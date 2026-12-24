"""
OMR Answer Sheet Scanner Views (apps/tests/views_omr.py).

GET  /api/v1/tests/scan-omr/          tests that can be checked with a sheet
POST /api/v1/tests/scan-omr/          photo → per-question review (no grading)
POST /api/v1/tests/scan-omr/confirm/  confirmed answers → graded attempt
"""

from __future__ import annotations

import logging
from typing import Any

from rest_framework import permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.ai_health import record_ai_failure, record_ai_success
from apps.payments.ai_quota import consume_feature_cap, refund_feature_cap
from apps.webapi.permissions_entitlements import RequiresTitulPermission

from .numbering import number_questions
from .omr_service import OmrError, confirm_sheet, omr_tests_queryset, scan_sheet

logger = logging.getLogger(__name__)


def _error(exc: OmrError) -> Response:
    return Response({"ok": False, "code": exc.code, "error": exc.message}, status=exc.http_status)


def _int_or_none(value) -> int | None:
    return int(value) if value and str(value).isdigit() else None


class ScanOMRView(APIView):
    """
    POST multipart/form-data:
      - `image`: JPG/PNG/WEBP photo (required)
      - `test_id`: int, or `mock_code`: str
    """

    permission_classes = [permissions.IsAuthenticated, RequiresTitulPermission]
    parser_classes = [MultiPartParser, FormParser]

    def get_throttles(self):
        self.throttle_scope = "omr-scan" if self.request.method == "POST" else None
        return super().get_throttles()

    def get(self, request: Request) -> Response:
        tests = omr_tests_queryset(request.user).prefetch_related("questions__section").order_by("-id")
        data = []
        for t in tests:
            objective = len(number_questions(t, t.questions.all()))
            if not objective:
                continue
            data.append(
                {
                    "id": t.id,
                    "title": t.title,
                    "mock_code": t.mock_code or "",
                    "access_code": t.access_code,
                    "exam_type": t.exam_type,
                    "subject": getattr(t, "subject", "uzbek"),
                    "total_questions": objective,
                    "time_limit_minutes": t.time_limit_minutes,
                }
            )
        return Response({"ok": True, "count": len(data), "tests": data}, status=status.HTTP_200_OK)

    def post(self, request: Request) -> Response:
        image_file = request.FILES.get("image")
        if not image_file:
            return _error(OmrError("image_required", "Javoblar varaqasi rasmini yuklang."))
        taken = {"cap": False, "grant": None}

        def take_daily_scan() -> None:
            from apps.payments.entitlement_service import EntitlementService

            grant = EntitlementService.get_titul_grant(request.user)
            if grant is not None and not getattr(request.user, "is_superuser", False):
                if not grant.consume_scan(1):
                    raise OmrError("daily_limit", "Oylik Titul skanerlash limiti tugadi.", 429)
                taken["grant"] = grant
            allowed, limit = consume_feature_cap(request.user, "omr")
            if not allowed:
                if taken["grant"] is not None:
                    g = taken["grant"]
                    g.scans_used_this_month = max(0, int(g.scans_used_this_month or 0) - 1)
                    g.save(update_fields=["scans_used_this_month", "updated_at"])
                    taken["grant"] = None
                raise OmrError("daily_limit", "Bugungi skaner limiti tugadi. Ertaga qayta urinib ko'ring.", 429)
            taken["cap"] = True

        def _refund_scan() -> None:
            if taken["cap"]:
                refund_feature_cap(request.user, "omr")
                taken["cap"] = False
            if taken["grant"] is not None:
                g = taken["grant"]
                g.scans_used_this_month = max(0, int(g.scans_used_this_month or 0) - 1)
                g.save(update_fields=["scans_used_this_month", "updated_at"])
                taken["grant"] = None

        try:
            result = scan_sheet(
                image_file=image_file,
                test_id=_int_or_none(request.data.get("test_id")),
                mock_code=str(request.data.get("mock_code") or "").strip() or None,
                user=request.user,
                before_vision=take_daily_scan,
            )
        except OmrError as exc:
            if exc.code == "scanner_unavailable":
                # The reader itself failed: not the user's scan, so give it back.
                _refund_scan()
                record_ai_failure("omr", exc)
            return _error(exc)
        except Exception as exc:
            logger.exception("OMR scan failed")
            _refund_scan()
            record_ai_failure("omr", exc)
            return _error(OmrError("scan_failed", "Varaqni tahlil qilib bo'lmadi. Qayta urinib ko'ring.", 500))
        record_ai_success("omr")
        return Response(result, status=status.HTTP_200_OK)


class ConfirmOMRView(APIView):
    """
    POST JSON: {"test_id": 14, "answers": {"<question_id>": "B", ...}}
    Answers were reviewed by the student; grading uses the online pipeline.
    """

    permission_classes = [permissions.IsAuthenticated, RequiresTitulPermission]
    parser_classes = [JSONParser]
    throttle_scope = "omr-confirm"

    def post(self, request: Request) -> Response:
        test_id = _int_or_none(request.data.get("test_id"))
        answers = request.data.get("answers")
        if not test_id or not isinstance(answers, dict):
            return _error(OmrError("bad_request", "test_id va answers maydonlari talab qilinadi."))
        try:
            result = confirm_sheet(test_id=test_id, answers=answers, user=request.user)
        except OmrError as exc:
            return _error(exc)
        except ValueError as exc:
            return _error(OmrError("grading_failed", str(exc)))
        return Response(result, status=status.HTTP_200_OK)


def _is_platform_admin(user) -> bool:
    return bool(
        getattr(user, "is_superuser", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "role", "") in ("admin", "superadmin")
    )


def _is_teacher_or_admin(user) -> bool:
    return bool(_is_platform_admin(user) or getattr(user, "role", "") in ("teacher", "center_admin"))


def _teacher_owns_test(user, test) -> bool:
    if _is_platform_admin(user):
        return True
    if getattr(test, "created_by_id", None) == user.id:
        return True
    course = getattr(test, "course", None)
    if course is not None and getattr(course, "teacher_id", None) == user.id:
        return True
    return False


def _teacher_owns_group(user, group) -> bool:
    if _is_platform_admin(user):
        return True
    return getattr(group, "teacher_id", None) == user.id


def _build_answer_key_from_test(test) -> dict[str, str]:
    from .omr_service import correct_display

    key: dict[str, str] = {}
    for nq in number_questions(test):
        disp = correct_display(nq.question)
        if disp:
            key[nq.key] = disp
    return key


class TitulBatchScanView(APIView):
    """Teacher Batch Titul Varaq Scanner (single photo, album <=10, or PDF <=100 pages).

    POST /api/v1/tests/scan-omr/batch/
      Multipart fields:
        - ``files`` (one or more JPG/PNG/WEBP photos, or a multi-page PDF)
        - ``test_id`` (optional; enforces strict teacher ownership) OR ``answer_key`` JSON
        - ``group_id`` (optional; enforces strict teacher ownership, supplies roster for fuzzy matching)
        - ``mode``: ``milliy_45`` (1PL Rasch JMLE) or ``dtm_100`` (100% DTM linear)
        - ``subject``: ``uzbek`` | ``chemistry`` | ``biology`` | ``law``
        - ``variant_2_key``: optional JSON dict for Variant 2 cross-variant validation
    """

    permission_classes = [permissions.IsAuthenticated, RequiresTitulPermission]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request: Request) -> Response:
        import json

        from apps.core.validators import UploadTooLargeError
        from apps.courses.models import StudentGroup
        from apps.tests.models import Test
        from apps.tests.titul_omr import (
            extract_uploaded_batch_pages,
            process_titul_batch,
        )
        from apps.tests.titul_rasch import (
            MODE_DTM_100,
            MODE_MILLIY_45,
            validate_cross_variant_keys,
        )

        if not _is_teacher_or_admin(request.user):
            return Response(
                {"ok": False, "code": "forbidden", "error": "Faqat ustozlar guruhli titul skaneridan foydalana oladi."},
                status=status.HTTP_403_FORBIDDEN,
            )

        test_id = _int_or_none(request.data.get("test_id"))
        group_id = _int_or_none(request.data.get("group_id"))
        mode = str(request.data.get("mode") or MODE_MILLIY_45).strip()
        if mode not in (MODE_MILLIY_45, MODE_DTM_100):
            mode = MODE_MILLIY_45
        subject = str(request.data.get("subject") or "uzbek").strip().lower()

        answer_key: dict[str, str] = {}
        exam_id: str | int = f"custom:{request.user.id}"

        if test_id is not None:
            test = Test.objects.select_related("course").filter(pk=test_id).first()
            if not test:
                return _error(OmrError("test_not_found", "Test topilmadi.", 404))
            if not _teacher_owns_test(request.user, test):
                return Response(
                    {"ok": False, "code": "forbidden", "error": "Bu test sizga tegishli emas."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            answer_key = _build_answer_key_from_test(test)
            subject = getattr(test, "subject", subject) or subject
            exam_id = f"test:{test.id}"

        raw_key = request.data.get("answer_key")
        if raw_key and not answer_key:
            if isinstance(raw_key, str):
                try:
                    raw_key = json.loads(raw_key)
                except json.JSONDecodeError:
                    return _error(OmrError("bad_answer_key", "Javoblar kaliti JSON formatida bo'lishi kerak."))
            if isinstance(raw_key, dict):
                answer_key = {str(k).strip(): str(v).strip() for k, v in raw_key.items() if str(k).strip()}

        if not answer_key:
            return _error(OmrError("answer_key_required", "Test tanlang yoki javoblar kalitini kiriting."))

        variant_keys: dict[str, dict[str, str]] | None = None
        cross_variant_check: dict[str, Any] | None = None
        raw_v2 = request.data.get("variant_2_key")
        if raw_v2:
            if isinstance(raw_v2, str):
                try:
                    raw_v2 = json.loads(raw_v2)
                except json.JSONDecodeError:
                    return _error(OmrError("bad_variant_key", "Variant 2 kaliti noto'g'ri JSON."))
            if isinstance(raw_v2, dict) and raw_v2:
                v2_clean = {str(k).strip(): str(v).strip() for k, v in raw_v2.items() if str(k).strip()}
                cross_variant_check = validate_cross_variant_keys(answer_key, v2_clean)
                if not cross_variant_check["valid"]:
                    return _error(OmrError("variant_mismatch", "; ".join(cross_variant_check["errors"])))
                variant_keys = {"1": answer_key, "2": v2_clean}

        roster: list[dict[str, Any]] = []
        if group_id is not None:
            group = StudentGroup.objects.filter(pk=group_id).first()
            if not group:
                return _error(OmrError("group_not_found", "Guruh topilmadi.", 404))
            if not _teacher_owns_group(request.user, group):
                return Response(
                    {"ok": False, "code": "forbidden", "error": "Bu guruh sizga tegishli emas."},
                    status=status.HTTP_403_FORBIDDEN,
                )
            roster = [
                {
                    "id": u.id,
                    "full_name": (f"{u.first_name} {u.last_name}".strip() or u.email),
                }
                for u in group.students.only("id", "first_name", "last_name", "email")
            ]

        uploaded = request.FILES.getlist("files") or request.FILES.getlist("image")
        if not uploaded:
            return _error(OmrError("image_required", "Kamida bitta titul rasmi yoki PDF fayl yuklang."))

        try:
            pages = extract_uploaded_batch_pages(uploaded)
        except UploadTooLargeError as exc:
            return Response({"ok": False, "code": "file_too_large", "error": str(exc)}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
        except ValueError as exc:
            return _error(OmrError("invalid_batch", str(exc)))

        try:
            state = process_titul_batch(
                exam_id=exam_id,
                owner_user_id=request.user.id,
                pages=pages,
                answer_key=answer_key,
                mode=mode,
                subject=subject,
                roster=roster,
                variant_keys=variant_keys,
            )
        except RuntimeError as exc:
            return Response({"ok": False, "code": "exam_locked", "error": str(exc)}, status=status.HTTP_409_CONFLICT)

        return Response(
            {
                "ok": True,
                "batch_id": state["batch_id"],
                "mode": state["mode"],
                "subject": state["subject"],
                "progress": state["progress"],
                "cross_variant_check": cross_variant_check,
                "scored": state["scored"],
                "errors": state["errors"],
            },
            status=status.HTTP_200_OK,
        )


class TitulBatchItemUpdateView(APIView):
    """1-tap manual student name / answer edit + automatic cohort Rasch recalculation.

    PATCH /api/v1/tests/scan-omr/batch/<batch_id>/item/<item_index>/
    """

    permission_classes = [permissions.IsAuthenticated, RequiresTitulPermission]
    parser_classes = [JSONParser]

    def patch(self, request: Request, batch_id: str, item_index: int) -> Response:
        from apps.tests.titul_omr import update_titul_batch_submission

        if not _is_teacher_or_admin(request.user):
            return Response({"ok": False, "error": "Ruxsat yo'q."}, status=status.HTTP_403_FORBIDDEN)

        try:
            state = update_titul_batch_submission(
                batch_id=batch_id,
                owner_user_id=request.user.id,
                item_index=item_index,
                student_name=request.data.get("student_name"),
                answers=request.data.get("answers") if isinstance(request.data.get("answers"), dict) else None,
                variant=request.data.get("variant"),
                is_admin=_is_platform_admin(request.user),
            )
        except KeyError as exc:
            return Response({"ok": False, "error": str(exc)}, status=status.HTTP_404_NOT_FOUND)
        except PermissionError as exc:
            return Response({"ok": False, "error": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except IndexError as exc:
            return Response({"ok": False, "error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "ok": True,
                "batch_id": state["batch_id"],
                "scored": state["scored"],
            },
            status=status.HTTP_200_OK,
        )


class TitulBatchReportView(APIView):
    """Download 2-Page Uzbek PDF or Hardened 2-Sheet Excel report for an owned Titul batch.

    GET /api/v1/tests/scan-omr/batch/<batch_id>/report/<fmt>/  (fmt = pdf | xlsx)
    """

    permission_classes = [permissions.IsAuthenticated, RequiresTitulPermission]

    def get(self, request: Request, batch_id: str, fmt: str) -> Response:
        from django.http import HttpResponse
        from django.utils import timezone

        from apps.tests.titul_omr import load_titul_batch_state
        from apps.tests.titul_rasch import MODE_MILLIY_45
        from apps.tests.titul_reports import (
            generate_titul_excel_report,
            generate_titul_pdf_report,
        )

        if not _is_teacher_or_admin(request.user):
            return Response({"ok": False, "error": "Ruxsat yo'q."}, status=status.HTTP_403_FORBIDDEN)

        state = load_titul_batch_state(batch_id)
        if state is None:
            return Response({"ok": False, "error": "Titul hisoboti topilmadi."}, status=status.HTTP_404_NOT_FOUND)
        if not _is_platform_admin(request.user) and int(state.get("owner_user_id") or -1) != int(request.user.id):
            return Response({"ok": False, "error": "Bu hisobot sizga tegishli emas."}, status=status.HTTP_403_FORBIDDEN)

        scored = state.get("scored") or {}
        mode = state.get("mode", MODE_MILLIY_45)
        subject = str(state.get("subject") or "uzbek").upper()
        title = f"GRAND EDUCATION — TITUL VARAQ HISOBOTI ({subject})"
        subtitle = (
            f"Rejim: {'1PL Rasch (Milliy Sertifikat)' if mode == MODE_MILLIY_45 else '100% DTM'}  |  "
            f"O'quvchilar: {scored.get('cohort_size', 0)} nafar  |  "
            f"Sana: {timezone.localtime(timezone.now()).strftime('%d.%m.%Y %H:%M')}"
        )
        score_field = "rasch_score" if mode == MODE_MILLIY_45 else "percentage"
        score_label = "Rasch ball (T)" if mode == MODE_MILLIY_45 else "DTM ball (%)"

        fmt_low = (fmt or "").strip().lower()
        if fmt_low == "pdf":
            pdf_bytes = generate_titul_pdf_report(
                title=title,
                subtitle=subtitle,
                results=scored.get("results") or [],
                item_stats=scored.get("item_stats") or [],
                score_label=score_label,
                score_field=score_field,
            )
            resp = HttpResponse(pdf_bytes, content_type="application/pdf")
            resp["Content-Disposition"] = f'attachment; filename="Titul_{batch_id}_hisobot.pdf"'
            return resp

        if fmt_low == "xlsx":
            xlsx_bytes = generate_titul_excel_report(
                title=title,
                subtitle=subtitle,
                results=scored.get("results") or [],
                item_stats=scored.get("item_stats") or [],
                previous_scores_by_name=state.get("previous_scores_by_name") or {},
                score_field=score_field,
            )
            resp = HttpResponse(
                xlsx_bytes,
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            resp["Content-Disposition"] = f'attachment; filename="Titul_{batch_id}_hisobot.xlsx"'
            return resp

        return Response({"ok": False, "error": "Format faqat pdf yoki xlsx bo'lishi kerak."}, status=status.HTTP_400_BAD_REQUEST)

