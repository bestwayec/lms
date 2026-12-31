"""Wave B regression & security tests: National Live Mock, QR Certificates, and Cached AI Explanations."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.courses.models import Course
from apps.results.models import Result
from apps.tests.ai_explain_cache import (
    PROMPT_VERSION,
    _lock_key,
    compute_question_content_hash,
)
from apps.tests.models import (
    Choice,
    ExamResultCertificate,
    NationalMockEvent,
    NationalMockRegistration,
    Question,
    QuestionExplanationCache,
    StudentAnswer,
    TeacherTestAccessCode,
    TeacherTestAccessRedemption,
    Test,
    TestAttempt,
)
from apps.tests.national_mock import verify_certificate_hmac

User = get_user_model()


def _create_mcq_test(teacher, *, title="Milliy Sertifikat Mock", access_type="PUBLIC", audience_mode="PUBLIC_FREE"):
    course = Course.objects.create(
        title=f"Course {title}",
        slug=f"course-{abs(hash(title)) % 100000}",
        teacher=teacher,
    )
    test = Test.objects.create(
        title=title,
        course=course,
        created_by=teacher,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        is_active=True,
        access_type=access_type,
        audience_mode=audience_mode,
        time_limit_minutes=60,
        max_attempts=0,
        show_results_immediately=True,
    )
    questions = []
    for idx in range(1, 5):
        q = Question.objects.create(
            test=test,
            text=f"Savol #{idx}: O'zbek tili qoidasi?",
            question_type=Question.QuestionType.SINGLE_CHOICE,
            points=1,
            position=idx,
        )
        c_ok = Choice.objects.create(question=q, text=f"To'g'ri javob {idx}", is_correct=True, position=1)
        c_bad = Choice.objects.create(question=q, text=f"Chalg'ituvchi {idx}", is_correct=False, position=2)
        questions.append((q, c_ok, c_bad))
    return test, questions


def _answer_attempt(attempt, questions, correct_count: int):
    for idx, (q, c_ok, c_bad) in enumerate(questions):
        ans = StudentAnswer.objects.create(attempt=attempt, question=q)
        picked = c_ok if idx < correct_count else c_bad
        ans.selected_choices.add(picked)
        ans.is_correct = idx < correct_count
        ans.save(update_fields=["is_correct"])


@pytest.mark.django_db
class TestNationalMockWindowAndFinalization:
    """Feature #4: National Live Mock time window, single attempt, staff RBAC, cohort Rasch & zero PII."""

    def setup_method(self):
        cache.clear()
        self.admin = User.objects.create_user(
            email="admin_nm@example.com",
            password="pass",
            role="admin",
            is_staff=True,
            first_name="Admin",
            last_name="User",
        )
        self.teacher = User.objects.create_user(
            email="teacher_nm@example.com",
            password="pass",
            role="teacher",
            first_name="Ustoz",
            last_name="Aliyev",
        )
        self.student1 = User.objects.create_user(
            email="tg_998901234567@telegram.tma",
            password="pass",
            role="student",
            first_name="Azizbek",
            last_name="Karimov",
        )
        self.student2 = User.objects.create_user(
            email="tg_998907777777@telegram.tma",
            password="pass",
            role="student",
            first_name="",
            last_name="",
        )
        self.test, self.questions = _create_mcq_test(self.teacher, title="Respublika Mock #1")

    def test_early_and_late_window_enforcement_and_direct_start_bypass_blocked(self):
        now = timezone.now()
        upcoming = NationalMockEvent.objects.create(
            title="Upcoming Mock",
            test=self.test,
            subject="uzbek",
            starts_at=now + timedelta(hours=2),
            ends_at=now + timedelta(hours=4),
            is_free=True,
            created_by=self.admin,
        )
        client = APIClient()
        client.force_authenticate(user=self.student1)

        # Register before start works with valid Uzbekistan region
        reg_resp = client.post(
            f"/api/v1/national-mocks/{upcoming.pk}/register/",
            {"region": "samarkand"},
            format="json",
        )
        assert reg_resp.status_code == 201
        assert reg_resp.data["region"] == "samarkand"

        # Invalid region rejected cleanly
        bad_reg = client.post(
            f"/api/v1/national-mocks/{upcoming.pk}/register/",
            {"region": "mars_colony_99"},
            format="json",
        )
        assert bad_reg.status_code == 400
        assert bad_reg.data["code"] == "INVALID_REGION"

        # Start before starts_at -> 403 MOCK_NOT_STARTED with starts_at
        early_resp = client.post(f"/api/v1/national-mocks/{upcoming.pk}/start/", {}, format="json")
        assert early_resp.status_code == 403
        assert early_resp.data["code"] == "MOCK_NOT_STARTED"
        assert early_resp.data["starts_at"] == upcoming.starts_at.isoformat()

        # Direct /api/v1/tests/<id>/start/ bypass is ALSO blocked before starts_at
        bypass_resp = client.post(f"/api/v1/tests/{self.test.pk}/start/", {}, format="json")
        assert bypass_resp.status_code == 403
        assert bypass_resp.data["code"] == "MOCK_NOT_STARTED"

        # Move event window into the past -> 403 MOCK_ENDED
        upcoming.starts_at = now - timedelta(hours=3)
        upcoming.ends_at = now - timedelta(hours=1)
        upcoming.save(update_fields=["starts_at", "ends_at"])

        late_resp = client.post(f"/api/v1/national-mocks/{upcoming.pk}/start/", {}, format="json")
        assert late_resp.status_code == 403
        assert late_resp.data["code"] == "MOCK_ENDED"

        late_bypass = client.post(f"/api/v1/tests/{self.test.pk}/start/", {}, format="json")
        assert late_bypass.status_code == 403
        assert late_bypass.data["code"] == "MOCK_ENDED"

    def test_single_ranked_attempt_staff_rbac_idempotent_rasch_finalize_and_zero_pii(self):
        now = timezone.now()
        event = NationalMockEvent.objects.create(
            title="Live Republic Mock",
            test=self.test,
            subject="uzbek",
            starts_at=now - timedelta(minutes=20),
            ends_at=now + timedelta(minutes=40),
            is_free=True,
            created_by=self.admin,
        )

        c1 = APIClient()
        c1.force_authenticate(user=self.student1)
        c2 = APIClient()
        c2.force_authenticate(user=self.student2)

        # Student 1 registers & starts
        assert c1.post(f"/api/v1/national-mocks/{event.pk}/register/", {"region": "tashkent_city"}, format="json").status_code == 201
        s1_start = c1.post(f"/api/v1/national-mocks/{event.pk}/start/", {}, format="json")
        assert s1_start.status_code == 201
        att1_id = s1_start.data["attempt_id"]

        # Calling start again while in_progress resumes same attempt (never creates a 2nd attempt)
        s1_resume = c1.post(f"/api/v1/national-mocks/{event.pk}/start/", {}, format="json")
        assert s1_resume.status_code == 200
        assert s1_resume.data["attempt_id"] == att1_id
        assert s1_resume.data["resumed"] is True

        att1 = TestAttempt.objects.get(pk=att1_id)
        _answer_attempt(att1, self.questions, correct_count=4)
        # Submit student 1's attempt normally
        from apps.tests.services import SubmitAttemptService

        SubmitAttemptService.execute(attempt_id=att1_id, student=self.student1)

        # Attempting a second official attempt after completion -> 403 MOCK_ALREADY_ATTEMPTED
        s1_second = c1.post(f"/api/v1/national-mocks/{event.pk}/start/", {}, format="json")
        assert s1_second.status_code == 403
        assert s1_second.data["code"] == "MOCK_ALREADY_ATTEMPTED"

        # Early finisher MUST NOT leak answers via AI Explain while National Mock window is still live!
        mid_explain = c1.post(
            f"/api/v1/attempts/{att1_id}/questions/{self.questions[0][0].pk}/explain/",
            {"lang": "uz"},
            format="json",
        )
        assert mid_explain.status_code == 403
        assert mid_explain.data["code"] == "MOCK_STILL_RUNNING"

        # Student 2 starts and leaves attempt IN_PROGRESS (tests auto-submit during finalize!)
        s2_start = c2.post(f"/api/v1/national-mocks/{event.pk}/start/", {"region": "tashkent_city"}, format="json")
        assert s2_start.status_code == 201
        att2 = TestAttempt.objects.get(pk=s2_start.data["attempt_id"])
        _answer_attempt(att2, self.questions, correct_count=1)

        # Close window
        event.ends_at = now - timedelta(minutes=1)
        event.save(update_fields=["ends_at"])

        # Strict staff RBAC: Student -> 403, Teacher -> 403
        assert c1.post(f"/api/v1/admin/national-mocks/{event.pk}/finalize/", {}, format="json").status_code == 403
        ct = APIClient()
        ct.force_authenticate(user=self.teacher)
        assert ct.post(f"/api/v1/admin/national-mocks/{event.pk}/finalize/", {}, format="json").status_code == 403

        # Admin finalize -> 200, auto-submits att2, runs 1PL+PCM Rasch, issues QR certs
        ca = APIClient()
        ca.force_authenticate(user=self.admin)
        fin1 = ca.post(f"/api/v1/admin/national-mocks/{event.pk}/finalize/", {}, format="json")
        assert fin1.status_code == 200
        assert fin1.data["status"] == NationalMockEvent.Status.PUBLISHED
        assert fin1.data["already_finalized"] is False
        assert fin1.data["scored_count"] == 2
        assert fin1.data["auto_submitted"] == 1
        assert fin1.data["certificates_issued"] == 2

        # Second finalize call is strictly idempotent (zero duplicate certs!)
        fin2 = ca.post(f"/api/v1/admin/national-mocks/{event.pk}/finalize/", {}, format="json")
        assert fin2.status_code == 200
        assert fin2.data["already_finalized"] is True
        assert ExamResultCertificate.objects.filter(national_mock_event=event).count() == 2

        # Verify ranking order & Rasch scores
        reg1 = NationalMockRegistration.objects.get(event=event, user=self.student1)
        reg2 = NationalMockRegistration.objects.get(event=event, user=self.student2)
        assert reg1.republic_rank == 1
        assert reg2.republic_rank == 2
        assert reg1.region_rank == 1
        assert reg2.region_rank == 2
        assert reg1.rasch_score > reg2.rasch_score
        assert reg1.percentile == Decimal("100.00")

        # Verify public leaderboard returns clean names and ZERO .tma emails or phones
        anon = APIClient()
        lb = anon.get(f"/api/v1/national-mocks/{event.pk}/leaderboard/?region=tashkent_city")
        assert lb.status_code == 200
        assert lb.data["count"] == 2
        body_text = str(lb.data)
        assert ".tma" not in body_text
        assert "99890" not in body_text
        assert "@" not in body_text
        assert lb.data["results"][0]["display_name"] == "Azizbek Karimov"
        assert lb.data["results"][1]["display_name"].startswith("Ishtirokchi #")

        # Verify public list returns user's registration and verification_code
        mine = c1.get("/api/v1/national-mocks/")
        assert mine.status_code == 200
        ev_item = next(x for x in mine.data["results"] if x["id"] == event.pk)
        assert ev_item["my_registration"]["republic_rank"] == 1
        assert ev_item["my_registration"]["verification_code"].startswith("GRC-")


@pytest.mark.django_db
class TestQrCertificateHmacVerification:
    """Feature #4: HMAC-SHA256 QR certificate verification, tamper detection & zero PII."""

    def setup_method(self):
        cache.clear()
        self.teacher = User.objects.create_user(email="t_cert@example.com", password="pass", role="teacher")
        self.student = User.objects.create_user(
            email="tg_555000111@telegram.tma",
            password="pass",
            role="student",
            first_name="Madina",
            last_name="Saidova",
        )
        self.other = User.objects.create_user(email="other_cert@example.com", password="pass", role="student")
        self.test, self.questions = _create_mcq_test(self.teacher, title="Kimyo Milliy Mock")

    def test_issue_verify_tamper_revoke_and_zero_pii(self):
        from django.test import override_settings

        from apps.tests.services import StartAttemptService, SubmitAttemptService

        test_secret = "unit-test-hmac-certificate-secret-99999"
        with override_settings(CERTIFICATE_SECRET_KEY=test_secret):
            att = StartAttemptService.execute(test_id=self.test.pk, student=self.student)
            _answer_attempt(att, self.questions, correct_count=4)
            SubmitAttemptService.execute(attempt_id=att.pk, student=self.student)
            result = Result.objects.get(attempt=att)

            # Other student cannot issue certificate for someone else's result
            c_other = APIClient()
            c_other.force_authenticate(user=self.other)
            assert c_other.post(f"/api/v1/results/{result.pk}/certificate/", {}, format="json").status_code == 403

            # Owner issues QR certificate idempotently
            c_owner = APIClient()
            c_owner.force_authenticate(user=self.student)
            r1 = c_owner.post(f"/api/v1/results/{result.pk}/certificate/", {}, format="json")
            r2 = c_owner.post(f"/api/v1/results/{result.pk}/certificate/", {}, format="json")
            assert r1.status_code == 200
            assert r2.status_code == 200
            code = r1.data["verification_code"]
            assert code == r2.data["verification_code"]
            assert code.startswith("GRC-")

            # Public verify endpoint returns verified payload with DD.MM.YYYY date and ZERO PII
            anon = APIClient()
            ver = anon.get(f"/api/v1/certificates/verify/{code}/")
            assert ver.status_code == 200
            assert ver.data["verified"] is True
            assert ver.data["hmac_verified"] is True
            assert ver.data["display_name"] == "Madina Saidova"
            assert len(ver.data["issued_date"]) == 10 and ver.data["issued_date"][2] == "." and ver.data["issued_date"][5] == "."
            ver_text = str(ver.data)
            assert ".tma" not in ver_text
            assert "555000111" not in ver_text
            assert "email" not in ver.data
            assert "phone" not in ver.data
            assert "telegram_id" not in ver.data
            assert test_secret not in ver_text

            # Unknown code -> 404
            miss = anon.get("/api/v1/certificates/verify/GRC-NOPE9999/")
            assert miss.status_code == 404
            assert miss.data["verified"] is False

            # Tampering with stored grade/score invalidates HMAC -> 422 INVALID_SIGNATURE
            cert = ExamResultCertificate.objects.get(verification_code=code)
            assert verify_certificate_hmac(cert) is True
            ExamResultCertificate.objects.filter(pk=cert.pk).update(grade="C")
            tampered = anon.get(f"/api/v1/certificates/verify/{code}/")
            assert tampered.status_code == 422
            assert tampered.data["verified"] is False
            assert tampered.data["code"] == "INVALID_SIGNATURE"

            # Revoked certificate -> 422 CERTIFICATE_REVOKED
            ExamResultCertificate.objects.filter(pk=cert.pk).update(is_revoked=True)
            revoked = anon.get(f"/api/v1/certificates/verify/{code}/")
            assert revoked.status_code == 422
            assert revoked.data["code"] == "CERTIFICATE_REVOKED"


@pytest.mark.django_db
class TestCachedAiQuestionExplanation:
    """Feature #5: Anti-cheat, shared DB cache, stampede lock, hash invalidation & throttle checks."""

    def setup_method(self):
        from apps.payments.models import SubscriptionPlan, UserSubscription

        cache.clear()
        self.teacher = User.objects.create_user(email="t_ai@example.com", password="pass", role="teacher")
        self.student1 = User.objects.create_user(email="s1_ai@example.com", password="pass", role="student")
        self.student2 = User.objects.create_user(email="s2_ai@example.com", password="pass", role="student")
        self.free_student = User.objects.create_user(email="s_free_ai@example.com", password="pass", role="student")
        pro_plan, _ = SubscriptionPlan.objects.update_or_create(
            plan_type="pro",
            defaults={
                "name": "Pro",
                "description": "Pro plan",
                "price_monthly": Decimal("15000"),
                "duration_days": 30,
                "quota_period_days": 30,
                "is_unlimited_tests": True,
                "unlimited_tests": True,
                "text_essay_weekly_limit": 10,
                "image_essay_weekly_limit": 10,
                "is_active": True,
                "is_public": True,
            },
        )
        now = timezone.now()
        UserSubscription.objects.create(
            user=self.student1,
            plan=pro_plan,
            status=UserSubscription.Status.ACTIVE,
            started_at=now,
            expires_at=now + timedelta(days=30),
        )
        UserSubscription.objects.create(
            user=self.student2,
            plan=pro_plan,
            status=UserSubscription.Status.ACTIVE,
            started_at=now,
            expires_at=now + timedelta(days=30),
        )
        self.test, self.questions = _create_mcq_test(self.teacher, title="Free AI Explain Test")
        self.other_test, self.other_questions = _create_mcq_test(self.teacher, title="Other Test")

    def _mock_openrouter_response(self, text: str):
        return (
            SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))]),
            "deepseek/deepseek-r1-0528",
        )

    def test_anticheat_mid_exam_blocked_and_cross_user_blocked(self):
        from apps.tests.services import StartAttemptService

        att = StartAttemptService.execute(test_id=self.test.pk, student=self.student1)
        q = self.questions[0][0]

        c1 = APIClient()
        c1.force_authenticate(user=self.student1)

        # Active IN_PROGRESS attempt MUST be blocked (anti-cheat!)
        resp = c1.post(f"/api/v1/attempts/{att.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json")
        assert resp.status_code == 403
        assert resp.data["code"] == "ATTEMPT_NOT_SUBMITTED"

        # Another student cannot access student1's attempt
        c2 = APIClient()
        c2.force_authenticate(user=self.student2)
        cross = c2.post(f"/api/v1/attempts/{att.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json")
        assert cross.status_code == 403

    def test_shared_db_cache_hit_zero_duplicate_spend_and_content_hash_invalidation(self):
        from apps.tests.services import StartAttemptService, SubmitAttemptService

        att1 = StartAttemptService.execute(test_id=self.test.pk, student=self.student1)
        _answer_attempt(att1, self.questions, correct_count=1)
        SubmitAttemptService.execute(attempt_id=att1.pk, student=self.student1)

        att2 = StartAttemptService.execute(test_id=self.test.pk, student=self.student2)
        _answer_attempt(att2, self.questions, correct_count=2)
        SubmitAttemptService.execute(attempt_id=att2.pk, student=self.student2)

        q = self.questions[0][0]
        other_q = self.other_questions[0][0]

        c1 = APIClient()
        c1.force_authenticate(user=self.student1)
        c2 = APIClient()
        c2.force_authenticate(user=self.student2)

        # Question not belonging to attempt's test -> 404
        wrong_q = c1.post(f"/api/v1/attempts/{att1.pk}/questions/{other_q.pk}/explain/", {"lang": "uz"}, format="json")
        assert wrong_q.status_code == 404
        assert wrong_q.data["code"] == "QUESTION_NOT_IN_ATTEMPT"

        fake_client = MagicMock()
        with (
            patch.object(settings, "OPENROUTER_API_KEY", "sk-or-v1-testsecret9999999999"),
            patch("apps.essays.services._has_real_key", return_value=True),
            patch("apps.essays.services._get_llm_client", return_value=fake_client),
            patch(
                "apps.essays.services._chat_with_fallback",
                return_value=self._mock_openrouter_response(
                    "1. To'g'ri javob sababi.\n2. <script>alert(1)</script>Chalg'ituvchi tahlili.\n3. Qoida: H2SO4."
                ),
            ) as mock_llm,
        ):
            # First student -> MISS -> calls OpenRouter ONCE, strips HTML/XSS tags
            r1 = c1.post(f"/api/v1/attempts/{att1.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json")
            assert r1.status_code == 200
            assert r1.data["cached"] is False
            assert r1.data["lang"] == "uz"
            assert "<script>" not in r1.data["explanation"]
            assert mock_llm.call_count == 1

            # Second student on SAME question -> HIT -> ZERO OpenRouter calls!
            r2 = c2.post(f"/api/v1/attempts/{att2.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json")
            assert r2.status_code == 200
            assert r2.data["cached"] is True
            assert r2.data["explanation"] == r1.data["explanation"]
            assert mock_llm.call_count == 1

            row = QuestionExplanationCache.objects.get(question=q, lang="uz")
            assert row.hit_count == 1

            # Editing question text changes content_hash -> regenerates cleanly!
            old_hash = compute_question_content_hash(q)
            q.text = "Yangilangan savol matni: morfologiya qoidasi?"
            q.save(update_fields=["text"])
            new_hash = compute_question_content_hash(q)
            assert old_hash != new_hash

            mock_llm.return_value = self._mock_openrouter_response("Yangilangan tushuntirish matni.")
            r3 = c2.post(f"/api/v1/attempts/{att2.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json")
            assert r3.status_code == 200
            assert r3.data["cached"] is False
            assert "Yangilangan tushuntirish" in r3.data["explanation"]
            assert mock_llm.call_count == 2

    def test_stampede_lock_waits_for_peer_and_spends_zero_extra_calls(self):
        from apps.tests.services import StartAttemptService, SubmitAttemptService

        att = StartAttemptService.execute(test_id=self.test.pk, student=self.student1)
        _answer_attempt(att, self.questions, correct_count=1)
        SubmitAttemptService.execute(attempt_id=att.pk, student=self.student1)
        q = self.questions[0][0]
        chash = compute_question_content_hash(q)
        lkey = _lock_key(q.pk, "uz", chash)

        # Simulate peer holding stampede lock when our request arrives, then writing cache on wait tick
        cache.set(lkey, "peer-token", timeout=30)
        written = {"done": False}

        def fake_sleep(_seconds: float) -> None:
            if not written["done"]:
                written["done"] = True
                QuestionExplanationCache.objects.create(
                    question=q,
                    lang="uz",
                    content_hash=chash,
                    prompt_version=PROMPT_VERSION,
                    explanation_md="Peer cached explanation.",
                    model_used="deepseek/deepseek-r1-0528",
                    hit_count=0,
                )
                cache.delete(lkey)

        c1 = APIClient()
        c1.force_authenticate(user=self.student1)
        with (
            patch("apps.tests.ai_explain_cache.time.sleep", side_effect=fake_sleep),
            patch("apps.tests.ai_explain_cache._call_openrouter_explanation") as mock_call,
        ):
            resp = c1.post(f"/api/v1/attempts/{att.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json")
        assert resp.status_code == 200
        assert resp.data["cached"] is True
        assert resp.data["explanation"] == "Peer cached explanation."
        assert mock_call.call_count == 0

    def test_unavailable_openrouter_returns_503_without_leaking_api_key(self):
        from apps.tests.services import StartAttemptService, SubmitAttemptService

        att = StartAttemptService.execute(test_id=self.test.pk, student=self.student1)
        _answer_attempt(att, self.questions, correct_count=1)
        SubmitAttemptService.execute(attempt_id=att.pk, student=self.student1)
        q = self.questions[0][0]

        c1 = APIClient()
        c1.force_authenticate(user=self.student1)

        with (
            patch.object(settings, "OPENROUTER_API_KEY", ""),
            patch("apps.essays.services._has_real_key", return_value=False),
        ):
            resp = c1.post(f"/api/v1/attempts/{att.pk}/questions/{q.pk}/explain/", {"lang": "en"}, format="json")
        assert resp.status_code == 503
        assert resp.data["code"] == "AI_EXPLAIN_UNAVAILABLE"
        assert "sk-or-" not in str(resp.data)

    def test_free_and_teacher_code_only_blocked_pro_premium_allowed(self):
        paid_test, paid_qs = _create_mcq_test(
            self.teacher,
            title="Paid Pro Mock",
            access_type="PRO_ONLY",
            audience_mode="SUBSCRIBERS_ONLY",
        )
        # Create completed attempt for free student to test strict Pro/Premium gate on AI explain
        att_free = TestAttempt.objects.create(
            test=paid_test,
            student=self.free_student,
            status=TestAttempt.Status.COMPLETED,
            access_source="public",
        )
        q = paid_qs[0][0]

        c_free = APIClient()
        c_free.force_authenticate(user=self.free_student)
        denied = c_free.post(f"/api/v1/attempts/{att_free.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json")
        assert denied.status_code == 403
        assert denied.data["code"] == "PLAN_REQUIRED"

        # Teacher free access code unlocks the test itself, NOT AI explain (still 403 PLAN_REQUIRED!)
        code_obj = TeacherTestAccessCode.objects.create(
            teacher=self.teacher,
            test=paid_test,
            code="GR-UNLOCK123",
            is_active=True,
        )
        TeacherTestAccessRedemption.objects.create(access_code=code_obj, student=self.free_student)
        still_denied = c_free.post(
            f"/api/v1/attempts/{att_free.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json"
        )
        assert still_denied.status_code == 403
        assert still_denied.data["code"] == "PLAN_REQUIRED"

        # Active Pro subscriber succeeds
        att_pro = TestAttempt.objects.create(
            test=paid_test,
            student=self.student1,
            status=TestAttempt.Status.COMPLETED,
            access_source="subscription",
        )
        c_pro = APIClient()
        c_pro.force_authenticate(user=self.student1)
        with patch(
            "apps.tests.ai_explain_cache._call_openrouter_explanation",
            return_value=("Pro obuna orqali tushuntirish.", "deepseek/deepseek-r1-0528"),
        ):
            ok = c_pro.post(f"/api/v1/attempts/{att_pro.pk}/questions/{q.pk}/explain/", {"lang": "uz"}, format="json")
        assert ok.status_code == 200
        assert ok.data["explanation"] == "Pro obuna orqali tushuntirish."

    def test_throttle_rates_configured_across_base_test_and_production_settings(self):
        root = Path(settings.BASE_DIR)
        for rel in ("config/settings/base.py", "config/settings/test.py", "config/settings/production.py"):
            txt = (root / rel).read_text(encoding="utf-8")
            assert '"ai-explain": "15/minute"' in txt, f"Missing ai-explain throttle in {rel}"
            assert '"certificate-verify": "60/minute"' in txt, f"Missing certificate-verify throttle in {rel}"
