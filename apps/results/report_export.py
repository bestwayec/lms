"""Teacher PDF & Excel (.xlsx) Exam Result Report Generator & @grandec_uz_bot Delivery.

Guarantees:
- ZERO synthetic `.tma` emails, phone numbers, or private PII in Excel/PDF outputs.
- Strict spreadsheet formula-injection sanitization on every string cell (`=`, `+`, `-`, `@`, tab, CR).
- Full UTF-8 Uzbek/Cyrillic glyph rendering in PDF via DejaVuSans TrueType fonts.
- Safe temp-file cleanup (`os.unlink` in `finally:`) and `sanitize_bot_error` token redaction
  on Telegram `@grandec_uz_bot` document dispatches.
"""

from __future__ import annotations

import io
import logging
import math
import os
import re
import tempfile
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import openpyxl
from django.utils import timezone
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from apps.core.spreadsheet import safe_cell
from apps.results.models import Result
from apps.results.services.pdf_service import ensure_unicode_fonts
from apps.tests.models import Choice, StudentAnswer, Test, TestAttempt
from apps.tests.national_mock import format_date_dmy, safe_public_display_name

logger = logging.getLogger(__name__)

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_SYNTHETIC_EMAIL_RE = re.compile(r"(?:@|\btg_\d+|\.tma\b)", re.IGNORECASE)
_GRADE_ORDER = ("A+", "A", "B+", "B", "C+", "C")
_FINISHED_STATUSES = (
    TestAttempt.Status.COMPLETED,
    TestAttempt.Status.PENDING_GRADING,
    TestAttempt.Status.TIMEOUT,
)
_ESSAY_QTYPES = frozenset({"essay", "written", "ESSAY", "WRITTEN"})


def sanitize_excel_value(value: Any) -> Any:
    """Sanitize cell value against Excel/Calc formula injection and synthetic email leaks."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value if math.isfinite(float(value)) else 0
    raw = "" if value is None else str(value)
    if _SYNTHETIC_EMAIL_RE.search(raw):
        raw = "—"
    cleaned = safe_cell(raw)
    if isinstance(cleaned, str):
        stripped = cleaned.lstrip(" ")
        if stripped and stripped[0] in _FORMULA_PREFIXES and not cleaned.startswith("'"):
            cleaned = "'" + cleaned
    return cleaned


def safe_download_filename(prefix: str, test_id: int, ext: str) -> str:
    clean_prefix = re.sub(r"[^A-Za-z0-9_-]+", "_", prefix).strip("_") or "grandec_report"
    clean_ext = ext.lstrip(".").lower()
    return f"{clean_prefix}_{int(test_id)}.{clean_ext}"


def _resolve_teacher_name(test: Test, *, group: Any = None, session: Any = None) -> str:
    candidates = [
        getattr(test, "assigned_teacher", None),
        getattr(session, "host_teacher", None) if session is not None else None,
        getattr(group, "teacher", None) if group is not None else None,
        getattr(test, "created_by", None),
        getattr(getattr(test, "course", None), "teacher", None),
    ]
    for person in candidates:
        if person is not None:
            return safe_public_display_name(person)
    return "—"


def collect_teacher_exam_report_data(
    test: Test,
    *,
    group: Any = None,
    session: Any = None,
    lang: str = "uz",
) -> dict[str, Any]:
    """Assemble ranked cohort rows + per-question item matrix (including a/b dual open items)."""
    from apps.exam_ecosystem.models import LivePinParticipant
    from apps.tests.group_rasch_service import _evaluate_attempt_item_vector, _extract_scorable_items

    objective_questions = [
        q
        for q in test.questions.prefetch_related("choices").order_by("position", "id")
        if (q.question_type or "") not in _ESSAY_QTYPES
    ]
    obj_qids = {q.pk for q in objective_questions}
    all_items = _extract_scorable_items(test)
    items = [it for it in all_items if it.question_id in obj_qids]
    item_keys = [it.key for it in items]
    total_items = len(items)

    has_essay = bool(
        getattr(test, "linked_essay_topic_id", None)
        or test.questions.filter(question_type__in=list(_ESSAY_QTYPES)).exists()
    )

    correct_choice_ids_by_qid: dict[int, set[int]] = {}
    for qid, cid in Choice.objects.filter(
        question__test=test,
        question_id__in=obj_qids,
        is_correct=True,
    ).values_list("question_id", "id"):
        correct_choice_ids_by_qid.setdefault(qid, set()).add(cid)

    # Determine target attempts (scoped strictly by session, group, or test)
    attempts_qs = (
        TestAttempt.objects.filter(
            test=test,
            status__in=_FINISHED_STATUSES,
            is_preview=False,
            voided_at__isnull=True,
        )
        .select_related("student")
        .prefetch_related("answers__selected_choices")
        .order_by("student_id", "-completed_at", "-id")
    )
    if session is not None:
        part_attempt_ids = list(
            LivePinParticipant.objects.filter(session=session, attempt_id__isnull=False)
            .exclude(status=LivePinParticipant.Status.KICKED)
            .values_list("attempt_id", flat=True)
        )
        attempts_qs = attempts_qs.filter(pk__in=part_attempt_ids)
        if group is None and getattr(session, "group", None) is not None:
            group = session.group
    elif group is not None:
        student_ids = list(group.students.values_list("id", flat=True))
        attempts_qs = attempts_qs.filter(student_id__in=student_ids)

    latest_by_student: dict[int, TestAttempt] = {}
    for att in attempts_qs:
        if att.student_id not in latest_by_student:
            latest_by_student[att.student_id] = att

    attempt_ids = [att.pk for att in latest_by_student.values()]
    results_by_attempt = {
        r.attempt_id: r for r in Result.all_objects.filter(attempt_id__in=attempt_ids)
    }

    # Optional pre-calibrated summary rows from session for exact combined/essay alignment
    session_board_by_uid: dict[int, dict[str, Any]] = {}
    if session is not None and isinstance(session.calibration_summary_json, dict):
        for entry in session.calibration_summary_json.get("leaderboard") or []:
            uid = entry.get("user_id")
            if uid is not None:
                session_board_by_uid[int(uid)] = entry

    grade_distribution: dict[str, int] = {g: 0 for g in _GRADE_ORDER}
    rows: list[dict[str, Any]] = []

    for sid, att in latest_by_student.items():
        res = results_by_attempt.get(att.pk)
        ans_map = {a.question_id: a for a in att.answers.all()}
        vec, missed, _picked = _evaluate_attempt_item_vector(items, ans_map, correct_choice_ids_by_qid)
        correct_count = sum(1 for k in item_keys if vec.get(k))
        accuracy_pct = round((correct_count / total_items) * 100.0, 1) if total_items > 0 else float(att.percentage or 0.0)

        sb = session_board_by_uid.get(sid, {})
        essay_score: float | None = sb.get("essay_score")
        essay_status = str(sb.get("essay_status") or "none")
        if essay_score is None and res is not None and res.writing_score and float(res.writing_score) > 0:
            essay_score = round(float(res.writing_score), 2)
            essay_status = "graded"
        elif essay_status == "none" and has_essay:
            essay_ans = next(
                (a for a in ans_map.values() if getattr(a, "written_text", "").strip()),
                None,
            )
            if essay_ans is not None:
                fb = essay_ans.ai_feedback if isinstance(essay_ans.ai_feedback, dict) else {}
                if fb.get("total_score") is not None:
                    essay_score = round(float(fb["total_score"]), 2)
                    essay_status = "graded"
                else:
                    essay_status = "pending_regrade"

        rasch_val = sb.get("combined_score")
        if rasch_val is None:
            rasch_val = sb.get("rasch_score")
        if rasch_val is None and res is not None and res.rasch_score and float(res.rasch_score) > 0:
            rasch_val = round(float(res.rasch_score), 2)
        elif rasch_val is None and att.rasch_score and float(att.rasch_score) > 0:
            rasch_val = round(float(att.rasch_score), 2)
        elif rasch_val is None:
            rasch_val = round(accuracy_pct * 0.75, 2)

        grade = str(
            sb.get("rasch_grade")
            or sb.get("grade_label")
            or (res.rasch_grade if res is not None else "")
            or att.rasch_grade
            or ""
        ).strip()
        if not grade:
            from apps.exam_ecosystem.rasch_pcm import GRADE_CUTOFFS

            grade = "NO_CERT"
            for cutoff, lbl in GRADE_CUTOFFS:
                if float(rasch_val) >= cutoff:
                    grade = lbl
                    break

        if grade in grade_distribution:
            grade_distribution[grade] += 1

        trust_score = int(sb.get("trust_score") if sb.get("trust_score") is not None else (getattr(att, "integrity_score", 100) or 100))
        student_name = safe_public_display_name(att.student)

        rows.append(
            {
                "rank": 0,
                "student_id": sid,
                "student_name": student_name,
                "correct_count": correct_count,
                "total_questions": total_items,
                "accuracy_pct": accuracy_pct,
                "essay_score": essay_score,
                "essay_status": essay_status,
                "rasch_score": round(float(rasch_val), 2),
                "rasch_grade": grade,
                "trust_score": trust_score,
                "missed_questions": missed,
                "item_results": {k: (1 if vec.get(k) else 0) for k in item_keys},
            }
        )

    rows.sort(
        key=lambda r: (
            -(r["rasch_score"] or 0.0),
            -r["correct_count"],
            -r["trust_score"],
            r["student_name"].lower(),
        )
    )
    for idx, row in enumerate(rows, start=1):
        row["rank"] = idx

    return {
        "test_id": test.pk,
        "exam_title": test.title,
        "subject": getattr(test, "subject", "uzbek") or "uzbek",
        "teacher_name": _resolve_teacher_name(test, group=group, session=session),
        "group_name": group.name if group is not None else "",
        "session_pin": session.pin_code if session is not None else "",
        "date_dmy": format_date_dmy(timezone.now()),
        "has_essay": has_essay,
        "item_keys": item_keys,
        "total_items": total_items,
        "participant_count": len(rows),
        "grade_distribution": grade_distribution,
        "rows": rows,
        "lang": lang if lang in ("uz", "ru", "en") else "uz",
    }


def generate_teacher_exam_xlsx(report: dict[str, Any], *, lang: str = "uz") -> bytes:
    """Generate 2-sheet formula-injection-safe `.xlsx` report (Leaderboard + Savollar kesimida)."""
    active_lang = lang if lang in ("uz", "ru", "en") else report.get("lang", "uz")
    has_essay = bool(report.get("has_essay"))
    item_keys: list[str] = list(report.get("item_keys") or [])
    rows: list[dict[str, Any]] = list(report.get("rows") or [])

    labels = {
        "uz": {
            "sheet1": "Leaderboard",
            "sheet2": "Savollar kesimida",
            "exam": "Imtihon",
            "teacher": "Ustoz",
            "group": "Guruh",
            "date": "Sana",
            "rank": "O'rin",
            "student": "O'quvchi F.I.Sh.",
            "correct": "To'g'ri",
            "accuracy": "Aniqlik %",
            "essay": "Esse bali",
            "rasch": "Rasch ball",
            "grade": "Daraja",
            "trust": "Ishonch %",
            "missed": "Xato savollar",
            "essay_status": "Esse holati",
        },
        "ru": {
            "sheet1": "Leaderboard",
            "sheet2": "По вопросам",
            "exam": "Экзамен",
            "teacher": "Преподаватель",
            "group": "Группа",
            "date": "Дата",
            "rank": "Место",
            "student": "ФИО ученика",
            "correct": "Верно",
            "accuracy": "Точность %",
            "essay": "Балл эссе",
            "rasch": "Балл Rasch",
            "grade": "Уровень",
            "trust": "Доверие %",
            "missed": "Ошибки",
            "essay_status": "Статус эссе",
        },
        "en": {
            "sheet1": "Leaderboard",
            "sheet2": "Per-Question Matrix",
            "exam": "Exam",
            "teacher": "Teacher",
            "group": "Group",
            "date": "Date",
            "rank": "Rank",
            "student": "Student Name",
            "correct": "Correct",
            "accuracy": "Accuracy %",
            "essay": "Essay Score",
            "rasch": "Rasch Score",
            "grade": "Grade",
            "trust": "Trust %",
            "missed": "Incorrect Questions",
            "essay_status": "Essay Status",
        },
    }[active_lang]

    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    meta_font = Font(bold=True)

    # Sheet 1: Leaderboard
    ws1 = wb.active
    ws1.title = labels["sheet1"]
    meta_rows = [
        (labels["exam"], report.get("exam_title") or ""),
        (labels["teacher"], report.get("teacher_name") or "—"),
        (labels["group"], report.get("group_name") or "—"),
        (labels["date"], report.get("date_dmy") or format_date_dmy(timezone.now())),
    ]
    for r_idx, (k, v) in enumerate(meta_rows, start=1):
        ws1.cell(row=r_idx, column=1, value=sanitize_excel_value(k)).font = meta_font
        ws1.cell(row=r_idx, column=2, value=sanitize_excel_value(v))

    ws1.append([])  # Row 5 spacer
    h1 = [
        labels["rank"],
        labels["student"],
        labels["correct"],
        labels["accuracy"],
    ]
    if has_essay:
        h1.append(labels["essay"])
    h1.extend([labels["rasch"], labels["grade"], labels["trust"], labels["missed"]])
    ws1.append([sanitize_excel_value(h) for h in h1])
    header_row_idx = ws1.max_row
    for col_idx in range(1, len(h1) + 1):
        cell = ws1.cell(row=header_row_idx, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row in rows:
        vals: list[Any] = [
            sanitize_excel_value(row["rank"]),
            sanitize_excel_value(row["student_name"]),
            sanitize_excel_value(f"{row['correct_count']}/{row['total_questions']}"),
            sanitize_excel_value(row["accuracy_pct"]),
        ]
        if has_essay:
            vals.append(sanitize_excel_value(row["essay_score"] if row["essay_score"] is not None else "—"))
        vals.extend(
            [
                sanitize_excel_value(row["rasch_score"]),
                sanitize_excel_value(row["rasch_grade"]),
                sanitize_excel_value(row["trust_score"]),
                sanitize_excel_value(", ".join(row["missed_questions"])),
            ]
        )
        ws1.append(vals)

    # Sheet 2: Per-Question Matrix (1..44 including a/b sub-items + Essay status)
    ws2 = wb.create_sheet(labels["sheet2"])
    h2 = [labels["rank"], labels["student"], *item_keys]
    if has_essay:
        h2.append(labels["essay_status"])
    ws2.append([sanitize_excel_value(h) for h in h2])
    for col_idx in range(1, len(h2) + 1):
        cell = ws2.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for row in rows:
        item_cells = [row["item_results"].get(k, 0) for k in item_keys]
        row_vals: list[Any] = [
            sanitize_excel_value(row["rank"]),
            sanitize_excel_value(row["student_name"]),
            *item_cells,
        ]
        if has_essay:
            row_vals.append(sanitize_excel_value(row["essay_status"]))
        ws2.append(row_vals)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def generate_teacher_exam_pdf(report: dict[str, Any], *, lang: str = "uz") -> bytes:
    """Generate clean UTF-8 (DejaVuSans) A4 landscape PDF cohort leaderboard report."""
    active_lang = lang if lang in ("uz", "ru", "en") else report.get("lang", "uz")
    font_regular, font_bold = ensure_unicode_fonts()
    has_essay = bool(report.get("has_essay"))
    rows: list[dict[str, Any]] = list(report.get("rows") or [])
    dist: dict[str, int] = dict(report.get("grade_distribution") or {})

    tr = {
        "uz": {
            "subtitle": "IMTIHON NATIJALARI VA RASCH HISOBOTI",
            "exam": "Imtihon",
            "teacher": "Ustoz",
            "group": "Guruh",
            "date": "Sana",
            "participants": "Ishtirokchilar",
            "rank": "№",
            "student": "O'quvchi F.I.Sh.",
            "correct": "To'g'ri",
            "accuracy": "Aniqlik",
            "essay": "Esse",
            "rasch": "Rasch",
            "grade": "Daraja",
            "trust": "Ishonch",
        },
        "ru": {
            "subtitle": "ОТЧЁТ ПО РЕЗУЛЬТАТАМ И ШКАЛЕ RASCH",
            "exam": "Экзамен",
            "teacher": "Преподаватель",
            "group": "Группа",
            "date": "Дата",
            "participants": "Участники",
            "rank": "№",
            "student": "ФИО ученика",
            "correct": "Верно",
            "accuracy": "Точность",
            "essay": "Эссе",
            "rasch": "Rasch",
            "grade": "Уровень",
            "trust": "Доверие",
        },
        "en": {
            "subtitle": "EXAMINATION RESULTS & RASCH COHORT REPORT",
            "exam": "Exam",
            "teacher": "Teacher",
            "group": "Group",
            "date": "Date",
            "participants": "Participants",
            "rank": "#",
            "student": "Student Name",
            "correct": "Correct",
            "accuracy": "Accuracy",
            "essay": "Essay",
            "rasch": "Rasch",
            "grade": "Grade",
            "trust": "Trust",
        },
    }[active_lang]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )

    base = getSampleStyleSheet()
    st_title = ParagraphStyle(
        "GrandecRepTitle",
        parent=base["Normal"],
        fontName=font_bold,
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#1e3a8a"),
        alignment=1,
    )
    st_sub = ParagraphStyle(
        "GrandecRepSub",
        parent=base["Normal"],
        fontName=font_regular,
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#475569"),
        alignment=1,
    )
    st_cell = ParagraphStyle(
        "GrandecRepCell",
        parent=base["Normal"],
        fontName=font_regular,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#0f172a"),
    )
    st_cell_c = ParagraphStyle(
        "GrandecRepCellC",
        parent=st_cell,
        alignment=1,
    )
    st_head = ParagraphStyle(
        "GrandecRepHead",
        parent=st_cell,
        fontName=font_bold,
        textColor=colors.white,
        alignment=1,
    )

    story: list[Any] = [
        Paragraph("GRANDEC — GRAND EDUCATION LMS", st_title),
        Spacer(1, 1.5 * mm),
        Paragraph(xml_escape(tr["subtitle"]), st_sub),
        Spacer(1, 3 * mm),
        HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#1e3a8a"), spaceAfter=6),
    ]

    meta_data = [
        [
            Paragraph(f"<b>{xml_escape(tr['exam'])}:</b> {xml_escape(str(report.get('exam_title') or ''))}", st_cell),
            Paragraph(f"<b>{xml_escape(tr['teacher'])}:</b> {xml_escape(str(report.get('teacher_name') or '—'))}", st_cell),
            Paragraph(f"<b>{xml_escape(tr['group'])}:</b> {xml_escape(str(report.get('group_name') or '—'))}", st_cell),
            Paragraph(
                f"<b>{xml_escape(tr['date'])}:</b> {xml_escape(str(report.get('date_dmy') or ''))} · "
                f"<b>{xml_escape(tr['participants'])}:</b> {int(report.get('participant_count') or 0)}",
                st_cell,
            ),
        ]
    ]
    meta_tbl = Table(meta_data, colWidths=[85 * mm, 62 * mm, 58 * mm, 68 * mm])
    meta_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(meta_tbl)
    story.append(Spacer(1, 3.5 * mm))

    # Cohort grade distribution bar (A+, A, B+, B, C+, C)
    dist_row = [
        Paragraph(f"<b>{g}:</b> {int(dist.get(g, 0))}", st_cell_c) for g in _GRADE_ORDER
    ]
    dist_tbl = Table([dist_row], colWidths=[45.5 * mm] * len(_GRADE_ORDER))
    dist_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#eef2ff")),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#c7d2fe")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#c7d2fe")),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(dist_tbl)
    story.append(Spacer(1, 4.5 * mm))

    # Ranked leaderboard table
    header_cells = [
        Paragraph(xml_escape(tr["rank"]), st_head),
        Paragraph(xml_escape(tr["student"]), st_head),
        Paragraph(xml_escape(tr["correct"]), st_head),
        Paragraph(xml_escape(tr["accuracy"]), st_head),
    ]
    if has_essay:
        header_cells.append(Paragraph(xml_escape(tr["essay"]), st_head))
    header_cells.extend(
        [
            Paragraph(xml_escape(tr["rasch"]), st_head),
            Paragraph(xml_escape(tr["grade"]), st_head),
            Paragraph(xml_escape(tr["trust"]), st_head),
        ]
    )

    table_rows: list[list[Any]] = [header_cells]
    for row in rows:
        cells = [
            Paragraph(str(row["rank"]), st_cell_c),
            Paragraph(xml_escape(str(row["student_name"])), st_cell),
            Paragraph(f"{row['correct_count']}/{row['total_questions']}", st_cell_c),
            Paragraph(f"{row['accuracy_pct']:.1f}%", st_cell_c),
        ]
        if has_essay:
            essay_lbl = f"{row['essay_score']:.1f}" if row["essay_score"] is not None else "—"
            cells.append(Paragraph(essay_lbl, st_cell_c))
        cells.extend(
            [
                Paragraph(f"{row['rasch_score']:.2f}", st_cell_c),
                Paragraph(f"<b>{xml_escape(str(row['rasch_grade']))}</b>", st_cell_c),
                Paragraph(f"{int(row['trust_score'])}%", st_cell_c),
            ]
        )
        table_rows.append(cells)

    if has_essay:
        col_widths = [14 * mm, 96 * mm, 26 * mm, 26 * mm, 26 * mm, 30 * mm, 27 * mm, 28 * mm]
    else:
        col_widths = [14 * mm, 114 * mm, 28 * mm, 28 * mm, 32 * mm, 28 * mm, 29 * mm]

    lb_tbl = Table(table_rows, colWidths=col_widths, repeatRows=1)
    lb_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(lb_tbl)
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def send_teacher_exam_report_telegram(
    test: Test,
    *,
    recipient_user: Any,
    fmt: str = "both",
    group: Any = None,
    session: Any = None,
    lang: str = "uz",
    dedup_key: str = "",
) -> dict[str, Any]:
    """Generate PDF and/or Excel report(s) and dispatch via @grandec_uz_bot to teacher's Telegram."""
    from apps.notifications.management.commands.run_bot import sanitize_bot_error
    from apps.notifications.services.telegram_service import TelegramService

    chat_id = getattr(recipient_user, "telegram_chat_id", None) or getattr(recipient_user, "telegram_id", None)
    if not chat_id:
        return {
            "sent": False,
            "code": "NO_TELEGRAM_LINKED",
            "message": "Ustozning Telegram hisobi ulanmagan (@grandec_uz_bot orqali ulang).",
            "files": [],
        }

    report = collect_teacher_exam_report_data(test, group=group, session=session, lang=lang)
    clean_fmt = (fmt or "both").strip().lower()
    if clean_fmt not in ("both", "pdf", "xlsx"):
        clean_fmt = "both"

    targets: list[tuple[str, str, bytes]] = []
    if clean_fmt in ("both", "pdf"):
        targets.append(("pdf", safe_download_filename("grandec_report", test.pk, "pdf"), generate_teacher_exam_pdf(report, lang=lang)))
    if clean_fmt in ("both", "xlsx"):
        targets.append(("xlsx", safe_download_filename("grandec_report", test.pk, "xlsx"), generate_teacher_exam_xlsx(report, lang=lang)))

    caption_base = (
        f"<b>{xml_escape(report['exam_title'])}</b>\n"
        f"Ustoz: {xml_escape(report['teacher_name'])}\n"
        + (f"Guruh: {xml_escape(report['group_name'])}\n" if report["group_name"] else "")
        + f"Sana: {report['date_dmy']} · Ishtirokchilar: {report['participant_count']}"
    )

    dispatched: list[dict[str, Any]] = []
    all_ok = True
    last_error = ""

    for kind, fname, payload_bytes in targets:
        fd, tmp_path = tempfile.mkstemp(prefix=f"grandec-teacher-{kind}-", suffix=f".{kind}")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload_bytes)
            part_dedup = f"{dedup_key}:{kind}" if dedup_key else ""
            res = TelegramService._send_document(
                chat_id=int(chat_id),
                file_path=tmp_path,
                caption=caption_base,
                recipient=recipient_user,
                parse_mode="HTML",
                dedup_key=part_dedup,
                filename=fname,
            )
            ok = bool(res.get("success"))
            if not ok:
                all_ok = False
                last_error = sanitize_bot_error(str(res.get("error") or "telegram_send_failed"))
            dispatched.append(
                {
                    "format": kind,
                    "filename": fname,
                    "success": ok,
                    "deduplicated": bool(res.get("deduplicated")),
                    "error": sanitize_bot_error(str(res.get("error"))) if res.get("error") else None,
                }
            )
        except Exception as exc:
            all_ok = False
            safe_err = sanitize_bot_error(exc)
            last_error = safe_err
            dispatched.append(
                {
                    "format": kind,
                    "filename": fname,
                    "success": False,
                    "deduplicated": False,
                    "error": safe_err,
                }
            )
        finally:
            try:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            except OSError:
                pass

    return {
        "sent": all_ok,
        "code": "SENT" if all_ok else "DELIVERY_FAILED",
        "message": (
            "Hisobot Telegramga (@grandec_uz_bot) muvaffaqiyatli yuborildi."
            if all_ok
            else f"Telegramga yuborishda xatolik: {last_error}"
        ),
        "files": dispatched,
    }
