"""Tests for 27,000 UZS subscription, teacher free access codes, token redaction, and deploy guard."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management.base import CommandError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.courses.models import Course
from apps.notifications.management.commands.run_bot import sanitize_bot_error
from apps.payments.manual import ManualReceiptProvider
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.tests.access_codes import (
    TEACHER_TESTS_MONTHLY_PRICE_UZS,
    redeem_teacher_access_code,
)
from apps.tests.access_policy import resolve_test_access
from apps.tests.models import (
    Choice,
    Question,
    TeacherTestAccessCode,
    TeacherTestAccessRedemption,
    Test,
)
from apps.tests.views_access_codes import RedeemTeacherAccessCodeView

User = get_user_model()


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _make_course_and_test(teacher, title: str, *, audience_mode="SUBSCRIBERS_ONLY", subject="uzbek"):
    course = Course.objects.create(
        title=f"{title} Course",
        slug=f"{title.lower().replace(' ', '-')}-{teacher.pk}",
        teacher=teacher,
        status=Course.Status.PUBLISHED,
    )
    test = Test.objects.create(
        title=title,
        course=course,
        created_by=teacher,
        subject=subject,
        status=Test.Status.PUBLISHED,
        access_type=Test.AccessType.PRO_ONLY if audience_mode == "SUBSCRIBERS_ONLY" else Test.AccessType.PUBLIC,
        audience_mode=audience_mode,
        time_limit_minutes=60,
        max_attempts=3,
    )
    q = Question.objects.create(test=test, text="Savol 1", question_type="single", position=1, points=1)
    Choice.objects.create(question=q, text="A javob", is_correct=True, position=1)
    Choice.objects.create(question=q, text="B javob", is_correct=False, position=2)
    return test


@pytest.fixture
def actors(db):
    teacher_a = User.objects.create_user(
        email="teacher_a@grandec.test", password="Password123!", first_name="UstozA", role="teacher"
    )
    teacher_b = User.objects.create_user(
        email="teacher_b@grandec.test", password="Password123!", first_name="UstozB", role="teacher"
    )
    student_1 = User.objects.create_user(
        email="student_1@grandec.test", password="Password123!", first_name="Oquvchi1", role="student"
    )
    student_2 = User.objects.create_user(
        email="student_2@grandec.test", password="Password123!", first_name="Oquvchi2", role="student"
    )
    plan_27k, _ = SubscriptionPlan.objects.update_or_create(
        plan_type="premium",
        defaults={
            "name": "Premium",
            "description": "27k monthly teacher tests",
            "price_monthly": Decimal("27000"),
            "duration_days": 30,
            "is_active": True,
            "is_public": True,
            "is_unlimited_tests": True,
            "unlimited_tests": True,
        },
    )
    test_a1 = _make_course_and_test(teacher_a, "Teacher A Mock 1")
    test_a2 = _make_course_and_test(teacher_a, "Teacher A Mock 2")
    test_b1 = _make_course_and_test(teacher_b, "Teacher B Mock 1")
    return {
        "teacher_a": teacher_a,
        "teacher_b": teacher_b,
        "student_1": student_1,
        "student_2": student_2,
        "plan_27k": plan_27k,
        "test_a1": test_a1,
        "test_a2": test_a2,
        "test_b1": test_b1,
    }


@pytest.mark.django_db
class TestMonthly27kSubscription:
    def test_active_27k_sub_unlocks_and_expired_blocks(self, actors):
        student = actors["student_1"]
        test_a1 = actors["test_a1"]
        plan = actors["plan_27k"]

        # Without sub -> denied
        assert resolve_test_access(student, test_a1, action="start").allowed is False

        # Active 27,000 UZS subscription -> allowed
        sub = UserSubscription.objects.create(
            user=student,
            plan=plan,
            status=UserSubscription.Status.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timedelta(days=30),
        )
        assert resolve_test_access(student, test_a1, action="start").allowed is True

        # Expired subscription -> blocked (403 on start API)
        sub.expires_at = timezone.now() - timedelta(seconds=1)
        sub.save(update_fields=["expires_at"])
        assert resolve_test_access(student, test_a1, action="start").allowed is False

        client = APIClient()
        client.force_authenticate(user=student)
        resp = client.post(f"/api/tests/{test_a1.pk}/start/", {}, format="json")
        assert resp.status_code == 403
        assert resp.data["reason_code"] == "DENIED_SUBSCRIPTION_REQUIRED"
        assert resp.data["access_reason"] == "DENIED_SUBSCRIPTION_REQUIRED"

        # QuickMockJoinView must also enforce 403 ACCESS_DENIED (never 400 / old attempt)
        test_a1.mock_code = "#MOCK-987"
        test_a1.save(update_fields=["mock_code"])
        join_resp = client.post(
            "/api/tests/mock/join/",
            {"code": "#MOCK-987", "auto_start": True},
            format="json",
        )
        assert join_resp.status_code == 403
        assert join_resp.data["reason_code"] == "DENIED_SUBSCRIPTION_REQUIRED"

    def test_manual_receipt_order_ignores_client_price_and_uses_27000(self, actors):
        receipt = ManualReceiptProvider.create_order(actors["student_1"], "premium")
        assert int(receipt.expected_amount) == TEACHER_TESTS_MONTHLY_PRICE_UZS
        assert int(receipt.amount) >= TEACHER_TESTS_MONTHLY_PRICE_UZS


@pytest.mark.django_db
class TestTeacherFreeAccessCodes:
    def test_single_test_code_unlocks_only_that_test(self, actors):
        t_a = actors["teacher_a"]
        s1 = actors["student_1"]
        code_obj = TeacherTestAccessCode.objects.create(
            teacher=t_a, test=actors["test_a1"], code="GR-ONLYONE1", max_uses=5
        )
        redemption, already = redeem_teacher_access_code(s1, "gr-onlyone1")
        assert already is False
        assert redemption.access_code_id == code_obj.pk

        assert resolve_test_access(s1, actors["test_a1"], action="start").reason_code == "ALLOWED_TEACHER_ACCESS_CODE"
        assert resolve_test_access(s1, actors["test_a2"], action="start").allowed is False
        assert resolve_test_access(s1, actors["test_b1"], action="start").allowed is False

    def test_all_own_tests_code_unlocks_only_that_teachers_tests(self, actors):
        t_a = actors["teacher_a"]
        s1 = actors["student_1"]
        TeacherTestAccessCode.objects.create(teacher=t_a, test=None, code="GR-ALLA0001")
        redeem_teacher_access_code(s1, "GR-ALLA0001")

        assert resolve_test_access(s1, actors["test_a1"], action="start").allowed is True
        assert resolve_test_access(s1, actors["test_a2"], action="start").allowed is True
        assert resolve_test_access(s1, actors["test_b1"], action="start").allowed is False

    def test_max_uses_idempotency_expiry_and_deactivation(self, actors):
        t_a = actors["teacher_a"]
        s1, s2 = actors["student_1"], actors["student_2"]
        c = TeacherTestAccessCode.objects.create(
            teacher=t_a, test=actors["test_a1"], code="GR-CAP12345", max_uses=1
        )
        # First redeem succeeds
        _, already1 = redeem_teacher_access_code(s1, "GR-CAP12345")
        assert already1 is False
        c.refresh_from_db()
        assert c.uses_count == 1

        # Duplicate redeem by same student is idempotent (no double increment)
        _, already2 = redeem_teacher_access_code(s1, "GR-CAP12345")
        assert already2 is True
        c.refresh_from_db()
        assert c.uses_count == 1
        assert TeacherTestAccessRedemption.objects.filter(access_code=c).count() == 1

        # Second student hits max_uses cap
        client = APIClient()
        client.force_authenticate(user=s2)
        resp = client.post("/api/v1/tests/access-codes/redeem/", {"code": "GR-CAP12345"}, format="json")
        assert resp.status_code == 400
        assert resp.data["code"] == "CODE_EXHAUSTED"

        # Expired code rejected
        c_exp = TeacherTestAccessCode.objects.create(
            teacher=t_a,
            test=actors["test_a1"],
            code="GR-EXP12345",
            expires_at=timezone.now() - timedelta(minutes=5),
        )
        r_exp = client.post("/api/v1/tests/access-codes/redeem/", {"code": c_exp.code}, format="json")
        assert r_exp.status_code == 400
        assert r_exp.data["code"] == "CODE_EXPIRED"

        # Deactivated code rejected
        c_off = TeacherTestAccessCode.objects.create(
            teacher=t_a, test=actors["test_a1"], code="GR-OFF12345", is_active=False
        )
        r_off = client.post("/api/v1/tests/access-codes/redeem/", {"code": c_off.code}, format="json")
        assert r_off.status_code == 400
        assert r_off.data["code"] == "CODE_INACTIVE"

    def test_inactive_teacher_and_unpublished_test_are_blocked(self, actors):
        t_a = actors["teacher_a"]
        s1, s2 = actors["student_1"], actors["student_2"]
        test_a1 = actors["test_a1"]
        code_obj = TeacherTestAccessCode.objects.create(
            teacher=t_a, test=test_a1, code="GR-EDGE0001", max_uses=5
        )
        redeem_teacher_access_code(s1, code_obj.code)
        assert resolve_test_access(s1, test_a1, action="start").allowed is True

        # Deactivating teacher immediately revokes both redemption and active access
        t_a.is_active = False
        t_a.save(update_fields=["is_active"])
        assert resolve_test_access(s1, test_a1, action="start").allowed is False

        client = APIClient()
        client.force_authenticate(user=s2)
        r_inactive_teacher = client.post("/api/v1/tests/access-codes/redeem/", {"code": code_obj.code}, format="json")
        assert r_inactive_teacher.status_code == 400
        assert r_inactive_teacher.data["code"] == "CODE_INACTIVE"

        # Re-activate teacher, unpublish single test -> redemption rejected without burning uses
        t_a.is_active = True
        t_a.save(update_fields=["is_active"])
        test_a1.status = Test.Status.DRAFT
        test_a1.save(update_fields=["status"])
        before_uses = TeacherTestAccessCode.objects.get(pk=code_obj.pk).uses_count
        r_draft = client.post("/api/v1/tests/access-codes/redeem/", {"code": code_obj.code}, format="json")
        assert r_draft.status_code == 400
        assert r_draft.data["code"] == "TEST_UNAVAILABLE"
        assert TeacherTestAccessCode.objects.get(pk=code_obj.pk).uses_count == before_uses

    def test_strict_rbac_and_throttle_config(self, actors):
        s_client = APIClient()
        s_client.force_authenticate(user=actors["student_1"])
        assert s_client.get("/api/v1/teacher/access-codes/").status_code == 403
        assert s_client.post("/api/v1/teacher/access-codes/", {}, format="json").status_code == 403

        ta_client = APIClient()
        ta_client.force_authenticate(user=actors["teacher_a"])
        # Cross-teacher test_id forbidden
        cross = ta_client.post(
            "/api/v1/teacher/access-codes/",
            {"test_id": actors["test_b1"].pk},
            format="json",
        )
        assert cross.status_code == 403

        # Invalid custom code charset rejected
        bad_code = ta_client.post(
            "/api/v1/teacher/access-codes/",
            {"test_id": actors["test_a1"].pk, "code": "BAD CODE!@#"},
            format="json",
        )
        assert bad_code.status_code == 400
        assert bad_code.data["error"] == "INVALID_CODE"

        # Own test allowed
        ok = ta_client.post(
            "/api/v1/teacher/access-codes/",
            {"test_id": actors["test_a1"].pk, "max_uses": 10},
            format="json",
        )
        assert ok.status_code == 201
        code_id = ok.data["id"]

        # Duplicate custom code returns 409 CODE_EXISTS
        dup = ta_client.post(
            "/api/v1/teacher/access-codes/",
            {"test_id": actors["test_a1"].pk, "code": ok.data["code"]},
            format="json",
        )
        assert dup.status_code == 409
        assert dup.data["error"] == "CODE_EXISTS"

        # Teacher B cannot view or deactivate Teacher A's code
        tb_client = APIClient()
        tb_client.force_authenticate(user=actors["teacher_b"])
        assert tb_client.get("/api/v1/teacher/access-codes/").data["results"] == []
        assert tb_client.post(f"/api/v1/teacher/access-codes/{code_id}/deactivate/").status_code == 404

        # Teacher A can deactivate own code
        deact = ta_client.post(f"/api/v1/teacher/access-codes/{code_id}/deactivate/")
        assert deact.status_code == 200
        assert deact.data["is_active"] is False

        # Throttle wired
        assert RedeemTeacherAccessCodeView.throttle_scope == "access-code-redeem"
        assert "access-code-redeem" in settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]


class TestCarryoverHardeningFixes:
    def test_sanitize_bot_error_redacts_token_shapes_and_chained_causes(self):
        from apps.notifications.management.commands.run_bot import _has_exception_named

        fake_part_a = "123456789"
        fake_part_b = "AA" + "x" * 33
        fake_token = f"{fake_part_a}:{fake_part_b}"
        msg = f"The token token_{fake_token} was rejected at /bot{fake_token}/getMe"
        sanitized = sanitize_bot_error(CommandError(msg))
        assert fake_token not in sanitized
        assert fake_part_b not in sanitized
        assert "[REDACTED" in sanitized

        # Chained exception containing a token and wrapped InvalidToken detection
        InvalidToken = type("InvalidToken", (Exception,), {})
        try:
            try:
                raise InvalidToken(f"Rejected {fake_token}")
            except Exception as inner:
                raise RuntimeError("Startup failed") from inner
        except Exception as outer:
            assert _has_exception_named(outer, "InvalidToken") is True
            chained_clean = sanitize_bot_error(outer)
            assert fake_token not in chained_clean
            assert "[REDACTED_TOKEN]" in chained_clean

    def test_remote_deploy_syncs_ims_image_tag_in_env_prod_safely(self, tmp_path):
        import os
        import stat
        import subprocess

        script = (Path(settings.BASE_DIR) / "deploy" / "remote-deploy.sh").read_text(encoding="utf-8")
        assert "IMS_IMAGE_TAG=" in script
        assert "chmod 600 .env.prod" in script
        assert ".last_good_tag" in script
        assert 'ENVIRON["IMS_IMAGE_TAG"]' in script
        assert 'sed -i "s|^IMS_IMAGE_TAG=' not in script

        # Execute the exact sync block against a temp .env.prod with special chars (&, |, \)
        env_file = tmp_path / ".env.prod"
        env_file.write_text("DB_PASSWORD=keep&me\nIMS_IMAGE_TAG=old-tag\nOTHER=1\n", encoding="utf-8")
        os.chmod(env_file, 0o600)
        special_tag = r"sha-abc&123|v2\test"
        snippet = (
            'if [ -f .env.prod ] && grep -q "^IMS_IMAGE_TAG=" .env.prod; then\n'
            '  (\n'
            '    umask 077\n'
            '    IMS_IMAGE_TAG="$IMS_IMAGE_TAG" awk \'\n'
            '      /^IMS_IMAGE_TAG=/ { print "IMS_IMAGE_TAG=" ENVIRON["IMS_IMAGE_TAG"]; next }\n'
            '      { print }\n'
            '    \' .env.prod > .env.prod.tmp\n'
            '    chmod 600 .env.prod.tmp\n'
            '    mv .env.prod.tmp .env.prod\n'
            '  )\n'
            '  chmod 600 .env.prod\n'
            'fi\n'
        )
        subprocess.run(
            ["bash", "-euo", "pipefail", "-c", snippet],
            cwd=tmp_path,
            env={**os.environ, "IMS_IMAGE_TAG": special_tag},
            check=True,
        )
        content = env_file.read_text(encoding="utf-8")
        assert f"IMS_IMAGE_TAG={special_tag}\n" in content
        assert "DB_PASSWORD=keep&me\n" in content
        assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
