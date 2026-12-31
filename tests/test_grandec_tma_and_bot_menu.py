"""Tests for GRANDEC Telegram Mini App Menu Button, /start launcher, and Auth confirmation."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone

from apps.accounts.services.telegram_auth import create_bot_auth_session
from apps.notifications.bot.handlers import _handle_auth_token, post_init, start_handler
from apps.notifications.models import TelegramAuthToken

User = get_user_model()


@pytest.fixture(autouse=True)
def _tg_settings(settings):
    settings.TELEGRAM_BOT_TOKEN = "unit-test-placeholder-not-a-real-token"
    settings.TELEGRAM_BOT_NAME = "grandec_uz_bot"
    settings.SITE_URL = "https://grandec.uz"
    settings.FRONTEND_URL = "https://grandec.uz"
    cache.clear()
    yield
    cache.clear()


class TestBotMenuButtonRegistration:
    def test_post_init_registers_grandec_webapp_menu_button(self):
        app = SimpleNamespace(
            bot=SimpleNamespace(
                set_my_commands=AsyncMock(),
                set_chat_menu_button=AsyncMock(),
            )
        )
        asyncio.run(post_init(app))

        app.bot.set_my_commands.assert_awaited_once()
        app.bot.set_chat_menu_button.assert_awaited_once()
        menu_button = app.bot.set_chat_menu_button.await_args.kwargs["menu_button"]
        assert menu_button.text == "GRANDEC"
        assert menu_button.web_app.url == "https://grandec.uz"

    def test_post_init_does_not_crash_if_menu_button_rate_limited(self):
        app = SimpleNamespace(
            bot=SimpleNamespace(
                set_my_commands=AsyncMock(),
                set_chat_menu_button=AsyncMock(side_effect=RuntimeError("RetryAfter: 30")),
            )
        )
        asyncio.run(post_init(app))
        app.bot.set_my_commands.assert_awaited_once()
        app.bot.set_chat_menu_button.assert_awaited_once()


@pytest.mark.django_db(transaction=True)
class TestPlainStartMiniAppButtons:
    @pytest.mark.parametrize(
        ("lang_code", "expected_tests_label", "expected_live_label", "expected_web_label"),
        [
            ("uz", "Mini App’ni ochish (Test ishlash)", "PIN Live imtihonga kirish", "Brauzerda ochish"),
            ("ru", "Открыть Mini App (Решать тесты)", "Войти в PIN Live экзамен", "Открыть в браузере"),
            ("en", "Open Mini App (Take Tests)", "Join PIN Live Exam", "Open in Browser"),
        ],
    )
    def test_new_user_plain_start_includes_localized_webapp_and_web_buttons(
        self, lang_code, expected_tests_label, expected_live_label, expected_web_label
    ):
        reply_mock = AsyncMock()
        update = SimpleNamespace(
            effective_user=SimpleNamespace(
                id=99001100 + len(lang_code) + ord(lang_code[0]),
                first_name="Akmal",
                last_name="Test",
                username="akmal_test",
                language_code=lang_code,
            ),
            effective_chat=SimpleNamespace(id=123, type="private"),
            message=SimpleNamespace(text="/start", reply_text=reply_mock),
        )
        ctx = SimpleNamespace(args=[], user_data={})

        asyncio.run(start_handler(update, ctx))

        reply_mock.assert_awaited_once()
        markup = reply_mock.call_args.kwargs["reply_markup"]
        buttons = [b for row in markup.inline_keyboard for b in row]
        assert any(
            getattr(b, "web_app", None) and b.web_app.url == "https://grandec.uz/tests" and expected_tests_label in b.text
            for b in buttons
        )
        assert any(
            getattr(b, "web_app", None) and b.web_app.url == "https://grandec.uz/live" and expected_live_label in b.text
            for b in buttons
        )
        assert any(b.url == "https://grandec.uz" and expected_web_label in b.text for b in buttons)

    def test_existing_student_plain_start_includes_webapp_and_live_buttons(self):
        tg_id = 99002211
        User.objects.create(
            email=f"tg_{tg_id}@grandec.uz",
            first_name="Madina",
            role=User.Role.STUDENT,
            language="uz",
            telegram_chat_id=tg_id,
            telegram_identity_verified_at=timezone.now(),
            is_active=True,
        )
        reply_mock = AsyncMock()
        update = SimpleNamespace(
            effective_user=SimpleNamespace(
                id=tg_id,
                first_name="Madina",
                last_name="",
                username="madina_uz",
                language_code="uz",
            ),
            effective_chat=SimpleNamespace(id=tg_id, type="private"),
            message=SimpleNamespace(text="/start", reply_text=reply_mock),
        )
        ctx = SimpleNamespace(args=[], user_data={})

        asyncio.run(start_handler(update, ctx))

        assert reply_mock.await_count >= 2
        menu_markup = reply_mock.await_args_list[-1].kwargs["reply_markup"]
        buttons = [b for row in menu_markup.inline_keyboard for b in row]
        assert any(getattr(b, "web_app", None) and b.web_app.url == "https://grandec.uz/tests" for b in buttons)
        assert any(getattr(b, "web_app", None) and b.web_app.url == "https://grandec.uz/live" for b in buttons)
        assert any(b.url == "https://grandec.uz" for b in buttons)


@pytest.mark.django_db(transaction=True)
class TestAuthTokenDualButtons:
    def test_auth_token_confirmation_includes_name_return_url_and_mini_app_button(self):
        _session, raw_token = create_bot_auth_session(purpose=TelegramAuthToken.Purpose.LOGIN)
        reply_mock = AsyncMock()
        update = SimpleNamespace(
            effective_user=SimpleNamespace(
                id=99003344,
                first_name="Nodir",
                last_name="Ergashev",
                username="nodir_uz",
                language_code="uz",
            ),
            message=SimpleNamespace(reply_text=reply_mock),
        )
        ctx = SimpleNamespace(user_data={})

        asyncio.run(_handle_auth_token(update, ctx, f"auth_{raw_token}"))

        reply_mock.assert_awaited_once()
        text = reply_mock.call_args.args[0]
        assert "Nodir Ergashev" in text
        assert "Kirish tasdiqlandi" in text
        markup = reply_mock.call_args.kwargs["reply_markup"]
        buttons = [b for row in markup.inline_keyboard for b in row]
        assert any(
            b.url and b.url.startswith("https://grandec.uz/login?tg_exchange=") and "grandec.uz" in b.text
            for b in buttons
        )
        assert any(
            getattr(b, "web_app", None) and b.web_app.url.rstrip("/") == "https://grandec.uz"
            for b in buttons
        )
