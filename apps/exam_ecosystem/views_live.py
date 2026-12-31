"""REST API views for 6-digit PIN Live Test sessions & anti-enumeration join throttle."""

from __future__ import annotations

from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.access import is_platform_admin
from apps.courses.models import StudentGroup
from apps.tests.models import Test
from apps.tests.national_mock import safe_public_display_name

from .i18n import eco_msg, resolve_lang
from .live_pin import (
    LivePinError,
    build_live_session_excel,
    can_manage_live_session,
    control_live_session,
    create_live_session,
    get_host_snapshot,
    get_live_state_payload,
    join_live_session,
)
from .models import LivePinSession
from .session_finalize import finalize_session_rasch_and_essays


def _client_key(request: Request) -> str:
    ip = (request.META.get("HTTP_X_FORWARDED_FOR") or request.META.get("REMOTE_ADDR") or "anon").split(",")[0].strip()
    uid = getattr(request.user, "pk", "anon")
    return f"live_pin_join:{uid}:{ip}"


def _check_join_rate_limit(key: str) -> tuple[bool, int]:
    """Allow max 10 attempts/min; block after 5 consecutive invalid PINs for 60s."""
    req_key = f"{key}:cnt"
    bad_key = f"{key}:bad"
    bad_cnt = int(cache.get(bad_key) or 0)
    if bad_cnt >= 5:
        return False, 60
    req_cnt = int(cache.get(req_key) or 0)
    if req_cnt >= 10:
        return False, 60
    cache.set(req_key, req_cnt + 1, timeout=60)
    return True, 0


def _record_invalid_pin(key: str) -> int:
    bad_key = f"{key}:bad"
    bad_cnt = int(cache.get(bad_key) or 0) + 1
    cache.set(bad_key, bad_cnt, timeout=60)
    return bad_cnt


def _clear_invalid_pin(key: str) -> None:
    cache.delete(f"{key}:bad")


def _get_session_by_pin(pin: str) -> LivePinSession:
    qs = LivePinSession.objects.select_related("test", "host_teacher", "group").filter(pin_code=str(pin).strip())
    session = qs.filter(status__in=LivePinSession.ACTIVE_STATUSES).first() or qs.order_by("-created_at").first()
    if session is None:
        from django.http import Http404

        raise Http404("Live PIN session not found")
    return session


class LiveSessionsListCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        from django.db.models import Count, Q

        user = request.user
        super_access = bool(getattr(user, "is_superuser", False) or is_platform_admin(user))
        if not super_access and getattr(user, "role", "") != "teacher":
            return Response(
                {"code": "LIVE_ACCESS_DENIED", "detail": eco_msg("LIVE_ACCESS_DENIED", resolve_lang(request))},
                status=status.HTTP_403_FORBIDDEN,
            )
        qs = (
            LivePinSession.objects.select_related("test", "host_teacher", "group")
            .annotate(active_participant_count=Count("participants", filter=~Q(participants__status="KICKED")))
            .order_by("-created_at")
        )
        if not super_access:
            qs = qs.filter(host_teacher=user)
        status_filter = request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter)
        subject_filter = request.query_params.get("subject")
        if subject_filter:
            qs = qs.filter(subject_code=subject_filter)
        center_filter = request.query_params.get("center_id")
        if super_access and center_filter and str(center_filter).isdigit():
            qs = qs.filter(center_id=int(center_filter))
        rows = [
            {
                "id": s.pk,
                "pin_code": s.pin_code,
                "title": s.title,
                "subject_code": s.subject_code,
                "status": s.status,
                "test_id": s.test_id,
                "group_id": s.group_id,
                "group_name": s.group.name if s.group_id and s.group else "",
                "host_teacher_id": s.host_teacher_id,
                "host_teacher_name": (
                    safe_public_display_name(s.host_teacher) if s.host_teacher_id and s.host_teacher else ""
                ),
                "center_id": s.center_id,
                "duration_minutes": s.duration_minutes,
                "is_untimed": bool(s.is_untimed),
                "participant_count": int(getattr(s, "active_participant_count", 0) or 0),
                "created_at": s.created_at.isoformat(),
            }
            for s in qs[:100]
        ]
        return Response({"results": rows}, status=status.HTTP_200_OK)

    def post(self, request: Request) -> Response:
        lang = resolve_lang(request)
        user = request.user
        super_access = bool(getattr(user, "is_superuser", False) or is_platform_admin(user))
        if not super_access and getattr(user, "role", "") != "teacher":
            return Response(
                {"code": "LIVE_ACCESS_DENIED", "detail": eco_msg("LIVE_ACCESS_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data if isinstance(request.data, dict) else {}
        test_id = data.get("test_id")
        if not test_id:
            return Response({"code": "INVALID_TEST", "detail": "test_id is required."}, status=400)
        test = get_object_or_404(Test, pk=int(test_id))
        group = None
        if data.get("group_id"):
            group = StudentGroup.objects.filter(pk=int(data["group_id"])).first()
            if group is not None and not super_access and group.teacher_id != user.pk:
                return Response(
                    {"code": "LIVE_ACCESS_DENIED", "detail": eco_msg("LIVE_ACCESS_DENIED", lang)},
                    status=status.HTTP_403_FORBIDDEN,
                )
        try:
            session = create_live_session(
                host_teacher=user,
                test=test,
                title=str(data.get("title") or ""),
                group=group,
                duration_minutes=data.get("duration_minutes", 120),
                is_untimed=bool(data.get("is_untimed", False)),
                shuffle_questions=bool(data.get("shuffle_questions", True)),
                shuffle_options=bool(data.get("shuffle_options", True)),
                reveal_answers=bool(data.get("reveal_answers", False)),
            )
        except ValueError as exc:
            return Response({"code": "INVALID_DURATION", "detail": str(exc)}, status=400)
        except LivePinError as exc:
            return Response({"code": exc.code, "detail": eco_msg(exc.code, lang)}, status=exc.http_status)
        return Response(get_host_snapshot(session), status=status.HTTP_201_CREATED)


class LiveSessionHostView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, pin: str) -> Response:
        session = _get_session_by_pin(pin)
        if not can_manage_live_session(request.user, session):
            return Response(
                {"code": "LIVE_ACCESS_DENIED", "detail": eco_msg("LIVE_ACCESS_DENIED", resolve_lang(request))},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(get_host_snapshot(session), status=status.HTTP_200_OK)


class LiveSessionControlView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request, pin: str) -> Response:
        lang = resolve_lang(request)
        session = _get_session_by_pin(pin)
        if not can_manage_live_session(request.user, session):
            return Response(
                {"code": "LIVE_ACCESS_DENIED", "detail": eco_msg("LIVE_ACCESS_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data if isinstance(request.data, dict) else {}
        action = str(data.get("action") or "")
        minutes = data.get("minutes")
        participant_id = data.get("participant_id")
        try:
            updated = control_live_session(
                session,
                request.user,
                action,
                minutes=int(minutes) if minutes not in (None, "") else None,
                participant_id=int(participant_id) if participant_id not in (None, "") else None,
            )
        except LivePinError as exc:
            return Response({"code": exc.code, "detail": eco_msg(exc.code, lang)}, status=exc.http_status)
        return Response(get_host_snapshot(updated), status=status.HTTP_200_OK)


class LiveSessionCalibrateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request, pin: str) -> Response:
        lang = resolve_lang(request)
        session = _get_session_by_pin(pin)
        if not can_manage_live_session(request.user, session):
            return Response(
                {"code": "LIVE_ACCESS_DENIED", "detail": eco_msg("LIVE_ACCESS_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        summary = finalize_session_rasch_and_essays(session, request.user, lang=lang)
        return Response(summary, status=status.HTTP_200_OK)


class LiveSessionExportExcelView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, pin: str):
        session = _get_session_by_pin(pin)
        if not can_manage_live_session(request.user, session):
            return Response(
                {"code": "LIVE_ACCESS_DENIED", "detail": eco_msg("LIVE_ACCESS_DENIED", resolve_lang(request))},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = build_live_session_excel(session)
        resp = HttpResponse(
            data,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="grandec_live_{session.pin_code}.xlsx"'
        return resp


class LivePinJoinView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        lang = resolve_lang(request)
        key = _client_key(request)
        allowed, retry_after = _check_join_rate_limit(key)
        if not allowed:
            resp = Response(
                {"code": "LIVE_PIN_RATE_LIMITED", "detail": eco_msg("LIVE_PIN_RATE_LIMITED", lang)},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
            resp["Retry-After"] = str(retry_after)
            return resp

        data = request.data if isinstance(request.data, dict) else {}
        pin_code = str(data.get("pin_code") or data.get("pin") or "").strip()
        try:
            session, _ = join_live_session(pin_code, request.user)
        except LivePinError as exc:
            if exc.code == "LIVE_PIN_NOT_FOUND":
                _record_invalid_pin(key)
            return Response({"code": exc.code, "detail": eco_msg(exc.code, lang)}, status=exc.http_status)

        _clear_invalid_pin(key)
        return Response(get_live_state_payload(session, request.user, after_event_id=0), status=status.HTTP_200_OK)


class LivePinStateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, pin: str) -> Response:
        session = _get_session_by_pin(pin)
        try:
            after_id = int(request.query_params.get("after_event_id") or 0)
        except (TypeError, ValueError):
            after_id = 0
        return Response(
            get_live_state_payload(session, request.user, after_event_id=after_id),
            status=status.HTTP_200_OK,
        )
