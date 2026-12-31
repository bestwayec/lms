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

from django.db.models import Exists, OuterRef, Prefetch

from apps.tests.models import (
    GapResponse,
    MatchingResponse,
    Question,
    RashResultRevision,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.question_review import LETTERS
from apps.tests.rasch_core import SCORING_STATE_OFFICIAL_EQUIVALENT, resolve_scoring_state
from apps.tests.rash_architecture import assessment_subject, is_english_assessment
from apps.tests.rash_calibration import question_rash_label

STATUS_ORDER = ("completed", "pending_grading", "expired", "in_progress", "not_started")


def _attempt_time_spent(attempt: TestAttempt | None, result=None) -> int | None:
    if attempt is None:
        return None
    if result is not None and getattr(result, "time_taken_seconds", 0):
        return int(result.time_taken_seconds)
    if attempt.started_at and attempt.completed_at:
        return max(0, int((attempt.completed_at - attempt.started_at).total_seconds()))
    return None


def _attempt_scoring_state(test: Test, attempt: TestAttempt | None, result=None, rev=None) -> str | None:
    """Resolve honest Phase 1 scoring_state for non-English tests; always None for English."""
    if is_english_assessment(test) or attempt is None:
        return None
    if rev is not None:
        return resolve_scoring_state(
            scoring_tier=rev.scoring_tier or "",
            official_national_equivalence=bool(rev.official_national_equivalence),
        )
    rasch_mode = (getattr(result, "rasch_mode", "") or getattr(attempt, "rasch_mode", "") or "").strip()
    has_rasch = bool(
        (result is not None and float(getattr(result, "rasch_score", 0) or 0) > 0)
        or float(getattr(attempt, "rasch_score", 0) or 0) > 0
    )
    return resolve_scoring_state(
        rasch_mode=rasch_mode,
        official_national_equivalence=False,
        has_rasch_score=has_rasch,
    )


def _english_skills_payload(attempt: TestAttempt | None) -> dict[str, Any] | None:
    if attempt is None:
        return None
    return {
        "band_score": float(attempt.band_score) if attempt.band_score is not None else None,
        "cefr_level": attempt.cefr_level or "",
        "section_scores": dict(attempt.section_scores or {}),
    }


def _difficulty_label(accuracy: float | None) -> str | None:
    if accuracy is None:
        return None
    if accuracy >= 75.0:
        return "easy"
    if accuracy >= 40.0:
        return "medium"
    return "hard"


def _assigned_students(test: Test, group=None, teacher=None):
    from apps.accounts.models import User
    from apps.courses.models import Homework, StudentGroup

    managed_rash = hasattr(test, "rash_package") and not is_english_assessment(test)
    if group is not None and not managed_rash:
        return list(group.students.order_by("first_name", "last_name", "email"))
    assignments = Homework.objects.filter(test=test).exclude(status="cancelled")
    if managed_rash and group is not None:
        assignments = assignments.filter(group=group)
    if managed_rash and teacher is not None:
        from django.db.models import Q

        assignments = assignments.filter(Q(group__teacher=teacher) | Q(group__isnull=True, created_by=teacher))
    hw_pairs = list(assignments.values_list("group_id", "student_id"))
    ids: set[int] = {sid for _, sid in hw_pairs if sid}
    group_ids = {gid for gid, _ in hw_pairs if gid}
    if group_ids:
        ids.update(
            StudentGroup.students.through.objects.filter(studentgroup_id__in=group_ids)
            .values_list("user_id", flat=True)
        )
    if not managed_rash:
        ids.update(TestAttempt.objects.filter(test=test, is_preview=False).values_list("student_id", flat=True))
    if not ids:
        return []
    return list(User.objects.filter(pk__in=ids).order_by("first_name", "last_name", "email"))


def _latest_attempts(test: Test, student_ids, group=None, teacher=None) -> dict[int, TestAttempt]:
    if not student_ids:
        return {}
    latest: dict[int, TestAttempt] = {}
    attempts = TestAttempt.objects.filter(
        test=test, is_preview=False, voided_at__isnull=True, student_id__in=student_ids,
    ).exclude(status=TestAttempt.Status.CANCELLED).order_by("student_id", "-started_at", "-pk")
    if hasattr(test, "rash_package") and not is_english_assessment(test):
        from apps.tests.rash_policy import assigned_teacher_q

        if teacher is not None:
            attempts = attempts.filter(assigned_teacher_q(teacher))
        if group is not None:
            attempts = attempts.filter(classroom_assignment__group=group)
    for attempt in attempts:
        latest.setdefault(attempt.student_id, attempt)
    return latest


def _prefetched_results_by_attempt(attempt_ids: list[int]) -> dict[int, Any]:
    from apps.results.models import Result

    if not attempt_ids:
        return {}
    revisions_prefetch = Prefetch(
        "rash_revisions",
        queryset=RashResultRevision.objects.select_related("calibration").order_by("-number", "-pk"),
        to_attr="ordered_rash_revisions",
    )
    return {
        r.attempt_id: r
        for r in Result.objects.filter(attempt_id__in=attempt_ids)
        .prefetch_related(revisions_prefetch)
        .order_by("calculated_at", "pk")
    }


def _latest_revision(result) -> RashResultRevision | None:
    if result is None:
        return None
    cached = getattr(result, "ordered_rash_revisions", None)
    if cached is not None:
        return cached[0] if cached else None
    revs = list(result.rash_revisions.all())
    return revs[0] if revs else None


def _state(attempt: TestAttempt | None) -> str:
    if attempt is None:
        return "not_started"
    return {
        TestAttempt.Status.COMPLETED: "completed",
        TestAttempt.Status.TIMEOUT: "expired",
        TestAttempt.Status.PENDING_GRADING: "pending_grading",
        TestAttempt.Status.IN_PROGRESS: "in_progress",
    }.get(attempt.status, "not_started")


def completion(
    test: Test,
    group=None,
    teacher=None,
    *,
    students=None,
    latest: dict[int, TestAttempt] | None = None,
    results_by_attempt: dict[int, Any] | None = None,
) -> dict[str, Any]:
    if students is None:
        students = _assigned_students(test, group, teacher)
    if latest is None:
        latest = _latest_attempts(test, [s.pk for s in students], group, teacher)
    if results_by_attempt is None:
        results_by_attempt = _prefetched_results_by_attempt([a.pk for a in latest.values()])

    english = is_english_assessment(test)
    rows = []
    for student in students:
        attempt = latest.get(student.pk)
        state = _state(attempt)
        res = results_by_attempt.get(attempt.pk) if attempt else None
        rev = None if english else _latest_revision(res)
        row: dict[str, Any] = {
            "student_id": student.pk,
            "student": student.get_full_name() or student.email,
            "state": state,
            "attempt_id": attempt.pk if attempt else None,
            "percentage": float(attempt.percentage) if attempt and state in ("completed", "expired") else None,
            "raw_score": float(res.score) if res is not None else (
                float(attempt.score) if attempt and state in ("completed", "expired") else None
            ),
            "correct_answers": int(res.correct_answers) if res is not None else None,
            "max_score": float(res.max_score) if res is not None else None,
            "time_spent_seconds": _attempt_time_spent(attempt, res),
            "scoring_state": _attempt_scoring_state(test, attempt, res, rev),
            "started_at": attempt.started_at if attempt else None,
            "completed_at": attempt.completed_at if attempt else None,
            "integrity_score": (
                int(getattr(attempt, "integrity_score", 100) if getattr(attempt, "integrity_score", None) is not None else 100)
                if attempt
                else None
            ),
            "trust_level": (
                ("high" if int(getattr(attempt, "integrity_score", 100) or 0) >= 85 else ("medium" if int(getattr(attempt, "integrity_score", 100) or 0) >= 60 else "low"))
                if attempt
                else None
            ),
            "tab_switch_count": int(getattr(attempt, "tab_switch_count", 0) or 0) if attempt else 0,
            "copy_attempt_count": int(getattr(attempt, "copy_attempt_count", 0) or 0) if attempt else 0,
            "auto_submitted_for_integrity": bool(getattr(attempt, "auto_submitted_for_integrity", False)) if attempt else False,
        }
        if english and attempt is not None:
            row["english_skills"] = _english_skills_payload(attempt)
        rows.append(row)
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
    if attempts:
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
    from apps.essays.models import TeacherReview
    from apps.tests.models import ExamWrittenBridge
    from apps.tests.rash_policy import package_for
    from apps.tests.rash_results import assessment_payload

    subject = assessment_subject(test)
    english = is_english_assessment(test)
    pkg = None if english else package_for(test)
    result = getattr(attempt, "result", None)
    latest_rev = (
        result.rash_revisions.select_related("calibration").order_by("-number", "-pk").first()
        if (result and not english and (pkg is not None or result.scoring_version.startswith("rash:")))
        else None
    )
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
        category = attempt.rash_objective_categories.get(label) if not english else None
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
            "grading_contribution": float(difficulties[label]) if (not english and label in difficulties and not isinstance(difficulties[label], list)) else q.points,
            "earned_steps": category[0] if category else None,
            "maximum_steps": category[1] if category else None,
            "state": state,
            "answer": given[:500],
            "key": _key_text(q)[:500],
            "teacher_feedback": feedback[:500] if isinstance(feedback, str) else "",
            "explanation": (q.explanation or "")[:1000],
        })
    counts = Counter(r["state"] for r in rows)

    # Essay criterion scores for this attempt (when bridged to an essay submission)
    essay_criteria: list[dict[str, Any]] = []
    sub_ids = list(
        ExamWrittenBridge.objects.filter(attempt=attempt, essay_submission__isnull=False)
        .values_list("essay_submission_id", flat=True)
    )
    if sub_ids:
        for rev in TeacherReview.objects.filter(submission_id__in=sub_ids):
            for cid, val in sorted(
                (rev.criteria_scores or {}).items(),
                key=lambda kv: int(kv[0]) if str(kv[0]).isdigit() else 99,
            ):
                try:
                    essay_criteria.append({"criterion": int(cid) if str(cid).isdigit() else str(cid), "score": float(val)})
                except (TypeError, ValueError):
                    continue

    scoring_state = _attempt_scoring_state(test, attempt, result, latest_rev)
    scoring_mode = "english_skill" if english else ("rasch" if (pkg is not None or latest_rev is not None) else "standard")
    return {
        "attempt_id": attempt.pk,
        "subject": subject,
        "is_english": english,
        "scoring_mode": scoring_mode,
        "scoring_state": scoring_state,
        "is_official": bool(scoring_state == SCORING_STATE_OFFICIAL_EQUIVALENT),
        "student": attempt.student.get_full_name() or attempt.student.email,
        "status": attempt.status,
        "percentage": float(attempt.percentage) if attempt.status != TestAttempt.Status.PENDING_GRADING else None,
        "raw_score": float(result.score) if result is not None else float(attempt.score or 0),
        "max_score": float(result.max_score) if result is not None else float(sum(r["points"] for r in rows)),
        "time_spent_seconds": _attempt_time_spent(attempt, result),
        "teacher_comment": (attempt.teacher_comment or "")[:500],
        "section_scores": attempt.section_scores,
        "english_skills": _english_skills_payload(attempt) if english else None,
        "rash_assessment": None if english else assessment_payload(latest_rev),
        "essay_criterion_scores": essay_criteria,
        "counts": {
            **{k: counts.get(k, 0) for k in ("correct", "incorrect", "unanswered", "written")},
            **({"partial_multipart": counts.get("partial_multipart", 0)} if (not english and attempt.rash_objective_categories) else {}),
        },
        "questions": rows,
        "mistakes": [r for r in rows if r["state"] in ("incorrect", "unanswered", "partial_multipart")],
    }


def _essay_criterion_averages(attempt_ids: list[int]) -> list[dict[str, Any]]:
    from apps.essays.models import TeacherReview
    from apps.tests.models import ExamWrittenBridge

    if not attempt_ids:
        return []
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
    return [
        {"criterion": int(cid) if cid.isdigit() else cid, "average": round(sum(vals) / len(vals), 2), "count": len(vals)}
        for cid, vals in sorted(crit_totals.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 99)
    ]


def _historical_progress(results_by_attempt: dict[int, Any]) -> list[dict[str, Any]]:
    by_day: dict[str, list[float]] = defaultdict(list)
    for r in results_by_attempt.values():
        if r.calculated_at:
            day_key = r.calculated_at.strftime("%Y-%m-%d")
            by_day[day_key].append(float(r.percentage or 0))
    return [
        {"date": day, "average_raw_percentage": round(sum(vals) / len(vals), 1), "count": len(vals)}
        for day, vals in sorted(by_day.items())
    ]


def _pending_grading_queue(finished: list[TestAttempt]) -> list[dict[str, Any]]:
    from apps.tests.models import ExamWrittenBridge

    pending = [a for a in finished if a.status == TestAttempt.Status.PENDING_GRADING]
    if not pending:
        return []
    pending_ids = [a.pk for a in pending]
    bridge_map: dict[int, list[int]] = defaultdict(list)
    for aid, sub_id in ExamWrittenBridge.objects.filter(
        attempt_id__in=pending_ids, essay_submission__isnull=False,
    ).values_list("attempt_id", "essay_submission_id"):
        bridge_map[aid].append(sub_id)
    return [
        {
            "attempt_id": a.pk,
            "student_id": a.student_id,
            "student": a.student.get_full_name() or a.student.email,
            "submitted_at": (a.completed_at or a.started_at).isoformat() if (a.completed_at or a.started_at) else None,
            "essay_submission_ids": bridge_map.get(a.pk, []),
        }
        for a in pending
    ]


def _english_group_summary(finished: list[TestAttempt]) -> dict[str, Any]:
    bands: list[float] = []
    cefr_dist: Counter[str] = Counter()
    skill_totals: dict[str, list[float]] = defaultdict(list)
    for att in finished:
        if att.band_score is not None:
            bands.append(float(att.band_score))
        if att.cefr_level:
            cefr_dist[att.cefr_level] += 1
        for skill, val in (att.section_scores or {}).items():
            if isinstance(val, dict):
                num = val.get("band") if val.get("band") is not None else val.get("percentage")
            else:
                num = val
            try:
                if num is not None:
                    skill_totals[str(skill)].append(float(num))
            except (TypeError, ValueError):
                continue
    return {
        "scale": "english_independent_skills",
        "average_band_score": round(sum(bands) / len(bands), 2) if bands else None,
        "cefr_distribution": dict(sorted(cefr_dist.items())),
        "skill_averages": {
            skill: round(sum(vals) / len(vals), 2)
            for skill, vals in sorted(skill_totals.items())
        },
        "scored_count": len(bands),
    }


def _rash_group_summary(
    test: Test,
    status: dict[str, Any],
    finished: list[TestAttempt],
    results_by_attempt: dict[int, Any],
    essay_criteria: list[dict[str, Any]],
    historical: list[dict[str, Any]],
) -> dict[str, Any]:
    total = status["total"]
    participated = sum(1 for s in status["students"] if s["state"] != "not_started")
    completed_n = len(finished)

    results = list(results_by_attempt.values())
    raw_scores = [int(r.correct_answers or 0) for r in results]
    calibrated_scores: list[float] = []
    band_dist: Counter[str] = Counter()
    scoring_state_counts: Counter[str] = Counter()
    by_attempt_rash: dict[int, dict[str, Any]] = {}

    for r in results:
        rev = _latest_revision(r)
        s_state = _attempt_scoring_state(test, next((a for a in finished if a.pk == r.attempt_id), None), r, rev)
        if s_state:
            scoring_state_counts[s_state] += 1
        is_official = s_state == SCORING_STATE_OFFICIAL_EQUIVALENT
        if rev and rev.state == "final" and rev.score is not None:
            sc = float(rev.score)
            calibrated_scores.append(sc)
            band_dist[rev.level or "below_46"] += 1
            by_attempt_rash[r.attempt_id] = {
                "raw": rev.objective_raw,
                "essay_raw": str(rev.essay_raw) if rev.essay_raw is not None else "",
                "calibrated_score": str(rev.score),
                "level": rev.level or "below_46",
                "state": rev.state,
                "scoring_state": s_state,
                "is_official": is_official,
            }
        else:
            by_attempt_rash[r.attempt_id] = {
                "raw": rev.objective_raw if rev else r.correct_answers,
                "essay_raw": str(rev.essay_raw) if (rev and rev.essay_raw is not None) else "",
                "calibrated_score": "",
                "level": "",
                "state": rev.state if rev else "practice",
                "scoring_state": s_state,
                "is_official": False,
            }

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
        "official_count": scoring_state_counts.get(SCORING_STATE_OFFICIAL_EQUIVALENT, 0),
        "scoring_state_counts": dict(scoring_state_counts),
        "grade_distribution": {
            band: band_dist.get(band, 0)
            for band in ("A+", "A", "B+", "B", "C+", "C", "below_46")
        },
        "essay_criterion_averages": essay_criteria,
        "historical_progress": historical,
    }


def _student_question_matrix(test: Test, status: dict[str, Any], finished: list[TestAttempt]) -> dict[str, Any]:
    """Student-by-question performance matrix across all 5 subjects (correct, incorrect, unanswered, partial_multipart)."""
    english = is_english_assessment(test)
    questions = list(
        test.questions.exclude(question_type__in=[Question.QuestionType.WRITTEN, Question.QuestionType.SPEAKING_PROMPT])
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
            "section": grouped_nums[n][0].section.name if grouped_nums[n][0].section_id else "",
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
        categories = {} if english else (attempts[aid].rash_objective_categories or {})
        cells: dict[str, str] = {}
        correct_total = 0
        incorrect_total = 0
        unanswered_total = 0
        partial_total = 0
        fields_total = len(questions)
        for n in num_order:
            qs = grouped_nums[n]
            states = []
            for q in qs:
                ok, has_val = ans_map.get((aid, q.pk), (None, False))
                category = categories.get(question_rash_label(q)) if categories else None
                if not has_val:
                    states.append("unanswered")
                    unanswered_total += 1
                elif ok is True:
                    states.append("correct")
                    correct_total += 1
                elif category and 0 < category[0] < category[1]:
                    states.append("partial_multipart")
                    partial_total += 1
                else:
                    states.append("incorrect")
                    incorrect_total += 1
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
        row_payload: dict[str, Any] = {
            "student_id": s["student_id"],
            "student": s["student"],
            "attempt_id": aid,
            "correct": correct_total,
            "incorrect": incorrect_total,
            "unanswered": unanswered_total,
            "partial": partial_total,
            "total": fields_total,
            "accuracy": pct,
            "raw_score": s.get("raw_score"),
            "max_score": s.get("max_score"),
            "time_spent_seconds": s.get("time_spent_seconds"),
            "scoring_state": s.get("scoring_state"),
            "rash": None if english else s.get("rash"),
            "cells": cells,
        }
        if english:
            row_payload["english_skills"] = s.get("english_skills")
        rows.append(row_payload)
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

    subject = assessment_subject(test)
    english = is_english_assessment(test)
    pkg = None if english else package_for(test)

    base = item_analysis(test, group=group, teacher=teacher)
    students = _assigned_students(test, group, teacher)
    latest = _latest_attempts(test, [s.pk for s in students], group, teacher)
    finished = _finished(latest)
    # Hydrate student FK on finished attempts from already-fetched students (zero extra queries)
    students_by_id = {s.pk: s for s in students}
    for att in finished:
        if att.student_id in students_by_id:
            att.student = students_by_id[att.student_id]

    results_by_attempt = _prefetched_results_by_attempt([a.pk for a in finished])
    status = completion(test, group, teacher, students=students, latest=latest, results_by_attempt=results_by_attempt)

    # Enrich per-item question difficulty metrics (and calibrated logit when available)
    cal_difficulties: dict[str, Any] = {}
    if not english:
        for res in results_by_attempt.values():
            rev = _latest_revision(res)
            if rev and rev.calibration_id and rev.calibration.difficulties:
                cal_difficulties = rev.calibration.difficulties
                break
    for item in base["items"]:
        acc = item.get("accuracy")
        item["difficulty_p"] = round(acc / 100.0, 3) if acc is not None else None
        item["difficulty_label"] = _difficulty_label(acc)
        num_key = str(item.get("number"))
        if not english and num_key in cal_difficulties and not isinstance(cal_difficulties[num_key], list):
            try:
                item["difficulty_logit"] = float(cal_difficulties[num_key])
            except (TypeError, ValueError):
                pass

    attempt_ids = [a.pk for a in finished]
    essay_criteria = _essay_criterion_averages(attempt_ids)
    historical = _historical_progress(results_by_attempt)
    times = [r["time_spent_seconds"] for r in status["students"] if r.get("time_spent_seconds") is not None]
    scoring_states = [r["scoring_state"] for r in status["students"] if r.get("scoring_state")]

    base["subject"] = subject
    base["test_title"] = test.title
    base["mode_label"] = result_mode_label(test)
    base["is_english"] = english
    base["scoring_mode"] = "english_skill" if english else ("rasch" if pkg is not None else "standard")
    base["scoring_state"] = None if english else (scoring_states[0] if len(set(scoring_states)) == 1 else (
        "MIXED" if scoring_states else resolve_scoring_state(official_national_equivalence=False)
    ))
    base["average_time_seconds"] = round(sum(times) / len(times), 1) if times else None
    base["pending_grading_queue"] = _pending_grading_queue(finished)
    base["essay_criterion_averages"] = essay_criteria
    base["historical_progress"] = historical
    base["completion"] = status
    base["options"] = option_distribution(test, finished)
    base["most_missed"] = most_missed(base["items"])
    if english:
        base["english_summary"] = _english_group_summary(finished)
    elif pkg is not None:
        base["rash_summary"] = _rash_group_summary(test, status, finished, results_by_attempt, essay_criteria, historical)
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
# Canonical .xlsx result columns — identical for every subject and every test.
RESULT_EXPORT_HEADERS = [
    "F.I.Sh.",
    "Fan",
    "Test",
    "Rejim (Exam/Practice)",
    "To'g'ri javoblar",
    "Foiz (%)",
    "RASH ball",
    "Daraja",
    "Sana",
]
EXPORT_SUBJECT_LABELS = {
    "uzbek": "Ona tili",
    "chemistry": "Kimyo",
    "biology": "Biologiya",
    "law": "Huquq",
    "english": "Ingliz tili",
}


def export_subject_label(subject: str | None) -> str:
    raw = (subject or "").strip().lower()
    if not raw:
        return "—"
    return EXPORT_SUBJECT_LABELS.get(raw, raw.title())


def result_mode_label(test) -> str:
    """'Exam' for full mocks / exam-family tests (incl. RASH full packages), else 'Practice'."""
    if test is None:
        return ""
    from apps.tests.rash_policy import package_for

    pkg = None if is_english_assessment(test) else package_for(test)
    if pkg is not None:
        return "Exam" if pkg.mode == pkg.Mode.FULL else "Practice"
    if test.assessment_category == Test.AssessmentCategory.FULL_MOCK:
        return "Exam"
    if test.exam_type in (
        Test.ExamType.IELTS_ACADEMIC,
        Test.ExamType.IELTS_GENERAL,
        Test.ExamType.CEFR_MULTILEVEL,
    ):
        return "Exam"
    if test.mock_code and str(test.mock_code).upper().startswith("#MOCK"):
        return "Exam"
    return "Practice"


def _fmt_export_date(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else ""


def _rash_export_cells(result) -> tuple[str, str]:
    """(calibrated_score, rash_level) from the latest authoritative RASH revision, else blanks."""
    if result is None:
        return "", ""
    rev = _latest_revision(result)
    if rev is None or rev.state != "final" or rev.score is None:
        return "", ""
    return str(rev.score), rev.level or ""


def _band_level(attempt) -> str:
    """IELTS Band / CEFR level label for English attempts."""
    if attempt is None:
        return ""
    band = attempt.band_score
    cefr = attempt.cefr_level or ""
    if band is not None and cefr:
        return f"{float(band):.1f} ({cefr})"
    if band is not None:
        return f"{float(band):.1f}"
    return cefr


def unified_result_rows(
    report: dict[str, Any], title: str
) -> tuple[list[str], list[list[Any]]]:
    """Canonical 9-column result rows for ANY subject/test (one row per assigned student)."""
    subject_label = export_subject_label(report.get("subject"))
    test_title = report.get("test_title") or title
    mode = report.get("mode_label") or ""
    rows: list[list[Any]] = []
    for s in report.get("completion", {}).get("students", []):
        state = s.get("state")
        finished = state in ("completed", "expired")
        rash = s.get("rash") or {}
        if rash:
            calibrated = rash.get("calibrated_score", "") if finished else ""
            level = (
                (rash.get("level") or "")
                if finished and calibrated not in ("", None)
                else ""
            )
        else:
            calibrated = ""
            level = _band_level_from_payload(s.get("english_skills")) if finished else ""
        percentage = s.get("percentage")
        correct = s.get("correct_answers")
        rows.append(
            [
                s.get("student", ""),
                subject_label,
                test_title,
                mode,
                correct if finished and correct is not None else "",
                round(float(percentage), 2) if finished and percentage is not None else "",
                calibrated,
                level,
                _fmt_export_date(s.get("completed_at")),
            ]
        )
    return list(RESULT_EXPORT_HEADERS), rows


def _band_level_from_payload(payload: dict[str, Any] | None) -> str:
    if not payload:
        return ""
    band = payload.get("band_score")
    cefr = payload.get("cefr_level") or ""
    if band is not None and cefr:
        return f"{float(band):.1f} ({cefr})"
    if band is not None:
        return f"{float(band):.1f}"
    return str(cefr)


def _group_rows(report: dict[str, Any]) -> tuple[list[str], list[list[Any]]]:
    if report.get("is_english"):
        header = ["Student", "Status", "Percentage", "IELTS Band", "CEFR", "Started", "Completed"]
        rows = [
            [
                s["student"],
                s["state"],
                s["percentage"] if s["percentage"] is not None else "",
                (s.get("english_skills") or {}).get("band_score", ""),
                (s.get("english_skills") or {}).get("cefr_level", ""),
                s["started_at"].strftime("%Y-%m-%d %H:%M") if s["started_at"] else "",
                s["completed_at"].strftime("%Y-%m-%d %H:%M") if s["completed_at"] else "",
            ]
            for s in report["completion"]["students"]
        ]
        return header, rows
    has_rash = "rash_summary" in report
    if has_rash:
        header = ["Student", "Status", "Scoring State", "Raw Objective", "Essay (/24)", "Calibrated Score", "Grade Band", "Started", "Completed"]
        rows = [
            [
                s["student"],
                s["state"],
                (s.get("rash") or {}).get("scoring_state") or s.get("scoring_state") or "",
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
    """Return (content, content type, file extension).

    The group .xlsx "Report" sheet always uses the canonical 9-column layout
    (F.I.Sh., Fan, Test, Rejim, To'g'ri javoblar, Foiz %, RASH ball, Daraja, Sana)
    so RASH and IELTS/CEFR results export identically for every subject.
    """
    from apps.core.spreadsheet import safe_row

    if fmt == "xlsx" and kind == "group":
        header, rows = unified_result_rows(data, title)
    else:
        header, rows = _group_rows(data) if kind == "group" else _student_rows(data)
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(safe_row(header))
        for row in rows:
            writer.writerow(safe_row(row))
        return ("﻿" + buffer.getvalue()).encode("utf-8"), "text/csv; charset=utf-8", "csv"
    if fmt == "xlsx":
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.title = "Report"
        sheet.append(safe_row([title[:200]]))
        sheet.append(safe_row(header))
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
            [Paragraph(xml_escape("" if v is None else str(v)), cell) for v in row] for row in rows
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
