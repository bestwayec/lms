"""Large-group exam session & one-click 1PL Rasch calibration service.

Reuses the platform's canonical ``rasch_core.estimate_1pl_jmle`` /
``estimate_1pl_ability`` and ``titul_rasch`` grade cutoffs + Uzbek explanation
helpers. Supports both standard MCQs (1..N) and two-part open questions
(``36a..45b``).
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import openpyxl
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.core.spreadsheet import safe_cell
from apps.courses.models import StudentGroup
from apps.results.models import Result
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt
from apps.tests.rasch_core import estimate_1pl_ability, estimate_1pl_jmle
from apps.tests.titul_rasch import (
    SMALL_COHORT_PRIOR_STRENGTH,
    SMALL_COHORT_THRESHOLD,
    _safe_finite_float,
    build_why_grade_explanation,
    rasch_grade_for_tscore,
)

CALIBRATION_GRADES = ("A+", "A", "B+", "B", "C+", "C", "NC")
FINISHED_STATUSES = (
    TestAttempt.Status.COMPLETED,
    TestAttempt.Status.PENDING_GRADING,
    TestAttempt.Status.TIMEOUT,
)


def can_manage_group(user, group: StudentGroup) -> bool:
    """Strict owner-teacher / platform-admin RBAC for group Rasch actions."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False) or is_platform_admin(user):
        return True
    return group.teacher_id == user.pk


@dataclass(frozen=True)
class ScorableItem:
    key: str
    question_id: int
    position: int
    part: str  # "" | "a" | "b"
    prompt_preview: str
    correct_text: str


def _is_dual_part_question(q: Question) -> bool:
    if (q.question_type or "").lower() == "dual_open_calc":
        return True
    txt = q.text or ""
    if q.position >= 36 and q.position <= 45 and ("a)" in txt and "b)" in txt):
        return True
    return False


def _extract_scorable_items(test: Test) -> list[ScorableItem]:
    """Expand test questions into ordered scorable items (supporting 36a..45b)."""
    questions = list(
        test.questions.prefetch_related("choices").order_by("position", "id")
    )
    items: list[ScorableItem] = []
    for idx, q in enumerate(questions, start=1):
        # Use 1-based position (normalized if question.position is 0-indexed)
        pos = q.position if q.position >= 1 else idx
        if _is_dual_part_question(q):
            expected_a, expected_b = "", ""
            # Try reading expected key from first choice text or question.correct_text split by '|'
            key_choice = next((c for c in q.choices.all() if c.is_correct), None)
            if key_choice and "|" in (key_choice.text or ""):
                parts = key_choice.text.split("|", 1)
                expected_a, expected_b = parts[0].strip(), parts[1].strip()
            elif "|" in (q.correct_text or ""):
                parts = (q.correct_text or "").split("|", 1)
                expected_a, expected_b = parts[0].strip(), parts[1].strip()
            snippet = (q.text or "").replace("\n", " ")[:90]
            items.append(
                ScorableItem(
                    key=f"{pos}a",
                    question_id=q.pk,
                    position=pos,
                    part="a",
                    prompt_preview=f"{pos}a: {snippet}",
                    correct_text=expected_a,
                )
            )
            items.append(
                ScorableItem(
                    key=f"{pos}b",
                    question_id=q.pk,
                    position=pos,
                    part="b",
                    prompt_preview=f"{pos}b: {snippet}",
                    correct_text=expected_b,
                )
            )
        else:
            snippet = (q.text or "").replace("\n", " ")[:90]
            key_choice = next((c for c in q.choices.all() if c.is_correct), None)
            items.append(
                ScorableItem(
                    key=str(pos),
                    question_id=q.pk,
                    position=pos,
                    part="",
                    prompt_preview=snippet,
                    correct_text=(key_choice.text if key_choice else (q.correct_text or ""))[:40],
                )
            )
    return items


def _normalize_short_answer(val: str) -> str:
    return (val or "").strip().lower().replace(",", ".").replace("’", "'").replace("‘", "'")


def _evaluate_attempt_item_vector(
    items: list[ScorableItem],
    answers_by_qid: dict[int, StudentAnswer],
    correct_choice_ids_by_qid: dict[int, set[int]],
) -> tuple[dict[str, bool], list[str], dict[str, str]]:
    """Evaluate every scorable item cleanly — safe even when raw_score == 0."""
    from apps.exam_ecosystem.grading_ast import single_answer_matches

    vector: dict[str, bool] = {}
    missed: list[str] = []
    picked_letters: dict[str, str] = {}

    for item in items:
        ans = answers_by_qid.get(item.question_id)
        is_ok = False
        picked_lbl = ""

        if ans is not None:
            if item.part in ("a", "b"):
                raw_txt = ans.text_answer or ""
                if "|" in raw_txt:
                    pa, pb = raw_txt.split("|", 1)
                    student_part = pa if item.part == "a" else pb
                    picked_lbl = student_part.strip()[:20]
                    if item.correct_text:
                        accepted = [x.strip() for x in item.correct_text.split(";") if x.strip()]
                        is_ok = (
                            _normalize_short_answer(student_part) == _normalize_short_answer(item.correct_text)
                            or single_answer_matches(student_part, accepted or [item.correct_text], subject="matematika")
                        )
                    else:
                        is_ok = bool(ans.is_correct)
                elif isinstance(ans.ai_feedback, dict) and item.part in ans.ai_feedback:
                    is_ok = bool(ans.ai_feedback[item.part])
                else:
                    is_ok = bool(ans.is_correct)
            else:
                if ans.is_correct is not None:
                    is_ok = bool(ans.is_correct)
                else:
                    sel_ids = {c.pk for c in ans.selected_choices.all()}
                    expected_ids = correct_choice_ids_by_qid.get(item.question_id, set())
                    if expected_ids and sel_ids:
                        is_ok = sel_ids == expected_ids
                sel_choices = sorted(ans.selected_choices.all(), key=lambda c: (c.position, c.pk))
                if sel_choices:
                    pos0 = sel_choices[0].position
                    picked_lbl = ["A", "B", "C", "D", "E"][pos0] if 0 <= pos0 < 5 else str(pos0 + 1)
                elif ans.text_answer:
                    picked_lbl = ans.text_answer.strip()[:20]

        vector[item.key] = is_ok
        if not is_ok:
            missed.append(item.key)
        if picked_lbl:
            picked_letters[item.key] = picked_lbl

    return vector, missed, picked_letters


def _source_label(attempt: TestAttempt | None) -> str:
    if attempt is None:
        return "—"
    src = (getattr(attempt, "access_source", "") or "").lower()
    if "omr" in src or "titul" in src:
        return "Titul"
    if "manual" in src or "bulk" in src:
        return "Qo'lda"
    return "CBT"


def _clamp_tscore(val: float) -> float:
    return round(max(0.0, min(100.0, _safe_finite_float(val, 50.0))), 2)


def _excel_safe(val: Any) -> Any:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return val if math.isfinite(float(val)) else 0
    return safe_cell("" if val is None else str(val))


def build_group_rasch_report(
    group: StudentGroup,
    test: Test,
    *,
    recalibrate: bool = False,
    lang: str = "uz",
) -> dict[str, Any]:
    """Compute (and optionally persist 1PL Rasch JMLE calibration for) a group & exam."""
    active_lang = lang if lang in ("uz", "ru", "en") else "uz"
    students = list(
        group.students.order_by("first_name", "last_name", "email", "id")
    )
    student_ids = [s.pk for s in students]

    items = _extract_scorable_items(test)
    item_keys = [it.key for it in items]
    total_items = len(items)

    correct_choice_ids_by_qid: dict[int, set[int]] = {}
    for qid, cid in Choice.objects.filter(question__test=test, is_correct=True).values_list(
        "question_id", "id"
    ):
        correct_choice_ids_by_qid.setdefault(qid, set()).add(cid)

    # Latest completed attempt per group student for this exam
    attempts_qs = (
        TestAttempt.objects.filter(
            test=test,
            student_id__in=student_ids,
            status__in=FINISHED_STATUSES,
            is_preview=False,
            voided_at__isnull=True,
        )
        .select_related("student")
        .prefetch_related("answers__selected_choices")
        .order_by("student_id", "-completed_at", "-id")
    )
    latest_attempt_by_sid: dict[int, TestAttempt] = {}
    for att in attempts_qs:
        if att.student_id not in latest_attempt_by_sid:
            latest_attempt_by_sid[att.student_id] = att

    results_by_attempt_id: dict[int, Result] = {
        r.attempt_id: r
        for r in Result.objects.filter(
            attempt_id__in=[a.pk for a in latest_attempt_by_sid.values()]
        )
    }

    # Build full response matrix (even when raw_score == 0!)
    vectors_by_sid: dict[int, dict[str, bool]] = {}
    missed_by_sid: dict[int, list[str]] = {}
    picked_by_sid: dict[int, dict[str, str]] = {}
    answered_count_by_sid: dict[int, int] = {}

    for sid, att in latest_attempt_by_sid.items():
        ans_map = {a.question_id: a for a in att.answers.all()}
        vec, missed, picked = _evaluate_attempt_item_vector(items, ans_map, correct_choice_ids_by_qid)
        vectors_by_sid[sid] = vec
        missed_by_sid[sid] = missed
        picked_by_sid[sid] = picked
        answered_count_by_sid[sid] = len(
            [
                a
                for a in ans_map.values()
                if a.selected_choices.all() or (a.text_answer or "").strip() or (a.written_text or "").strip()
            ]
        )

    submitted_count = len(latest_attempt_by_sid)
    is_calibrated = submitted_count >= SMALL_COHORT_THRESHOLD and total_items >= 2
    cal_labels = {
        "uz": ("To'liq 1PL Rasch", "Dastlabki hisob"),
        "ru": ("Полная 1PL Rasch", "Предварительный расчёт"),
        "en": ("Full 1PL Rasch", "Preliminary estimate"),
    }
    calibration_mode = cal_labels[active_lang][0] if is_calibrated else cal_labels[active_lang][1]

    # Estimate 1PL Rasch JMLE item difficulties & reference distribution
    difficulties: dict[str, float] = {k: 0.0 for k in item_keys}
    ref_mean = 0.0
    ref_sd = 1.0
    used_jmle = False

    if submitted_count >= 2 and total_items >= 2:
        try:
            observations = [vectors_by_sid[sid] for sid in latest_attempt_by_sid]
            jmle = estimate_1pl_jmle(
                observations,
                item_keys,
                subject=test.subject or "uzbek",
            )
            difficulties = {k: _safe_finite_float(v, 0.0) for k, v in jmle["difficulties"].items()}
            ref_mean = _safe_finite_float(jmle["mean"], 0.0)
            ref_sd = max(_safe_finite_float(jmle["standard_deviation"], 1.0), 1e-4)
            used_jmle = True
        except ValueError:
            used_jmle = False

    # Build item-level stats & distractor counts
    item_stats: list[dict[str, Any]] = []
    for it in items:
        correct_cnt = sum(1 for sid in latest_attempt_by_sid if vectors_by_sid[sid].get(it.key))
        correct_pct = round((correct_cnt / submitted_count) * 100.0, 1) if submitted_count else 0.0
        distractors: dict[str, int] = {}
        for sid in latest_attempt_by_sid:
            if not vectors_by_sid[sid].get(it.key):
                pick = picked_by_sid[sid].get(it.key) or "Bo'sh"
                distractors[pick] = distractors.get(pick, 0) + 1
        item_stats.append(
            {
                "item_key": it.key,
                "question_id": it.question_id,
                "position": it.position,
                "prompt_preview": it.prompt_preview,
                "difficulty_beta": round(difficulties.get(it.key, 0.0), 3),
                "correct_count": correct_cnt,
                "total_count": submitted_count,
                "correct_pct": correct_pct,
                "distractor_counts": distractors,
            }
        )

    # Compute per-student Rasch ability, T-score, grade, explanation & persist if requested
    grade_distribution: dict[str, int] = {g: 0 for g in CALIBRATION_GRADES}
    student_rows: list[dict[str, Any]] = []
    pct_values: list[float] = []
    rasch_values: list[float] = []

    small_group_stabilized = submitted_count < SMALL_COHORT_THRESHOLD

    with transaction.atomic():
        for st in students:
            full_name = (st.get_full_name() or "").strip() or st.email
            att = latest_attempt_by_sid.get(st.pk)
            if att is None:
                student_rows.append(
                    {
                        "rank": None,
                        "student_id": st.pk,
                        "full_name": full_name,
                        "email": st.email,
                        "submitted": False,
                        "source": "—",
                        "attempt_id": None,
                        "result_id": None,
                        "raw_score": 0,
                        "max_raw_score": total_items,
                        "score_pct": 0.0,
                        "accuracy_pct": 0.0,
                        "rasch_theta": None,
                        "rasch_score": None,
                        "rasch_grade": "",
                        "grade_reason": "",
                        "next_grade_hint": "",
                        "missed_questions": [],
                        "item_results": {},
                    }
                )
                continue

            vec = vectors_by_sid[st.pk]
            missed = missed_by_sid[st.pk]
            raw_correct = sum(1 for k in item_keys if vec.get(k))
            score_pct = round((raw_correct / total_items) * 100.0, 1) if total_items else 0.0
            answered_n = max(answered_count_by_sid[st.pk], raw_correct)
            accuracy_pct = round((raw_correct / answered_n) * 100.0, 1) if answered_n > 0 else 0.0

            theta: float | None = None
            if used_jmle and total_items >= 2:
                theta = estimate_1pl_ability(vec, difficulties)
            if theta is not None and math.isfinite(theta):
                # Empirical-Bayes shrinkage when N < 20 prevents extreme spikes on small groups
                if small_group_stabilized:
                    weight = submitted_count / (submitted_count + SMALL_COHORT_PRIOR_STRENGTH)
                    z = weight * ((theta - ref_mean) / max(ref_sd, 1e-4)) + (1.0 - weight) * ((score_pct - 50.0) / 18.0)
                else:
                    z = (theta - ref_mean) / max(ref_sd, 1e-4)
                t_score = _clamp_tscore(50.0 + 10.0 * z)
            else:
                t_score = _clamp_tscore(score_pct)
                theta = 0.0

            grade = rasch_grade_for_tscore(t_score)
            why = build_why_grade_explanation(
                grade=grade,
                t_score=t_score,
                theta=theta,
                raw_correct=raw_correct,
                total_items=total_items,
                cohort_size=submitted_count,
                small_group_stabilized=small_group_stabilized,
                lang=active_lang,
            )

            grade_distribution[grade] = grade_distribution.get(grade, 0) + 1
            pct_values.append(score_pct)
            rasch_values.append(t_score)

            res = results_by_attempt_id.get(att.pk)
            if recalibrate:
                mode = "official" if is_calibrated else "practice"
                att.rasch_score = Decimal(f"{t_score:.2f}")
                att.rasch_grade = grade
                att.rasch_mode = mode
                att.raw_score = raw_correct
                att.save(update_fields=["rasch_score", "rasch_grade", "rasch_mode", "raw_score"])

                if res is not None:
                    res.rasch_score = Decimal(f"{t_score:.2f}")
                    res.max_rasch_score = Decimal("100.00")
                    res.rasch_grade = grade
                    res.rasch_mode = mode
                    res.rasch_explanation = why["summary"]
                    res.correct_answers = raw_correct
                    res.wrong_answers = max(total_items - raw_correct, 0)
                    res.total_questions = total_items
                    res.percentage = Decimal(f"{score_pct:.2f}")
                    res.save(
                        update_fields=[
                            "rasch_score",
                            "max_rasch_score",
                            "rasch_grade",
                            "rasch_mode",
                            "rasch_explanation",
                            "correct_answers",
                            "wrong_answers",
                            "total_questions",
                            "percentage",
                        ]
                    )
                else:
                    res = Result.objects.create(
                        attempt=att,
                        student=st,
                        test=test,
                        course=test.course,
                        total_questions=total_items,
                        correct_answers=raw_correct,
                        wrong_answers=max(total_items - raw_correct, 0),
                        unanswered=max(total_items - answered_n, 0),
                        score=Decimal(str(raw_correct)),
                        max_score=Decimal(str(max(total_items, 1))),
                        percentage=Decimal(f"{score_pct:.2f}"),
                        is_passed=t_score >= 46.0,
                        rasch_score=Decimal(f"{t_score:.2f}"),
                        max_rasch_score=Decimal("100.00"),
                        rasch_grade=grade,
                        rasch_mode=mode,
                        rasch_explanation=why["summary"],
                    )
                    results_by_attempt_id[att.pk] = res

            student_rows.append(
                {
                    "rank": None,
                    "student_id": st.pk,
                    "full_name": full_name,
                    "email": st.email,
                    "submitted": True,
                    "source": _source_label(att),
                    "attempt_id": att.pk,
                    "result_id": res.pk if res else None,
                    "raw_score": raw_correct,
                    "max_raw_score": total_items,
                    "score_pct": score_pct,
                    "accuracy_pct": accuracy_pct,
                    "rasch_theta": round(theta, 3),
                    "rasch_score": t_score,
                    "rasch_grade": grade,
                    "grade_reason": why["summary"],
                    "next_grade_hint": why["next_grade_hint"],
                    "missed_questions": missed,
                    "item_results": {k: (1 if vec.get(k) else 0) for k in item_keys},
                }
            )

    # Sort submitted students by Rasch score desc, raw desc, name asc; pending at end
    submitted_rows = sorted(
        [r for r in student_rows if r["submitted"]],
        key=lambda r: (-(r["rasch_score"] or 0.0), -r["raw_score"], r["full_name"].lower()),
    )
    for idx, row in enumerate(submitted_rows, start=1):
        row["rank"] = idx
    pending_rows = sorted(
        [r for r in student_rows if not r["submitted"]],
        key=lambda r: r["full_name"].lower(),
    )

    avg_pct = round(sum(pct_values) / len(pct_values), 1) if pct_values else 0.0
    avg_rasch = round(sum(rasch_values) / len(rasch_values), 1) if rasch_values else 0.0
    join_code = group.invite_code or str(group.pk)

    # Enrich with unified 1PL+PCM fit diagnostics, broken-key alerts, and DTM conversions
    from apps.exam_ecosystem.rasch_pcm import compute_dtm_scores, compute_item_diagnostics

    for row in submitted_rows:
        row["dtm_scores"] = compute_dtm_scores(row.get("rasch_score"))

    item_diagnostics: list[dict[str, Any]] = []
    broken_key_items: list[dict[str, Any]] = []
    if submitted_rows and item_keys:
        matrix = [
            [int((r.get("item_results") or {}).get(k, 0)) for k in item_keys]
            for r in submitted_rows
        ]
        max_sc = [1] * len(item_keys)
        thetas = [float(r.get("rasch_theta") or 0.0) for r in submitted_rows]
        thresholds = [
            [float((item_stats[i].get("difficulty_b") or 0.0) if i < len(item_stats) else 0.0)]
            for i in range(len(item_keys))
        ]
        item_diagnostics = compute_item_diagnostics(
            matrix,
            max_sc,
            thresholds,
            thetas,
            item_labels=item_keys,
            lang=lang,
        )
        broken_key_items = [d for d in item_diagnostics if d["broken_key_suspected"]]

    return {
        "group": {
            "id": group.pk,
            "name": group.name,
            "subject": group.subject,
            "invite_code": join_code,
            "invite_url": f"https://grandec.uz/tests/{test.pk}?group={group.pk}",
            "telegram_url": f"https://t.me/uz_essaygrader_bot?start=test_{test.pk}_g_{group.pk}",
            "total_students": len(students),
        },
        "exam": {
            "id": test.pk,
            "title": test.title,
            "subject": test.subject,
            "total_items": total_items,
            "item_keys": item_keys,
        },
        "stats": {
            "total_students": len(students),
            "submitted_count": submitted_count,
            "pending_count": max(0, len(students) - submitted_count),
            "calibration_threshold": SMALL_COHORT_THRESHOLD,
            "calibration_mode": calibration_mode,
            "is_calibrated": is_calibrated,
            "average_pct": avg_pct,
            "average_rasch": avg_rasch,
            "grade_distribution": grade_distribution,
            "broken_key_count": len(broken_key_items),
        },
        "students": submitted_rows + pending_rows,
        "item_stats": item_stats,
        "item_diagnostics": item_diagnostics,
        "broken_key_items": broken_key_items,
        "generated_at": timezone.now().isoformat(),
        "recalibrated": recalibrate,
    }


def list_group_exams_summary(group: StudentGroup) -> list[dict[str, Any]]:
    """List exams assigned to this group or published for the group's subject."""
    student_ids = list(group.students.values_list("id", flat=True))
    total_students = len(student_ids)

    tests_qs = (
        Test.objects.filter(
            Q(assigned_group=group)
            | Q(homework_assignments__group=group)
            | Q(status=Test.Status.PUBLISHED, is_active=True, subject=group.subject)
        )
        .distinct()
        .order_by("-created_at", "-id")[:50]
    )

    out: list[dict[str, Any]] = []
    for tst in tests_qs:
        submitted = (
            TestAttempt.objects.filter(
                test=tst,
                student_id__in=student_ids,
                status__in=FINISHED_STATUSES,
                is_preview=False,
                voided_at__isnull=True,
            )
            .values("student_id")
            .distinct()
            .count()
            if student_ids
            else 0
        )
        out.append(
            {
                "id": tst.pk,
                "title": tst.title,
                "subject": tst.subject,
                "status": tst.status,
                "question_count": tst.questions.count(),
                "submitted_count": submitted,
                "total_students": total_students,
                "invite_url": f"https://grandec.uz/tests/{tst.pk}?group={group.pk}",
                "telegram_url": f"https://t.me/uz_essaygrader_bot?start=test_{tst.pk}_g_{group.pk}",
            }
        )
    return out


def build_group_rasch_excel(report: dict[str, Any], *, lang: str = "uz") -> bytes:
    """Build a 3-sheet formula-injection-safe .xlsx vedomost for a group exam."""
    active_lang = lang if lang in ("uz", "ru", "en") else "uz"
    wb = openpyxl.Workbook()
    item_keys: list[str] = list(report["exam"]["item_keys"])
    students: list[dict[str, Any]] = report["students"]
    item_stats: list[dict[str, Any]] = report["item_stats"]
    stats = report["stats"]

    tr = {
        "uz": {
            "s1": "Natijalar",
            "s2": "Savollar tahlili",
            "s3": "Guruh xulosasi",
            "h1": [
                "O'rin", "O'quvchi F.I.Sh.", "Email", "Holat", "Manba", "Xom ball",
                "Ball %", "Aniqlik %", "Rasch θ", "Rasch ball", "Daraja",
                "Nega shu daraja?", "Xato savollar",
            ],
            "submitted": "Topshirdi",
            "pending": "Kutilmoqda",
            "h2": [
                "Savol", "Matn (qisqa)", "Qiyinlik (beta)", "To'g'ri soni",
                "Jami urinish", "To'g'ri %", "Chalg'ituvchi variantlar",
            ],
            "h3": ["Ko'rsatkich", "Qiymat"],
            "summary": [
                ("Guruh nomi", report["group"]["name"]),
                ("Imtihon nomi", report["exam"]["title"]),
                ("Yaratilgan sana", timezone.localtime().strftime("%d.%m.%Y, %H:%M")),
                ("Kalibrlash rejimi", stats["calibration_mode"]),
                ("Topshirdi / Jami", f"{stats['submitted_count']} / {stats['total_students']}"),
                ("Kutilmoqda", stats["pending_count"]),
                ("O'rtacha ball %", stats["average_pct"]),
                ("O'rtacha Rasch ball", stats["average_rasch"]),
            ],
            "grade_h": ["Daraja", "O'quvchilar soni"],
            "f_max": "Excel formula: Maks Rasch",
            "f_min": "Excel formula: Min Rasch",
            "f_avg": "Excel formula: O'rtacha Rasch",
        },
        "ru": {
            "s1": "Результаты",
            "s2": "Анализ вопросов",
            "s3": "Сводка группы",
            "h1": [
                "Место", "ФИО ученика", "Email", "Статус", "Источник", "Сырой балл",
                "Балл %", "Точность %", "Rasch θ", "Балл Rasch", "Уровень",
                "Почему такой уровень?", "Ошибочные вопросы",
            ],
            "submitted": "Сдал(а)",
            "pending": "Ожидается",
            "h2": [
                "Вопрос", "Текст (кратко)", "Сложность (beta)", "Верных",
                "Всего попыток", "Верно %", "Дистракторы",
            ],
            "h3": ["Показатель", "Значение"],
            "summary": [
                ("Название группы", report["group"]["name"]),
                ("Название экзамена", report["exam"]["title"]),
                ("Дата формирования", timezone.localtime().strftime("%d.%m.%Y, %H:%M")),
                ("Режим калибровки", stats["calibration_mode"]),
                ("Сдали / Всего", f"{stats['submitted_count']} / {stats['total_students']}"),
                ("Ожидается", stats["pending_count"]),
                ("Средний балл %", stats["average_pct"]),
                ("Средний балл Rasch", stats["average_rasch"]),
            ],
            "grade_h": ["Уровень", "Кол-во учеников"],
            "f_max": "Формула Excel: Макс. Rasch",
            "f_min": "Формула Excel: Мин. Rasch",
            "f_avg": "Формула Excel: Сред. Rasch",
        },
        "en": {
            "s1": "Results",
            "s2": "Item Analysis",
            "s3": "Group Summary",
            "h1": [
                "Rank", "Student Name", "Email", "Status", "Source", "Raw Score",
                "Score %", "Accuracy %", "Rasch θ", "Rasch Score", "Grade",
                "Why this grade?", "Missed items",
            ],
            "submitted": "Submitted",
            "pending": "Pending",
            "h2": [
                "Item", "Prompt (short)", "Difficulty (beta)", "Correct Count",
                "Total Attempts", "Correct %", "Distractors",
            ],
            "h3": ["Metric", "Value"],
            "summary": [
                ("Group Name", report["group"]["name"]),
                ("Exam Title", report["exam"]["title"]),
                ("Generated At", timezone.localtime().strftime("%d.%m.%Y, %H:%M")),
                ("Calibration Mode", stats["calibration_mode"]),
                ("Submitted / Total", f"{stats['submitted_count']} / {stats['total_students']}"),
                ("Pending", stats["pending_count"]),
                ("Average Score %", stats["average_pct"]),
                ("Average Rasch Score", stats["average_rasch"]),
            ],
            "grade_h": ["Grade", "Students"],
            "f_max": "Excel formula: Max Rasch",
            "f_min": "Excel formula: Min Rasch",
            "f_avg": "Excel formula: Average Rasch",
        },
    }[active_lang]

    # Sheet 1: Results (full item matrix)
    ws1 = wb.active
    ws1.title = tr["s1"]
    headers = [*tr["h1"], *item_keys]
    ws1.append([_excel_safe(h) for h in headers])
    for row in students:
        item_vals = [
            row["item_results"].get(k, "") if row["submitted"] else ""
            for k in item_keys
        ]
        ws1.append(
            [
                _excel_safe(row["rank"] if row["rank"] is not None else "—"),
                _excel_safe(row["full_name"]),
                _excel_safe(row["email"]),
                _excel_safe(tr["submitted"] if row["submitted"] else tr["pending"]),
                _excel_safe(row["source"]),
                _excel_safe(f"{row['raw_score']}/{row['max_raw_score']}" if row["submitted"] else "—"),
                _excel_safe(row["score_pct"] if row["submitted"] else 0),
                _excel_safe(row["accuracy_pct"] if row["submitted"] else 0),
                _excel_safe(row["rasch_theta"] if row["rasch_theta"] is not None else ""),
                _excel_safe(row["rasch_score"] if row["rasch_score"] is not None else ""),
                _excel_safe(row["rasch_grade"] or "—"),
                _excel_safe(row["grade_reason"]),
                _excel_safe(", ".join(row["missed_questions"])),
                *item_vals,
            ]
        )

    # Sheet 2: Item Analysis
    ws2 = wb.create_sheet(tr["s2"])
    ws2.append(tr["h2"])
    for it in item_stats:
        dist_str = ", ".join(f"{k}: {v}" for k, v in sorted(it["distractor_counts"].items()))
        ws2.append(
            [
                _excel_safe(it["item_key"]),
                _excel_safe(it["prompt_preview"]),
                _excel_safe(it["difficulty_beta"]),
                _excel_safe(it["correct_count"]),
                _excel_safe(it["total_count"]),
                _excel_safe(it["correct_pct"]),
                _excel_safe(dist_str),
            ]
        )

    # Sheet 3: Group Summary
    ws3 = wb.create_sheet(tr["s3"])
    ws3.append(tr["h3"])
    for k, v in tr["summary"]:
        ws3.append([_excel_safe(k), _excel_safe(v)])
    ws3.append([])
    ws3.append(tr["grade_h"])
    for grade in CALIBRATION_GRADES:
        ws3.append([grade, int(stats["grade_distribution"].get(grade, 0))])

    # Live Excel stats formulas on Sheet 1 Rasch column (J)
    last_row = max(2, len(students) + 1)
    s1_ref = tr["s1"].replace("'", "''")
    ws3.append([])
    ws3.append([tr["f_max"], f"=MAX('{s1_ref}'!J2:J{last_row})"])
    ws3.append([tr["f_min"], f"=MIN('{s1_ref}'!J2:J{last_row})"])
    ws3.append([tr["f_avg"], f"=AVERAGE('{s1_ref}'!J2:J{last_row})"])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
