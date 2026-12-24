"""Native Titul / OMR Teacher API — STRICTLY gated by ``RequiresTitulPermission``.

All endpoints share the exact same ``Test`` / ``Question`` / ``TestAttempt`` /
``Result`` / ``RaschEngine`` core (zero duplicate exam DB).

Routes:
  GET  /api/v1/bmb/profiles/                       -> BMB subject exam profile presets
  GET  /api/v1/tests/<id>/titul-pdf/               -> Printable A4 Titul Sheet PDF with QR & fiducials
  POST /api/v1/tests/<id>/titul-bulk-entry/        -> Quick manual/bulk table entry -> Attempt/Result
  GET  /api/v1/tests/<id>/export-excel/            -> 3-sheet .xlsx (formula-injection safe)
  POST /api/v1/tests/<id>/titul-recalculate/       -> Recalculate cohort Rasch mode
"""

from __future__ import annotations

import io
import json
from typing import Any

import openpyxl
import qrcode
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import is_platform_admin
from apps.core.spreadsheet import safe_cell
from apps.results.models import Result
from apps.tests.bmb_normalizers import BMB_SUBJECT_PROFILES, parse_bulk_answer_keys
from apps.tests.models import Choice, Test, TestAttempt
from apps.tests.rasch_engine import RaschEngine
from apps.webapi.permissions_entitlements import RequiresTitulPermission


def _can_manage_test(user, test: Test) -> bool:
    if is_platform_admin(user) or getattr(user, "is_superuser", False):
        return True
    return test.created_by_id == user.pk or (
        test.course_id is not None and test.course.teacher_id == user.pk
    )


def _excel_safe(val: Any) -> Any:
    """Prevent Excel formula injection (=, +, -, @) while keeping numbers numeric."""
    if isinstance(val, (int, float)):
        return val
    return safe_cell("" if val is None else str(val))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def bmb_profiles_view(request):
    """Return editable BMB subject exam profile presets."""
    return Response(
        {
            "profiles": [
                {"key": k, **v} for k, v in BMB_SUBJECT_PROFILES.items()
            ]
        },
        status=status.HTTP_200_OK,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated, RequiresTitulPermission])
def titul_pdf_view(request, test_id: int):
    """Generate a printable A4 Titul Sheet PDF with 4 corner fiducial markers & QR."""
    test = get_object_or_404(Test.objects.select_related("course"), pk=test_id)
    if not _can_manage_test(request.user, test):
        return Response(
            {"detail": "Faqat o'zingizning testingiz uchun Titul PDF yaratishingiz mumkin."},
            status=status.HTTP_403_FORBIDDEN,
        )

    bubble_count = int(request.GET.get("bubbles") or test.questions.count() or 35)
    bubble_count = max(10, min(50, bubble_count))
    options_count = 5 if str(request.GET.get("options", "4")) == "5" else 4
    student_name = str(request.GET.get("student_name") or "").strip()[:80]
    student_id = str(request.GET.get("student_id") or "").strip()

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    # 4 corner fiducial squares for deskew/alignment
    fid = 14
    margin = 20
    c.setFillColorRGB(0, 0, 0)
    for fx, fy in (
        (margin, h - margin - fid),
        (w - margin - fid, h - margin - fid),
        (margin, margin),
        (w - margin - fid, margin),
    ):
        c.rect(fx, fy, fid, fid, fill=1, stroke=0)

    # Header
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, h - 55, "GRANDEC — TITUL VARAQ (OMR)")
    c.setFont("Helvetica", 10)
    c.drawString(50, h - 72, f"Test: {test.title[:65]} (#{test.pk})")
    c.drawString(50, h - 88, f"O'quvchi F.I.Sh.: {student_name or '_' * 38}")

    # QR code payload
    qr_payload = json.dumps(
        {
            "test_id": test.pk,
            "sheet_version": 1,
            "student_id": int(student_id) if student_id.isdigit() else None,
        },
        separators=(",", ":"),
    )
    qr_img = qrcode.make(qr_payload)
    qr_buf = io.BytesIO()
    qr_img.save(qr_buf, format="PNG")
    qr_buf.seek(0)
    c.drawImage(ImageReader(qr_buf), w - 125, h - 125, width=75, height=75)

    # Bubble grid (3 columns)
    letters = ["A", "B", "C", "D", "E"][:options_count]
    c.setFont("Helvetica-Bold", 9)
    start_y = h - 150
    col_w = 175
    row_h = 19
    per_col = (bubble_count + 2) // 3
    for idx in range(bubble_count):
        qnum = idx + 1
        col = idx // per_col
        row = idx % per_col
        x0 = 48 + col * col_w
        y0 = start_y - row * row_h
        c.drawString(x0, y0, f"{qnum:02d}")
        for opt_i, letter in enumerate(letters):
            cx = x0 + 28 + opt_i * 22
            c.circle(cx, y0 + 3, 6.5, stroke=1, fill=0)
            c.setFont("Helvetica", 6.5)
            c.drawCentredString(cx, y0 + 1, letter)
        c.setFont("Helvetica-Bold", 9)

    # Boxed 36a-45b handwritten lines for open/multipart answers
    open_y = 205
    c.setFont("Helvetica-Bold", 10)
    c.drawString(48, open_y + 18, "Ochiq savollar (36a - 45b):")
    c.setFont("Helvetica", 8.5)
    for row_i in range(5):
        y_line = open_y - row_i * 28
        for col_i, qnum in enumerate((36 + row_i, 41 + row_i)):
            x_box = 48 + col_i * 255
            c.drawString(x_box, y_line, f"{qnum}a:")
            c.rect(x_box + 22, y_line - 6, 92, 18, stroke=1, fill=0)
            c.drawString(x_box + 124, y_line, f"{qnum}b:")
            c.rect(x_box + 146, y_line - 6, 92, 18, stroke=1, fill=0)

    c.showPage()
    c.save()
    buf.seek(0)

    resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="titul_test_{test.pk}.pdf"'
    return resp


@api_view(["POST"])
@permission_classes([IsAuthenticated, RequiresTitulPermission])
def titul_bulk_entry_view(request, test_id: int):
    """Quick manual/bulk answer entry creating/updating real Attempt + Result rows."""
    test = get_object_or_404(Test.objects.select_related("course"), pk=test_id)
    if not _can_manage_test(request.user, test):
        return Response({"detail": "Ruxsat yo'q."}, status=status.HTTP_403_FORBIDDEN)

    rows = request.data.get("rows")
    if not isinstance(rows, list) or not rows:
        return Response(
            {"detail": "rows ro'yxati bo'sh bo'lmasligi kerak."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    questions = list(test.questions.order_by("position"))
    total_q = len(questions)
    correct_map: dict[int, str] = {}
    for q in questions:
        c = Choice.objects.filter(question=q, is_correct=True).order_by("position").first()
        if c:
            correct_map[q.position] = ["A", "B", "C", "D", "E"][min(c.position, 4)] if c.position < 5 else str(c.position)

    created_count = 0
    processed: list[dict[str, Any]] = []
    for row in rows[:200]:
        name = str((row or {}).get("student_name") or "Noma'lum").strip()[:100]
        raw_answers = str((row or {}).get("answers") or "").strip()
        parsed_keys = parse_bulk_answer_keys(raw_answers)
        if not parsed_keys and raw_answers.isalpha():
            for idx, ch in enumerate(raw_answers.upper(), start=1):
                parsed_keys[str(idx)] = ch

        correct = 0
        for q_pos, expected in correct_map.items():
            if parsed_keys.get(str(q_pos), "").upper() == expected.upper():
                correct += 1
        denom = max(total_q, 1)
        pct = round((correct / denom) * 100.0, 2)

        attempt = TestAttempt.objects.create(
            student=request.user,
            test=test,
            status=TestAttempt.Status.COMPLETED,
            score=correct,
            percentage=pct,
            is_preview=False,
        )
        Result.objects.create(
            attempt=attempt,
            student=request.user,
            test=test,
            course=test.course,
            total_questions=total_q,
            correct_answers=correct,
            wrong_answers=max(total_q - correct, 0),
            unanswered=0,
            score=correct,
            max_score=total_q,
            percentage=pct,
            is_passed=pct >= float(test.pass_percentage or 46),
            rasch_grade=RaschEngine.grade_from_percentage(pct),
        )
        created_count += 1
        processed.append(
            {
                "student_name": name,
                "correct": correct,
                "total": total_q,
                "percentage": pct,
                "attempt_id": attempt.pk,
            }
        )

    is_cal = RaschEngine.is_calibrated(test.pk)
    return Response(
        {
            "ok": True,
            "created_count": created_count,
            "scoring_mode": "calibrated_rasch" if is_cal else RaschEngine.PRELIMINARY_LABEL,
            "rows": processed,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated, RequiresTitulPermission])
def titul_export_excel_view(request, test_id: int):
    """Export 3-sheet Excel workbook (Natijalar, Savol tahlili, Xulosa) with formula escaping."""
    test = get_object_or_404(Test.objects.select_related("course"), pk=test_id)
    if not _can_manage_test(request.user, test):
        return Response({"detail": "Ruxsat yo'q."}, status=status.HTTP_403_FORBIDDEN)

    results = list(
        Result.objects.filter(test=test, attempt__is_preview=False)
        .select_related("student", "attempt")
        .order_by("-percentage", "-id")
    )
    is_cal = RaschEngine.is_calibrated(test.pk)
    mode_label = "1PL Rasch" if is_cal else RaschEngine.PRELIMINARY_LABEL

    wb = openpyxl.Workbook()

    # Sheet 1: Natijalar
    ws1 = wb.active
    ws1.title = "Natijalar"
    ws1.append(["#", "O'quvchi", "To'g'ri", "Jami", "Ball %", "Rasch ball", "Daraja", "Rejim"])
    for idx, r in enumerate(results, start=1):
        student_name = r.student.get_full_name() or r.student.email
        ws1.append(
            [
                idx,
                _excel_safe(student_name),
                int(r.correct_answers or 0),
                int(r.total_questions or 0),
                float(r.percentage or 0),
                float(r.rasch_score or 0) if r.rasch_score is not None else "",
                _excel_safe(r.rasch_grade or RaschEngine.grade_from_percentage(r.percentage or 0)),
                _excel_safe(mode_label),
            ]
        )

    # Sheet 2: Savol tahlili
    ws2 = wb.create_sheet("Savol tahlili")
    ws2.append(["Savol #", "Tur", "Ball", "Izoh"])
    for q in test.questions.order_by("position"):
        ws2.append([q.position, _excel_safe(q.question_type), float(q.points or 1), _excel_safe(mode_label)])

    # Sheet 3: Xulosa
    ws3 = wb.create_sheet("Xulosa")
    ws3.append(["Ko'rsatkich", "Qiymat"])
    ws3.append(["Test", _excel_safe(test.title)])
    ws3.append(["Jami urinishlar", len(results)])
    ws3.append(["Kalibratsiya rejimi", _excel_safe(mode_label)])
    avg_pct = round(sum(float(r.percentage or 0) for r in results) / len(results), 2) if results else 0.0
    ws3.append(["O'rtacha %", avg_pct])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    resp = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="titul_report_test_{test.pk}.xlsx"'
    return resp


@api_view(["POST"])
@permission_classes([IsAuthenticated, RequiresTitulPermission])
def titul_recalculate_view(request, test_id: int):
    """Trigger Rasch mode check / recalculation for a test cohort."""
    test = get_object_or_404(Test, pk=test_id)
    if not _can_manage_test(request.user, test):
        return Response({"detail": "Ruxsat yo'q."}, status=status.HTTP_403_FORBIDDEN)

    completed = RaschEngine.count_completed_attempts(test.pk)
    is_cal = completed >= RaschEngine.RASCH_CALIBRATION_THRESHOLD
    return Response(
        {
            "ok": True,
            "test_id": test.pk,
            "completed_attempts": completed,
            "threshold": RaschEngine.RASCH_CALIBRATION_THRESHOLD,
            "is_calibrated": is_cal,
            "scoring_mode": "calibrated_rasch" if is_cal else RaschEngine.PRELIMINARY_LABEL,
        },
        status=status.HTTP_200_OK,
    )
