"""Part 1 wiring tests proving newly added modules run inside live flows:
1. Telegram bot handlers call bot_can_use_titul and bot_format_exam_summary.
2. Live scoring.blank_is_correct and CalculateAttemptScore invoke bmb_normalizers.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from django.utils import timezone

from apps.accounts.models import TeacherFeatureGrant, User
from apps.courses.models import Course
from apps.notifications.bot import chat_test, handlers
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.tests.models import Question, StudentAnswer, Test, TestAttempt
from apps.tests.scoring import blank_is_correct
from apps.tests.services import SubmitAttemptService


def _make_user(email: str, role: str = "student") -> User:
    return User.objects.create_user(
        email=email,
        password="StrongTestPassword123!",
        role=role,
        is_active=True,
    )


@pytest.mark.django_db(transaction=True)
class TestBotRuntimeEntitlementWiring:
    def test_omr_prompt_blocks_ungranted_teacher_and_allows_granted(self):
        teacher = _make_user("bot_gate_tch@test.local", "teacher")
        update = SimpleNamespace(message=SimpleNamespace())
        ctx = SimpleNamespace(user_data={})

        with (
            patch.object(handlers, "_get_or_create_user_async", AsyncMock(return_value=teacher)),
            patch.object(handlers, "send_reply", AsyncMock()) as mock_reply,
        ):
            asyncio.run(handlers.omr_scan_prompt_handler(update, ctx))
            assert mock_reply.called
            assert "admin ruxsati" in mock_reply.call_args.args[1].lower()

        TeacherFeatureGrant.objects.create(
            teacher=teacher,
            feature=TeacherFeatureGrant.Feature.TITUL_OMR,
            is_active=True,
            expires_at=timezone.now() + timedelta(days=7),
        )
        with (
            patch.object(handlers, "_get_or_create_user_async", AsyncMock(return_value=teacher)),
            patch.object(handlers, "send_reply", AsyncMock()) as mock_reply2,
        ):
            asyncio.run(handlers.omr_scan_prompt_handler(update, ctx))
            assert mock_reply2.called
            assert "javoblar varaqasini tekshirish" in mock_reply2.call_args.args[1].lower()

    def test_omr_photo_handler_blocks_ungranted_teacher(self):
        teacher = _make_user("bot_photo_tch@test.local", "teacher")
        update = SimpleNamespace(
            message=SimpleNamespace(photo=[object()], document=None, caption="titul varaq"),
        )
        ctx = SimpleNamespace(user_data={"titul_test_id": 1})

        with (
            patch.object(handlers, "_get_or_create_user_async", AsyncMock(return_value=teacher)),
            patch.object(handlers, "send_reply", AsyncMock()) as mock_reply,
        ):
            handled = asyncio.run(handlers.omr_photo_handler(update, ctx))
            assert handled is True
            assert "admin ruxsati" in mock_reply.call_args.args[1].lower()

    def test_chat_test_show_result_uses_tier_aware_summary(self):
        free_user = _make_user("ct_free@test.local", "student")
        pro_user = _make_user("ct_pro@test.local", "student")
        plan, _ = SubscriptionPlan.objects.get_or_create(
            plan_type="pro",
            defaults={"name": "PRO", "price_monthly": 49000, "price_yearly": 490000, "is_active": True},
        )
        UserSubscription.objects.create(
            user=pro_user,
            plan=plan,
            status=UserSubscription.Status.ACTIVE,
            expires_at=timezone.now() + timedelta(days=30),
        )
        fake_res = {
            "result_id": 10,
            "score": 15,
            "max_score": 20,
            "percentage": 75.0,
            "correct": 15,
            "total": 20,
            "grade": "A",
            "reason": "Barqaror yechim",
        }
        update = SimpleNamespace()

        with (
            patch.object(chat_test, "_submit", return_value=fake_res),
            patch.object(chat_test, "_edit_or_send", AsyncMock()) as mock_send_free,
        ):
            asyncio.run(chat_test._show_result(update, free_user, 99))
            free_text = mock_send_free.call_args.args[1]
            assert "Xom ball" in free_text
            assert "PRO" in free_text
            assert "Barqaror yechim" not in free_text

        with (
            patch.object(chat_test, "_submit", return_value=fake_res),
            patch.object(chat_test, "_edit_or_send", AsyncMock()) as mock_send_pro,
        ):
            asyncio.run(chat_test._show_result(update, pro_user, 99))
            pro_text = mock_send_pro.call_args.args[1]
            assert "Daraja: A" in pro_text
            assert "Barqaror yechim" in pro_text


@pytest.mark.django_db
class TestBmbNormalizersLiveGrading:
    def test_blank_is_correct_delegates_to_bmb_normalizers(self):
        assert blank_is_correct("0,5", ["1/2"], subject="matematika") is True
        assert blank_is_correct("o‘zbek tili", ["o'zbek tili"], subject="ona_tili") is True
        assert blank_is_correct("wrong", ["1/2"], subject="matematika") is False

    def test_scoring_service_dual_open_and_matching_partial_credit(self):
        teacher = _make_user("score_tch@test.local", "teacher")
        student = _make_user("score_std@test.local", "student")
        course = Course.objects.create(title="Math BMB", teacher=teacher)
        test = Test.objects.create(
            title="Matematika BMB",
            course=course,
            subject="math",
            status=Test.Status.PUBLISHED,
            created_by=teacher,
        )
        q_dual = Question.objects.create(
            test=test,
            text="36-savol",
            position=36,
            question_type=Question.QuestionType.DUAL_OPEN_CALC,
            correct_text="1/2 | 42",
            points=2,
        )
        q_match = Question.objects.create(
            test=test,
            text="33-savol",
            position=33,
            question_type=Question.QuestionType.MATCHING_MATRIX,
            correct_text="1-A; 2-B; 3-C",
            points=3,
        )
        attempt = TestAttempt.objects.create(
            student=student,
            test=test,
            status=TestAttempt.Status.IN_PROGRESS,
        )
        StudentAnswer.objects.create(attempt=attempt, question=q_dual, text_answer="0,5 | 999")
        StudentAnswer.objects.create(attempt=attempt, question=q_match, text_answer="1-A; 2-F; 3-C")

        scored = SubmitAttemptService._grade_attempt(attempt)
        # 36a: 0,5 == 1/2 (1 pt), 36b: wrong (0 pt) -> 1.0 / 2.0
        # Matching: 2 of 3 correct -> 2.0 / 3.0
        # Total earned: 3.0 / 5.0 -> 60.0%
        assert Decimal(str(scored.score)) == Decimal("3")
        assert Decimal(str(scored.max_score)) == Decimal("5")
        assert Decimal(str(scored.percentage)) == Decimal("60")
