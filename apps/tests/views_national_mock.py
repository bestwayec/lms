"""Wave B API Views: National Live Mock Events, QR-Verified Certificates, and Cached AI Explanations."""

from __future__ import annotations

import logging
from typing import Any

from django.utils.dateparse import parse_datetime
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.results.models import Result
from apps.tests.ai_explain_cache import (
    AiExplainError,
    get_or_generate_cached_explanation,
    normalize_lang,
)
from apps.tests.models import NationalMockEvent, NationalMockRegistration, Test
from apps.tests.national_mock import (
    NationalMockError,
    finalize_national_mock_event,
    get_national_mock_leaderboard,
    is_staff_admin,
    issue_exam_result_certificate,
    list_national_mocks_for_user,
    register_for_national_mock,
    serialize_certificate_public,
    start_national_mock_attempt,
    verify_public_certificate,
)

logger = logging.getLogger(__name__)


def _mock_error_response(exc: NationalMockError) -> Response:
    return Response(
        {
            "error": str(exc),
            "code": exc.code,
            "detail": str(exc),
            **exc.extra,
        },
        status=exc.status_code,
    )


class NationalMockListView(APIView):
    """GET /api/v1/national-mocks/ — Upcoming, live, and published National Mock events."""

    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        subject = request.query_params.get("subject")
        items = list_national_mocks_for_user(request.user, subject=subject)
        regions = [
            {"code": code, "label": str(label)}
            for code, label in NationalMockRegistration.Region.choices
            if code
        ]
        return Response(
            {
                "count": len(items),
                "server_time": timezone.now().isoformat(),
                "regions": regions,
                "results": items,
            },
            status=status.HTTP_200_OK,
        )


class NationalMockRegisterView(APIView):
    """POST /api/v1/national-mocks/<id>/register/ — Register with optional Uzbekistan region."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, event_id: int) -> Response:
        region = request.data.get("region", "")
        try:
            payload = register_for_national_mock(
                user=request.user,
                event_id=event_id,
                region=region,
            )
        except NationalMockError as exc:
            return _mock_error_response(exc)
        return Response(payload, status=status.HTTP_201_CREATED if payload["created"] else status.HTTP_200_OK)


class NationalMockStartView(APIView):
    """POST /api/v1/national-mocks/<id>/start/ — Start or resume the single official ranked attempt."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, event_id: int) -> Response:
        region = request.data.get("region", "")
        try:
            payload = start_national_mock_attempt(
                user=request.user,
                event_id=event_id,
                region=region,
            )
        except NationalMockError as exc:
            return _mock_error_response(exc)
        return Response(payload, status=status.HTTP_200_OK if payload.get("resumed") else status.HTTP_201_CREATED)


class NationalMockLeaderboardView(APIView):
    """GET /api/v1/national-mocks/<id>/leaderboard/ — Paginated Republic + optional region ranking (ZERO PII)."""

    permission_classes = [AllowAny]

    def get(self, request: Request, event_id: int) -> Response:
        region = request.query_params.get("region", "")
        try:
            page = int(request.query_params.get("page", 1))
        except (TypeError, ValueError):
            page = 1
        try:
            page_size = int(request.query_params.get("page_size", 25))
        except (TypeError, ValueError):
            page_size = 25
        try:
            payload = get_national_mock_leaderboard(
                event_id,
                region=region,
                page=page,
                page_size=page_size,
                user=request.user,
            )
        except NationalMockError as exc:
            return _mock_error_response(exc)
        return Response(payload, status=status.HTTP_200_OK)


class AdminNationalMockCreateView(APIView):
    """POST /api/v1/admin/national-mocks/ — Staff-only National Mock event creation."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        if not is_staff_admin(request.user):
            return Response(
                {"error": "Faqat administratorlar uchun ruxsat etilgan.", "code": "FORBIDDEN"},
                status=status.HTTP_403_FORBIDDEN,
            )
        title = str(request.data.get("title") or "").strip()
        test_id = request.data.get("test_id")
        starts_raw = request.data.get("starts_at")
        ends_raw = request.data.get("ends_at")
        is_free = bool(request.data.get("is_free", True))
        subject = str(request.data.get("subject") or "").strip().lower()

        if not title or not test_id or not starts_raw or not ends_raw:
            return Response(
                {"error": "title, test_id, starts_at va ends_at majburiy.", "code": "INVALID_PAYLOAD"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        test = Test.objects.filter(pk=test_id).first()
        if test is None:
            return Response({"error": "Test topilmadi.", "code": "TEST_NOT_FOUND"}, status=status.HTTP_404_NOT_FOUND)

        starts_at = parse_datetime(str(starts_raw))
        ends_at = parse_datetime(str(ends_raw))
        if starts_at is None or ends_at is None:
            return Response(
                {"error": "starts_at va ends_at ISO-8601 formatida bo'lishi kerak.", "code": "INVALID_DATETIME"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if timezone.is_naive(starts_at):
            starts_at = timezone.make_aware(starts_at, timezone.get_current_timezone())
        if timezone.is_naive(ends_at):
            ends_at = timezone.make_aware(ends_at, timezone.get_current_timezone())
        if ends_at <= starts_at:
            return Response(
                {"error": "ends_at starts_at dan keyin bo'lishi shart.", "code": "INVALID_WINDOW"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ev = NationalMockEvent.objects.create(
            title=title[:255],
            test=test,
            subject=(subject or getattr(test, "subject", "uzbek") or "uzbek")[:32],
            starts_at=starts_at,
            ends_at=ends_at,
            is_free=is_free,
            created_by=request.user,
        )
        return Response(
            {
                "id": ev.pk,
                "title": ev.title,
                "test_id": ev.test_id,
                "subject": ev.subject,
                "starts_at": ev.starts_at.isoformat(),
                "ends_at": ev.ends_at.isoformat(),
                "status": ev.status,
                "is_free": ev.is_free,
            },
            status=status.HTTP_201_CREATED,
        )


class AdminNationalMockFinalizeView(APIView):
    """POST /api/v1/admin/national-mocks/<id>/finalize/ — Strict staff-only idempotent cohort Rasch finalization."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, event_id: int) -> Response:
        if not is_staff_admin(request.user):
            return Response(
                {"error": "Faqat administratorlar uchun ruxsat etilgan.", "code": "FORBIDDEN"},
                status=status.HTTP_403_FORBIDDEN,
            )
        force = str(request.data.get("force", "")).lower() in ("1", "true", "yes")
        try:
            summary = finalize_national_mock_event(event_id, actor=request.user, force=force)
        except NationalMockError as exc:
            return _mock_error_response(exc)
        return Response(summary, status=status.HTTP_200_OK)


class AdminNationalMockDeleteView(APIView):
    """DELETE /api/v1/admin/national-mocks/<event_id>/?force=true — Superadmin/Admin safe cascade delete."""

    permission_classes = [IsAuthenticated]

    def delete(self, request: Request, event_id: int) -> Response:
        from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin

        if not is_force_delete_admin(request.user):
            return Response(
                {"error": "Faqat administratorlar uchun ruxsat etilgan.", "code": "FORBIDDEN"},
                status=status.HTTP_403_FORBIDDEN,
            )
        reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
        try:
            payload = force_delete_entity("national_mock", event_id, actor=request.user, reason=reason)
        except AdminDeleteError as exc:
            return Response({"error": exc.message, "detail": exc.message, "code": exc.code}, status=exc.status_code)
        return Response(payload, status=status.HTTP_200_OK)


class IssueResultCertificateView(APIView):
    """POST /api/v1/results/<result_id>/certificate/ — Idempotently issue/get QR-verified certificate for a Result."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, result_id: int) -> Response:
        result = Result.all_objects.select_related("student", "test", "attempt").filter(pk=result_id).first()
        if result is None:
            return Response({"error": "Natija topilmadi.", "code": "NOT_FOUND"}, status=status.HTTP_404_NOT_FOUND)
        if result.student_id != request.user.id and not is_staff_admin(request.user):
            return Response({"error": "Ruxsat yo'q.", "code": "FORBIDDEN"}, status=status.HTTP_403_FORBIDDEN)
        if result.grading_status == "voided" or result.certificate_withheld:
            return Response(
                {"error": "Bu natija uchun sertifikat cheklangan.", "code": "CERTIFICATE_WITHHELD"},
                status=status.HTTP_403_FORBIDDEN,
            )

        cert = issue_exam_result_certificate(
            user=result.student,
            attempt=result.attempt if result.attempt_id else None,
            result=result,
        )
        return Response(serialize_certificate_public(cert, verified=True), status=status.HTTP_200_OK)


class PublicCertificateVerifyView(APIView):
    """GET /api/v1/certificates/verify/<code>/ — Public, throttled, read-only HMAC certificate verifier (ZERO PII)."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "certificate-verify"

    def get(self, request: Request, code: str) -> Response:
        payload, http_status = verify_public_certificate(code)
        return Response(payload, status=http_status)


class CachedAiQuestionExplainView(APIView):
    """POST /api/v1/attempts/<attempt_id>/questions/<question_id>/explain/ — Anti-cheat + shared DB-cached AI explanation."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai-explain"

    def post(self, request: Request, attempt_id: int, question_id: int) -> Response:
        raw_lang = (
            request.data.get("lang")
            or request.query_params.get("lang")
            or request.headers.get("Accept-Language", "")
        )
        lang = normalize_lang(raw_lang)
        try:
            payload = get_or_generate_cached_explanation(
                user=request.user,
                attempt_id=attempt_id,
                question_id=question_id,
                lang=lang,
            )
        except AiExplainError as exc:
            return Response(
                {
                    "error": str(exc),
                    "code": exc.code,
                    "detail": str(exc),
                    **exc.extra,
                },
                status=exc.status_code,
            )
        return Response(payload, status=status.HTTP_200_OK)
