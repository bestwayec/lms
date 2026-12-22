"""Regression: /start must never fall back to the generic "Xatolik yuz berdi".

Covers plain start for new / verified / legacy-unverified / inactive users,
names that broke legacy Markdown, a stale join code and test deep links whose
test the sender may not see.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

from asgiref.sync import async_to_sync
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.courses.models import Course
from apps.notifications.bot.handlers import start_handler
from apps.tests.models import Test

GENERIC = "Xatolik yuz berdi"


def _update(tg_id, first_name="Ali", text="/start"):
    msg = SimpleNamespace(text=text, reply_text=AsyncMock(), chat=SimpleNamespace(id=tg_id, type="private"))
    return SimpleNamespace(
        effective_user=SimpleNamespace(id=tg_id, first_name=first_name, last_name="", username=None, full_name=first_name),
        effective_chat=SimpleNamespace(id=tg_id, type="private"),
        message=msg,
        callback_query=None,
    ), msg


def _ctx(args=None):
    return SimpleNamespace(args=args or [], user_data={}, bot=SimpleNamespace(send_message=AsyncMock()))


def _replies(msg):
    return [(c.args[0], c.kwargs) for c in msg.reply_text.await_args_list]


class StartHandlerRegressionTests(TestCase):
    def _run(self, tg_id, args=None, first_name="Ali"):
        update, msg = _update(tg_id, first_name=first_name, text="/start " + " ".join(args or []))
        async_to_sync(start_handler)(update, _ctx(args))
        replies = _replies(msg)
        self.assertTrue(replies, "start_handler sent nothing")
        for text, _ in replies:
            self.assertNotIn(GENERIC, text)
        return replies

    def test_new_user_gets_role_choice(self):
        replies = self._run(5550001)
        self.assertIn("rolingizni tanlang", replies[0][0])
        self.assertFalse(User.objects.filter(telegram_chat_id=5550001).exists())

    def test_legacy_unverified_link_gets_reverify_guidance_not_generic_error(self):
        User.objects.create_user(email="legacy@example.test", password="x-Strong-1!", telegram_chat_id=5550002)
        replies = self._run(5550002)
        text, kwargs = replies[0]
        self.assertIn("qayta tasdiqlash", text)
        urls = [b.url for row in kwargs["reply_markup"].inline_keyboard for b in row]
        self.assertTrue(any(u and u.endswith("/profile") for u in urls))
        # Nothing was silently re-verified.
        self.assertIsNone(User.objects.get(telegram_chat_id=5550002).telegram_identity_verified_at)

    def test_inactive_account_is_explained(self):
        User.objects.create_user(
            email="off@example.test", password="x-Strong-1!", telegram_chat_id=5550003,
            telegram_identity_verified_at=timezone.now(), is_active=False,
        )
        replies = self._run(5550003)
        self.assertIn("faol emas", replies[0][0])

    def test_names_with_markdown_characters_are_escaped_html(self):
        User.objects.create_user(
            email="star@example.test", password="x-Strong-1!", first_name="A*li_<b>",
            telegram_chat_id=5550004, telegram_identity_verified_at=timezone.now(),
        )
        replies = self._run(5550004, first_name="A*li_<b>")
        for text, kwargs in replies:
            self.assertNotEqual(kwargs.get("parse_mode"), "Markdown")
        self.assertIn("A*li_&lt;b&gt;", replies[0][0])

    def test_teacher_menu_opens(self):
        User.objects.create_user(
            email="t@example.test", password="x-Strong-1!", role="teacher", first_name="Ustoz",
            telegram_chat_id=5550005, telegram_identity_verified_at=timezone.now(),
        )
        replies = self._run(5550005)
        self.assertIn("Ustoz", replies[0][0])
        self.assertEqual(len(replies), 2)

    def test_stale_join_code_gets_specific_message(self):
        User.objects.create_user(
            email="s@example.test", password="x-Strong-1!", telegram_chat_id=5550006,
            telegram_identity_verified_at=timezone.now(),
        )
        replies = self._run(5550006, args=["join_NOPE-0000"])
        self.assertEqual(len(replies), 1)

    def test_private_test_deep_link_does_not_leak_title(self):
        student = User.objects.create_user(
            email="s2@example.test", password="x-Strong-1!", telegram_chat_id=5550007,
            telegram_identity_verified_at=timezone.now(),
        )
        teacher = User.objects.create_user(email="own@example.test", password="x-Strong-1!", role="teacher")
        course = Course.objects.create(title="Kurs", slug="kurs-bot", teacher=teacher)
        hidden = Test.objects.create(title="Yashirin guruh testi", course=course, status="draft", is_active=True)
        self.assertTrue(student.pk)
        replies = self._run(5550007, args=[f"test_{hidden.id}"])
        self.assertTrue(all("Yashirin" not in text for text, _ in replies))
        self.assertIn("topilmadi", replies[0][0])

    def test_public_test_deep_link_shows_card_with_mini_app_button(self):
        User.objects.create_user(
            email="s3@example.test", password="x-Strong-1!", telegram_chat_id=5550008,
            telegram_identity_verified_at=timezone.now(),
        )
        teacher = User.objects.create_user(email="own2@example.test", password="x-Strong-1!", role="teacher")
        course = Course.objects.create(title="Kurs2", slug="kurs-bot-2", teacher=teacher)
        public = Test.objects.create(
            title="Ochiq <kimyo> testi", course=course, subject="chemistry",
            status="published", is_active=True, time_limit_minutes=20,
        )
        replies = self._run(5550008, args=[f"test_{public.id}"])
        text, kwargs = replies[0]
        self.assertIn("Ochiq &lt;kimyo&gt; testi", text)
        self.assertIn("20 daqiqa", text)
        self.assertEqual(kwargs.get("parse_mode"), "HTML")
        urls = [b.web_app.url for row in kwargs["reply_markup"].inline_keyboard for b in row if b.web_app]
        self.assertTrue(urls and urls[0].endswith(f"/tma/?test={public.id}"))
