"""Unified Telegram Authentication & Identity Service.

Single source of truth for:
1. Official Telegram Login Widget HMAC-SHA256 verification (SHA-256(bot_token) key).
2. Official Telegram Mini App initData HMAC-SHA256 verification (HMAC("WebAppData", bot_token) key).
3. Canonical atomic identity resolver (strictly by telegram_chat_id first,
   plus safe backfill for legacy synthetic tg_<id>@telegram.tma / @grandec.uz rows).
4. Hashed-at-rest 1-Click Bot Deep-Link Auth & Account-Link sessions
   (reusing TelegramAuthToken with token_hash, status, purpose, link_user, TTL=180s).
5. Authenticated Telegram link / unlink with lockout protection.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qsl, unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.accounts.models import Profile
from apps.accounts.services.session_tokens import SessionRefreshToken
from apps.accounts.services.telegram_identity import (
    TelegramIdentityUnverified,
    _numeric_telegram_id,
)
from apps.notifications.models import TELEGRAM_BOT_SESSION_TTL, TelegramAuthToken

logger = logging.getLogger(__name__)

BOT_USERNAME_DEFAULT = "uz_essaygrader_bot"
DEFAULT_MAX_AGE_SECONDS = 300
WEBAPP_MAX_AGE_SECONDS = 86400
MAX_FUTURE_SKEW_SECONDS = 60
BOT_SESSION_TTL_SECONDS = int(TELEGRAM_BOT_SESSION_TTL.total_seconds())
EXCHANGE_CODE_TTL_SECONDS = 300
SUPPORTED_AUTH_LANGS = ("uz", "ru", "en")

_SYNTHETIC_TG_EMAIL_RE = re.compile(
    r"^tg_\d+(?:_\d+)?@(?:grandec\.uz|telegram\.tma)$", re.IGNORECASE
)


def normalize_auth_lang(value: Any, default: str = "uz") -> str:
    raw = str(value or "").strip().lower()
    if raw.startswith("ru"):
        return "ru"
    if raw.startswith("en"):
        return "en"
    if raw.startswith("uz"):
        return "uz"
    return default if default in SUPPORTED_AUTH_LANGS else "uz"


class TelegramAuthError(Exception):
    """Typed domain error mapped cleanly to HTTP status and machine code."""

    def __init__(self, message: str, *, code: str = "TELEGRAM_AUTH_FAILED", status_code: int = 401):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class TelegramAccountDisabled(TelegramAuthError):
    def __init__(self, message: str = "Hisob faol emas yoki bloklangan."):
        super().__init__(message, code="ACCOUNT_DISABLED", status_code=403)


class TelegramAlreadyLinked(TelegramAuthError):
    def __init__(self, message: str = "Bu Telegram hisobi boshqa foydalanuvchiga bog'langan."):
        super().__init__(message, code="TELEGRAM_ALREADY_LINKED", status_code=409)


class TelegramCannotUnlink(TelegramAuthError):
    def __init__(
        self,
        message: str = "Telegram yagona kirish usuli. Avval haqiqiy email va parol o'rnating.",
    ):
        super().__init__(message, code="CANNOT_UNLINK_ONLY_AUTH_METHOD", status_code=400)


def get_bot_username() -> str:
    return (getattr(settings, "TELEGRAM_BOT_NAME", "") or BOT_USERNAME_DEFAULT).strip().lstrip("@")


def get_bot_token() -> str:
    return (getattr(settings, "TELEGRAM_BOT_TOKEN", "") or "").strip()


def is_synthetic_telegram_email(email: str | None) -> bool:
    return bool(email and _SYNTHETIC_TG_EMAIL_RE.match(email.strip()))


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _storage_token_placeholder(token_hash: str) -> str:
    """Unique non-plaintext value for legacy TelegramAuthToken.token column."""
    return f"sh:{token_hash[:61]}"


def _validate_auth_date(raw_auth_date: Any, max_age_seconds: int) -> int:
    if raw_auth_date is None or isinstance(raw_auth_date, bool) or not str(raw_auth_date).strip():
        raise TelegramAuthError("auth_date parametri topilmadi.", code="MISSING_AUTH_DATE", status_code=401)
    try:
        auth_date = int(str(raw_auth_date).strip())
    except (TypeError, ValueError) as exc:
        raise TelegramAuthError("auth_date noto'g'ri formatda.", code="INVALID_AUTH_DATE", status_code=401) from exc

    age = time.time() - auth_date
    if auth_date <= 0 or age > max_age_seconds or age < -MAX_FUTURE_SKEW_SECONDS:
        raise TelegramAuthError(
            "Telegram avtorizatsiya muddati tugagan. Qaytadan urinib ko'ring.",
            code="AUTH_DATE_EXPIRED",
            status_code=401,
        )
    return auth_date


def _parse_positive_tg_id(value: Any) -> int:
    if isinstance(value, bool):
        raise TelegramAuthError("Noto'g'ri Telegram ID.", code="INVALID_TELEGRAM_ID", status_code=401)
    if isinstance(value, int):
        raw_int = value
    elif isinstance(value, str) and value.strip().isdigit():
        raw_int = int(value.strip())
    else:
        raise TelegramAuthError("Noto'g'ri Telegram ID.", code="INVALID_TELEGRAM_ID", status_code=401)
    try:
        return _numeric_telegram_id(raw_int)
    except ValueError as exc:
        raise TelegramAuthError("Noto'g'ri Telegram ID.", code="INVALID_TELEGRAM_ID", status_code=401) from exc


def _check_replay(namespace: str, signature_hex: str, ttl_seconds: int) -> None:
    sig_key = hashlib.sha256(signature_hex.encode("utf-8")).hexdigest()
    cache_key = f"tg-replay:{namespace}:{sig_key}"
    if not cache.add(cache_key, 1, timeout=max(60, ttl_seconds)):
        raise TelegramAuthError(
            "Ushbu Telegram imzosi allaqachon ishlatilgan. Qaytadan kiring.",
            code="SIGNATURE_REPLAYED",
            status_code=401,
        )


TELEGRAM_WIDGET_ALLOWED_FIELDS = frozenset(
    {"id", "first_name", "last_name", "username", "photo_url", "auth_date"}
)


def verify_telegram_widget_payload(
    payload: dict[str, Any],
    bot_token: str,
    *,
    max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS,
    consume_replay: bool = True,
) -> dict[str, Any]:
    """Verify official Telegram Login Widget payload using SHA-256(bot_token)."""
    if not bot_token:
        raise TelegramAuthError(
            "Telegram bot tokeni sozlanmagan.", code="BOT_NOT_CONFIGURED", status_code=503
        )
    if not isinstance(payload, dict):
        raise TelegramAuthError("Noto'g'ri so'rov formati.", code="INVALID_PAYLOAD", status_code=400)

    received_hash = payload.get("hash")
    if not isinstance(received_hash, str) or not received_hash.strip():
        raise TelegramAuthError("Hash parametri topilmadi.", code="MISSING_HASH", status_code=401)
    received_hash = received_hash.strip().lower()

    # Official Telegram Login Widget fields only; skip omitted / None optional keys
    # and coerce ints (id, auth_date) consistently to str before HMAC signing.
    check_items: list[str] = []
    for k in sorted(TELEGRAM_WIDGET_ALLOWED_FIELDS):
        if k not in payload:
            continue
        val = payload[k]
        if val is None or isinstance(val, bool):
            continue
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            val_str = str(int(val)) if isinstance(val, int) else str(val)
        else:
            val_str = str(val)
        check_items.append(f"{k}={val_str}")
    data_check_string = "\n".join(check_items)

    # Official Telegram Login Widget key derivation: SHA-256(bot_token)
    secret_key = hashlib.sha256(bot_token.encode("utf-8")).digest()
    computed_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        logger.warning("Telegram widget HMAC mismatch")
        raise TelegramAuthError(
            "Telegram ma'lumotlari tasdiqlanmadi.", code="INVALID_SIGNATURE", status_code=401
        )

    auth_date = _validate_auth_date(payload.get("auth_date"), max_age_seconds)
    tg_id = _parse_positive_tg_id(payload.get("id"))

    # Replay nonce is consumed ONLY AFTER signature, auth_date, and ID validation pass
    if consume_replay:
        _check_replay("widget", received_hash, max_age_seconds + 300)

    return {
        "id": tg_id,
        "first_name": str(payload.get("first_name") or "")[:150],
        "last_name": str(payload.get("last_name") or "")[:150],
        "username": str(payload.get("username") or "").lstrip("@")[:64],
        "photo_url": str(payload.get("photo_url") or "")[:500],
        "language_code": str(payload.get("language_code") or "")[:10],
        "auth_date": auth_date,
        "_signature": received_hash,
    }


def _parse_init_data_pairs(init_data_raw: str) -> dict[str, str]:
    raw = (init_data_raw or "").strip()
    if raw.startswith("?") or raw.startswith("#"):
        raw = raw[1:]
    if "tgWebAppData=" in raw:
        for part in raw.split("&"):
            if part.startswith("tgWebAppData="):
                raw = unquote(part[len("tgWebAppData="):])
                break
    if "&" not in raw and ("%26" in raw or "%3D" in raw or "%3d" in raw):
        raw = unquote(raw)
    pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=False)
    result: dict[str, str] = {}
    for key, value in pairs:
        result[key] = value
    return result


def verify_telegram_webapp_init_data(
    init_data_raw: str,
    bot_token: str,
    *,
    max_age_seconds: int = WEBAPP_MAX_AGE_SECONDS,
    consume_replay: bool = False,
) -> dict[str, Any]:
    """Verify official Telegram Mini App initData using HMAC("WebAppData", bot_token)."""
    if not bot_token:
        raise TelegramAuthError(
            "Telegram bot tokeni sozlanmagan.", code="BOT_NOT_CONFIGURED", status_code=503
        )
    if not isinstance(init_data_raw, str) or not init_data_raw.strip():
        raise TelegramAuthError("initData bo'sh.", code="MISSING_INIT_DATA", status_code=401)
    if len(init_data_raw) > 8192:
        raise TelegramAuthError("initData juda uzun.", code="INIT_DATA_TOO_LARGE", status_code=400)

    try:
        parsed = _parse_init_data_pairs(init_data_raw)
    except ValueError as exc:
        raise TelegramAuthError("initData formati noto'g'ri.", code="INVALID_INIT_DATA", status_code=401) from exc

    received_hash = parsed.pop("hash", None)
    if not received_hash or not received_hash.strip():
        raise TelegramAuthError("initData ichida hash yo'q.", code="MISSING_HASH", status_code=401)
    received_hash = received_hash.strip().lower()

    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))

    # Official Telegram Mini App key derivation: HMAC-SHA256("WebAppData", bot_token)
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(
        secret_key, data_check_string.encode("utf-8"), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(computed_hash, received_hash):
        logger.warning("Telegram WebApp initData HMAC mismatch")
        raise TelegramAuthError(
            "Telegram WebApp imzosi tasdiqlanmadi.", code="INVALID_SIGNATURE", status_code=401
        )

    auth_date = _validate_auth_date(parsed.get("auth_date"), max_age_seconds)

    user_json = parsed.get("user")
    if not user_json:
        raise TelegramAuthError("initData ichida user topilmadi.", code="MISSING_USER", status_code=401)
    try:
        user_obj = json.loads(user_json)
    except json.JSONDecodeError as exc:
        raise TelegramAuthError("initData user JSON noto'g'ri.", code="INVALID_USER_JSON", status_code=401) from exc

    if not isinstance(user_obj, dict):
        raise TelegramAuthError("initData user noto'g'ri.", code="INVALID_USER_JSON", status_code=401)

    tg_id = _parse_positive_tg_id(user_obj.get("id"))

    if consume_replay:
        _check_replay("webapp", received_hash, max_age_seconds + 300)

    return {
        "id": tg_id,
        "first_name": str(user_obj.get("first_name") or "")[:150],
        "last_name": str(user_obj.get("last_name") or "")[:150],
        "username": str(user_obj.get("username") or "").lstrip("@")[:64],
        "photo_url": str(user_obj.get("photo_url") or "")[:500],
        "language_code": str(user_obj.get("language_code") or "")[:10],
        "start_param": str(parsed.get("start_param") or "")[:256],
        "auth_date": auth_date,
        "_signature": received_hash,
    }


def _sync_verified_telegram_metadata(user: Any, tg_username: str | None) -> None:
    update_fields: list[str] = []
    if tg_username and getattr(user, "telegram_username", None) != tg_username:
        user.telegram_username = tg_username
        update_fields.append("telegram_username")
    if update_fields:
        user.save(update_fields=update_fields)


def resolve_or_create_telegram_user(telegram_user: dict[str, Any]) -> tuple[Any, bool]:
    """Atomically resolve a verified Telegram identity to a single User row.

    Lookup order:
      1. Exact ``telegram_chat_id`` match.
      2. Legacy synthetic ``tg_<id>@grandec.uz`` or ``tg_<id>@telegram.tma``
         student row whose ``telegram_chat_id`` was never backfilled.
      3. Otherwise create a new student with canonical ``tg_<id>@grandec.uz``.
    """
    User = get_user_model()
    tg_id = _parse_positive_tg_id(telegram_user.get("id"))
    tg_username = str(telegram_user.get("username") or "").lstrip("@")[:64] or None
    first_name = str(telegram_user.get("first_name") or "")[:150]
    last_name = str(telegram_user.get("last_name") or "")[:150]
    lang_raw = str(telegram_user.get("language_code") or "").strip().lower()
    detected_lang = "ru" if lang_raw.startswith("ru") else ("en" if lang_raw.startswith("en") else "uz")

    with transaction.atomic():
        user = User.objects.select_for_update().filter(telegram_chat_id=tg_id).first()
        if user is not None:
            if not user.is_active or getattr(user, "is_banned", False):
                raise TelegramAccountDisabled()
            if user.telegram_identity_verified_at is None:
                raise TelegramIdentityUnverified(
                    "Telegram hisobining eski bog'lanishi qayta tasdiqlanishi kerak."
                )
            _sync_verified_telegram_metadata(user, tg_username)
            Profile.objects.get_or_create(user=user)
            return user, False

        # Safe legacy synthetic email backfill (prevents duplicate accounts)
        legacy_candidates = [f"tg_{tg_id}@grandec.uz", f"tg_{tg_id}@telegram.tma"]
        legacy_user = (
            User.objects.select_for_update()
            .filter(
                email__in=legacy_candidates,
                telegram_chat_id__isnull=True,
                is_staff=False,
                is_superuser=False,
                role=User.Role.STUDENT,
            )
            .order_by("pk")
            .first()
        )
        if legacy_user is not None:
            if not legacy_user.is_active or getattr(legacy_user, "is_banned", False):
                raise TelegramAccountDisabled()
            legacy_user.telegram_chat_id = tg_id
            legacy_user.telegram_username = tg_username or legacy_user.telegram_username
            legacy_user.telegram_identity_verified_at = timezone.now()
            legacy_user.save(
                update_fields=[
                    "telegram_chat_id",
                    "telegram_username",
                    "telegram_identity_verified_at",
                ]
            )
            Profile.objects.get_or_create(user=legacy_user)
            return legacy_user, False

        # Create a clean new student account with canonical synthetic email
        base_local = f"tg_{tg_id}"
        suffix = 0
        user = None
        for _attempt in range(5):
            while True:
                local = base_local if suffix == 0 else f"{base_local}_{suffix}"
                email = f"{local}@grandec.uz"
                if not User.objects.filter(email__iexact=email).exists():
                    break
                suffix += 1

            try:
                with transaction.atomic():
                    user = User.objects.create(
                        email=email,
                        first_name=first_name,
                        last_name=last_name,
                        role=User.Role.STUDENT,
                        language=detected_lang,
                        telegram_chat_id=tg_id,
                        telegram_username=tg_username,
                        telegram_identity_verified_at=timezone.now(),
                        is_active=True,
                    )
                    user.set_unusable_password()
                    user.save(update_fields=["password"])
                    break
            except IntegrityError:
                existing = User.objects.select_for_update().filter(telegram_chat_id=tg_id).first()
                if existing is not None:
                    if not existing.is_active or getattr(existing, "is_banned", False):
                        raise TelegramAccountDisabled()
                    if existing.telegram_identity_verified_at is None:
                        raise TelegramIdentityUnverified(
                            "Telegram hisobining eski bog'lanishi qayta tasdiqlanishi kerak."
                        )
                    _sync_verified_telegram_metadata(existing, tg_username)
                    Profile.objects.get_or_create(user=existing)
                    return existing, False
                suffix += 1

        if user is None:
            raise TelegramAuthError(
                "Hisob yaratishda vaqtinchalik xatolik yuz berdi. Qaytadan urinib ko'ring.",
                code="ACCOUNT_CREATE_CONFLICT",
                status_code=409,
            )

        Profile.objects.get_or_create(user=user)
        return user, True


def build_auth_response_payload(
    user: Any,
    *,
    is_new_user: bool = False,
    request: Any = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Mint JWT pair and serialize unified user payload including subject capabilities."""
    from apps.accounts.serializers import UserProfileSerializer

    refresh = SessionRefreshToken.for_user(user)
    profile = getattr(user, "profile", None)
    if profile is None:
        profile, _ = Profile.objects.get_or_create(user=user)

    ser = UserProfileSerializer(user, context={"request": request} if request else {})
    active_subject_code = ser.get_active_subject_code(user)
    subject_capabilities = ser.get_subject_capabilities(user)
    admin_flag = is_platform_admin(user)
    role_val = str(getattr(user, "role", "student") or "student").lower()
    is_privileged = bool(
        admin_flag
        or getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or role_val in ("teacher", "admin")
    )
    needs_subject_onboarding = (
        False
        if is_privileged
        else bool(is_new_user or not getattr(profile, "onboarding_completed", False))
    )

    payload: dict[str, Any] = {
        "status": "ok",
        "success": True,
        "redirect": "/panel" if admin_flag else ("/profile#subject-choose" if needs_subject_onboarding else "/dashboard"),
        "is_new_user": is_new_user,
        "user_name": user.get_full_name() or user.email,
        "tokens": {
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        },
        "user": {
            "id": user.pk,
            "email": user.email,
            "role": getattr(user, "role", "student"),
            "first_name": user.first_name,
            "last_name": user.last_name,
            "full_name": user.get_full_name(),
            "is_active": user.is_active,
            "language": getattr(user, "language", "uz"),
            "is_staff": user.is_staff,
            "is_superuser": user.is_superuser,
            "is_platform_admin": admin_flag,
            "plan": ser.get_plan(user),
            "tariff": ser.get_tariff(user),
            "is_paid": ser.get_is_paid(user),
            "is_premium": ser.get_is_premium(user),
            "has_pro_access": ser.get_has_pro_access(user),
            "telegram_chat_id": user.telegram_chat_id,
            "telegram_username": getattr(user, "telegram_username", None) or "",
            "telegram_linked": bool(user.telegram_chat_id),
            "has_usable_password": user.has_usable_password(),
            "active_subject": getattr(profile, "active_subject", "uzbek"),
            "active_subject_code": active_subject_code,
            "subject_capabilities": subject_capabilities,
            "onboarding_completed": bool(getattr(profile, "onboarding_completed", False)),
            "needs_subject_onboarding": needs_subject_onboarding,
            "is_new_user": is_new_user,
        },
    }
    if extra:
        payload.update(extra)
    return payload


def create_bot_auth_session(
    *,
    purpose: str = TelegramAuthToken.Purpose.LOGIN,
    link_user: Any = None,
    ttl_seconds: int = BOT_SESSION_TTL_SECONDS,
    lang: str = "",
) -> tuple[TelegramAuthToken, str]:
    """Create a hashed-at-rest 1-Click bot LOGIN or LINK session."""
    raw_token = secrets.token_urlsafe(32)
    digest = hash_session_token(raw_token)
    expires_at = timezone.now() + timedelta(seconds=ttl_seconds)
    clean_lang = normalize_auth_lang(lang, default="") if str(lang or "").strip() else ""

    session = TelegramAuthToken.objects.create(
        token=_storage_token_placeholder(digest),
        token_hash=digest,
        status=TelegramAuthToken.Status.PENDING,
        purpose=purpose,
        link_user=link_user,
        lang=clean_lang,
        expires_at=expires_at,
    )
    return session, raw_token


def build_bot_deep_link(raw_token: str, *, purpose: str = TelegramAuthToken.Purpose.LOGIN) -> str:
    prefix = "link_" if purpose == TelegramAuthToken.Purpose.LINK else "auth_"
    return f"https://t.me/{get_bot_username()}?start={prefix}{raw_token}"


def _session_is_expired(session: TelegramAuthToken) -> bool:
    if session.expires_at is not None:
        return timezone.now() > session.expires_at
    return session.is_expired


def approve_bot_auth_session(
    raw_token: str,
    tg_user_data: dict[str, Any],
    *,
    expected_purpose: str | None = None,
) -> tuple[str, TelegramAuthToken | None, Any | None]:
    """Called by ``@grandec_uz_bot`` when handling ``/start auth_<token>`` or ``link_<token>``.

    Returns ``(outcome, session, user)`` where outcome is one of:
      ``"approved"`` | ``"linked"`` | ``"already_linked"`` | ``"expired"`` |
      ``"used"`` | ``"not_found"`` | ``"invalid"``
    For approved LOGIN sessions, attaches a single-use short-TTL ``_raw_exchange_code``
    attribute to ``session`` (stored only as SHA-256 ``exchange_code_hash`` in DB).
    """
    if not raw_token or not isinstance(raw_token, str):
        return "not_found", None, None

    try:
        tg_id = _parse_positive_tg_id(tg_user_data.get("id"))
    except TelegramAuthError:
        return "invalid", None, None

    tg_username = str(tg_user_data.get("username") or "").lstrip("@")[:64] or ""
    first_name = str(tg_user_data.get("first_name") or "")[:150]
    last_name = str(tg_user_data.get("last_name") or "")[:150]
    language_code = str(tg_user_data.get("language_code") or "")[:10]

    digest = hash_session_token(raw_token)
    User = get_user_model()

    with transaction.atomic():
        session = (
            TelegramAuthToken.objects.select_for_update()
            .filter(token_hash=digest)
            .first()
        )
        if session is None:
            return "not_found", None, None

        if expected_purpose and session.purpose != expected_purpose:
            return "invalid", session, None

        if _session_is_expired(session):
            if session.status == TelegramAuthToken.Status.PENDING:
                session.status = TelegramAuthToken.Status.EXPIRED
                session.save(update_fields=["status"])
            return "expired", session, None

        if session.status != TelegramAuthToken.Status.PENDING or session.consumed_at is not None:
            return "used", session, None

        now = timezone.now()
        if session.purpose == TelegramAuthToken.Purpose.LINK:
            if not session.link_user_id:
                return "invalid", session, None
            link_user = User.objects.select_for_update().filter(pk=session.link_user_id).first()
            if link_user is None or not link_user.is_active:
                return "invalid", session, None
            if User.objects.filter(telegram_chat_id=tg_id).exclude(pk=link_user.pk).exists():
                return "already_linked", session, link_user
            try:
                with transaction.atomic():
                    link_user.telegram_chat_id = tg_id
                    if tg_username:
                        link_user.telegram_username = tg_username
                    link_user.telegram_identity_verified_at = now
                    update_fields = ["telegram_chat_id", "telegram_identity_verified_at"]
                    if tg_username:
                        update_fields.append("telegram_username")
                    link_user.save(update_fields=update_fields)
            except IntegrityError:
                return "already_linked", session, link_user

            session.status = TelegramAuthToken.Status.CONSUMED
            session.user = link_user
            session.telegram_chat_id = tg_id
            session.approved_telegram_id = tg_id
            session.approved_payload_json = {
                "id": tg_id,
                "first_name": first_name,
                "last_name": last_name,
                "username": tg_username,
                "language_code": language_code,
            }
            session.is_verified = True
            session.verified_at = now
            session.consumed_at = now
            session.save(
                update_fields=[
                    "status",
                    "user",
                    "telegram_chat_id",
                    "approved_telegram_id",
                    "approved_payload_json",
                    "is_verified",
                    "verified_at",
                    "consumed_at",
                ]
            )
            _log_audit_event(
                actor_id=link_user.pk,
                subject_id=link_user.pk,
                action="account.telegram_linked",
                reason="bot_deeplink_link",
                details={"telegram_id": tg_id, "telegram_username": tg_username},
            )
            return "linked", session, link_user

        # LOGIN purpose: mark APPROVED & mint single-use hashed magic exchange code
        # so BOTH the original polling tab AND a newly opened browser tab from Telegram work.
        raw_exchange_code = secrets.token_urlsafe(32)
        exchange_digest = hash_session_token(raw_exchange_code)
        exchange_expires = now + timedelta(seconds=EXCHANGE_CODE_TTL_SECONDS)

        session.status = TelegramAuthToken.Status.APPROVED
        session.telegram_chat_id = tg_id
        session.approved_telegram_id = tg_id
        session.approved_payload_json = {
            "id": tg_id,
            "first_name": first_name,
            "last_name": last_name,
            "username": tg_username,
            "language_code": language_code,
        }
        session.exchange_code_hash = exchange_digest
        session.exchange_expires_at = exchange_expires
        session.is_verified = True
        session.verified_at = now
        session.save(
            update_fields=[
                "status",
                "telegram_chat_id",
                "approved_telegram_id",
                "approved_payload_json",
                "exchange_code_hash",
                "exchange_expires_at",
                "is_verified",
                "verified_at",
            ]
        )
        # Keep raw code strictly in-memory for the bot's immediate return URL button.
        session._raw_exchange_code = raw_exchange_code  # type: ignore[attr-defined]
        return "approved", session, None


def poll_and_consume_bot_auth_session(
    raw_token: str,
) -> tuple[str, Any | None, bool, dict[str, Any]]:
    """Poll a hashed bot session. When LOGIN is APPROVED, atomically consume & resolve user."""
    if not raw_token or not isinstance(raw_token, str):
        return "NOT_FOUND", None, False, {}

    digest = hash_session_token(raw_token)
    with transaction.atomic():
        session = (
            TelegramAuthToken.objects.select_for_update()
            .filter(token_hash=digest)
            .first()
        )
        if session is None:
            return "NOT_FOUND", None, False, {}

        if session.status == TelegramAuthToken.Status.CONSUMED:
            if session.purpose == TelegramAuthToken.Purpose.LINK and session.user_id:
                return "LINKED", session.user, False, {"purpose": "LINK"}
            return "CONSUMED", None, False, {"purpose": session.purpose}

        if _session_is_expired(session):
            session.status = TelegramAuthToken.Status.EXPIRED
            session.exchange_code_hash = None
            session.save(update_fields=["status", "exchange_code_hash"])
            return "EXPIRED", None, False, {"purpose": session.purpose}

        if session.status == TelegramAuthToken.Status.PENDING:
            return "PENDING", None, False, {"purpose": session.purpose}

        if session.status == TelegramAuthToken.Status.APPROVED and session.purpose == TelegramAuthToken.Purpose.LOGIN:
            tg_payload = dict(session.approved_payload_json or {})
            if session.approved_telegram_id and not tg_payload.get("id"):
                tg_payload["id"] = session.approved_telegram_id
            user, is_new_user = resolve_or_create_telegram_user(tg_payload)
            session.user = user
            session.status = TelegramAuthToken.Status.CONSUMED
            session.consumed_at = timezone.now()
            session.exchange_code_hash = None
            session.save(update_fields=["user", "status", "consumed_at", "exchange_code_hash"])
            return "APPROVED", user, is_new_user, {"purpose": "LOGIN"}

        return session.status, None, False, {"purpose": session.purpose}


def exchange_bot_auth_code(
    raw_code: str,
) -> tuple[str, Any | None, bool, dict[str, Any]]:
    """Atomically exchange a single-use magic code from the bot return button for a session.

    Replay-proof: consumes the session and clears ``exchange_code_hash`` inside
    ``select_for_update()`` so a second call with the same code ALWAYS fails.
    """
    if not raw_code or not isinstance(raw_code, str) or not raw_code.strip():
        return "NOT_FOUND", None, False, {}

    clean_code = raw_code.strip()
    if len(clean_code) > 128:
        return "NOT_FOUND", None, False, {}

    digest = hash_session_token(clean_code)
    now = timezone.now()
    with transaction.atomic():
        session = (
            TelegramAuthToken.objects.select_for_update()
            .filter(exchange_code_hash=digest)
            .first()
        )
        if session is None:
            return "NOT_FOUND", None, False, {}

        if session.purpose != TelegramAuthToken.Purpose.LOGIN:
            return "INVALID", None, False, {"purpose": session.purpose}

        if session.status == TelegramAuthToken.Status.CONSUMED or session.consumed_at is not None:
            return "CONSUMED", None, False, {"purpose": session.purpose}

        exchange_expired = (
            session.exchange_expires_at is not None and now > session.exchange_expires_at
        )
        if exchange_expired or _session_is_expired(session):
            session.status = TelegramAuthToken.Status.EXPIRED
            session.exchange_code_hash = None
            session.save(update_fields=["status", "exchange_code_hash"])
            return "EXPIRED", None, False, {"purpose": session.purpose}

        if session.status != TelegramAuthToken.Status.APPROVED:
            return "INVALID", None, False, {"purpose": session.purpose}

        tg_payload = dict(session.approved_payload_json or {})
        if session.approved_telegram_id and not tg_payload.get("id"):
            tg_payload["id"] = session.approved_telegram_id
        user, is_new_user = resolve_or_create_telegram_user(tg_payload)
        session.user = user
        session.status = TelegramAuthToken.Status.CONSUMED
        session.consumed_at = now
        session.exchange_code_hash = None
        session.save(update_fields=["user", "status", "consumed_at", "exchange_code_hash"])
        return "APPROVED", user, is_new_user, {"purpose": "LOGIN", "lang": session.lang or "uz"}


def link_telegram_to_user(user: Any, tg_user_data: dict[str, Any], *, actor_id: int | None = None) -> Any:
    """Directly bind a verified Telegram identity to an authenticated user."""
    User = get_user_model()
    tg_id = _parse_positive_tg_id(tg_user_data.get("id"))
    tg_username = str(tg_user_data.get("username") or "").lstrip("@")[:64] or None
    now = timezone.now()

    with transaction.atomic():
        locked = User.objects.select_for_update().get(pk=user.pk)
        if not locked.is_active or getattr(locked, "is_banned", False):
            raise TelegramAccountDisabled()
        conflict = User.objects.filter(telegram_chat_id=tg_id).exclude(pk=locked.pk).exists()
        if conflict:
            raise TelegramAlreadyLinked()
        try:
            with transaction.atomic():
                locked.telegram_chat_id = tg_id
                if tg_username:
                    locked.telegram_username = tg_username
                locked.telegram_identity_verified_at = now
                fields = ["telegram_chat_id", "telegram_identity_verified_at"]
                if tg_username:
                    fields.append("telegram_username")
                locked.save(update_fields=fields)
        except IntegrityError as exc:
            raise TelegramAlreadyLinked() from exc

    _log_audit_event(
        actor_id=actor_id or locked.pk,
        subject_id=locked.pk,
        action="account.telegram_linked",
        reason="widget_link",
        details={"telegram_id": tg_id, "telegram_username": tg_username or ""},
    )
    return locked


def can_user_unlink_telegram(user: Any) -> bool:
    """Allow unlink ONLY when user has a usable password and real non-synthetic email."""
    if not user:
        return False
    return bool(user.has_usable_password() and not is_synthetic_telegram_email(getattr(user, "email", "")))


def unlink_telegram_from_user(user: Any, *, actor_id: int | None = None, reason: str = "user_self_unlink") -> Any:
    """Safely unlink Telegram from user while preventing lockout."""
    User = get_user_model()
    with transaction.atomic():
        locked = User.objects.select_for_update().get(pk=user.pk)
        if not locked.telegram_chat_id:
            return locked
        if not can_user_unlink_telegram(locked):
            raise TelegramCannotUnlink()

        prev_tg_id = locked.telegram_chat_id
        prev_username = locked.telegram_username or ""
        TelegramAuthToken.objects.filter(
            user=locked, consumed_at__isnull=True
        ).update(consumed_at=timezone.now(), status=TelegramAuthToken.Status.CONSUMED)
        TelegramAuthToken.objects.filter(
            link_user=locked, status=TelegramAuthToken.Status.PENDING
        ).update(consumed_at=timezone.now(), status=TelegramAuthToken.Status.CONSUMED)
        locked.telegram_link_challenges.all().delete()
        locked.telegram_chat_id = None
        locked.telegram_username = None
        locked.telegram_identity_verified_at = None
        locked.save(
            update_fields=[
                "telegram_chat_id",
                "telegram_username",
                "telegram_identity_verified_at",
            ]
        )

    _log_audit_event(
        actor_id=actor_id or locked.pk,
        subject_id=locked.pk,
        action="account.telegram_unlinked",
        reason=reason,
        details={"previous_telegram_id": prev_tg_id, "previous_username": prev_username},
    )
    return locked


def _log_audit_event(
    *,
    actor_id: int,
    subject_id: int,
    action: str,
    reason: str = "",
    details: dict[str, Any] | None = None,
) -> None:
    try:
        from apps.accounts.models import AdministrativeAuditEvent

        AdministrativeAuditEvent.objects.create(
            actor_id=actor_id,
            subject_id=subject_id,
            action=action,
            reason=reason[:500],
            details=details or {},
        )
    except Exception:
        logger.exception("Failed to write AdministrativeAuditEvent for %s", action)
