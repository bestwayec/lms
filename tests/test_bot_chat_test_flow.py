"""Bot chat test flow on the shared attempt services (apps.notifications.bot.chat_test).

For each of the five canonical subjects:
- bot: subject → test → start → answer every question → finish → one Result;
- web start → bot resume: the bot continues the same IN_PROGRESS attempt;
plus scope (group-only test hidden), late callbacks after finishing and a
double submit producing a single Result.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

from asgiref.sync import async_to_sync
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.courses.models import Course
from apps.notifications.bot.chat_test import SUBJECTS, chat_test_callback
from apps.results.models import Result
from apps.tests.models import Choice, Question, Test, TestAttempt
from apps.tests.services import SaveAnswerService, StartAttemptService

TG = 7770001


def _update(data: str):
    msg = SimpleNamespace(reply_text=AsyncMock())
    query = SimpleNamespace(data=data, answer=AsyncMock(), edit_message_text=AsyncMock(), message=msg)
    upd = SimpleNamespace(
        callback_query=query,
        effective_user=SimpleNamespace(id=TG, first_name="Aziz"),
        effective_message=msg,
    )
    return upd, query


def _press(data: str):
    upd, query = _update(data)
    async_to_sync(chat_test_callback)(upd, SimpleNamespace(user_data={}, args=[]))
    call = query.edit_message_text.await_args
    return call.args[0], call.kwargs.get("reply_markup")


def _callbacks(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row if b.callback_data]


class ChatTestFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student = User.objects.create_user(
            email="chat@example.test", password="x-Strong-1!", role="student",
            telegram_chat_id=TG, telegram_identity_verified_at=timezone.now(),
        )
        teacher = User.objects.create_user(email="t-chat@example.test", password="x-Strong-1!", role="teacher")
        # A real PRO subscription (paid catalogue), granted like an admin would.
        from apps.payments.models import SubscriptionPlan, UserSubscription
        from apps.payments.subscriptions import grant_subscription

        admin = User.objects.create_user(email="adm-chat@example.test", password="x-Strong-1!", role="admin")
        plan = SubscriptionPlan.objects.filter(plan_type="pro").first() or SubscriptionPlan.objects.create(
            name="PRO", plan_type="pro", price_monthly=15000, is_active=True
        )
        grant_subscription(
            user=cls.student, plan=plan, days=30, kind="admin", reason="test",
            source=UserSubscription.Source.ADMIN, payment_method="test", actor=admin,
        )
        cls.course = Course.objects.create(title="C", slug="chat-c", teacher=teacher)
        cls.tests = {}
        for code, _label in SUBJECTS:
            test = Test.objects.create(
                title=f"{code} <chat>", course=cls.course, subject=code,
                status="published", is_active=True, max_attempts=0,
            )
            for i in range(3):
                q = Question.objects.create(test=test, text=f"{code} Q{i} *bold*", position=i)
                for j in range(3):
                    Choice.objects.create(question=q, text=f"opt{j}", is_correct=(j == 1), position=j)
            cls.tests[code] = test

    def _answer_all_and_finish(self, test):
        text, markup = _press(f"ct:t:{test.id}")
        self.assertIn("&lt;chat&gt;", text)  # titles are HTML-escaped
        go = [c for c in _callbacks(markup) if c.startswith("ct:go:")][0]
        text, markup = _press(go)
        attempt = TestAttempt.objects.get(test=test, student=self.student, status="in_progress")
        for _ in range(3):
            answer = [c for c in _callbacks(markup) if c.startswith(f"ct:a:{attempt.id}:")][0]
            text, markup = _press(answer)
        self.assertIn("javob berilgan: 3", text)
        text, markup = _press(f"ct:f:{attempt.id}")
        self.assertIn("3/3", text)
        text, markup = _press(f"ct:fc:{attempt.id}")
        self.assertIn("Test yakunlandi", text)
        return attempt

    def test_each_subject_bot_start_to_single_result(self):
        for code, label in SUBJECTS:
            with self.subTest(subject=code):
                text, markup = _press(f"ct:s:{code}")
                self.assertIn(f"ct:t:{self.tests[code].id}", _callbacks(markup))
                attempt = self._answer_all_and_finish(self.tests[code])
                attempt.refresh_from_db()
                self.assertEqual(attempt.status, "completed")
                self.assertEqual(Result.objects.filter(attempt=attempt).count(), 1)

    def test_web_start_then_bot_resume_same_attempt(self):
        for code, _ in SUBJECTS:
            with self.subTest(subject=code):
                test = self.tests[code]
                web = StartAttemptService.execute(test_id=test.id, student=self.student, mode="strict")
                q0 = test.questions.order_by("position").first()
                SaveAnswerService.execute(
                    attempt_id=web.id, question_id=q0.id,
                    choice_ids=[q0.choices.first().id], student=self.student,
                )
                text, markup = _press(f"ct:t:{test.id}")
                self.assertIn(f"ct:go:{test.id}", _callbacks(markup))
                text, markup = _press(f"ct:go:{test.id}")
                self.assertIn("javob berilgan: 1", text)
                self.assertTrue(all(f"ct:a:{web.id}:" in c for c in _callbacks(markup) if c.startswith("ct:a:")))
                self.assertEqual(TestAttempt.objects.filter(test=test, student=self.student).count(), 1)

    def test_late_callback_and_double_submit_keep_one_result(self):
        test = self.tests["chemistry"]
        attempt = self._answer_all_and_finish(test)
        text, _ = _press(f"ct:fc:{attempt.id}")  # double submit
        self.assertIn("Test yakunlandi", text)
        q = test.questions.first()
        text, _ = _press(f"ct:a:{attempt.id}:0:{q.choices.first().id}")  # late answer
        self.assertIn("Test yakunlandi", text)
        self.assertEqual(Result.objects.filter(attempt=attempt).count(), 1)

    def test_group_only_test_is_hidden_and_cannot_start(self):
        hidden = Test.objects.create(
            title="Guruh testi", course=self.course, subject="law", status="published",
            is_active=True, audience_mode="GROUP_ONLY", created_by=self.course.teacher,
        )
        _, markup = _press("ct:s:law")
        self.assertNotIn(f"ct:t:{hidden.id}", _callbacks(markup))
        text, _ = _press(f"ct:go:{hidden.id}")
        self.assertIn("ochiq emas", text)
        self.assertFalse(TestAttempt.objects.filter(test=hidden).exists())

    def test_other_users_attempt_is_not_reachable(self):
        other = User.objects.create_user(email="o@example.test", password="x-Strong-1!", role="student")
        foreign = StartAttemptService.execute(test_id=self.tests["biology"].id, student=other, mode="strict")
        text, _ = _press(f"ct:q:{foreign.id}:0")
        self.assertIn("topilmadi", text)

    def test_unverified_link_is_asked_to_verify(self):
        User.objects.filter(pk=self.student.pk).update(telegram_identity_verified_at=None)
        text, _ = _press("ct:s:english")
        self.assertIn("tasdiqlangan", text)

    def test_catalogue_paginates_without_repeating_items(self):
        from apps.notifications.bot.chat_test import PAGE_SIZE

        for i in range(PAGE_SIZE + 2):
            Test.objects.create(
                title=f"Catalogue {i}", course=self.course, subject="law",
                status="published", audience_mode="PUBLIC_FREE",
            )
        _, first = _press("ct:s:law")
        _, second = _press("ct:s:law:1")
        first_tests = {c for c in _callbacks(first) if c.startswith("ct:t:")}
        second_tests = {c for c in _callbacks(second) if c.startswith("ct:t:")}
        self.assertEqual(len(first_tests), PAGE_SIZE)
        self.assertTrue(second_tests)
        self.assertFalse(first_tests & second_tests)
        self.assertIn("ct:s:law:1", _callbacks(first))
        self.assertIn("ct:s:law:0", _callbacks(second))

    def test_stale_chat_callback_cannot_submit_unsupported_exam(self):
        test = self.tests["law"]
        question = test.questions.first()
        question.question_type = Question.QuestionType.MULTIPLE_CHOICE
        question.save(update_fields=["question_type"])
        attempt = StartAttemptService.execute(test_id=test.id, student=self.student)
        _, markup = _press(f"ct:fc:{attempt.pk}")
        self.assertTrue(any(button.web_app for row in markup.inline_keyboard for button in row))
        attempt.refresh_from_db()
        self.assertEqual(attempt.status, TestAttempt.Status.IN_PROGRESS)
        self.assertFalse(Result.objects.filter(attempt=attempt).exists())
