"""Faza 7B: #MOCK-XXX parity across Web, Bot and TMA, and safe report file names.

Covers the three places where the five subjects used to diverge:
- the bot chat start used to force practice mode, which ships every authored
  explanation to the chat and drops the attempt out of RASH calibration;
- QuickMockJoinView returned the raw ``test.subject``, so a legacy English mock
  stored as ``subject="uzbek"`` joined as Ona tili;
- the Excel/PDF report file name was built from free-text group titles.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from asgiref.sync import async_to_sync
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.group_service import report_filename
from apps.courses.models import Course, StudentGroup
from apps.notifications.bot.chat_test import chat_test_callback
from apps.tests.mock_service import MOCK_SUBJECTS
from apps.tests.models import Choice, Question, Test, TestAttempt
from apps.tests.serializers import AttemptDetailSerializer

TG = 7788001
EXPLANATION = "Chunki ergash gap bog'lovchi orqali birikadi."


def _press(data: str):
    msg = SimpleNamespace(reply_text=AsyncMock())
    query = SimpleNamespace(data=data, answer=AsyncMock(), edit_message_text=AsyncMock(), message=msg)
    update = SimpleNamespace(
        callback_query=query,
        effective_user=SimpleNamespace(id=TG, first_name="Aziza"),
        effective_message=msg,
    )
    async_to_sync(chat_test_callback)(update, SimpleNamespace(user_data={}, args=[]))
    return query


class BotChatStartModeTests(TestCase):
    """The bot must start exactly like the web join path: strict, no answer keys."""

    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(
            email="mock-parity@example.test",
            password="x-Strong-1!",
            role="student",
            telegram_chat_id=TG,
            telegram_identity_verified_at=timezone.now(),
        )
        teacher = User.objects.create_user(
            email="mock-parity-t@example.test", password="x-Strong-1!", role="teacher"
        )
        # Five subjects are started back to back, so the free quota is not enough.
        from apps.payments.models import SubscriptionPlan, UserSubscription
        from apps.payments.subscriptions import grant_subscription

        admin = User.objects.create_user(
            email="mock-parity-a@example.test", password="x-Strong-1!", role="admin"
        )
        plan = SubscriptionPlan.objects.filter(plan_type="pro").first() or SubscriptionPlan.objects.create(
            name="PRO", plan_type="pro", price_monthly=15000, is_active=True
        )
        grant_subscription(
            user=cls.student, plan=plan, days=30, kind="admin", reason="test",
            source=UserSubscription.Source.ADMIN, payment_method="test", actor=admin,
        )
        cls.course = Course.objects.create(title="MP", slug="mock-parity", teacher=teacher)
        cls.tests = {}
        for subject in MOCK_SUBJECTS:
            test = Test.objects.create(
                title=f"{subject} chat mock",
                course=cls.course,
                subject=subject,
                status="published",
                is_active=True,
                max_attempts=0,
                access_type="PUBLIC",
                audience_mode=Test.AudienceMode.PUBLIC_FREE,
            )
            for position in range(2):
                question = Question.objects.create(
                    test=test,
                    text=f"{subject} Q{position}",
                    question_type="single",
                    position=position,
                    explanation=EXPLANATION,
                )
                for index in range(3):
                    Choice.objects.create(
                        question=question, text=f"opt{index}", is_correct=(index == 1), position=index
                    )
            cls.tests[subject] = test

    def test_bot_start_is_strict_and_withholds_explanations(self):
        for subject in MOCK_SUBJECTS:
            with self.subTest(subject=subject):
                test = self.tests[subject]
                _press(f"ct:go:{test.id}")
                attempt = TestAttempt.objects.get(test=test, student=self.student)
                self.assertEqual(attempt.mode, TestAttempt.Mode.STRICT)
                questions = AttemptDetailSerializer(attempt).data["questions"]
                self.assertEqual(len(questions), 2)
                for payload in questions:
                    self.assertNotIn("explanation", payload)

    def test_practice_attempt_still_reveals_explanations(self):
        """Guard against the assertion above passing only because keys are never sent."""
        from apps.tests.services import StartAttemptService

        attempt = StartAttemptService.execute(
            test_id=self.tests["law"].id, student=self.student, mode="practice"
        )
        questions = AttemptDetailSerializer(attempt).data["questions"]
        self.assertTrue(all(q.get("explanation") == EXPLANATION for q in questions))


@pytest.mark.django_db
def test_quick_mock_join_reports_english_for_legacy_subject():
    """A legacy English mock stored as subject='uzbek' must not join as Ona tili."""
    teacher = User.objects.create_user(email="join-t@example.test", password="x-Strong-1!", role="teacher")
    student = User.objects.create_user(email="join-s@example.test", password="x-Strong-1!", role="student")
    course = Course.objects.create(title="Legacy EN", slug="legacy-en", teacher=teacher)
    test = Test.objects.create(
        title="IELTS Academic Mock",
        course=course,
        created_by=teacher,
        subject="uzbek",
        exam_type=Test.ExamType.IELTS_ACADEMIC,
        mock_code="#MOCK-777",
        status="published",
        is_active=True,
        max_attempts=0,
        access_type="PUBLIC",
        audience_mode=Test.AudienceMode.PUBLIC_FREE,
    )

    client = APIClient()
    client.force_authenticate(student)
    response = client.post("/api/tests/mock/join/", {"code": "#MOCK-777"}, format="json")

    assert response.status_code == 200, response.data
    assert response.data["test_id"] == test.id
    assert response.data["subject"] == "english"
    assert response.data["is_english"] is True


@pytest.mark.django_db
def test_quick_mock_join_reports_rash_subjects_unchanged():
    teacher = User.objects.create_user(email="join-t2@example.test", password="x-Strong-1!", role="teacher")
    student = User.objects.create_user(email="join-s2@example.test", password="x-Strong-1!", role="student")
    course = Course.objects.create(title="RASH EN", slug="rash-en", teacher=teacher)
    client = APIClient()
    client.force_authenticate(student)

    for subject in ("uzbek", "chemistry", "biology", "law"):
        test = Test.objects.create(
            title=f"{subject} mock",
            course=course,
            created_by=teacher,
            subject=subject,
            exam_type=Test.ExamType.NATIONAL_CERT,
            mock_code=f"#MOCK-{subject[:3].upper()}",
            status="published",
            is_active=True,
            max_attempts=0,
            access_type="PUBLIC",
            audience_mode=Test.AudienceMode.PUBLIC_FREE,
        )
        response = client.post(
            "/api/tests/mock/join/", {"code": test.mock_code, "auto_start": False}, format="json"
        )
        assert response.status_code == 200, response.data
        assert response.data["subject"] == subject
        assert response.data["is_english"] is False


@pytest.mark.django_db
def test_report_filename_is_safe_for_headers_and_telegram():
    teacher = User.objects.create_user(email="fn-t@example.test", password="x-Strong-1!", role="teacher")
    group = StudentGroup.objects.create(
        name='5-"A"\\../../hisobot', subject="biology", teacher=teacher
    )

    name = report_filename(group, "xlsx")

    assert name.endswith(".xlsx")
    # Dots are legal in a file name; without a separator they cannot traverse.
    for forbidden in ('"', "\\", "/", "\r", "\n", "\x00"):
        assert forbidden not in name, forbidden
    assert report_filename(group, "pdf").endswith(".pdf")
    # The stem survives so teachers still recognise their group.
    assert "5" in name and "A" in name


@pytest.mark.django_db
def test_report_filename_falls_back_when_the_title_is_unusable():
    teacher = User.objects.create_user(email="fn-t2@example.test", password="x-Strong-1!", role="teacher")
    group = StudentGroup.objects.create(name="///", subject="law", teacher=teacher)

    assert report_filename(group) == "Guruh_guruh_hisobot.xlsx"
