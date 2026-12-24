"""Regression tests for Phase 2 release guards:
- Rubric API RBAC (panel CRUD vs authenticated active list)
- grade_essay_with_rubric_safe never returns score 0.0 on AI errors
- Explicit PII context redaction in apps/essays/pii.py
- AI Exam Result Analysis zero-PII + caching
- cleanup_test_artifacts dry-run / confirm-backup safety
"""

from __future__ import annotations

from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.essays.models import EssayRubric, EssaySubmission
from apps.essays.pii import strip_pii, strip_pii_from_messages
from apps.essays.rubric_grader import RubricGradingError, grade_essay_with_rubric_safe
from apps.tests.ai_analysis import (
    ExamAnalysisSchema,
    analyze_exam_result,
    build_anonymized_summary,
)
from apps.tests.models import Test


@pytest.mark.django_db
class TestRubricApiRbac:
    def _make_user(self, email: str, role: str, is_superuser: bool = False) -> User:
        u = User.objects.create_user(
            email=email,
            password="StrongTestPassword123!",
            role=role,
            is_active=True,
        )
        if is_superuser:
            u.is_staff = True
            u.is_superuser = True
            u.save(update_fields=["is_staff", "is_superuser"])
        return u

    def test_panel_rubrics_requires_admin(self):
        client = APIClient()
        # Unauthenticated -> 401/403
        res = client.get("/api/v1/panel/essay-rubrics/")
        assert res.status_code in (401, 403)

        # Student -> 403
        student = self._make_user("stud_rubric@test.local", "student")
        client.force_authenticate(user=student)
        res = client.get("/api/v1/panel/essay-rubrics/")
        assert res.status_code == 403

        # Admin -> 200
        admin = self._make_user("adm_rubric@test.local", "admin", is_superuser=True)
        client.force_authenticate(user=admin)
        res = client.get("/api/v1/panel/essay-rubrics/")
        assert res.status_code == 200

    def test_rubrics_list_teacher_and_admin(self):
        rubric = EssayRubric.objects.create(
            name="Test Rubric",
            subject="uzbek",
            is_active=True,
        )
        client = APIClient()
        teacher = self._make_user("tch_rubric@test.local", "teacher")
        client.force_authenticate(user=teacher)
        res = client.get("/api/v1/essays/rubrics/")
        assert res.status_code == 200
        body = res.json()
        results = body.get("results", body) if isinstance(body, dict) else body
        assert any(r.get("id") == rubric.pk for r in results)


class TestRubricGraderFailureIsNotZero:
    def test_rubric_grading_error_returns_none_score_and_retryable_status(self):
        dummy_rubric = SimpleNamespace(pk=1, name="Test")
        with patch(
            "apps.essays.rubric_grader.grade_essay_with_rubric",
            side_effect=RubricGradingError(
                "OpenRouter timeout",
                error_code="timeout",
                model_attempted="nvidia/nemotron-test",
                retryable=True,
            ),
        ):
            out = grade_essay_with_rubric_safe("Matn", dummy_rubric)
        assert out["ok"] is False
        assert out["status"] == "grading_failed_retryable"
        assert out["total_score"] is None
        assert out["average_score"] is None
        assert out["percentage"] is None
        assert out["retryable"] is True

    def test_unexpected_error_returns_none_score(self):
        dummy_rubric = SimpleNamespace(pk=1, name="Test")
        with patch(
            "apps.essays.rubric_grader.grade_essay_with_rubric",
            side_effect=RuntimeError("boom"),
        ):
            out = grade_essay_with_rubric_safe("Matn", dummy_rubric)
        assert out["ok"] is False
        assert out["status"] == "grading_failed_retryable"
        assert out["total_score"] is None


class TestExplicitPiiContextRedaction:
    def test_redacts_explicit_submission_fields(self):
        ctx = {
            "first_name": "azamat",
            "last_name": "karimov",
            "full_name": "Azamat Karimov",
            "username": "azamat_k99",
            "email": "azamat@example.com",
            "phone": "+998901112233",
            "telegram_id": "6988246393",
        }
        raw = (
            "Men Azamat Karimov (azamat_k99), tel +998901112233, "
            "email azamat@example.com, tg id 6988246393."
        )
        cleaned = strip_pii(raw, context=ctx)
        for secret in (
            "azamat",
            "karimov",
            "azamat_k99",
            "901112233",
            "azamat@example.com",
            "6988246393",
        ):
            assert secret not in cleaned.lower()

        msgs = strip_pii_from_messages([{"role": "user", "content": raw}], context=ctx)
        assert "azamat" not in msgs[0]["content"].lower()


class TestAiExamAnalysis:
    def test_analysis_uses_zero_pii_and_caches(self):
        cache.clear()
        summary = build_anonymized_summary(
            subject="uzbek",
            raw_score=32,
            max_score=45,
            percentage=71.1,
            accuracy_pct=71.1,
            level="B+",
            is_calibrated=False,
            missed_topics=["Sintaksis", "Ali Valiyev haqida"],
            strong_topics=["Morfologiya"],
            context_pii={"full_name": "Ali Valiyev"},
        )
        assert summary["scoring_mode"] == "Dastlabki hisob"
        assert "ali valiyev" not in str(summary).lower()

        parsed = ExamAnalysisSchema(
            strengths=["Morfologiya yaxshi", "Vaqt boshqaruvi barqaror"],
            weak_topics=["Sintaksis", "Punktuatsiya"],
            level_explanation="B+ daraja 71.1% aniqlik asosida belgilandi.",
            study_plan_3_days=[
                "1-kun: Sintaksis qoidalari",
                "2-kun: Tinish belgilari mashqlari",
                "3-kun: Qayta mini-mock",
            ],
        )
        mock_router = MagicMock()
        mock_router.chat.return_value = SimpleNamespace(
            success=True,
            parsed=parsed,
            model_used="mock/model",
            fallback_used=False,
            error_code="",
        )

        r1 = analyze_exam_result(cache_key_id="t99", summary=summary, router=mock_router)
        assert r1["ok"] is True
        assert r1["cached"] is False
        assert r1["analysis"]["level_explanation"].startswith("B+")

        r2 = analyze_exam_result(cache_key_id="t99", summary=summary, router=mock_router)
        assert r2["ok"] is True
        assert r2["cached"] is True
        assert mock_router.chat.call_count == 1


@pytest.mark.django_db
class TestCleanupTestArtifactsCommand:
    def test_dry_run_and_confirm_backup_guard(self):
        user = User.objects.create_user(
            email="tg_6988246393@grandec.uz",
            password="StrongTestPassword123!",
            role="student",
            is_active=True,
        )
        teacher = User.objects.create_user(
            email="tch_cleanup@test.local",
            password="StrongTestPassword123!",
            role="teacher",
            is_active=True,
        )
        course = Course.objects.create(title="Cleanup Course", teacher=teacher)
        junk_test = Test.objects.create(
            title="if testi",
            course=course,
            subject="uzbek",
            status=Test.Status.DRAFT,
            is_active=True,
        )
        EssaySubmission.objects.create(
            student=user,
            topic=None,
            essay_text="qisqa test matn",
        )

        out = StringIO()
        call_command("cleanup_test_artifacts", "--dry-run", stdout=out)
        user.refresh_from_db()
        junk_test.refresh_from_db()
        assert user.is_active is True
        assert junk_test.status == Test.Status.DRAFT
        assert "DRY-RUN" in out.getvalue()

        with pytest.raises(CommandError):
            call_command("cleanup_test_artifacts", "--apply", stdout=StringIO())

        out2 = StringIO()
        call_command(
            "cleanup_test_artifacts", "--apply", "--confirm-backup", stdout=out2
        )
        user.refresh_from_db()
        junk_test.refresh_from_db()
        assert user.is_active is False
        assert junk_test.status == Test.Status.ARCHIVED
        assert junk_test.is_active is False
