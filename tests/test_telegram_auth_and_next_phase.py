"""Comprehensive tests for Telegram Auth Overhaul & Next Phase (PR #181)."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlencode

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Profile
from apps.accounts.services.telegram_auth import (
    approve_bot_auth_session,
    build_auth_response_payload,
    create_bot_auth_session,
    resolve_or_create_telegram_user,
)
from apps.notifications.bot.handlers import _handle_auth_token
from apps.notifications.models import TelegramAuthToken

User = get_user_model()
BOT_TOKEN = "987654:TEST_BOT_TOKEN_PR181_SECURE"


def _sign_widget(payload: dict, bot_token: str = BOT_TOKEN) -> dict:
    allowed = {"id", "first_name", "last_name", "username", "photo_url", "auth_date"}
    data = dict(payload)
    check_string = "\n".join(
        f"{k}={data[k]}" for k in sorted(allowed) if k in data and data[k] is not None
    )
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    data["hash"] = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return data


def _sign_webapp(
    user_obj: dict,
    *,
    extra_params: dict[str, str] | None = None,
    auth_date: int | None = None,
    bot_token: str = BOT_TOKEN,
) -> str:
    params = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "user": json.dumps(user_obj, separators=(",", ":")),
    }
    if extra_params:
        params.update(extra_params)
    check_string = "\n".join(f"{k}={params[k]}" for k in sorted(params.keys()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    params["hash"] = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode(params)


@pytest.fixture(autouse=True)
def _settings_and_cache(settings):
    settings.TELEGRAM_BOT_TOKEN = BOT_TOKEN
    settings.TELEGRAM_BOT_NAME = "uz_essaygrader_bot"
    settings.SITE_URL = "https://grandec.uz"
    settings.FRONTEND_URL = "https://grandec.uz"
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
class TestTelegramWidgetAndWebAppHardening:
    def test_widget_omitted_and_none_optional_fields_plus_extra_keys_succeed(self):
        client = APIClient()
        # Simulate Telegram Widget user without username/last_name/photo_url + extra client field
        base = {
            "id": 91002233,
            "first_name": "Dilshod",
            "username": None,
            "auth_date": int(time.time()),
        }
        signed = _sign_widget(base)
        signed["extra_ignored_key"] = "should_not_break_hmac"

        resp = client.post("/api/v1/auth/telegram/widget/", data=signed, format="json")
        assert resp.status_code == 200
        assert resp.data["tokens"]["access"]
        assert resp.data["tokens"]["refresh"]
        assert resp.data["user"]["telegram_chat_id"] == 91002233
        assert resp.data["user"]["first_name"] == "Dilshod"

    def test_invalid_hmac_probe_does_not_poison_replay_cache_for_valid_signature(self):
        client = APIClient()
        valid = _sign_widget(
            {
                "id": 91002244,
                "first_name": "Aziza",
                "auth_date": int(time.time()),
            }
        )

        # Attacker sends tampered payload reusing the same hash
        tampered = dict(valid)
        tampered["first_name"] = "Mallory"
        bad_resp = client.post("/api/v1/auth/telegram/widget/", data=tampered, format="json")
        assert bad_resp.status_code == 401
        assert bad_resp.data["code"] == "INVALID_SIGNATURE"

        # Subsequent genuine payload with the exact same hash MUST still succeed (200)
        ok_resp = client.post("/api/v1/auth/telegram/widget/", data=valid, format="json")
        assert ok_resp.status_code == 200
        assert ok_resp.data["tokens"]["access"]

        # Replaying the valid payload AFTER it succeeded MUST be blocked
        replay = client.post("/api/v1/auth/telegram/widget/", data=valid, format="json")
        assert replay.status_code == 401
        assert replay.data["code"] == "SIGNATURE_REPLAYED"

    def test_webapp_init_data_with_newer_bot_api_extra_fields_verifies_cleanly(self):
        client = APIClient()
        init_data = _sign_webapp(
            {"id": 91002255, "first_name": "Jasur", "username": "jasur_tma", "language_code": "uz"},
            extra_params={
                "signature": "AbCdEf1234567890_Ed25519SigSample",
                "chat_type": "private",
                "chat_instance": "1122334455667788",
                "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
            },
        )
        resp = client.post("/api/v1/auth/telegram/webapp/", data={"init_data": init_data}, format="json")
        assert resp.status_code == 200
        assert resp.data["tokens"]["access"]
        assert resp.data["user"]["telegram_chat_id"] == 91002255
        assert resp.data["user"]["telegram_username"] == "jasur_tma"


@pytest.mark.django_db
class TestRaceConditionAndRolePreservation:
    def test_concurrent_integrity_error_resolves_single_user_without_500_or_duplicates(self):
        tg_id = 91003311
        existing = User.objects.create(
            email=f"tg_{tg_id}@grandec.uz",
            first_name="Existing",
            role=User.Role.STUDENT,
            telegram_chat_id=tg_id,
            telegram_identity_verified_at=timezone.now(),
            is_active=True,
        )
        existing.set_unusable_password()
        existing.save()

        # Simulate a race where the initial select_for_update misses, create raises IntegrityError,
        # and the fallback lookup finds the concurrently created user.
        miss_qs = User.objects.none()
        hit_qs = User.objects.filter(pk=existing.pk)
        with (
            patch.object(
                User.objects,
                "create",
                side_effect=IntegrityError("duplicate key value violates unique constraint"),
            ),
            patch.object(
                User.objects,
                "select_for_update",
                side_effect=[miss_qs, miss_qs, hit_qs],
            ),
        ):
            resolved, is_new = resolve_or_create_telegram_user(
                {"id": tg_id, "first_name": "Existing", "username": "race_ok"}
            )
            assert resolved.pk == existing.pk
            assert is_new is False
            assert User.objects.filter(telegram_chat_id=tg_id).count() == 1

    def test_linked_teacher_and_admin_preserve_roles_and_skip_student_onboarding(self):
        teacher = User.objects.create_user(
            email="ustoz@grandec.uz",
            password="StrongPassword123!",
            first_name="Ustoz",
            role=User.Role.TEACHER,
            telegram_chat_id=91004411,
            telegram_identity_verified_at=timezone.now(),
        )
        t_profile, _ = Profile.objects.get_or_create(user=teacher)
        t_profile.onboarding_completed = False
        t_profile.save(update_fields=["onboarding_completed"])

        admin = User.objects.create_superuser(
            email="boss@grandec.uz",
            password="AdminPassword123!",
            first_name="Admin",
            telegram_chat_id=91004422,
            telegram_identity_verified_at=timezone.now(),
        )
        a_profile, _ = Profile.objects.get_or_create(user=admin)
        a_profile.onboarding_completed = False
        a_profile.save(update_fields=["onboarding_completed"])

        resolved_t, new_t = resolve_or_create_telegram_user({"id": 91004411, "first_name": "Ustoz"})
        assert resolved_t.pk == teacher.pk
        assert new_t is False
        assert resolved_t.role == User.Role.TEACHER
        t_payload = build_auth_response_payload(resolved_t, is_new_user=False)
        assert t_payload["user"]["role"] == User.Role.TEACHER
        assert t_payload["user"]["needs_subject_onboarding"] is False
        assert t_payload["redirect"] == "/dashboard"
        assert "/profile#subject-choose" not in t_payload["redirect"]

        resolved_a, new_a = resolve_or_create_telegram_user({"id": 91004422, "first_name": "Admin"})
        assert resolved_a.pk == admin.pk
        assert new_a is False
        assert resolved_a.is_superuser is True
        a_payload = build_auth_response_payload(resolved_a, is_new_user=False)
        assert a_payload["user"]["is_platform_admin"] is True
        assert a_payload["user"]["needs_subject_onboarding"] is False
        assert a_payload["redirect"] == "/panel"


@pytest.mark.django_db(transaction=True)
class TestBotAuthTokenReplyUX:
    def test_start_auth_approved_sends_localized_message_with_grandec_return_button(self):
        _session, raw_token = create_bot_auth_session(purpose=TelegramAuthToken.Purpose.LOGIN)
        reply_mock = AsyncMock()
        update = SimpleNamespace(
            effective_user=SimpleNamespace(
                id=91005511,
                first_name="Sardor",
                last_name="Karimov",
                username="sardor_uz",
                language_code="uz",
            ),
            message=SimpleNamespace(reply_text=reply_mock),
        )
        ctx = SimpleNamespace(user_data={})

        asyncio.run(_handle_auth_token(update, ctx, f"auth_{raw_token}"))

        reply_mock.assert_awaited_once()
        text = reply_mock.call_args.args[0]
        kwargs = reply_mock.call_args.kwargs
        assert "Kirish tasdiqlandi" in text
        markup = kwargs["reply_markup"]
        buttons = [btn for row in markup.inline_keyboard for btn in row]
        assert any(
            btn.url and btn.url.startswith("https://grandec.uz/login?tg_exchange=")
            for btn in buttons
        )
        assert any("grandec.uz" in btn.text for btn in buttons)

    def test_start_auth_expired_and_consumed_return_friendly_localized_retry_message(self):
        # 1) Expired token
        exp_session, exp_token = create_bot_auth_session(purpose=TelegramAuthToken.Purpose.LOGIN)
        exp_session.expires_at = timezone.now() - timedelta(seconds=10)
        exp_session.save(update_fields=["expires_at"])

        reply_exp = AsyncMock()
        update_exp = SimpleNamespace(
            effective_user=SimpleNamespace(
                id=91005522, first_name="Ivan", last_name="", username="ivan_ru", language_code="ru"
            ),
            message=SimpleNamespace(reply_text=reply_exp),
        )
        asyncio.run(_handle_auth_token(update_exp, SimpleNamespace(user_data={}), f"auth_{exp_token}"))
        reply_exp.assert_awaited_once()
        exp_text = reply_exp.call_args.args[0]
        assert "истёк" in exp_text
        assert "grandec.uz" in exp_text
        exp_buttons = [b for row in reply_exp.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
        assert any(b.url == "https://grandec.uz/login" for b in exp_buttons)

        # 2) Already consumed token
        _used_session, used_token = create_bot_auth_session(purpose=TelegramAuthToken.Purpose.LOGIN)
        outcome, _, _ = approve_bot_auth_session(
            used_token, {"id": 91005533, "first_name": "Alice", "language_code": "en"}, expected_purpose="LOGIN"
        )
        assert outcome == "approved"

        reply_used = AsyncMock()
        update_used = SimpleNamespace(
            effective_user=SimpleNamespace(
                id=91005533, first_name="Alice", last_name="", username="alice_en", language_code="en"
            ),
            message=SimpleNamespace(reply_text=reply_used),
        )
        asyncio.run(_handle_auth_token(update_used, SimpleNamespace(user_data={}), f"auth_{used_token}"))
        reply_used.assert_awaited_once()
        used_text = reply_used.call_args.args[0]
        assert "already been used" in used_text
        assert "grandec.uz" in used_text
