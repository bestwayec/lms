"""Comprehensive tests for PR #179 Unified Telegram Auth & Ecosystem Finish."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, Profile
from apps.accounts.services.telegram_auth import (
    TelegramAuthError,
    approve_bot_auth_session,
    hash_session_token,
    verify_telegram_webapp_init_data,
    verify_telegram_widget_payload,
)
from apps.exam_ecosystem.models import UnifiedExamResult
from apps.exam_ecosystem.telegram_notify import (
    format_exam_result_telegram_message,
    notify_user_exam_result_via_telegram,
)
from apps.notifications.models import TelegramAuthToken

User = get_user_model()
BOT_TOKEN = "123456:ABCDEF_unit_test_bot_token_xyz"


def _sign_widget(payload: dict, bot_token: str = BOT_TOKEN) -> dict:
    data = dict(payload)
    check_string = "\n".join(f"{k}={data[k]}" for k in sorted(data.keys()) if data[k] is not None)
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    data["hash"] = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return data


def _sign_webapp(user_obj: dict, *, auth_date: int | None = None, bot_token: str = BOT_TOKEN, start_param: str = "") -> str:
    params = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "user": json.dumps(user_obj, separators=(",", ":")),
    }
    if start_param:
        params["start_param"] = start_param
    check_string = "\n".join(f"{k}={params[k]}" for k in sorted(params.keys()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    params["hash"] = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode(params)


@pytest.fixture(autouse=True)
def _clear_cache_and_settings(settings):
    settings.TELEGRAM_BOT_TOKEN = BOT_TOKEN
    settings.TELEGRAM_BOT_NAME = "uz_essaygrader_bot"
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
class TestTelegramAuthConfig:
    def test_config_returns_public_fields_without_token(self):
        client = APIClient()
        resp = client.get("/api/v1/auth/telegram/config/")
        assert resp.status_code == 200
        assert resp.data["bot_username"] == "uz_essaygrader_bot"
        assert resp.data["widget_enabled"] is True
        assert resp.data["deeplink_enabled"] is True
        assert BOT_TOKEN not in json.dumps(resp.data)


@pytest.mark.django_db
class TestTelegramWidgetAndWebAppHMAC:
    def test_widget_valid_issues_jwt_and_replays_blocked(self):
        client = APIClient()
        payload = _sign_widget({
            "id": 99001122,
            "first_name": "Ali",
            "last_name": "Valiyev",
            "username": "ali_valiyev",
            "auth_date": int(time.time()),
        })
        resp = client.post("/api/v1/auth/telegram/widget/", data=payload, format="json")
        assert resp.status_code == 200
        assert resp.data["tokens"]["access"]
        assert resp.data["tokens"]["refresh"]
        assert resp.data["is_new_user"] is True
        assert resp.data["user"]["needs_subject_onboarding"] is True
        assert resp.data["user"]["telegram_username"] == "ali_valiyev"
        assert resp.data["user"]["telegram_linked"] is True
        assert resp.data["user"]["email"] == "tg_99001122@grandec.uz"

        # Replay of exact same signed payload MUST be rejected with 401
        replay = client.post("/api/v1/auth/telegram/widget/", data=payload, format="json")
        assert replay.status_code == 401
        assert replay.data["code"] == "SIGNATURE_REPLAYED"

    def test_widget_tampered_and_expired_rejected(self):
        client = APIClient()
        payload = _sign_widget({"id": 99001123, "first_name": "Tamper", "auth_date": int(time.time())})
        payload["first_name"] = "Evil"
        resp = client.post("/api/v1/auth/telegram/widget/", data=payload, format="json")
        assert resp.status_code == 401
        assert resp.data["code"] == "INVALID_SIGNATURE"

        expired = _sign_widget({"id": 99001124, "first_name": "Old", "auth_date": int(time.time()) - 301})
        resp_old = client.post("/api/v1/auth/telegram/widget/", data=expired, format="json")
        assert resp_old.status_code == 401
        assert resp_old.data["code"] == "AUTH_DATE_EXPIRED"

        future = _sign_widget({"id": 99001125, "first_name": "Future", "auth_date": int(time.time()) + 120})
        resp_fut = client.post("/api/v1/auth/telegram/widget/", data=future, format="json")
        assert resp_fut.status_code == 401
        assert resp_fut.data["code"] == "AUTH_DATE_EXPIRED"

    def test_webapp_valid_and_cross_key_rejection(self):
        client = APIClient()
        init_data = _sign_webapp({"id": 88001122, "first_name": "Madina", "username": "madina_tma", "language_code": "ru"})
        resp = client.post("/api/v1/auth/telegram/webapp/", data={"init_data": init_data}, format="json")
        assert resp.status_code == 200
        assert resp.data["tokens"]["access"]
        assert resp.data["user"]["language"] == "ru"

        # Widget signature MUST fail WebApp verification (key separation!)
        widget_signed = _sign_widget({"auth_date": int(time.time()), "user": json.dumps({"id": 88001123})})
        bad_webapp_raw = urlencode(widget_signed)
        with pytest.raises(TelegramAuthError) as exc_wa:
            verify_telegram_webapp_init_data(bad_webapp_raw, BOT_TOKEN)
        assert exc_wa.value.code == "INVALID_SIGNATURE"

        # WebApp signature MUST fail Widget verification (key separation!)
        wa_user_str = json.dumps({"id": 88001124}, separators=(",", ":"))
        now_ts = str(int(time.time()))
        check = f"auth_date={now_ts}\nuser={wa_user_str}"
        wa_secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        wa_hash = hmac.new(wa_secret, check.encode(), hashlib.sha256).hexdigest()
        with pytest.raises(TelegramAuthError) as exc_wg:
            verify_telegram_widget_payload({"auth_date": now_ts, "user": wa_user_str, "hash": wa_hash}, BOT_TOKEN)
        assert exc_wg.value.code == "INVALID_SIGNATURE"


@pytest.mark.django_db
class TestBotDeepLinkAndIdentityUnification:
    def test_bot_session_lifecycle_hashed_and_single_use(self):
        client = APIClient()
        start = client.post("/api/v1/auth/telegram/bot-session/")
        assert start.status_code == 201
        raw_token = start.data["session_token"]
        assert start.data["bot_url"] == f"https://t.me/uz_essaygrader_bot?start=auth_{raw_token}"
        assert start.data["expires_in"] == 180

        # Raw plaintext token MUST NOT be stored at rest!
        row = TelegramAuthToken.objects.get(token_hash=hash_session_token(raw_token))
        assert row.token != raw_token
        assert raw_token not in row.token
        assert row.status == "PENDING"

        # Initial poll is PENDING
        p1 = client.get(f"/api/v1/auth/telegram/bot-session/{raw_token}/")
        assert p1.status_code == 200
        assert p1.data["status"] == "PENDING"

        # Bot approves /start auth_<token>
        outcome, _sess, _ = approve_bot_auth_session(
            raw_token,
            {"id": 77001122, "first_name": "Sardor", "username": "sardor_bot", "language_code": "en"},
            expected_purpose="LOGIN",
        )
        assert outcome == "approved"

        # Poll returns JWT and marks CONSUMED atomically
        p2 = client.get(f"/api/v1/auth/telegram/bot-session/{raw_token}/")
        assert p2.status_code == 200
        assert p2.data["status"] == "APPROVED"
        assert p2.data["tokens"]["access"]
        assert p2.data["user"]["telegram_username"] == "sardor_bot"

        # Second poll CANNOT reuse token
        p3 = client.get(f"/api/v1/auth/telegram/bot-session/{raw_token}/")
        assert p3.status_code == 410
        assert p3.data["status"] == "CONSUMED"
        assert "tokens" not in p3.data

    def test_identity_unification_across_widget_webapp_and_bot(self):
        tg_id = 66554433
        client = APIClient()

        # 1. Widget login
        w_payload = _sign_widget({"id": tg_id, "first_name": "Unified", "auth_date": int(time.time())})
        r1 = client.post("/api/v1/auth/telegram/widget/", data=w_payload, format="json")
        assert r1.status_code == 200
        uid = r1.data["user"]["id"]

        # 2. WebApp login with same telegram_id
        init_data = _sign_webapp({"id": tg_id, "first_name": "Unified", "username": "unified_user"})
        r2 = client.post("/api/v1/auth/telegram/webapp/", data={"init_data": init_data}, format="json")
        assert r2.status_code == 200
        assert r2.data["user"]["id"] == uid
        assert r2.data["is_new_user"] is False

        # 3. Bot deep-link login with same telegram_id
        s = client.post("/api/v1/auth/telegram/bot-session/")
        raw_token = s.data["session_token"]
        approve_bot_auth_session(raw_token, {"id": tg_id, "first_name": "Unified"}, expected_purpose="LOGIN")
        r3 = client.get(f"/api/v1/auth/telegram/bot-session/{raw_token}/")
        assert r3.status_code == 200
        assert r3.data["user"]["id"] == uid

        assert User.objects.filter(telegram_chat_id=tg_id).count() == 1

    def test_legacy_telegram_tma_email_backfilled_without_duplicate(self):
        tg_id = 55443322
        legacy = User.objects.create(
            email=f"tg_{tg_id}@telegram.tma",
            first_name="Legacy",
            role=User.Role.STUDENT,
            is_active=True,
        )
        legacy.set_unusable_password()
        legacy.save()

        client = APIClient()
        payload = _sign_widget({"id": tg_id, "first_name": "Legacy", "username": "legacy_ok", "auth_date": int(time.time())})
        resp = client.post("/api/v1/auth/telegram/widget/", data=payload, format="json")
        assert resp.status_code == 200
        assert resp.data["user"]["id"] == legacy.pk
        legacy.refresh_from_db()
        assert legacy.telegram_chat_id == tg_id
        assert legacy.telegram_identity_verified_at is not None


@pytest.mark.django_db
class TestAccountLinkingLockoutAdminAndRateLimit:
    def test_email_user_link_conflict_and_unlink(self):
        user_a = User.objects.create_user(
            email="student_a@example.com", password="StrongPassword123!", first_name="A", role=User.Role.STUDENT
        )
        user_b = User.objects.create_user(
            email="student_b@example.com", password="StrongPassword123!", first_name="B", role=User.Role.STUDENT
        )

        client = APIClient()
        client.force_authenticate(user=user_a)
        link_payload = _sign_widget({"id": 44332211, "first_name": "A", "username": "user_a_tg", "auth_date": int(time.time())})
        resp = client.post("/api/v1/auth/telegram/link/widget/", data=link_payload, format="json")
        assert resp.status_code == 200
        assert resp.data["telegram_linked"] is True
        assert resp.data["can_unlink"] is True

        # User B tries linking SAME telegram_id -> 409 TELEGRAM_ALREADY_LINKED
        client.force_authenticate(user=user_b)
        conflict_payload = _sign_widget({"id": 44332211, "first_name": "B", "auth_date": int(time.time())})
        conflict = client.post("/api/v1/auth/telegram/link/widget/", data=conflict_payload, format="json")
        assert conflict.status_code == 409
        assert conflict.data["code"] == "TELEGRAM_ALREADY_LINKED"

        # User A has real email + usable password -> can unlink safely
        client.force_authenticate(user=user_a)
        unlink = client.post("/api/v1/auth/telegram/unlink/")
        assert unlink.status_code == 200
        assert unlink.data["telegram_linked"] is False

    def test_telegram_only_user_cannot_unlink(self):
        tg_user = User.objects.create(
            email="tg_33221100@grandec.uz",
            first_name="OnlyTG",
            role=User.Role.STUDENT,
            telegram_chat_id=33221100,
            telegram_identity_verified_at=timezone.now(),
            is_active=True,
        )
        tg_user.set_unusable_password()
        tg_user.save()

        client = APIClient()
        client.force_authenticate(user=tg_user)
        resp = client.post("/api/v1/auth/telegram/unlink/")
        assert resp.status_code == 400
        assert resp.data["code"] == "CANNOT_UNLINK_ONLY_AUTH_METHOD"

    def test_admin_disconnect_and_non_admin_403(self):
        admin = User.objects.create_superuser(
            email="super@grandec.uz", password="AdminPassword123!", first_name="Super", last_name="Admin"
        )
        student = User.objects.create_user(
            email="target@example.com",
            password="StrongPassword123!",
            first_name="Target",
            role=User.Role.STUDENT,
            telegram_chat_id=22110099,
            telegram_username="target_tg",
            telegram_identity_verified_at=timezone.now(),
        )

        # Non-admin gets 403
        client = APIClient()
        client.force_authenticate(user=student)
        denied = client.post(
            f"/api/v1/panel/users/{student.pk}/disconnect-telegram/",
            data={"reason": "attempt"},
            format="json",
        )
        assert denied.status_code == 403

        # Superadmin sees telegram_linked + telegram_username and can disconnect with audit log
        client.force_authenticate(user=admin)
        listed = client.get("/api/v1/panel/users/?q=target@example.com")
        assert listed.status_code == 200
        row = next(r for r in listed.data["results"] if r["id"] == student.pk)
        assert row["telegram_linked"] is True
        assert row["telegram_username"] == "target_tg"

        ok = client.post(
            f"/api/v1/panel/users/{student.pk}/disconnect-telegram/",
            data={"reason": "compromised device"},
            format="json",
        )
        assert ok.status_code == 200
        assert ok.data["telegram_linked"] is False
        assert AdministrativeAuditEvent.objects.filter(
            subject_id=student.pk, action="account.telegram_disconnected"
        ).exists()

    def test_invalid_bot_session_rate_limit_and_fail_safe_notify(self):
        client = APIClient()
        statuses = [client.get("/api/v1/auth/telegram/bot-session/invalid-token-xyz/").status_code for _ in range(12)]
        assert 429 in statuses

        # Fail-safe Telegram result notification never crashes without token/chat_id
        student = User.objects.create_user(
            email="notify@example.com", password="StrongPassword123!", first_name="Notify", role=User.Role.STUDENT, language="ru"
        )
        Profile.objects.get_or_create(user=student)
        uni = UnifiedExamResult.objects.create(
            source_key="attempt:test-notify-1",
            user=student,
            subject_code="ona_tili",
            source_mode=UnifiedExamResult.SourceMode.RASCH_MOCK,
            status=UnifiedExamResult.Status.GRADED,
            title="Milliy sertifikat mock",
            raw_score=38,
            max_score=45,
            score_pct=84.44,
            accuracy_pct=84.44,
            t_score_75=64.5,
            grade_label="A",
        )
        msg = format_exam_result_telegram_message(uni, lang="ru")
        assert "Новый результат экзамена" in msg
        assert "64.5" in msg
        with override_settings(TELEGRAM_BOT_TOKEN=""):
            assert notify_user_exam_result_via_telegram(uni, force_in_test=True) is False
