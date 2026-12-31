"""Teacher/Admin REST views for Post-Exam Rasch Finalization, Live Leaderboard, PDF/Excel Exports & Telegram Delivery."""

from __future__ import annotations

from typing import Any

from django.http import HttpResponse
from rest_framework import status
from rest_framework.negotiation import DefaultContentNegotiation
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.access import is_platform_admin
from apps.core.locale import resolve_lang
from apps.courses.models import StudentGroup
from apps.exam_ecosystem.models import LivePinSession
from apps.exam_ecosystem.session_finalize import (
    build_session_leaderboard_payload,
    can_manage_session,
    can_view_session_leaderboard,
    finalize_session_rasch_and_essays,
)
from apps.results.report_export import (
    collect_teacher_exam_report_data,
    generate_teacher_exam_pdf,
    generate_teacher_exam_xlsx,
    safe_download_filename,
    send_teacher_exam_report_telegram,
)
from apps.tests.models import Test


def _is_admin(user: Any) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(
        is_platform_admin(user)
        or getattr(user, "is_superuser", False)
        or getattr(user, "role", "") == "admin"
    )


def _can_export_teacher_test(
    user: Any,
    test: Test,
    *,
    group: StudentGroup | None = None,
    session: LivePinSession | None = None,
) -> bool:
    """Strict RBAC: only platform admin, test author/assigned_teacher/course teacher,
    session host_teacher, or group owner teacher may export or dispatch reports.
    Students and unrelated teachers ALWAYS get 403.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if _is_admin(user):
        return True
    if getattr(user, "role", "") != "teacher":
        return False

    owns_test = bool(
        getattr(test, "created_by_id", None) == user.pk
        or getattr(test, "assigned_teacher_id", None) == user.pk
        or getattr(getattr(test, "course", None), "teacher_id", None) == user.pk
    )
    if group is not None and group.teacher_id != user.pk:
        return False
    if session is not None and not can_manage_session(user, session):
        return False
    if owns_test:
        return True
    if session is not None and session.host_teacher_id == user.pk and session.test_id == test.pk:
        return True
    if group is not None and group.teacher_id == user.pk:
        from apps.courses.models import Homework

        is_group_assigned = (
            getattr(test, "assigned_group_id", None) == group.pk
            or Homework.objects.filter(group=group, test=test).exists()
        )
        if is_group_assigned:
            return True
    return False


def _resolve_optional_scope(
    request: Request,
    test: Test,
    *,
    from_body: bool = False,
) -> tuple[StudentGroup | None, LivePinSession | None, Response | None]:
    src = request.data if (from_body and isinstance(request.data, dict)) else request.query_params
    raw_gid = src.get("group_id")
    raw_sid = src.get("session_id")
    group: StudentGroup | None = None
    session: LivePinSession | None = None

    if raw_gid not in (None, ""):
        try:
            gid = int(raw_gid)
        except (TypeError, ValueError):
            return None, None, Response({"error": "INVALID_GROUP_ID", "detail": "group_id noto'g'ri."}, status=400)
        group = StudentGroup.objects.select_related("teacher").filter(pk=gid).first()
        if group is None:
            return None, None, Response({"error": "GROUP_NOT_FOUND", "detail": "Guruh topilmadi."}, status=404)

    if raw_sid not in (None, ""):
        try:
            sid = int(raw_sid)
        except (TypeError, ValueError):
            return None, None, Response({"error": "INVALID_SESSION_ID", "detail": "session_id noto'g'ri."}, status=400)
        session = (
            LivePinSession.objects.select_related("host_teacher", "group", "test")
            .filter(pk=sid, test_id=test.pk)
            .first()
        )
        if session is None:
            return None, None, Response({"error": "SESSION_NOT_FOUND", "detail": "Sessiya topilmadi."}, status=404)

    return group, session, None


class TeacherSessionFinalizeRaschView(APIView):
    """POST /api/v1/teacher/sessions/<int:session_id>/finalize-rasch/"""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, session_id: int) -> Response:
        session = (
            LivePinSession.objects.select_related("test", "host_teacher", "group")
            .filter(pk=session_id)
            .first()
        )
        if session is None:
            return Response({"error": "SESSION_NOT_FOUND", "detail": "Sessiya topilmadi."}, status=404)
        if not can_manage_session(request.user, session):
            return Response(
                {"error": "FORBIDDEN", "detail": "Bu amal faqat sessiya ustozi yoki admin uchun."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data if isinstance(request.data, dict) else {}
        lang = resolve_lang(request)
        force_regrade = bool(data.get("force_regrade_essays", False))
        auto_tg = bool(data.get("auto_deliver_telegram", True))
        summary = finalize_session_rasch_and_essays(
            session,
            request.user,
            lang=lang,
            force_regrade_essays=force_regrade,
            auto_deliver_telegram=auto_tg,
        )
        return Response(summary, status=status.HTTP_200_OK)


class TeacherSessionLeaderboardView(APIView):
    """GET /api/v1/teacher/sessions/<int:session_id>/leaderboard/"""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, session_id: int) -> Response:
        session = (
            LivePinSession.objects.select_related(
                "test",
                "test__assigned_teacher",
                "test__created_by",
                "host_teacher",
                "group",
            )
            .filter(pk=session_id)
            .first()
        )
        if session is None:
            return Response({"error": "SESSION_NOT_FOUND", "detail": "Sessiya topilmadi."}, status=404)
        if not can_view_session_leaderboard(request.user, session):
            return Response(
                {"error": "FORBIDDEN", "detail": "Reytingni ko'rish uchun ruxsat yo'q."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_session_leaderboard_payload(session, request.user), status=status.HTTP_200_OK)


class _ExportContentNegotiation(DefaultContentNegotiation):
    """Bypass DRF's ?format= renderer override so ?format=xlsx|pdf reaches the export view."""

    def select_renderer(self, request, renderers, format_suffix=None):
        renderer = renderers[0]
        return (renderer, renderer.media_type)


class TeacherTestExportReportView(APIView):
    """GET /api/v1/teacher/tests/<int:test_id>/export/?format=xlsx|pdf&group_id=&session_id="""

    permission_classes = [IsAuthenticated]
    content_negotiation_class = _ExportContentNegotiation

    def get(self, request: Request, test_id: int):
        test = (
            Test.objects.select_related("assigned_teacher", "created_by", "course", "linked_essay_topic")
            .filter(pk=test_id)
            .first()
        )
        if test is None:
            return Response({"error": "TEST_NOT_FOUND", "detail": "Test topilmadi."}, status=404)

        group, session, scope_err = _resolve_optional_scope(request, test, from_body=False)
        if scope_err is not None:
            return scope_err

        if not _can_export_teacher_test(request.user, test, group=group, session=session):
            return Response(
                {"error": "FORBIDDEN", "detail": "Hisobotni yuklab olish faqat test ustozi yoki admin uchun."},
                status=status.HTTP_403_FORBIDDEN,
            )

        fmt = (request.query_params.get("format") or "xlsx").strip().lower()
        if fmt not in ("xlsx", "pdf"):
            return Response(
                {"error": "INVALID_FORMAT", "detail": "format faqat 'xlsx' yoki 'pdf' bo'lishi kerak."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        lang = resolve_lang(request)
        report = collect_teacher_exam_report_data(test, group=group, session=session, lang=lang)
        if fmt == "pdf":
            payload = generate_teacher_exam_pdf(report, lang=lang)
            fname = safe_download_filename("grandec_report", test.pk, "pdf")
            resp = HttpResponse(payload, content_type="application/pdf")
        else:
            payload = generate_teacher_exam_xlsx(report, lang=lang)
            fname = safe_download_filename("grandec_report", test.pk, "xlsx")
            resp = HttpResponse(
                payload,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        resp["Content-Disposition"] = f'attachment; filename="{fname}"'
        resp["X-Content-Type-Options"] = "nosniff"
        return resp


class TeacherTestSendReportTelegramView(APIView):
    """POST /api/v1/teacher/tests/<int:test_id>/send-report-telegram/"""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, test_id: int) -> Response:
        test = (
            Test.objects.select_related("assigned_teacher", "created_by", "course", "linked_essay_topic")
            .filter(pk=test_id)
            .first()
        )
        if test is None:
            return Response({"error": "TEST_NOT_FOUND", "detail": "Test topilmadi."}, status=404)

        group, session, scope_err = _resolve_optional_scope(request, test, from_body=True)
        if scope_err is not None:
            return scope_err

        if not _can_export_teacher_test(request.user, test, group=group, session=session):
            return Response(
                {"error": "FORBIDDEN", "detail": "Telegramga yuborish faqat test ustozi yoki admin uchun."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data if isinstance(request.data, dict) else {}
        fmt = str(data.get("format") or "both").strip().lower()
        if fmt not in ("both", "pdf", "xlsx"):
            return Response(
                {"error": "INVALID_FORMAT", "detail": "format 'both', 'pdf' yoki 'xlsx' bo'lishi kerak."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Prefer assigned teacher if linked, otherwise fall back to requesting teacher/admin
        recipient = request.user
        assigned = getattr(test, "assigned_teacher", None)
        if _is_admin(request.user) and assigned is not None and (
            getattr(assigned, "telegram_chat_id", None) or getattr(assigned, "telegram_id", None)
        ):
            recipient = assigned
        elif not (getattr(recipient, "telegram_chat_id", None) or getattr(recipient, "telegram_id", None)):
            if assigned is not None and (
                getattr(assigned, "telegram_chat_id", None) or getattr(assigned, "telegram_id", None)
            ):
                recipient = assigned

        lang = resolve_lang(request)
        outcome = send_teacher_exam_report_telegram(
            test,
            recipient_user=recipient,
            fmt=fmt,
            group=group,
            session=session,
            lang=lang,
        )
        http_status = status.HTTP_200_OK if outcome.get("sent") else (
            status.HTTP_400_BAD_REQUEST if outcome.get("code") == "NO_TELEGRAM_LINKED" else status.HTTP_502_BAD_GATEWAY
        )
        return Response(outcome, status=http_status)
