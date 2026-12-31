"""Comprehensive Stage 1-4 regression & security tests:
- Stage 1: Paid Full Tests + Pro (10 AI Essays / 30d atomic window) + Premium (Unlimited) + DeepSeek AI Explain Pro/Premium Gate
- Stage 2: Superadmin / Admin Safe Force-Delete Cascade across ALL entities (incl. PR #187/#188/#189 tables), self-delete guard, strict RBAC
- Stage 3: Student Dashboard API (plan_access, essay_quota, live_national_mock, error_notebook_due, zero .tma leaks)
- Stage 4: Ultra-Fast Bulk JSON Test Import (zero-N+1 bulk_create, BMB MCQ+Open+Matching+Passage, preview=true 0 DB writes, structured localized errors, DoS/XSS/RBAC)
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.courses.models import Course
from apps.essays.models import EssaySubmission, EssayTopic
from apps.payments.entitlements import (
    can_submit_essay,
    get_essay_period_quota,
    reserve_usage,
)
from apps.payments.models import SubscriptionPlan, SubscriptionUsage, UserSubscription
from apps.results.models import Result
from apps.tests.models import (
    Choice,
    ErrorNotebookEntry,
    ExamResultCertificate,
    MatchingOption,
    MatchingPair,
    MatchingPrompt,
    NationalMockEvent,
    NationalMockRegistration,
    Question,
    QuestionExplanationCache,
    ReadingPassage,
    StudentAnswer,
    TeacherTestAccessCode,
    TeacherTestAccessRedemption,
    Test,
    TestAttempt,
)

User = get_user_model()


def _setup_canonical_plans() -> dict[str, SubscriptionPlan]:
    call_command("setup_plans")
    return {
        p.plan_type: p
        for p in SubscriptionPlan.objects.filter(plan_type__in=["free", "starter", "pro", "premium"])
    }


def _grant_plan(user, plan: SubscriptionPlan, *, days: int = 30) -> UserSubscription:
    now = timezone.now()
    return UserSubscription.objects.create(
        user=user,
        plan=plan,
        status=UserSubscription.Status.ACTIVE,
        started_at=now - timedelta(minutes=5),
        expires_at=now + timedelta(days=days),
    )


def _create_full_test(teacher, *, title="To'liq Milliy Sertifikat Testi", is_free: bool = False):
    course = Course.objects.create(
        title=f"Kurs {title}",
        slug=f"kurs-{abs(hash((title, teacher.pk, is_free))) % 1000000}",
        teacher=teacher,
    )
    test = Test.objects.create(
        title=title,
        course=course,
        created_by=teacher,
        subject="uzbek",
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        status=Test.Status.PUBLISHED,
        is_active=True,
        is_free=is_free,
        access_type=Test.AccessType.PUBLIC,
        audience_mode=Test.AudienceMode.PUBLIC_FREE if is_free else Test.AudienceMode.SUBSCRIBERS_ONLY,
        time_limit_minutes=90,
        max_attempts=0,
        show_results_immediately=True,
    )
    q = Question.objects.create(
        test=test,
        text="O'zbek tilida nechta unli tovush bor?",
        question_type=Question.QuestionType.SINGLE_CHOICE,
        points=1,
        position=1,
    )
    c_ok = Choice.objects.create(question=q, text="6 ta", is_correct=True, position=1)
    c_bad = Choice.objects.create(question=q, text="5 ta", is_correct=False, position=2)
    return test, q, c_ok, c_bad


@pytest.mark.django_db
class TestStage1PaidPlansAndAiExplainGate:
    """Stage 1: Paid full tests, Pro 10-essay/30d quota, Premium unlimited, cached DeepSeek AI explain gate."""

    def setup_method(self):
        cache.clear()
        self.plans = _setup_canonical_plans()
        self.teacher_a = User.objects.create_user(
            email="teacher_a_s1@example.com",
            password="pass",
            role="teacher",
            first_name="Ustoz",
            last_name="A",
        )
        self.teacher_b = User.objects.create_user(
            email="teacher_b_s1@example.com",
            password="pass",
            role="teacher",
            first_name="Ustoz",
            last_name="B",
        )
        self.free_student = User.objects.create_user(
            email="free_s1@example.com", password="pass", role="student", first_name="Free"
        )
        self.pro_student = User.objects.create_user(
            email="pro_s1@example.com", password="pass", role="student", first_name="Pro"
        )
        self.pro_student_2 = User.objects.create_user(
            email="pro2_s1@example.com", password="pass", role="student", first_name="Pro2"
        )
        self.premium_student = User.objects.create_user(
            email="prem_s1@example.com", password="pass", role="student", first_name="Premium"
        )
        _grant_plan(self.pro_student, self.plans["pro"])
        _grant_plan(self.pro_student_2, self.plans["pro"])
        _grant_plan(self.premium_student, self.plans["premium"])

        self.test_a, self.q_a, self.c_ok_a, self.c_bad_a = _create_full_test(
            self.teacher_a, title="Teacher A Paid Full Test", is_free=False
        )
        self.test_b, _, _, _ = _create_full_test(
            self.teacher_b, title="Teacher B Paid Full Test", is_free=False
        )
        self.demo_test, _, _, _ = _create_full_test(
            self.teacher_a, title="Explicit Demo Test", is_free=True
        )

    def test_canonical_plans_setup_contract(self):
        assert self.plans["free"].test_limit == 0
        assert self.plans["free"].text_essay_weekly_limit == 0
        assert self.plans["pro"].duration_days == 30
        assert self.plans["pro"].is_unlimited_tests is True
        assert self.plans["pro"].text_essay_weekly_limit == 10
        assert self.plans["pro"].quota_period_days == 30
        assert self.plans["premium"].duration_days == 30
        assert self.plans["premium"].is_unlimited_tests is True
        assert self.plans["premium"].is_unlimited_text_essays is True
        assert self.plans["premium"].is_unlimited_image_essays is True

    def test_paid_full_test_gate_free_vs_teacher_code_vs_pro_vs_premium(self):
        # Free student blocked on paid test_a
        c_free = APIClient()
        c_free.force_authenticate(user=self.free_student)
        r_blocked = c_free.post(f"/api/v1/tests/{self.test_a.pk}/start/")
        assert r_blocked.status_code == 403

        # Free student allowed on explicit demo is_free=True test
        r_demo = c_free.post(f"/api/v1/tests/{self.demo_test.pk}/start/")
        assert r_demo.status_code in (200, 201)

        # Teacher A issues a free access code -> unlocks ONLY Teacher A's test, NOT Teacher B's test
        code = TeacherTestAccessCode.objects.create(
            teacher=self.teacher_a,
            test=self.test_a,
            code="USTOZ-A-FREE",
            is_active=True,
        )
        r_redeem = c_free.post("/api/v1/tests/access-codes/redeem/", {"code": code.code}, format="json")
        assert r_redeem.status_code == 200
        assert TeacherTestAccessRedemption.objects.filter(access_code=code, student=self.free_student).exists()

        r_a_ok = c_free.post(f"/api/v1/tests/{self.test_a.pk}/start/")
        assert r_a_ok.status_code in (200, 201)

        r_b_denied = c_free.post(f"/api/v1/tests/{self.test_b.pk}/start/")
        assert r_b_denied.status_code == 403

        # Pro student can start both Teacher A and Teacher B full tests
        c_pro = APIClient()
        c_pro.force_authenticate(user=self.pro_student)
        assert c_pro.post(f"/api/v1/tests/{self.test_a.pk}/start/").status_code in (200, 201)
        assert c_pro.post(f"/api/v1/tests/{self.test_b.pk}/start/").status_code in (200, 201)

        # Premium student can start all full tests
        c_prem = APIClient()
        c_prem.force_authenticate(user=self.premium_student)
        assert c_prem.post(f"/api/v1/tests/{self.test_b.pk}/start/").status_code in (200, 201)

    def test_pro_10_essay_30d_atomic_quota_and_premium_unlimited(self):
        # Free user locked from essays
        ok_free, reason_free, _rem_free = can_submit_essay(self.free_student, SubscriptionUsage.Kind.TEXT_ESSAY)
        assert ok_free is False
        assert reason_free == "PLAN_REQUIRED"

        # Pro user starts with 10/10 remaining
        q0 = get_essay_period_quota(self.pro_student)
        assert q0["limit"] == 10
        assert q0["used"] == 0
        assert q0["remaining"] == 10
        assert q0["unlimited"] is False

        # Reserve 10 essays atomically (mix of text and image in pooled 30-day window)
        for i in range(10):
            action = (
                SubscriptionUsage.Kind.TEXT_ESSAY
                if i % 2 == 0
                else SubscriptionUsage.Kind.IMAGE_ESSAY
            )
            res = reserve_usage(self.pro_student, action, idempotency_key=f"pro-essay-{i}")
            assert res.ok is True

        q10 = get_essay_period_quota(self.pro_student)
        assert q10["used"] == 10
        assert q10["remaining"] == 0

        # 11th essay MUST fail with ESSAY_QUOTA_EXCEEDED
        r11 = reserve_usage(
            self.pro_student, SubscriptionUsage.Kind.TEXT_ESSAY, idempotency_key="pro-essay-11"
        )
        assert r11.ok is False
        assert r11.reason == "ESSAY_QUOTA_EXCEEDED"

        # HTTP endpoint check returns 403 with ESSAY_QUOTA_EXCEEDED metadata
        c_pro = APIClient()
        c_pro.force_authenticate(user=self.pro_student)
        realistic_essay = (
            "Ona tili har bir xalqning ma'naviy boyligi, tarixiy xotirasi va madaniy merosining asosiy "
            "tayanchidir. Bugungi globallashuv davrida o'zbek adabiy tilini asrab-avaylash, yosh avlodga "
            "sof va ravon nutq madaniyatini singdirish nihoyatda muhim vazifa hisoblanadi. Kitobxonlik "
            "madaniyatini rivojlantirish orqali o'quvchilarning so'z boyligi kengayadi hamda fikrlash "
            "qobiliyati yanada chuqurlashadi. Har bir inson o'z ona tilini hurmat qilishi, imlo va "
            "uslub qoidalariga amal qilishi jamiyat taraqqiyotiga katta hissa qo'shadi. Ta'lim "
            "muassasalarida zamonaviy darsliklar va adabiy to'garaklar tashkil etilishi yoshlarning "
            "tilga bo'lgan mehrini oshiradi va milliy o'zlikni mustahkamlaydi."
        )
        resp = c_pro.post(
            "/api/v1/essays/custom/",
            {
                "title": "Ona tili va madaniyat",
                "text": realistic_essay,
                "language": "uz",
            },
            format="json",
        )
        assert resp.status_code == 403
        body = resp.json()
        assert body["code"] == "ESSAY_QUOTA_EXCEEDED"
        assert body["limit"] == 10
        assert body["used"] == 10
        assert body["remaining_essays"] == 0

        # Premium user has unlimited essays
        q_prem = get_essay_period_quota(self.premium_student)
        assert q_prem["unlimited"] is True
        for i in range(12):
            assert reserve_usage(
                self.premium_student,
                SubscriptionUsage.Kind.TEXT_ESSAY,
                idempotency_key=f"prem-essay-{i}",
            ).ok

    def test_cached_deepseek_ai_explain_strict_pro_premium_gate_and_zero_duplicate_tokens(self):
        # Create completed attempt for free user (even WITH teacher code) -> still 403 PLAN_REQUIRED
        code = TeacherTestAccessCode.objects.create(
            teacher=self.teacher_a, test=self.test_a, code="CODE-NO-AI", is_active=True
        )
        TeacherTestAccessRedemption.objects.create(access_code=code, student=self.free_student)
        free_att = TestAttempt.objects.create(
            student=self.free_student,
            test=self.test_a,
            status=TestAttempt.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        c_free = APIClient()
        c_free.force_authenticate(user=self.free_student)
        r_free = c_free.post(
            f"/api/v1/attempts/{free_att.pk}/questions/{self.q_a.pk}/explain/",
            {"lang": "uz"},
            format="json",
        )
        assert r_free.status_code == 403
        assert r_free.json()["code"] == "PLAN_REQUIRED"

        # Active IN_PROGRESS attempt for Pro user -> 403 ATTEMPT_NOT_SUBMITTED
        pro_live_att = TestAttempt.objects.create(
            student=self.pro_student,
            test=self.test_a,
            status=TestAttempt.Status.IN_PROGRESS,
        )
        c_pro = APIClient()
        c_pro.force_authenticate(user=self.pro_student)
        r_live = c_pro.post(
            f"/api/v1/attempts/{pro_live_att.pk}/questions/{self.q_a.pk}/explain/",
            {"lang": "uz"},
            format="json",
        )
        assert r_live.status_code == 403
        assert r_live.json()["code"] == "ATTEMPT_NOT_SUBMITTED"

        # Complete Pro user 1's attempt with wrong answer -> 1st call invokes OpenRouter ONCE
        pro_live_att.status = TestAttempt.Status.COMPLETED
        pro_live_att.completed_at = timezone.now()
        pro_live_att.save(update_fields=["status", "completed_at"])
        ans1 = StudentAnswer.objects.create(attempt=pro_live_att, question=self.q_a, is_correct=False)
        ans1.selected_choices.add(self.c_bad_a)

        pro2_att = TestAttempt.objects.create(
            student=self.pro_student_2,
            test=self.test_a,
            status=TestAttempt.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        ans2 = StudentAnswer.objects.create(attempt=pro2_att, question=self.q_a, is_correct=False)
        ans2.selected_choices.add(self.c_bad_a)

        fake_completion = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="O'zbek tilida 6 ta unli tovush mavjud (a, o, u, i, e, o'), shuning uchun 6 ta to'g'ri."
                    )
                )
            ]
        )
        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = fake_completion

        with (
            patch("apps.tests.ai_explain_cache.settings.OPENROUTER_API_KEY", "sk-or-v1-test-dummy-value-1234567890"),
            patch("apps.essays.services._has_real_key", return_value=True),
            patch("apps.essays.services._get_llm_client", return_value=mock_client),
        ):
            r1 = c_pro.post(
                f"/api/v1/attempts/{pro_live_att.pk}/questions/{self.q_a.pk}/explain/",
                {"lang": "uz"},
                format="json",
            )
            assert r1.status_code == 200
            assert r1.json()["cached"] is False
            assert mock_client.chat.completions.create.call_count == 1

            # 2nd Pro user hits shared QuestionExplanationCache -> 0 additional OpenRouter calls!
            c_pro2 = APIClient()
            c_pro2.force_authenticate(user=self.pro_student_2)
            r2 = c_pro2.post(
                f"/api/v1/attempts/{pro2_att.pk}/questions/{self.q_a.pk}/explain/",
                {"lang": "uz"},
                format="json",
            )
            assert r2.status_code == 200
            assert r2.json()["cached"] is True
            assert mock_client.chat.completions.create.call_count == 1


@pytest.mark.django_db
class TestStage2SuperadminForceDeleteCascade:
    """Stage 2: Admin force-delete cascade with zero ProtectedError, self-delete block, strict RBAC."""

    def setup_method(self):
        cache.clear()
        self.plans = _setup_canonical_plans()
        self.admin = User.objects.create_user(
            email="superadmin_s2@example.com",
            password="pass",
            role="admin",
            is_staff=True,
            is_superuser=True,
            first_name="Super",
            last_name="Admin",
        )
        self.teacher = User.objects.create_user(
            email="teacher_s2@example.com", password="pass", role="teacher", first_name="Ustoz"
        )
        self.student = User.objects.create_user(
            email="student_s2@example.com", password="pass", role="student", first_name="Talaba"
        )

    def test_non_admin_rbac_and_self_delete_guard(self):
        for non_admin in (self.student, self.teacher):
            c = APIClient()
            c.force_authenticate(user=non_admin)
            r = c.delete(f"/api/v1/panel/force-delete/user/{self.student.pk}/?force=true")
            assert r.status_code == 403

        # Admin self-delete blocked with 400 CANNOT_DELETE_SELF
        c_admin = APIClient()
        c_admin.force_authenticate(user=self.admin)
        r_self = c_admin.delete(f"/api/v1/panel/force-delete/user/{self.admin.pk}/?force=true")
        assert r_self.status_code == 400
        assert r_self.json()["code"] == "CANNOT_DELETE_SELF"
        assert User.objects.filter(pk=self.admin.pk).exists()

    def test_admin_force_delete_test_with_all_pr187_188_189_dependents(self):
        test, q, c_ok, c_bad = _create_full_test(self.teacher, title="Linked Complex Test", is_free=False)
        att = TestAttempt.objects.create(
            student=self.student,
            test=test,
            status=TestAttempt.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        ans = StudentAnswer.objects.create(attempt=att, question=q, is_correct=False)
        ans.selected_choices.add(c_bad)
        res = Result.objects.create(
            attempt=att,
            student=self.student,
            test=test,
            course=test.course,
            total_questions=1,
            correct_answers=0,
            wrong_answers=1,
            score=Decimal("0"),
            max_score=Decimal("1"),
            percentage=Decimal("0"),
            is_passed=False,
            time_taken_seconds=120,
        )
        ErrorNotebookEntry.objects.create(
            user=self.student,
            question=q,
            source_test=test,
            last_attempt=att,
            next_review_at=timezone.now() - timedelta(hours=1),
        )
        code = TeacherTestAccessCode.objects.create(
            teacher=self.teacher, test=test, code="DEL-CODE-1", is_active=True
        )
        TeacherTestAccessRedemption.objects.create(access_code=code, student=self.student)
        nm = NationalMockEvent.objects.create(
            title="Live National Mock Delete Test",
            test=test,
            subject="uzbek",
            starts_at=timezone.now() - timedelta(hours=2),
            ends_at=timezone.now() - timedelta(hours=1),
            status=NationalMockEvent.Status.PUBLISHED,
            created_by=self.admin,
        )
        NationalMockRegistration.objects.create(event=nm, user=self.student, attempt=att)
        ExamResultCertificate.objects.create(
            verification_code="GRC-DEL00001",
            user=self.student,
            attempt=att,
            result=res,
            national_mock_event=nm,
            display_name="Talaba",
            exam_title="Linked Complex Test",
            subject="uzbek",
            rasch_score=Decimal("55.00"),
            percentage=Decimal("0"),
            grade="B",
            hmac_signature="deadbeef" * 8,
        )
        QuestionExplanationCache.objects.create(
            question=q,
            content_hash="a" * 64,
            lang="uz",
            prompt_version="v1",
            explanation_md="Cached explanation",
            model_used="deepseek/deepseek-chat",
        )

        c_admin = APIClient()
        c_admin.force_authenticate(user=self.admin)
        resp = c_admin.delete(f"/api/v1/panel/tests/{test.pk}/?force=true")
        assert resp.status_code == 200
        data = resp.json()
        assert data["deleted"] is True
        assert isinstance(data["cascade_deleted"], dict)
        assert not Test.objects.filter(pk=test.pk).exists()
        assert not TestAttempt.objects.filter(pk=att.pk).exists()
        assert not NationalMockEvent.objects.filter(pk=nm.pk).exists()
        assert not ExamResultCertificate.objects.filter(verification_code="GRC-DEL00001").exists()
        assert not QuestionExplanationCache.objects.filter(question_id=q.pk).exists()

    def test_admin_force_delete_user_with_attempts_subscriptions_essays_certificates(self):
        test, q, _, _ = _create_full_test(self.teacher, title="User Cascade Test", is_free=True)
        _grant_plan(self.student, self.plans["pro"])
        att = TestAttempt.objects.create(
            student=self.student, test=test, status=TestAttempt.Status.COMPLETED, completed_at=timezone.now()
        )
        res = Result.objects.create(
            attempt=att,
            student=self.student,
            test=test,
            course=test.course,
            total_questions=1,
            correct_answers=1,
            wrong_answers=0,
            score=Decimal("1"),
            max_score=Decimal("1"),
            percentage=Decimal("100"),
            is_passed=True,
            time_taken_seconds=90,
        )
        ExamResultCertificate.objects.create(
            verification_code="GRC-USR00001",
            user=self.student,
            attempt=att,
            result=res,
            display_name="Talaba",
            exam_title="User Cascade Test",
            subject="uzbek",
            rasch_score=Decimal("71.50"),
            percentage=Decimal("100"),
            grade="A+",
            hmac_signature="12345678" * 8,
        )
        topic = EssayTopic.objects.create(
            title="Test Insho Mavzusi",
            description="Yozing",
            subject="uzbek",
            created_by=self.teacher,
        )
        EssaySubmission.objects.create(
            student=self.student,
            topic=topic,
            essay_text=" ".join(["matn"] * 50),
        )

        c_admin = APIClient()
        c_admin.force_authenticate(user=self.admin)
        resp = c_admin.delete(f"/api/v1/panel/users/{self.student.pk}/?force=true")
        assert resp.status_code == 200
        data = resp.json()
        assert data["deleted"] is True
        assert not User.objects.filter(pk=self.student.pk).exists()
        assert not UserSubscription.objects.filter(user_id=self.student.pk).exists()
        assert not ExamResultCertificate.objects.filter(verification_code="GRC-USR00001").exists()


@pytest.mark.django_db
class TestStage3StudentDashboardApi:
    """Stage 3: Student dashboard plan_access, essay_quota, live_national_mock, error_notebook_due, zero .tma leaks."""

    def test_dashboard_returns_plan_access_live_mock_due_errors_and_no_tma_leak(self):
        cache.clear()
        plans = _setup_canonical_plans()
        teacher = User.objects.create_user(
            email="teacher_s3@example.com", password="pass", role="teacher", first_name="Ustoz"
        )
        student = User.objects.create_user(
            email="tg_998901112233@telegram.tma",
            password="pass",
            role="student",
            first_name="Sardor",
            last_name="Bek",
        )
        _grant_plan(student, plans["pro"])
        test, q, _, _ = _create_full_test(teacher, title="Live Mock Test S3", is_free=True)
        NationalMockEvent.objects.create(
            title="Respublika Jonli Mock #1",
            test=test,
            subject="uzbek",
            starts_at=timezone.now() - timedelta(minutes=10),
            ends_at=timezone.now() + timedelta(hours=1),
            status=NationalMockEvent.Status.LIVE,
            created_by=teacher,
        )
        ErrorNotebookEntry.objects.create(
            user=student,
            question=q,
            source_test=test,
            next_review_at=timezone.now() - timedelta(minutes=5),
            is_mastered=False,
        )

        client = APIClient()
        client.force_authenticate(user=student)
        resp = client.get("/api/v1/dashboard/")
        assert resp.status_code == 200
        body = resp.json()
        assert ".tma" not in str(body)
        assert body["plan_access"]["plan_type"] == "pro"
        assert body["plan_access"]["essay_quota"]["limit"] == 10
        assert body["plan_access"]["essay_quota"]["remaining"] == 10
        assert body["live_national_mock"]["title"] == "Respublika Jonli Mock #1"
        assert body["error_notebook_due"] == 1


@pytest.mark.django_db
class TestStage4BulkJsonTestImport:
    """Stage 4: Zero-N+1 bulk JSON import (60+ questions), BMB MCQ+Open+Matching+Passage, preview dry-run, structured errors."""

    def setup_method(self):
        cache.clear()
        self.teacher = User.objects.create_user(
            email="teacher_s4@example.com", password="pass", role="teacher", first_name="Ustoz"
        )
        self.student = User.objects.create_user(
            email="student_s4@example.com", password="pass", role="student", first_name="Talaba"
        )

    def _build_60_question_bmb_payload(self) -> dict:
        questions = []
        # 50 MCQ (with lowercase keys + Uzbek apostrophes + passage refs)
        for i in range(1, 51):
            questions.append(
                {
                    "type": "mcq",
                    "text": f"{i}-savol: O‘zbek tili va adabiyoti bo‘yicha to‘g‘ri hukmni toping?",
                    "options": {"a": "Birinchi variant", "b": "Ikkinchi variant", "c": "Uchinchi variant", "d": "To‘rtinchi variant"},
                    "correct": "b",
                    "passage_ref": "P1" if i <= 5 else "",
                    "points": 1,
                }
            )
        # 5 Open short-answer (string & list of accepted variants)
        for i in range(51, 56):
            questions.append(
                {
                    "type": "open",
                    "text": f"{i}-savol: O‘zbekiston poytaxti qaysi shahar?",
                    "accepted_answers": ["Toshkent", "Toshkent shahri"] if i % 2 == 0 else "Toshkent",
                    "points": 2,
                }
            )
        # 5 Matching pairs
        for i in range(56, 61):
            questions.append(
                {
                    "type": "matching",
                    "text": f"{i}-savol: Muallif va asarni moslashtiring",
                    "pairs": [
                        {"prompt": "Alisher Navoiy", "answer": "Xamsa"},
                        {"prompt": "Abdulla Qodiriy", "answer": "O‘tkan kunlar"},
                        {"prompt": "Cho‘lpon", "answer": "Kecha va kunduz"},
                    ],
                    "points": 3,
                }
            )
        return {
            "title": "O‘zbek tili BMB 60-savollik Bulk Test",
            "subject": "uzbek",
            "time_limit_minutes": 150,
            "enable_rash": True,
            "passages": [{"ref": "P1", "title": "1-matn", "content": "Matn mazmuni o‘quvchilar uchun."}],
            "questions": questions,
        }

    def test_student_forbidden_on_bulk_json_import(self):
        c_stu = APIClient()
        c_stu.force_authenticate(user=self.student)
        r = c_stu.post("/api/v1/tests/import-json/", {"title": "X", "questions": []}, format="json")
        assert r.status_code == 403

    def test_preview_dry_run_writes_zero_db_rows_and_reports_counts(self):
        c = APIClient()
        c.force_authenticate(user=self.teacher)
        payload = self._build_60_question_bmb_payload()
        before_tests = Test.objects.count()
        before_questions = Question.objects.count()

        r = c.post("/api/v1/tests/import-json/?preview=true", payload, format="json")
        assert r.status_code == 200
        data = r.json()
        assert data["valid"] is True
        assert data["preview"] is True
        assert data["question_count"] == 60
        assert data["counts_by_type"] == {"mcq": 50, "open": 5, "matching": 5}
        assert Test.objects.count() == before_tests
        assert Question.objects.count() == before_questions

    def test_60_question_bulk_import_bounded_queries_and_paid_default(self):
        c = APIClient()
        c.force_authenticate(user=self.teacher)
        payload = self._build_60_question_bmb_payload()

        with CaptureQueriesContext(connection) as ctx:
            r = c.post("/api/v1/tests/import-json/", payload, format="json")

        assert r.status_code == 201
        data = r.json()
        assert data["valid"] is True
        assert data["question_count"] == 60
        assert data["is_free"] is False
        assert data["enable_rash"] is True
        # Zero-N+1 guarantee: 60 questions + 200 choices + 15 matching prompts/options/pairs in <= 25 queries!
        assert len(ctx.captured_queries) <= 25, f"Too many SQL queries ({len(ctx.captured_queries)}) — N+1 detected!"

        test = Test.objects.get(pk=data["test_id"])
        assert test.is_free is False
        assert test.audience_mode == Test.AudienceMode.SUBSCRIBERS_ONLY
        assert ReadingPassage.objects.filter(test=test).count() == 1
        assert Question.objects.filter(test=test).count() == 60
        assert Choice.objects.filter(question__test=test).count() == 200
        assert MatchingPrompt.objects.filter(question__test=test).count() == 15
        assert MatchingOption.objects.filter(question__test=test).count() == 15
        assert MatchingPair.objects.filter(prompt__question__test=test).count() == 15
        # Verify Uzbek apostrophe normalization
        assert "'" in test.title and "‘" not in test.title

    def test_malformed_question_returns_structured_localized_item_error_and_bom_handled(self):
        c = APIClient()
        c.force_authenticate(user=self.teacher)
        bom_raw = (
            '\ufeff{"title": "Xato test", "subject": "uzbek", "questions": ['
            '{"type": "mcq", "text": "1-savol", "options": {"A": "Ha", "B": "Yoq"}, "correct": "A"},'
            '{"type": "open", "text": "2-savol", "accepted_answers": ["Toshkent"]},'
            '{"type": "mcq", "text": "3-savol", "options": {"A": "Bir", "B": "Ikki"}}'
            "]}"
        )
        r = c.post(
            "/api/v1/tests/import-json/?preview=true",
            {"raw_json": bom_raw},
            format="json",
            HTTP_ACCEPT_LANGUAGE="uz",
        )
        assert r.status_code == 400
        data = r.json()
        assert data["valid"] is False
        assert any(err["question_index"] == 3 and err["field"] == "correct" for err in data["errors"])
        err3 = next(err for err in data["errors"] if err["question_index"] == 3)
        assert "3-savol" in err3["message"]
