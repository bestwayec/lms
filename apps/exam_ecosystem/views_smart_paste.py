"""Smart Paste 2.0 API views: validate, publish, round-trip export, and templates."""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tests.models import Test

from .i18n import eco_msg, resolve_lang
from .smart_paste import (
    SmartPasteError,
    can_use_smart_paste,
    export_test_to_smart_paste_json,
    get_smart_paste_templates,
    publish_smart_paste_exam,
    validate_smart_paste_exam,
)


def _extract_payload(request: Request) -> tuple[object, dict]:
    data = request.data if isinstance(request.data, dict) else {}
    if "normalized_exam" in data and data.get("normalized_exam") is not None:
        return data["normalized_exam"], data
    if "raw_text" in data and data.get("raw_text") is not None:
        return data["raw_text"], data
    # Allow posting raw exam JSON directly
    return data, data


class SmartPasteValidateView(APIView):
    """POST /api/v1/ecosystem/smart-paste/validate/"""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        lang = resolve_lang(request)
        if not can_use_smart_paste(request.user):
            return Response(
                {"code": "FORBIDDEN", "detail": eco_msg("SP_ACCESS_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )

        payload, data = _extract_payload(request)
        overrides: dict[str, object] = {}
        for key in (
            "subject",
            "title",
            "exam_type",
            "topic_slug",
            "is_free",
            "difficulty",
            "enable_rasch",
            "duration_minutes",
            "is_untimed",
        ):
            if key in data and data.get(key) is not None:
                overrides[key] = data[key]

        try:
            result = validate_smart_paste_exam(payload, overrides=overrides, lang=lang)
        except SmartPasteError as exc:
            return Response(
                {"code": exc.code, "detail": exc.message, **exc.details},
                status=exc.http_status,
            )
        return Response(result, status=status.HTTP_200_OK)


class SmartPastePublishView(APIView):
    """POST /api/v1/ecosystem/smart-paste/publish/"""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        lang = resolve_lang(request)
        if not can_use_smart_paste(request.user):
            return Response(
                {"code": "FORBIDDEN", "detail": eco_msg("SP_ACCESS_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )

        payload, data = _extract_payload(request)
        group_id_raw = data.get("group_id")
        group_id = int(group_id_raw) if str(group_id_raw or "").isdigit() else None
        exam_id_raw = data.get("exam_id")
        exam_id = int(exam_id_raw) if str(exam_id_raw or "").isdigit() else None

        try:
            result = publish_smart_paste_exam(
                payload,
                actor=request.user,
                publish_status=str(data.get("publish_status") or "published"),
                enable_rasch=data.get("enable_rasch") if "enable_rasch" in data else None,
                duration_minutes=data.get("duration_minutes") if "duration_minutes" in data else None,
                is_untimed=data.get("is_untimed") if "is_untimed" in data else None,
                group_id=group_id,
                launch_pin_live=bool(data.get("launch_pin_live", False)),
                exam_id=exam_id,
                idempotency_key=str(data.get("idempotency_key") or ""),
                subject_override=data.get("subject") or None,
                title_override=data.get("title") or None,
                exam_type_override=data.get("exam_type") or None,
                topic_slug_override=data.get("topic_slug") or None,
                is_free_override=data.get("is_free") if "is_free" in data and data.get("is_free") is not None else None,
                difficulty_override=data.get("difficulty") or None,
                lang=lang,
            )
        except SmartPasteError as exc:
            return Response(
                {"code": exc.code, "detail": exc.message, **exc.details},
                status=exc.http_status,
            )

        http_code = (
            status.HTTP_200_OK
            if (exam_id is not None or result.get("idempotent_replay"))
            else status.HTTP_201_CREATED
        )
        return Response(result, status=http_code)


class SmartPasteExportView(APIView):
    """GET /api/v1/ecosystem/smart-paste/export/<test_id>/"""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, test_id: int) -> Response:
        lang = resolve_lang(request)
        if not can_use_smart_paste(request.user):
            return Response(
                {"code": "FORBIDDEN", "detail": eco_msg("SP_ACCESS_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        test = get_object_or_404(Test.objects.select_related("course"), pk=test_id)
        try:
            exported = export_test_to_smart_paste_json(test, actor=request.user, lang=lang)
        except SmartPasteError as exc:
            return Response(
                {"code": exc.code, "detail": exc.message},
                status=exc.http_status,
            )
        return Response(exported, status=status.HTTP_200_OK)


class SmartPasteTemplatesView(APIView):
    """GET /api/v1/ecosystem/smart-paste/templates/?subject=<code_optional>"""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        if not can_use_smart_paste(request.user):
            return Response(
                {"code": "FORBIDDEN", "detail": eco_msg("SP_ACCESS_DENIED", lang)},
                status=status.HTTP_403_FORBIDDEN,
            )
        subject_code = request.query_params.get("subject") or None
        try:
            payload = get_smart_paste_templates(subject_code=subject_code, lang=lang)
        except SmartPasteError as exc:
            return Response(
                {"code": exc.code, "detail": exc.message},
                status=exc.http_status,
            )
        return Response(payload, status=status.HTTP_200_OK)
