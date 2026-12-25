"""Sprint 2 API views: Live Time Control, Timer Sync, Active Attempts & One-Click Regrade."""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tests.models import Test, TestAttempt

from .i18n import eco_msg, resolve_lang
from .rasch_pcm import get_exam_diagnostics, regrade_exam
from .time_control import (
    _serialize_timer_state,
    apply_bulk_time_control,
    apply_time_control,
    can_control_exam_time,
    list_active_attempts_for_exam,
)


class AttemptTimerStatusView(APIView):
    """Owner/Admin/Teacher polling endpoint returning authoritative server timer state."""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, attempt_id: int) -> Response:
        attempt = get_object_or_404(
            TestAttempt.objects.select_related("test", "test__course"),
            pk=attempt_id,
        )
        if attempt.student_id != request.user.pk and not can_control_exam_time(request.user, attempt.test):
            return Response(
                {"code": "TIME_CONTROL_DENIED", "detail": eco_msg("TIME_CONTROL_DENIED", resolve_lang(request))},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(_serialize_timer_state(attempt), status=status.HTTP_200_OK)


class AttemptTimeControlView(APIView):
    """POST /api/v1/ecosystem/attempts/<attempt_id>/time-control/"""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, attempt_id: int) -> Response:
        lang = resolve_lang(request)
        attempt = get_object_or_404(
            TestAttempt.objects.select_related("test", "test__course"),
            pk=attempt_id,
        )
        if not can_control_exam_time(request.user, attempt.test):
            return Response(
                {"code": "TIME_CONTROL_DENIED", "detail": eco_msg("TIME_CONTROL_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data if isinstance(request.data, dict) else {}
        action = str(data.get("action") or "").strip().lower()
        minutes = data.get("minutes")
        reason = str(data.get("reason") or "")
        try:
            result = apply_time_control(
                attempt.pk,
                action,
                actor=request.user,
                minutes=minutes,
                reason=reason,
            )
        except ValueError as exc:
            code = str(exc)
            return Response(
                {"code": code, "detail": eco_msg(code, lang)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(result, status=status.HTTP_200_OK)


class ExamBulkTimeControlView(APIView):
    """POST /api/v1/ecosystem/exams/<test_id>/bulk-time-control/"""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, test_id: int) -> Response:
        lang = resolve_lang(request)
        test = get_object_or_404(Test.objects.select_related("course"), pk=test_id)
        if not can_control_exam_time(request.user, test):
            return Response(
                {"code": "TIME_CONTROL_DENIED", "detail": eco_msg("TIME_CONTROL_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data if isinstance(request.data, dict) else {}
        action = str(data.get("action") or "").strip().lower()
        minutes = data.get("minutes")
        group_id_raw = data.get("group_id")
        group_id = int(group_id_raw) if str(group_id_raw or "").isdigit() else None
        reason = str(data.get("reason") or "")
        try:
            payload = apply_bulk_time_control(
                test,
                action,
                actor=request.user,
                group_id=group_id,
                minutes=minutes,
                reason=reason,
            )
        except ValueError as exc:
            code = str(exc)
            return Response(
                {"code": code, "detail": eco_msg(code, lang)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(payload, status=status.HTTP_200_OK)


class ExamActiveAttemptsView(APIView):
    """GET /api/v1/ecosystem/exams/<test_id>/active-attempts/"""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, test_id: int) -> Response:
        lang = resolve_lang(request)
        test = get_object_or_404(Test.objects.select_related("course"), pk=test_id)
        if not can_control_exam_time(request.user, test):
            return Response(
                {"code": "TIME_CONTROL_DENIED", "detail": eco_msg("TIME_CONTROL_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        group_id_raw = request.query_params.get("group_id")
        group_id = int(group_id_raw) if str(group_id_raw or "").isdigit() else None
        rows = list_active_attempts_for_exam(test, group_id=group_id)
        return Response({"test_id": test.pk, "active_count": len(rows), "attempts": rows}, status=status.HTTP_200_OK)


class ExamDiagnosticsView(APIView):
    """GET /api/v1/ecosystem/exams/<test_id>/diagnostics/"""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, test_id: int) -> Response:
        lang = resolve_lang(request)
        test = get_object_or_404(Test.objects.select_related("course"), pk=test_id)
        if not can_control_exam_time(request.user, test):
            return Response(
                {"code": "REGRADE_DENIED", "detail": eco_msg("REGRADE_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        group_id_raw = request.query_params.get("group_id")
        group_id = int(group_id_raw) if str(group_id_raw or "").isdigit() else None
        payload = get_exam_diagnostics(test, group_id=group_id, lang=lang)
        return Response(payload, status=status.HTTP_200_OK)


class ExamRegradeView(APIView):
    """POST /api/v1/ecosystem/exams/<test_id>/regrade/"""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, test_id: int) -> Response:
        lang = resolve_lang(request)
        test = get_object_or_404(Test.objects.select_related("course"), pk=test_id)
        if not can_control_exam_time(request.user, test):
            return Response(
                {"code": "REGRADE_DENIED", "detail": eco_msg("REGRADE_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data if isinstance(request.data, dict) else {}
        group_id_raw = data.get("group_id")
        group_id = int(group_id_raw) if str(group_id_raw or "").isdigit() else None
        key_updates = data.get("key_updates") if isinstance(data.get("key_updates"), list) else None
        payload = regrade_exam(
            test,
            actor=request.user,
            group_id=group_id,
            key_updates=key_updates,
            lang=lang,
        )
        return Response(payload, status=status.HTTP_200_OK)
