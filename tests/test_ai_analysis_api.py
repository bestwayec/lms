"""API & RBAC tests for POST/GET /api/v1/results/<id>/ai-analysis/."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.utils import timezone
from datetime import timedelta
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.results.models import Result
from apps.tests.ai_analysis import ExamAnalysisSchema
from apps.tests.models import Test, TestAttempt


@pytest.mark.django_db
class TestResultAiAnalysisApi:
    def _setup_result(self):
        teacher = User.objects.create_user(
            email="tch_aia@test.local",
            password="StrongTestPassword123!",
            role="teacher",
            is_active=True,
        )
        student = User.objects.create_user(
            email="stud_aia@test.local",
            password="StrongTestPassword123!",
            first_name="Jasur",
            last_name="Karimov",
            role="student",
            is_active=True,
        )
        plan, _ = SubscriptionPlan.objects.get_or_create(
            plan_type="pro",
            defaults={"name": "PRO", "price_monthly": 49000, "price_yearly": 490000, "is_active": True},
        )
        UserSubscription.objects.create(
            user=student,
            plan=plan,
            status=UserSubscription.Status.ACTIVE,
            expires_at=timezone.now() + timedelta(days=30),
        )
        stranger = User.objects.create_user(
            email="other_aia@test.local",
            password="StrongTestPassword123!",
            role="student",
            is_active=True,
        )
        UserSubscription.objects.create(
            user=stranger,
            plan=plan,
            status=UserSubscription.Status.ACTIVE,
            expires_at=timezone.now() + timedelta(days=30),
        )
        course = Course.objects.create(title="AI Analysis Course", teacher=teacher)
        test = Test.objects.create(
            title="Ona tili mock",
            course=course,
            subject="uzbek",
            status=Test.Status.PUBLISHED,
            created_by=teacher,
        )
        attempt = TestAttempt.objects.create(
            student=student,
            test=test,
            status=TestAttempt.Status.COMPLETED,
        )
        result = Result.objects.create(
            attempt=attempt,
            student=student,
            test=test,
            course=course,
            total_questions=10,
            correct_answers=7,
            wrong_answers=3,
            unanswered=0,
            score=7,
            max_score=10,
            percentage=70,
            is_passed=True,
        )
        return student, stranger, teacher, result

    def test_owner_gets_analysis_and_stranger_gets_403(self):
        cache.clear()
        student, stranger, teacher, result = self._setup_result()
        client = APIClient()

        # Unauthenticated -> 401/403
        assert client.post(f"/api/v1/results/{result.pk}/ai-analysis/").status_code in (401, 403)

        # Stranger -> 403
        client.force_authenticate(user=stranger)
        assert client.post(f"/api/v1/results/{result.pk}/ai-analysis/").status_code == 403

        # Owner -> 200 with zero-PII mocked AI analysis
        parsed = ExamAnalysisSchema(
            strengths=["Fonetika yaxshi", "Morfologiya barqaror"],
            weak_topics=["Sintaksis", "Uslubiyat"],
            level_explanation="70% natija asosida dastlabki daraja hisoblandi.",
            study_plan_3_days=[
                "1-kun: Sintaksis",
                "2-kun: Tinish belgilari",
                "3-kun: Qayta mini-mock",
            ],
        )
        mock_res = SimpleNamespace(
            success=True,
            parsed=parsed,
            model_used="mock/model",
            fallback_used=False,
            error_code="",
        )
        client.force_authenticate(user=student)
        with patch("apps.tests.ai_analysis.AIRouterService.chat", return_value=mock_res) as m_call:
            resp = client.post(f"/api/v1/results/{result.pk}/ai-analysis/")
            assert resp.status_code == 200
            data = resp.json()
            assert data["ok"] is True
            assert len(data["analysis"]["strengths"]) == 2
            # Verify PII stripped from outbound messages
            sent_messages = m_call.call_args.kwargs["messages"]
            assert "jasur" not in str(sent_messages).lower()
            assert "stud_aia@test.local" not in str(sent_messages).lower()

        # Test creator (teacher) -> 200 (cached)
        client.force_authenticate(user=teacher)
        resp2 = client.get(f"/api/v1/results/{result.pk}/ai-analysis/")
        assert resp2.status_code == 200
        assert resp2.json()["cached"] is True
