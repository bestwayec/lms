"""
API views for Teacher AI Document-to-Test Converter.
"""

from __future__ import annotations

import logging
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.core.ai_health import record_ai_failure, record_ai_success
from apps.essays import ocr
from apps.payments.ai_quota import consume_feature_cap, refund_feature_cap
from apps.tests.ai_converter import (
    MAX_SCANNED_PAGES, MAX_UPLOAD_BYTES, ConverterError, convert_document_to_test_data,
    converter_capabilities, save_converted_test,
)
from apps.tests.converter_batch import MAX_KEY_BYTES, MAX_SOURCES, combine_converted
from apps.tests.import_extract import ImportError_, MAX_PDF_PAGES
from apps.tests.studio_service import StudioError

logger = logging.getLogger(__name__)


def _is_teacher_or_admin(user) -> bool:
    """Tekshiruv: faqat o'qituvchi va administratorlar test yarata oladi."""
    if not user or not user.is_authenticated:
        return False
    if getattr(user, "is_superuser", False):
        return True
    role = getattr(user, "role", "")
    return role in ("teacher", "admin", "center_admin")


class AiConvertDocumentView(APIView):
    """
    POST /api/v1/tests/ai-convert-document/
    POST /api/tests/ai-convert-document/

    Ustoz yuklagan qog'oz fotosurati yoki test PDF faylini tahlil qilib,
    interaktiv savollar to'plamiga aylantirib qaytaradi.
    """

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "ai-tools"
    def get(self, request: Request) -> Response:
        if not _is_teacher_or_admin(request.user):
            return Response(status=status.HTTP_403_FORBIDDEN)
        return Response({
            **converter_capabilities(),
            "max_bytes": MAX_UPLOAD_BYTES,
            "max_pdf_pages": MAX_PDF_PAGES,
            "max_scanned_pages": MAX_SCANNED_PAGES,
        })

    def post(self, request: Request) -> Response:
        if not _is_teacher_or_admin(request.user):
            return Response(
                {"error": "Faqat o'qituvchi va administratorlar test yarata oladi."},
                status=status.HTTP_403_FORBIDDEN,
            )

        files = request.FILES.getlist("file")
        key_file = request.FILES.get("answer_key")
        pasted = request.data.get("text", "")
        if not isinstance(pasted, str):
            return Response({"code": "invalid_text"}, status=400)
        if not files and not pasted.strip():
            return Response({"error": "Upload a document or paste its questions."}, status=400)
        if len(files) + bool(pasted.strip()) > MAX_SOURCES:
            return Response({"code": "too_many_sources", "limit": MAX_SOURCES}, status=400)
        text_bytes = pasted.encode("utf-8")
        total = len(text_bytes) + sum(upload.size for upload in files)
        if key_file:
            total += key_file.size
        if total > MAX_UPLOAD_BYTES or (key_file and key_file.size > MAX_KEY_BYTES):
            return Response({"code": "file_too_large"}, status=413)
        allowed_subjects = {"uzbek", "english", "biology", "chemistry", "law"}
        raw_subject = str(request.data.get("subject", "uzbek") or "").lower().strip()
        subject = raw_subject if raw_subject in allowed_subjects else "uzbek"
        mode = str(request.data.get("mode", "auto"))

        from apps.tests.converter_batch import answer_key_detailed
        from apps.tests.universal_import import validate_mode_for_sources

        try:
            validate_mode_for_sources(
                mode,
                [upload.name for upload in files],
                has_text=bool(pasted.strip()),
                key_filename=key_file.name if key_file else "",
            )
        except ImportError_ as exc:
            return Response(
                {"error": ConverterError.user_message, "code": exc.code, **exc.extra},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        allowed, limit = consume_feature_cap(request.user, "converter")
        if not allowed:
            return Response(
                {"error": "Bugungi konvertatsiya limiti tugadi.", "code": "daily_limit", "limit": limit},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        try:
            key_info = answer_key_detailed(key_file.read(), key_file.name) if key_file else None
            results = [convert_document_to_test_data(
                file_bytes=upload.read(), filename=upload.name, content_type=upload.content_type,
                subject=subject, mode=mode,
            ) for upload in files]
            if pasted.strip():
                results.append(convert_document_to_test_data(text_bytes, "pasted-exam.txt", "text/plain", subject, mode=mode))
            parsed_data = combine_converted(results, key_info=key_info) if len(results) > 1 or key_info else results[0]
            record_ai_success("converter")
            return Response(
                {"success": True, "data": parsed_data}, status=status.HTTP_200_OK
            )
        except (ImportError_, StudioError) as exc:
            refund_feature_cap(request.user, "converter")
            return Response(
                {"error": ConverterError.user_message, "code": exc.code, **exc.extra},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except ocr.OCRValidationError:
            refund_feature_cap(request.user, "converter")
            return Response({"code": "invalid_image", "error": "Image is unreadable or too large."}, status=422)
        except (ocr.OCRFailed, ocr.OCRUnavailable) as exc:
            refund_feature_cap(request.user, "converter")
            record_ai_failure("converter", type(exc).__name__)
            unavailable = isinstance(exc, ocr.OCRUnavailable)
            return Response(
                {"error": "Document recognition is unavailable. Try a text PDF or DOCX.",
                 "code": "ocr_unavailable" if unavailable else "ocr_failed"},
                status=503 if unavailable else 502,
            )
        except Exception as e:
            refund_feature_cap(request.user, "converter")
            logger.exception("AI convert failed (%s)", type(e).__name__)
            return Response(
                {"error": "Faylni konvertatsiya qilishda xatolik yuz berdi.", "code": "not_converted"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class AiSaveConvertedTestView(APIView):
    """
    POST /api/v1/tests/ai-save-converted/
    POST /api/tests/ai-save-converted/

    Ustoz tomonidan ko'rib chiqilgan va tahrirlangan savollarni bazaga
    rasmiy Test va #MOCK-... kodi sifatida saqlaydi.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        if not _is_teacher_or_admin(request.user):
            return Response(
                {"error": "Faqat o'qituvchi va administratorlar test saqlay oladi."},
                status=status.HTTP_403_FORBIDDEN,
            )

        try:
            result = save_converted_test(request.user, request.data)
            return Response(result, status=status.HTTP_201_CREATED)
        except ValueError as ve:
            return Response({"error": str(ve)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            logger.exception("Save converted test failed (%s)", type(e).__name__)
            return Response(
                {"error": "Testni saqlashda xatolik yuz berdi."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
