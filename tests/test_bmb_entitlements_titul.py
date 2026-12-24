"""Tests for Phase 1-4: EntitlementService, TeacherFeatureGrant RBAC + AuditLog,
BMB subject normalizers, Titul PDF/Bulk/Excel export (+ formula escaping),
and unified Telegram Bot gating.
"""

from __future__ import annotations

import io
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import openpyxl
import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, TeacherFeatureGrant, User
from apps.courses.models import Course
from apps.notifications.bot.entitlement_gate import (
    bot_can_use_titul,
    bot_format_exam_summary,
)
from apps.payments.entitlement_service import EntitlementService
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.results.models import Result
from apps.tests.ai_analysis import ExamAnalysisSchema
from apps.tests.bmb_normalizers import (
    answers_match,
    parse_bulk_answer_keys,
    score_matching_item,
    score_multipart_open_item,
)
from apps.tests.models import Choice, Question, Test, TestAttempt


def _make_user(email: str, role: str = "student", *, superuser: bool = False) -> User:
    u = User.objects.create_user(
        email=email,
        password="StrongTestPassword123!",
        first_name="Test",
        last_name=role.title(),
        role=role,
        is_active=True,
    )
    if superuser:
        u.is_staff = True
        u.is_superuser = True
        u.save(update_fields=["is_staff", "is_superuser"])
    return u


def _make_pro_sub(user: User) -> UserSubscription:
    plan, _ = SubscriptionPlan.objects.get_or_create(
        plan_type="pro",
        defaults={"name": "PRO", "price_monthly": 49000, "price_yearly": 490000, "is_active": True},
    )
    return UserSubscription.objects.create(
        user=user,
        plan=plan,
        status=UserSubscription.Status.ACTIVE,
        expires_at=timezone.now() + timedelta(days=30),
    )


def _make_test_with_q(teacher: User) -> Test:
    course = Course.objects.create(title="BMB Course", teacher=teacher)
    test = Test.objects.create(
        title="Ona tili BMB Mock",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        created_by=teacher,
    )
    q = Question.objects.create(test=test, text="Savol 1", position=1, points=1)
    Choice.objects.create(question=q, text="A", is_correct=True, position=0)
    Choice.objects.create(question=q, text="B", is_correct=False, position=1)
    return test


@pytest.mark.django_db
class TestEntitlementsAndTeacherGrants:
    def test_free_blocked_and_pro_allowed_on_ai_analysis(self):
        cache.clear()
        teacher = _make_user("tch_ent@test.local", "teacher")
        free_student = _make_user("free_ent@test.local", "student")
        pro_student = _make_user("pro_ent@test.local", "student")
        _make_pro_sub(pro_student)

        test = _make_test_with_q(teacher)
        att_free = TestAttempt.objects.create(student=free_student, test=test, status=TestAttempt.Status.COMPLETED)
        res_free = Result.objects.create(
            attempt=att_free, student=free_student, test=test, course=test.course,
            total_questions=1, correct_answers=1, wrong_answers=0, unanswered=0,
            score=1, max_score=1, percentage=100, is_passed=True,
        )
        att_pro = TestAttempt.objects.create(student=pro_student, test=test, status=TestAttempt.Status.COMPLETED)
        res_pro = Result.objects.create(
            attempt=att_pro, student=pro_student, test=test, course=test.course,
            total_questions=1, correct_answers=1, wrong_answers=0, unanswered=0,
            score=1, max_score=1, percentage=100, is_passed=True,
        )

        client = APIClient()
        client.force_authenticate(user=free_student)
        r_free = client.post(f"/api/v1/results/{res_free.pk}/ai-analysis/")
        assert r_free.status_code == 403
        assert r_free.json()["code"] == "PRO_REQUIRED"
        assert r_free.json()["upgrade_url"] == "/profile?tab=billing"

        parsed = ExamAnalysisSchema(
            strengths=["Fonetika", "Grammatika"],
            weak_topics=["Sintaksis"],
            level_explanation="100% natija.",
            study_plan_3_days=["1-kun", "2-kun", "3-kun"],
        )
        mock_out = SimpleNamespace(success=True, parsed=parsed, model_used="mock", fallback_used=False, error_code="")
        client.force_authenticate(user=pro_student)
        with patch("apps.tests.ai_analysis.AIRouterService.chat", return_value=mock_out):
            r_pro = client.post(f"/api/v1/results/{res_pro.pk}/ai-analysis/")
        assert r_pro.status_code == 200
        assert r_pro.json()["ok"] is True

    def test_titul_strictly_requires_admin_grant_and_audits(self):
        admin = _make_user("adm_grant@test.local", "admin", superuser=True)
        teacher = _make_user("tch_grant@test.local", "teacher")
        student = _make_user("std_grant@test.local", "student")
        test = _make_test_with_q(teacher)

        client = APIClient()

        # Ungranted teacher -> 403 on all Titul/OMR endpoints
        client.force_authenticate(user=teacher)
        for method, url in (
            ("get", f"/api/v1/tests/{test.pk}/titul-pdf/"),
            ("post", f"/api/v1/tests/{test.pk}/titul-bulk-entry/"),
            ("get", f"/api/v1/tests/{test.pk}/export-excel/"),
            ("post", f"/api/v1/tests/{test.pk}/titul-recalculate/"),
            ("get", "/api/v1/tests/scan-omr/"),
        ):
            resp = getattr(client, method)(url)
            assert resp.status_code == 403, f"Expected 403 on {url}, got {resp.status_code}"
            assert resp.json()["code"] == "TITUL_ADMIN_APPROVAL_REQUIRED"

        # Student cannot call admin grant endpoint
        client.force_authenticate(user=student)
        assert client.post(f"/api/v1/panel/teachers/{teacher.pk}/grants/").status_code == 403

        # Admin grants titul_omr with quota -> audit log written
        client.force_authenticate(user=admin)
        g_resp = client.post(
            f"/api/v1/panel/teachers/{teacher.pk}/grants/",
            {"feature": "titul_omr", "is_active": True, "monthly_scan_limit": 2, "notes": "Verified teacher"},
            format="json",
        )
        assert g_resp.status_code == 201
        assert AdministrativeAuditEvent.objects.filter(
            actor_id=admin.pk, subject_id=teacher.pk, action="teacher_grant_enable"
        ).exists()

        # Granted teacher -> PDF, bulk entry, recalculate, Excel with formula escaping
        client.force_authenticate(user=teacher)
        pdf_resp = client.get(f"/api/v1/tests/{test.pk}/titul-pdf/?bubbles=35&options=4")
        assert pdf_resp.status_code == 200
        assert pdf_resp.content.startswith(b"%PDF")

        bulk_resp = client.post(
            f"/api/v1/tests/{test.pk}/titul-bulk-entry/",
            {"rows": [{"student_name": "=CMD()", "answers": "1A"}]},
            format="json",
        )
        assert bulk_resp.status_code == 201
        assert bulk_resp.json()["created_count"] == 1

        recalc_resp = client.post(f"/api/v1/tests/{test.pk}/titul-recalculate/")
        assert recalc_resp.status_code == 200
        assert recalc_resp.json()["scoring_mode"] == "Dastlabki hisob"

        # Verify Excel 3 sheets & formula-injection escaping
        test.title = "=HYPERLINK('http://evil')"
        test.save(update_fields=["title"])
        xlsx_resp = client.get(f"/api/v1/tests/{test.pk}/export-excel/")
        assert xlsx_resp.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
        assert wb.sheetnames == ["Natijalar", "Savol tahlili", "Xulosa"]
        test_cell = wb["Xulosa"].cell(row=2, column=2).value
        assert not str(test_cell).startswith("=")

        # Expired grant -> 403 again
        grant = TeacherFeatureGrant.objects.get(teacher=teacher, feature="titul_omr")
        grant.expires_at = timezone.now() - timedelta(minutes=1)
        grant.save(update_fields=["expires_at"])
        assert client.get(f"/api/v1/tests/{test.pk}/titul-pdf/").status_code == 403

        # Quota consumption check
        grant.expires_at = timezone.now() + timedelta(days=10)
        grant.save(update_fields=["expires_at"])
        assert grant.consume_scan(1) is True
        assert grant.consume_scan(1) is True
        assert grant.consume_scan(1) is False  # quota=2 exhausted
        assert EntitlementService.can_use_titul_omr(teacher, check_quota=True) is False


class TestBmbNormalizersAndPartialCredit:
    def test_uzbek_apostrophe_normalization(self):
        assert answers_match("o‘zbek tili", "o'zbek tili", subject="ona_tili")
        assert answers_match("Gʼolib", "g'olib", subject="ona_tili")

    def test_numeric_fraction_and_decimal_tolerance(self):
        assert answers_match("0,5", "1/2", subject="matematika")
        assert answers_match("0.5000", "1/2", subject="fizika")
        assert not answers_match("0.6", "1/2", subject="matematika")

    def test_chemistry_subscript_normalization(self):
        assert answers_match("H₂SO₄", "H2SO4", subject="kimyo")

    def test_matching_and_multipart_partial_credit(self):
        m_res = score_matching_item({"33": "A", "34": "B", "35": "F"}, {"33": "A", "34": "C", "35": "F"}, max_points=3.0)
        assert m_res["correct"] == 2
        assert m_res["score"] == 2.0
        assert m_res["is_partial"] is True

        p_res = score_multipart_open_item({"a": "0,5", "b": "wrong"}, {"a": "1/2", "b": "2"}, subject="matematika", part_points=1.5)
        assert p_res["score"] == 1.5
        assert p_res["max_score"] == 3.0
        assert p_res["parts"] == {"a": True, "b": False}

    def test_bulk_key_parser(self):
        parsed = parse_bulk_answer_keys("1a 2B 35-d\n36a: H2SO4\n36b: 0.5")
        assert parsed["1"] == "A"
        assert parsed["2"] == "B"
        assert parsed["35"] == "D"
        assert parsed["36a"] == "H2SO4"
        assert parsed["36b"] == "0.5"


@pytest.mark.django_db
class TestUnifiedBotGating:
    def test_bot_gating_mirrors_entitlement_service(self):
        free_user = _make_user("bot_free@test.local", "student")
        pro_user = _make_user("bot_pro@test.local", "student")
        _make_pro_sub(pro_user)
        teacher = _make_user("bot_tch@test.local", "teacher")

        allowed, msg = bot_can_use_titul(teacher)
        assert allowed is False
        assert "admin" in msg.lower()

        free_txt = bot_format_exam_summary(
            free_user, raw_score=20, max_score=45, percentage=44.4,
            grade="C", reason="test reason", missed_items=["1", "2"], study_plan=["Day 1"],
        )
        assert "Xom ball: 20 / 45" in free_txt
        assert "test reason" not in free_txt
        assert "PRO" in free_txt

        pro_txt = bot_format_exam_summary(
            pro_user, raw_score=38, max_score=45, percentage=84.4,
            grade="A", reason="Barqaror", missed_items=["12", "36a"], study_plan=["1-kun: mashq"],
        )
        assert "Daraja: A" in pro_txt
        assert "Sabab: Barqaror" in pro_txt
        assert "1-kun: mashq" in pro_txt
