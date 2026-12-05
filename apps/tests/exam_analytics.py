"""Teacher exam analytics 3.0 for a test the teacher owns.

Builds on ``studio_service.item_analysis`` (per-question accuracy, distribution,
topics, correctness matrix) and adds: assignment status per student, answer
option distributions, the most frequently missed questions, a per-student
drill-down with the student's answer and the key, and CSV / XLSX / PDF exports.

Only real, non-voided attempts count. Each student's latest attempt is used.
Callers must resolve ``test`` through the teacher's own tests and ``group``
through the teacher's groups, which keeps ownership and center isolation.
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from typing import Any

from django.db.models import Exists, OuterRef

from apps.tests.models import GapResponse, MatchingResponse, Question, StudentAnswer, Test, TestAttempt
from apps.tests.question_review import LETTERS
from apps.tests.rash_calibration import question_rash_label

STATUS_ORDER = ("completed", "pending_grading", "expired", "in_progress", "not_started")


def _assigned_students(test: Test, group=None, teacher=None):
    from apps.accounts.models import User
    from apps.courses.models import Homework

    managed_rash = hasattr(test, "rash_package")
    if group is not None and not managed_rash:
        return list(group.students.order_by("first_name", "last_name", "email"))
    ids: set[int] = set()
    assignments = Homework.objects.filter(test=test).exclude(status="cancelled").select_related("group")
    if managed_rash and group is not None:
        assignments = assignments.filter(group=group)
    if managed_rash and teacher is not None:
        from django.db.models import Q

        assignments = assignments.filter(Q(group__teacher=teacher) | Q(group__isnull=True, created_by=teacher))
    for hw in assignments:
        if hw.group_id:
            ids.update(hw.group.students.values_list("id", flat=True))
        if hw.student_id:
            ids.add(hw.student_id)
    if not managed_rash:
        ids.update(TestAttempt.objects.filter(test=test, is_preview=False).values_list("student_id", flat=True))
    return list(User.objects.filter(pk__in=ids).order_by("first_name", "last_name", "email"))


def _latest_attempts(test: Test, student_ids, group=None, teacher=None) -> dict[int, TestAttempt]:
    latest: dict[int, TestAttempt] = {}
    attempts = TestAttempt.objects.filter(
        test=test, is_preview=False, voided_at__isnull=True, student_id__in=student_ids,
    ).exclude(status=TestAttempt.Status.CANCELLED).order_by("student_id", "-started_at", "-pk")
    if hasattr(test, "rash_package"):
        from apps.tests.rash_policy import assigned_teacher_q

        if teacher is not None:
            attempts = attempts.filter(assigned_teacher_q(teacher))
        if group is not None:
            attempts = attempts.filter(classroom_assignment__group=group)
    for attempt in attempts:
        latest.setdefault(attempt.student_id, attempt)
    return latest


def _state(attempt: TestAttempt | None) -> str:
    if attempt is None:
        return "not_started"
    return {
        TestAttempt.Status.COMPLETED: "completed",
        TestAttempt.Status.TIMEOUT: "expired",
        TestAttempt.Status.PENDING_GRADING: "pending_grading",
        TestAttempt.Status.IN_PROGRESS: "in_progress",
    }.get(attempt.status, "not_started")


def completion(test: Test, group=None, teacher=None) -> dict[str, Any]:
    students = _assigned_students(test, group, teacher)
    latest = _latest_attempts(test, [s.pk for s in students], group, teacher)
    rows = []
    for student in students:
        attempt = latest.get(student.pk)
        state = _state(attempt)
        rows.append({
            "student_id": student.pk,
            "student": student.get_full_name() or student.email,
            "state": state,
            "attempt_id": attempt.pk if attempt else None,
            "percentage": float(attempt.percentage) if attempt and state in ("completed", "expired") else None,
            "started_at": attempt.started_at if attempt else None,
            "completed_at": attempt.completed_at if attempt else None,
        })
    counts = Counter(r["state"] for r in rows)
    return {"students": rows, "counts": {k: counts.get(k, 0) for k in STATUS_ORDER}, "total": len(rows)}


def _finished(latest: dict[int, TestAttempt]) -> list[TestAttempt]:
    return [a for a in latest.values() if a.status in (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT,
                                                         TestAttempt.Status.PENDING_GRADING)]


def option_distribution(test: Test, attempts: list[TestAttempt]) -> list[dict[str, Any]]:
    questions = list(test.questions.prefetch_related("choices").order_by("position"))
    picks: dict[int, Counter] = defaultdict(Counter)
    blanks: Counter = Counter()
    answered: set[tuple[int, int]] = set()
    for answer in StudentAnswer.objects.filter(attempt__in=attempts).prefetch_related("selected_choices"):
        chosen = list(answer.selected_choices.all())
        if chosen:
            answered.add((answer.attempt_id, answer.question_id))
            for choice in chosen:
                picks[answer.question_id][choice.pk] += 1
        elif (answer.text_answer or "").strip():
            answered.add((answer.attempt_id, answer.question_id))
    out = []
    for index, q in enumerate(questions, start=1):
        choices = sorted(q.choices.all(), key=lambda c: (c.position, c.pk))
        if not choices:
            continue
        blanks[q.pk] = sum(1 for a in attempts if (a.pk, q.pk) not in answered)
        out.append({
            "question_id": q.pk,
            "number": (q.config or {}).get("rash_label") or (q.config or {}).get("number") or index,
            "text": q.text[:160],
            "options": [
                {"letter": LETTERS[i] if i < len(LETTERS) else str(i + 1), "text": c.text.strip()[:120],
                 "is_correct": c.is_correct, "count": picks[q.pk].get(c.pk, 0)}
                for i, c in enumerate(choices)
            ],
            "blank": blanks[q.pk],
            "total": len(attempts),
        })
    return out


def most_missed(items: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
    rows = [
        {**item, "missed": item["total"] - item["correct"]}
        for item in items if item.get("total")
    ]
    return sorted(rows, key=lambda r: (-r["missed"], r["number"]))[:limit]


def _answer_text(question: Question, answer: StudentAnswer | None) -> str:
    if answer is None:
        return ""
    chosen = sorted(answer.selected_choices.all(), key=lambda c: (c.position, c.pk))
    if chosen:
        ordered = sorted(question.choices.all(), key=lambda c: (c.position, c.pk))
        letters = {c.pk: LETTERS[i] for i, c in enumerate(ordered) if i < len(LETTERS)}
        return ", ".join(f"{letters.get(c.pk, '?')}) {c.text.strip()}" for c in chosen)
    gaps = [g.response_text for g in answer.gap_responses.all() if g.response_text]
    if gaps:
        return " | ".join(gaps)
    matches = [f"{m.prompt.text} → {m.selected_option.text}" for m in answer.matching_responses.all() if m.selected_option_id]
    if matches:
        return " | ".join(matches)
    return (answer.text_answer or answer.written_text or "").strip()


def _key_text(question: Question) -> str:
    ordered = sorted(question.choices.all(), key=lambda c: (c.position, c.pk))
    correct = [f"{LETTERS[i]}) {c.text.strip()}" for i, c in enumerate(ordered) if c.is_correct and i < len(LETTERS)]
    if correct:
        return ", ".join(correct)
    if question.correct_text:
        return question.correct_text.replace("|", " / ")
    pairs = [f"{prompt.text} → {pair.correct_option.text}" for prompt in question.matching_prompts.all()
             if (pair := getattr(prompt, "correct_pair", None))]
    if pairs:
        return " | ".join(pairs)
    return " / ".join(b.answer_text for b in question.gap_blanks.all() if b.answer_text)


def student_review(test: Test, attempt: TestAttempt) -> dict[str, Any]:
    """Every question with the student's answer and the key (teacher view)."""
    from apps.tests.rash_policy import package_for
    from apps.tests.rash_results import assessment_payload

    pkg = package_for(test)
    result = getattr(attempt, "result", None)
    latest_rev = result.rash_revisions.select_related("calibration").first() if result and pkg else None
    difficulties = (latest_rev.calibration.difficulties or {}) if latest_rev and latest_rev.calibration_id else {}

    answers = {
        a.question_id: a
        for a in StudentAnswer.objects.filter(attempt=attempt).prefetch_related(
            "selected_choices", "gap_responses", "matching_responses__prompt", "matching_responses__selected_option",
        )
    }
    rows = []
    questions = (
        test.questions.prefetch_related("choices", "gap_blanks", "matching_prompts__correct_pair__correct_option")
        .select_related("section", "reading_passage")
        .order_by("position")
    )
    for index, q in enumerate(questions, start=1):
        answer = answers.get(q.pk)
        given = _answer_text(q, answer)
        if q.question_type in ("written", "SPEAKING_PROMPT"):
            state = "written" if given else "unanswered"
        elif not given:
            state = "unanswered"
        else:
            state = "correct" if answer and answer.is_correct else "incorrect"
        cfg = q.config or {}
        label = question_rash_label(q)
        category = attempt.rash_objective_categories.get(label)
        award = attempt.objective_awards.get(str(q.pk))
        if category and 0 < category[0] < category[1]:
            state = "partial_multipart"
        feedback = answer.ai_feedback if answer else ""
        if isinstance(feedback, dict):
            feedback = feedback.get("full_explanation") or ""
        rows.append({
            "question_id": q.pk,
            "number": cfg.get("rash_label") or cfg.get("number") or index,
            "text": q.text[:500],
            "section": q.section.name if q.section_id else "",
            "topic": cfg.get("topic", ""),
            "passage_title": q.reading_passage.title if q.reading_passage_id else "",
            "passage_ref": q.reading_passage.stimulus_ref if q.reading_passage_id else "",
            "fragment": cfg.get("rash_fragment", ""),
            "points": q.points,
            "awarded_points": award[0] if award else None,
            "maximum_points": award[1] if award else None,
            "grading_contribution": float(difficulties[label]) if label in difficulties and not isinstance(difficulties[label], list) else q.points,
            "earned_steps": category[0] if category else None,
            "maximum_steps": category[1] if category else None,
            "state": state,
            "answer": given[:500],
            "key": _key_text(q)[:500],
            "teacher_feedback": feedback[:500] if isinstance(feedback, str) else "",
            "explanation": (q.explanation or "")[:1000],
        })
    counts = Counter(r["state"] for r in rows)
    return {
        "attempt_id": attempt.pk,
        "student": attempt.student.get_full_name() or attempt.student.email,
        "status": attempt.status,
        "percentage": float(attempt.percentage) if attempt.status != TestAttempt.Status.PENDING_GRADING else None,
        "teacher_comment": (attempt.teacher_comment or "")[:500],
        "section_scores": attempt.section_scores,
        "rash_assessment": assessment_payload(latest_rev),
        "counts": {
            **{k: counts.get(k, 0) for k in ("correct", "incorrect", "unanswered", "written")},
            **({"partial_multipart": counts.get("partial_multipart", 0)} if attempt.rash_objective_categories else {}),
        },
        "questions": rows,
        "mistakes": [r for r in rows if r["state"] in ("incorrect", "unanswered", "partial_multipart")],
    }


def _rash_group_summary(test: Test, status: dict[str, Any], finished: list[TestAttempt]) -> dict[str, Any]:
    from apps.essays.models import TeacherReview
    from apps.results.models import Result
    from apps.tests.models import ExamWrittenBridge

    total = status["total"]
    participated = sum(1 for s in status["students"] if s["state"] != "not_started")
    completed_n = len(finished)

    attempt_ids = [a.pk for a in finished]
    results = list(
        Result.objects.filter(attempt_id__in=attempt_ids)
        .prefetch_related("rash_revisions")
        .order_by("calculated_at", "pk")
    )
    raw_scores = [int(r.correct_answers or 0) for r in results]
    calibrated_scores: list[float] = []
    band_dist: Counter[str] = Counter()
    by_day: dict[str, list[float]] = defaultdict(list)
    by_attempt_rash: dict[int, dict[str, Any]] = {}

    for r in results:
        rev = r.rash_revisions.first()
        if rev and rev.state == "final" and rev.score is not None:
            sc = float(rev.score)
            calibrated_scores.append(sc)
            band_dist[rev.level or "below_46"] += 1
            by_attempt_rash[r.attempt_id] = {
                "raw": rev.objective_raw,
                "essay_raw": str(rev.essay_raw) if rev.essay_raw is not None else "",
                "calibrated_score": str(rev.score),
                "level": rev.level or "below_46",
            }
        else:
            by_attempt_rash[r.attempt_id] = {
                "raw": rev.objective_raw if rev else r.correct_answers,
                "essay_raw": str(rev.essay_raw) if (rev and rev.essay_raw is not None) else "",
                "calibrated_score": "",
                "level": "",
            }
        if r.calculated_at:
            day_key = r.calculated_at.strftime("%Y-%m-%d")
            by_day[day_key].append(float(r.percentage or 0))

    # Essay criterion averages across reviewed online essays in this scope
    sub_ids = list(
        ExamWrittenBridge.objects.filter(attempt_id__in=attempt_ids, essay_submission__isnull=False)
        .values_list("essay_submission_id", flat=True)
    )
    crit_totals: dict[str, list[float]] = defaultdict(list)
    if sub_ids:
        for rev in TeacherReview.objects.filter(submission_id__in=sub_ids):
            for cid, val in (rev.criteria_scores or {}).items():
                try:
                    crit_totals[str(cid)].append(float(val))
                except (TypeError, ValueError):
                    continue
    essay_criteria = [
        {"criterion": int(cid), "average": round(sum(vals) / len(vals), 2), "count": len(vals)}
        for cid, vals in sorted(crit_totals.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 99)
    ]

    # Attach RASH columns onto completion student rows for UI & exports
    for row in status["students"]:
        aid = row.get("attempt_id")
        if aid and aid in by_attempt_rash:
            row["rash"] = by_attempt_rash[aid]

    return {
        "participation_rate": round(100.0 * participated / total, 1) if total else 0.0,
        "completion_rate": round(100.0 * completed_n / total, 1) if total else 0.0,
        "average_raw_score": round(sum(raw_scores) / len(raw_scores), 2) if raw_scores else None,
        "average_calibrated_score": round(sum(calibrated_scores) / len(calibrated_scores), 2) if calibrated_scores else None,
        "calibrated_count": len(calibrated_scores),
        "grade_distribution": {
            band: band_dist.get(band, 0)
            for band in ("A+", "A", "B+", "B", "C+", "C", "below_46")
        },
        "essay_criterion_averages": essay_criteria,
        "historical_progress": [
            {"date": day, "average_raw_percentage": round(sum(vals) / len(vals), 1), "count": len(vals)}
            for day, vals in sorted(by_day.items())
        ],
    }


def _student_question_matrix(test: Test, status: dict[str, Any], finished: list[TestAttempt]) -> dict[str, Any]:
    """Student-by-question performance matrix supporting correct, incorrect, unanswered, and partial_multipart (40-44 a/b)."""
    questions = list(
        test.questions.exclude(question_type=Question.QuestionType.WRITTEN)
        .select_related("section")
        .order_by("position", "pk")
    )
    # Group questions by logical number (merging 40a + 40b into question 40 for multipart awareness)
    grouped_nums: dict[str, list[Question]] = {}
    num_order: list[str] = []
    for idx, q in enumerate(questions, start=1):
        cfg = q.config or {}
        base_num = str(cfg.get("number") or idx)
        if base_num not in grouped_nums:
            grouped_nums[base_num] = []
            num_order.append(base_num)
        grouped_nums[base_num].append(q)

    attempts = {a.pk: a for a in finished}
    attempt_ids = set(attempts)
    ans_map: dict[tuple[int, int], tuple[bool | None, bool]] = {}
    if attempt_ids:
        answers = StudentAnswer.objects.filter(attempt_id__in=attempt_ids).annotate(
            has_choice=Exists(StudentAnswer.selected_choices.through.objects.filter(studentanswer_id=OuterRef("pk"))),
            has_gap=Exists(GapResponse.objects.filter(answer_id=OuterRef("pk")).exclude(response_text="")),
            has_match=Exists(MatchingResponse.objects.filter(answer_id=OuterRef("pk"), selected_option__isnull=False)),
        )
        for ans in answers:
            has_val = ans.has_choice or ans.has_gap or ans.has_match or bool(ans.text_answer.strip())
            ans_map[(ans.attempt_id, ans.question_id)] = (ans.is_correct, has_val)

    columns = [
        {
            "number": n,
            "is_multipart": len(grouped_nums[n]) > 1,
            "topic": (grouped_nums[n][0].config or {}).get("topic", ""),
            "question_ids": [q.pk for q in grouped_nums[n]],
        }
        for n in num_order
    ]

    rows = []
    support_students = []
    for s in status["students"]:
        aid = s.get("attempt_id")
        if aid not in attempt_ids:
            continue
        categories = attempts[aid].rash_objective_categories
        cells: dict[str, str] = {}
        correct_total = 0
        fields_total = len(questions)
        for n in num_order:
            qs = grouped_nums[n]
            states = []
            for q in qs:
                ok, has_val = ans_map.get((aid, q.pk), (None, False))
                category = categories.get(question_rash_label(q))
                if not has_val:
                    states.append("unanswered")
                elif ok is True:
                    states.append("correct")
                    correct_total += 1
                elif category and 0 < category[0] < category[1]:
                    states.append("partial_multipart")
                else:
                    states.append("incorrect")
            if len(states) == 1:
                cells[n] = states[0]
            else:
                if all(st == "correct" for st in states):
                    cells[n] = "correct"
                elif all(st == "unanswered" for st in states):
                    cells[n] = "unanswered"
                elif any(st in ("correct", "partial_multipart") for st in states):
                    cells[n] = "partial_multipart"
                else:
                    cells[n] = "incorrect"
        pct = round(100.0 * correct_total / fields_total, 1) if fields_total else 0.0
        rows.append({
            "student_id": s["student_id"],
            "student": s["student"],
            "attempt_id": aid,
            "correct": correct_total,
            "total": fields_total,
            "accuracy": pct,
            "rash": s.get("rash"),
            "cells": cells,
        })
        if pct < 60.0:
            support_students.append({
                "student_id": s["student_id"],
                "student": s["student"],
                "attempt_id": aid,
                "accuracy": pct,
                "correct": correct_total,
                "total": fields_total,
            })

    support_students.sort(key=lambda item: item["accuracy"])
    return {
        "columns": columns,
        "rows": rows,
        "students_needing_support": support_students[:25],
    }


def exam_report(test: Test, group=None, *, teacher=None) -> dict[str, Any]:
    from apps.tests.rash_policy import package_for
    from apps.tests.studio_service import item_analysis

    base = item_analysis(test, group=group, teacher=teacher)
    status = completion(test, group, teacher)
    latest = _latest_attempts(test, [r["student_id"] for r in status["students"]], group, teacher)
    finished = _finished(latest)
    base["completion"] = status
    base["options"] = option_distribution(test, finished)
    base["most_missed"] = most_missed(base["items"])
    if package_for(test) is not None:
        base["rash_summary"] = _rash_group_summary(test, status, finished)
    matrix_data = _student_question_matrix(test, status, finished)
    base["student_question_matrix"] = {
        "columns": matrix_data["columns"],
        "rows": matrix_data["rows"],
    }
    base["students_needing_support"] = matrix_data["students_needing_support"]
    return base


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------
def _group_rows(report: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    has_rash = "rash_summary" in report
    if has_rash:
        header = ["Student", "Status", "Raw Objective", "Essay (/24)", "Calibrated Score", "Grade Band", "Started", "Completed"]
        rows = [
            [
                s["student"],
                s["state"],
                (s.get("rash") or {}).get("raw", ""),
                (s.get("rash") or {}).get("essay_raw", ""),
                (s.get("rash") or {}).get("calibrated_score", ""),
                (s.get("rash") or {}).get("level", ""),
                s["started_at"].strftime("%Y-%m-%d %H:%M") if s["started_at"] else "",
                s["completed_at"].strftime("%Y-%m-%d %H:%M") if s["completed_at"] else "",
            ]
            for s in report["completion"]["students"]
        ]
        return header, rows
    header = ["Student", "Status", "Percentage", "Started", "Completed"]
    rows = [
        [s["student"], s["state"], s["percentage"] if s["percentage"] is not None else "",
         s["started_at"].strftime("%Y-%m-%d %H:%M") if s["started_at"] else "",
         s["completed_at"].strftime("%Y-%m-%d %H:%M") if s["completed_at"] else ""]
        for s in report["completion"]["students"]
    ]
    return header, rows


def _student_rows(review: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    header = ["No", "Section", "Topic", "Status", "Student answer", "Correct answer", "Maximum points", "Awarded points"]
    rows = [[q["number"], q["section"], q["topic"], q["state"], q["answer"], q["key"],
             q.get("maximum_points") or q["points"], q.get("awarded_points")]
            for q in review["questions"]]
    return header, rows


def export(kind: str, fmt: str, title: str, data: dict[str, Any]) -> tuple[bytes, str, str]:
    """Return (content, content type, file extension)."""
    from apps.core.spreadsheet import safe_row

    header, rows = _group_rows(data) if kind == "group" else _student_rows(data)
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(header)
        for row in rows:
            writer.writerow(safe_row(row))
        return ("﻿" + buffer.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", "csv"
    if fmt == "xlsx":
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.title = "Report"
        sheet.append(safe_row([title[:200]]))
        sheet.append(header)
        for row in rows:
            sheet.append(safe_row(row))
        if kind == "group":
            items = book.create_sheet("Questions")
            items.append(["No", "Question", "Topic", "Correct", "Answered", "Students", "Accuracy %"])
            for item in data.get("items", []):
                items.append(safe_row([item["number"], item["text"], item["topic"], item["correct"], item["answered"],
                                       item["total"], item["accuracy"] if item["accuracy"] is not None else ""]))
        out = io.BytesIO()
        book.save(out)
        return out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"
    if fmt == "pdf":
        from xml.sax.saxutils import escape as xml_escape

        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
        from apps.results.services.pdf_service import ensure_unicode_fonts

        font_regular, font_bold = ensure_unicode_fonts()
        out = io.BytesIO()
        doc = SimpleDocTemplate(out, pagesize=landscape(A4), title=title[:200])
        styles = getSampleStyleSheet()
        heading = ParagraphStyle("ReportHeading", parent=styles["Heading2"], fontName=font_bold)
        cell = ParagraphStyle("ReportCell", parent=styles["BodyText"], fontName=font_regular, fontSize=8, leading=10)
        head_cell = ParagraphStyle("ReportHeadCell", parent=styles["BodyText"], fontName=font_bold, fontSize=8, leading=10, textColor=colors.white)
        story = [Paragraph(xml_escape(title[:200]), heading), Spacer(1, 8)]
        table_rows = [[Paragraph(xml_escape(str(h)), head_cell) for h in header]] + [
            [Paragraph(xml_escape(str(v)), cell) for v in row] for row in rows
        ]
        table = Table(table_rows, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f3b2d")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ("FONTNAME", (0, 0), (-1, 0), font_bold),
            ("FONTNAME", (0, 1), (-1, -1), font_regular),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(table)
        doc.build(story)
        return out.getvalue(), "application/pdf", "pdf"
    raise ValueError("Unsupported format.")
