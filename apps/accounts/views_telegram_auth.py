"""Unified Telegram Authentication & Account Linking API views (``/api/v1/auth/telegram/*``)."""

from __future__ import annotations

import logging
from typing import Any

from django.conf import settings
from django.contrib.auth import login
from django.core.cache import cache
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.services.telegram_auth import (
    BOT_SESSION_TTL_SECONDS,
    TelegramAuthError,
    build_auth_response_payload,
    build_bot_deep_link,
    can_user_unlink_telegram,
    create_bot_auth_session,
    exchange_bot_auth_code,
    get_bot_token,
    get_bot_username,
    link_telegram_to_user,
    normalize_auth_lang,
    poll_and_consume_bot_auth_session,
    resolve_or_create_telegram_user,
    unlink_telegram_from_user,
    verify_telegram_webapp_init_data,
    verify_telegram_widget_payload,
)
from apps.accounts.services.telegram_identity import TelegramIdentityUnverified
from apps.notifications.models import TelegramAuthToken

logger = logging.getLogger(__name__)


def _client_ip(request: Request) -> str:
    xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _check_rate_limit(scope: str, ident: str, limit: int, window_seconds: int) -> bool:
    """Atomic cache counter. Returns True when request is allowed."""
    key = f"tg-auth-rl:{scope}:{ident}"
    if cache.add(key, 1, timeout=window_seconds):
        return True
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window_seconds)
        return True
    return count <= limit


def _establish_session(request: Request, user: Any) -> None:
    login(request, user)
    request.session.set_expiry(60 * 60 * 24 * 30)
    get_token(request)


class TelegramAuthConfigView(APIView):
    """GET /api/v1/auth/telegram/config/ — public non-secret Telegram auth config."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request: Request) -> Response:
        token_present = bool(get_bot_token())
        widget_explicit = getattr(settings, "TELEGRAM_LOGIN_WIDGET_ENABLED", None)
        widget_enabled = token_present if widget_explicit is None else bool(widget_explicit and token_present)
        return Response(
            {
                "bot_username": get_bot_username(),
                "widget_enabled": widget_enabled,
                "deeplink_enabled": True,
            },
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_exempt, name="dispatch")
class TelegramWidgetLoginV1View(APIView):
    """POST /api/v1/auth/telegram/widget/ — verify Login Widget payload and issue JWT."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def post(self, request: Request) -> Response:
        ip = _client_ip(request)
        if not _check_rate_limit("widget", ip, limit=30, window_seconds=60):
            return Response(
                {"error": "Juda ko'p so'rov. Bir ozdan keyin urinib ko'ring.", "code": "RATE_LIMITED"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        data = request.data if isinstance(request.data, dict) else {}
        try:
            tg_user = verify_telegram_widget_payload(data, get_bot_token())
            user, is_new_user = resolve_or_create_telegram_user(tg_user)
        except TelegramAuthError as exc:
            return Response({"error": exc.message, "code": exc.code}, status=exc.status_code)
        except TelegramIdentityUnverified as exc:
            return Response({"error": str(exc), "code": "IDENTITY_UNVERIFIED"}, status=status.HTTP_409_CONFLICT)

        _establish_session(request, user)
        return Response(
            build_auth_response_payload(user, is_new_user=is_new_user, request=request),
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_exempt, name="dispatch")
class TelegramWebAppLoginV1View(APIView):
    """POST /api/v1/auth/telegram/webapp/ — verify Mini App initData and issue JWT."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def post(self, request: Request) -> Response:
        ip = _client_ip(request)
        if not _check_rate_limit("webapp", ip, limit=60, window_seconds=60):
            return Response(
                {"error": "Juda ko'p so'rov. Bir ozdan keyin urinib ko'ring.", "code": "RATE_LIMITED"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        raw = request.data.get("init_data") or request.data.get("initData") or ""
        try:
            tg_user = verify_telegram_webapp_init_data(raw, get_bot_token())
            user, is_new_user = resolve_or_create_telegram_user(tg_user)
        except TelegramAuthError as exc:
            return Response({"error": exc.message, "code": exc.code}, status=exc.status_code)
        except TelegramIdentityUnverified as exc:
            return Response({"error": str(exc), "code": "IDENTITY_UNVERIFIED"}, status=status.HTTP_409_CONFLICT)

        _establish_session(request, user)
        return Response(
            build_auth_response_payload(
                user,
                is_new_user=is_new_user,
                request=request,
                extra={"start_param": tg_user.get("start_param", "")},
            ),
            status=status.HTTP_200_OK,
        )


@method_decorator(csrf_exempt, name="dispatch")
class TelegramBotSessionCreateView(APIView):
    """POST /api/v1/auth/telegram/bot-session/ — start 1-click bot deep-link LOGIN."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def post(self, request: Request) -> Response:
        ip = _client_ip(request)
        if not _check_rate_limit("bot-session-create", ip, limit=12, window_seconds=60):
            return Response(
                {"error": "Juda ko'p so'rov. Bir ozdan keyin urinib ko'ring.", "code": "RATE_LIMITED"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        data = request.data if isinstance(request.data, dict) else {}
        lang = normalize_auth_lang(data.get("lang"), default="uz")
        _session, raw_token = create_bot_auth_session(
            purpose=TelegramAuthToken.Purpose.LOGIN,
            ttl_seconds=BOT_SESSION_TTL_SECONDS,
            lang=lang,
        )
        bot_url = build_bot_deep_link(raw_token, purpose=TelegramAuthToken.Purpose.LOGIN)
        get_token(request)
        return Response(
            {
                "session_token": raw_token,
                "bot_url": bot_url,
                "bot_username": get_bot_username(),
                "expires_in": BOT_SESSION_TTL_SECONDS,
                "lang": lang,
                "status": TelegramAuthToken.Status.PENDING,
            },
            status=status.HTTP_201_CREATED,
        )


@method_decorator(csrf_exempt, name="dispatch")
class TelegramBotExchangeView(APIView):
    """POST /api/v1/auth/telegram/bot-exchange/ — consume single-use magic return code."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def post(self, request: Request) -> Response:
        ip = _client_ip(request)
        if not _check_rate_limit("bot-exchange", ip, limit=30, window_seconds=60):
            return Response(
                {"error": "Juda ko'p so'rov. Bir ozdan keyin urinib ko'ring.", "code": "RATE_LIMITED"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        data = request.data if isinstance(request.data, dict) else {}
        raw_code = data.get("code") or data.get("exchange_code") or ""
        if not isinstance(raw_code, str) or not raw_code.strip():
            return Response(
                {"error": "Kirish kodi topilmadi.", "code": "MISSING_EXCHANGE_CODE"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            state, user, is_new_user, _meta = exchange_bot_auth_code(raw_code)
        except TelegramAuthError as exc:
            return Response({"error": exc.message, "code": exc.code}, status=exc.status_code)
        except TelegramIdentityUnverified as exc:
            return Response({"error": str(exc), "code": "IDENTITY_UNVERIFIED"}, status=status.HTTP_409_CONFLICT)

        if state == "APPROVED" and user is not None:
            _establish_session(request, user)
            return Response(
                build_auth_response_payload(
                    user,
                    is_new_user=is_new_user,
                    request=request,
                    extra={"status": "APPROVED"},
                ),
                status=status.HTTP_200_OK,
            )

        if state == "EXPIRED":
            return Response(
                {"status": "EXPIRED", "error": "Kirish havolasining muddati tugagan.", "code": "EXCHANGE_EXPIRED"},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        if state == "CONSUMED":
            return Response(
                {"status": "CONSUMED", "error": "Bu kirish havolasi allaqachon ishlatilgan.", "code": "EXCHANGE_CONSUMED"},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        return Response(
            {"status": "INVALID", "error": "Kirish havolasi noto'g'ri yoki muddati tugagan.", "code": "EXCHANGE_INVALID"},
            status=status.HTTP_401_UNAUTHORIZED,
        )


class TelegramBotSessionPollView(APIView):
    """GET /api/v1/auth/telegram/bot-session/<token>/ — poll and atomically consume."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request: Request, token: str) -> Response:
        ip = _client_ip(request)
        if not _check_rate_limit("bot-session-poll", ip, limit=120, window_seconds=60):
            return Response(
                {"error": "Juda ko'p so'rov.", "code": "RATE_LIMITED"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        try:
            state, user, is_new_user, meta = poll_and_consume_bot_auth_session(token)
        except TelegramAuthError as exc:
            return Response({"error": exc.message, "code": exc.code}, status=exc.status_code)
        except TelegramIdentityUnverified as exc:
            return Response({"error": str(exc), "code": "IDENTITY_UNVERIFIED"}, status=status.HTTP_409_CONFLICT)

        if state == "NOT_FOUND":
            if not _check_rate_limit("bot-session-invalid", ip, limit=10, window_seconds=60):
                return Response(
                    {"error": "Juda ko'p noto'g'ri urinish.", "code": "RATE_LIMITED"},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )
            return Response({"status": "NOT_FOUND", "error": "Sessiya topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        if state == "APPROVED" and user is not None:
            _establish_session(request, user)
            return Response(
                build_auth_response_payload(
                    user,
                    is_new_user=is_new_user,
                    request=request,
                    extra={"status": "APPROVED"},
                ),
                status=status.HTTP_200_OK,
            )

        if state == "LINKED" and user is not None:
            return Response(
                {
                    "status": "LINKED",
                    "telegram_linked": bool(user.telegram_chat_id),
                    "telegram_chat_id": user.telegram_chat_id,
                    "telegram_username": getattr(user, "telegram_username", "") or "",
                },
                status=status.HTTP_200_OK,
            )

        if state == "EXPIRED":
            return Response({"status": "EXPIRED"}, status=status.HTTP_410_GONE)

        if state == "CONSUMED":
            return Response({"status": "CONSUMED", "error": "Token allaqachon ishlatilgan."}, status=status.HTTP_410_GONE)

        return Response({"status": "PENDING", "purpose": meta.get("purpose", "LOGIN")}, status=status.HTTP_200_OK)


class TelegramLinkStartView(APIView):
    """POST /api/v1/auth/telegram/link/start/ — start authenticated LINK session."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        if not _check_rate_limit("link-start", str(request.user.pk), limit=10, window_seconds=60):
            return Response(
                {"error": "Juda ko'p so'rov.", "code": "RATE_LIMITED"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        _session, raw_token = create_bot_auth_session(
            purpose=TelegramAuthToken.Purpose.LINK,
            link_user=request.user,
            ttl_seconds=BOT_SESSION_TTL_SECONDS,
        )
        bot_url = build_bot_deep_link(raw_token, purpose=TelegramAuthToken.Purpose.LINK)
        return Response(
            {
                "session_token": raw_token,
                "bot_url": bot_url,
                "bot_username": get_bot_username(),
                "expires_in": BOT_SESSION_TTL_SECONDS,
                "status": TelegramAuthToken.Status.PENDING,
            },
            status=status.HTTP_201_CREATED,
        )


class TelegramLinkWidgetView(APIView):
    """POST /api/v1/auth/telegram/link/widget/ — link via verified Telegram Login Widget."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        try:
            tg_user = verify_telegram_widget_payload(data, get_bot_token())
            updated = link_telegram_to_user(request.user, tg_user, actor_id=request.user.pk)
        except TelegramAuthError as exc:
            return Response({"error": exc.message, "code": exc.code}, status=exc.status_code)

        return Response(
            {
                "status": "LINKED",
                "telegram_linked": True,
                "telegram_chat_id": updated.telegram_chat_id,
                "telegram_username": getattr(updated, "telegram_username", "") or "",
                "can_unlink": can_user_unlink_telegram(updated),
            },
            status=status.HTTP_200_OK,
        )


class TelegramUnlinkView(APIView):
    """POST /api/v1/auth/telegram/unlink/ — safely unlink Telegram (lockout guarded)."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        try:
            updated = unlink_telegram_from_user(request.user, actor_id=request.user.pk)
        except TelegramAuthError as exc:
            return Response({"error": exc.message, "code": exc.code}, status=exc.status_code)

        return Response(
            {
                "status": "UNLINKED",
                "telegram_linked": bool(updated.telegram_chat_id),
                "telegram_chat_id": updated.telegram_chat_id,
                "telegram_username": getattr(updated, "telegram_username", "") or "",
                "can_unlink": can_user_unlink_telegram(updated),
            },
            status=status.HTTP_200_OK,
        )
