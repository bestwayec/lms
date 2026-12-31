"""Wave A services: BMB CBT telemetry, cognitive diagnostics, item analysis, and Smart Error Notebook."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, InvalidOperation
import re
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone

from apps.tests.models import (
    ErrorNotebookEntry,
    Question,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.scoring import (
    evaluate_text_answer,
    grade_gap_fill,
    grade_matching,
    normalize_text,
    parse_matching_matrix,
    unify_apostrophes,
)

MAX_QUESTION_TIME_MS = 7_200_000  # 2 hours hard cap per question
MAX_CHANGE_COUNT = 500
STAGE_INTERVAL_DAYS: dict[int, int] = {
    1: 1,  # Stage 0 -> 1: review in +1 day
    2: 3,  # Stage 1 -> 2: review in +3 days
    3: 7,  # Stage 2 -> 3: mastered (+7 days)
}
_NUMERIC_RE = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")


def sanitize_time_spent_ms(raw: Any) -> int:
    """Clamp client-reported per-question time (ms) to a safe non-negative range."""
    if raw in (None, ""):
        return 0
    try:
        val = int(round(float(raw)))
    except (TypeError, ValueError):
        return 0
    if val < 0:
        return 0
    return min(val, MAX_QUESTION_TIME_MS)


def sanitize_change_count(raw: Any) -> int:
    """Clamp client-reported answer change counter to a safe non-negative SmallInt range."""
    if raw in (None, ""):
        return 0
    try:
        val = int(raw)
    except (TypeError, ValueError):
        return 0
    if val < 0:
        return 0
    return min(val, MAX_CHANGE_COUNT)


def extract_accepted_text_variants(question: Question) -> list[str]:
    """Return all accepted open-answer variants for BMB 33-35 short-answer questions."""
    variants: list[str] = []
    raw_correct = str(getattr(question, "correct_text", "") or "").strip()
    if raw_correct:
        if "|" in raw_correct:
            variants.extend(part.strip() for part in raw_correct.split("|") if part.strip())
        elif ";" in raw_correct and "a)" not in raw_correct.lower():
            variants.extend(part.strip() for part in raw_correct.split(";") if part.strip())
        else:
            variants.append(raw_correct)

    cfg = question.config if isinstance(question.config, dict) else {}
    for key in ("accepted_answers", "accepted_variants", "alternatives", "correct_answers"):
        extra = cfg.get(key)
        if isinstance(extra, list):
            for item in extra:
                text = str(item or "").strip()
                if text:
                    variants.append(text)
        elif isinstance(extra, str) and extra.strip():
            variants.append(extra.strip())

    seen: set[str] = set()
    deduped: list[str] = []
    for v in variants:
        key_norm = v.lower()
        if key_norm not in seen:
            seen.add(key_norm)
            deduped.append(v)
    return deduped


def _decimal_equal(a: str, b: str) -> bool:
    if not (_NUMERIC_RE.match(a) and _NUMERIC_RE.match(b)):
        return False
    try:
        return Decimal(a.replace(",", ".")) == Decimal(b.replace(",", "."))
    except InvalidOperation:
        return False


def evaluate_bmb_short_answer(
    given_text: Any,
    accepted_variants: list[str],
    *,
    case_sensitive: bool = False,
    word_limit_rule: str | None = None,
) -> bool:
    """BMB open short-answer evaluator: whitespace/case/apostrophe/decimal (',' vs '.') + multi-variant."""
    if not accepted_variants:
        return False
    if evaluate_text_answer(
        given_text,
        accepted_variants,
        case_sensitive=case_sensitive,
        word_limit_rule=word_limit_rule,
    ):
        return True

    given_clean = unify_apostrophes(normalize_text(given_text, case_sensitive=case_sensitive))
    if not given_clean:
        return False
    given_compact = re.sub(r"\s+", "", given_clean)
    for variant in accepted_variants:
        var_clean = unify_apostrophes(normalize_text(variant, case_sensitive=case_sensitive))
        if not var_clean:
            continue
        if _decimal_equal(given_compact, re.sub(r"\s+", "", var_clean)):
            return True
    return False


def build_answer_snapshot(
    *,
    choice_ids: list[int] | None = None,
    text_answer: str = "",
    gap_answers: dict[Any, Any] | None = None,
    matching: dict[Any, Any] | None = None,
) -> dict[str, Any]:
    """Compact deterministic snapshot of a student's first non-empty response."""
    clean_choices = sorted({int(cid) for cid in (choice_ids or []) if str(cid).isdigit()})
    clean_text = str(text_answer or "").strip()
    clean_gaps = (
        {str(k): str(v or "").strip() for k, v in gap_answers.items() if str(v or "").strip()}
        if isinstance(gap_answers, dict)
        else {}
    )
    clean_matching = (
        {str(k): v for k, v in matching.items() if v not in (None, "")}
        if isinstance(matching, dict)
        else {}
    )
    if not (clean_choices or clean_text or clean_gaps or clean_matching):
        return {}
    return {
        "choice_ids": clean_choices,
        "text_answer": clean_text,
        "gap_answers": clean_gaps,
        "matching": clean_matching,
    }


def evaluate_snapshot_correct(
    question: Question,
    snapshot: dict[str, Any],
    *,
    correct_choice_ids: set[int] | None = None,
    gaps_by_pos: dict[int, list[str]] | None = None,
    correct_pairs: dict[int, int | None] | None = None,
    subject_eval: str | None = None,
) -> bool | None:
    """Evaluate a saved first-answer snapshot using canonical grading rules."""
    if not isinstance(snapshot, dict) or not snapshot:
        return None
    qtype = question.question_type
    cfg = question.config if isinstance(question.config, dict) else {}
    case_sensitive = bool(cfg.get("case_sensitive", False))

    if qtype in (Question.QuestionType.WRITTEN, Question.QuestionType.SPEAKING_PROMPT):
        return None

    if qtype in (Question.QuestionType.GAP_FILL, Question.QuestionType.INLINE_GAP_FILL):
        raw_gaps = snapshot.get("gap_answers") or {}
        if not raw_gaps:
            return None
        parsed_gaps = {int(k): str(v) for k, v in raw_gaps.items() if str(k).isdigit()}
        blanks = gaps_by_pos if gaps_by_pos is not None else {}
        if not blanks:
            return None
        gs = grade_gap_fill(blanks, parsed_gaps, question.points, case_sensitive=case_sensitive, subject=subject_eval)
        return gs.fully_correct

    if qtype in (Question.QuestionType.MATCHING, Question.QuestionType.LEGACY_MATCHING):
        raw_match = snapshot.get("matching") or {}
        if not raw_match:
            return None
        parsed_match = {
            int(k): (int(v) if str(v).isdigit() else None)
            for k, v in raw_match.items()
            if str(k).isdigit()
        }
        pairs = correct_pairs if correct_pairs is not None else {}
        if not pairs:
            return None
        ms = grade_matching(pairs, parsed_match, question.points)
        return ms.fully_correct

    if qtype == Question.QuestionType.MATCHING_MATRIX:
        raw_text = str(snapshot.get("text_answer") or "").strip()
        if not raw_text:
            return None
        key_map = parse_matching_matrix(question.correct_text or "")
        given_map = parse_matching_matrix(raw_text)
        if not key_map:
            return None
        return all(given_map.get(k) == v for k, v in key_map.items())

    if qtype in (
        Question.QuestionType.TEXT_MATCH,
        Question.QuestionType.SHORT_ANSWER,
        Question.QuestionType.MAP_LABELING,
        Question.QuestionType.HEADING_MATCHING,
    ) or (
        question.correct_text
        and not (correct_choice_ids if correct_choice_ids is not None else set())
    ):
        raw_text = str(snapshot.get("text_answer") or "").strip()
        if not raw_text:
            return None
        accepted = extract_accepted_text_variants(question)
        return evaluate_bmb_short_answer(raw_text, accepted, case_sensitive=case_sensitive)

    # Objective choice questions (single / multiple / TFNG / MCQ)
    chosen = {int(c) for c in (snapshot.get("choice_ids") or []) if str(c).isdigit()}
    if not chosen:
        return None
    expected = (
        correct_choice_ids
        if correct_choice_ids is not None
        else set(question.choices.filter(is_correct=True).values_list("id", flat=True))
    )
    if not expected:
        return None
    return chosen == expected


def evaluate_single_question_submission(
    question: Question,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Grade one student retry payload (Error Notebook drill) cleanly on the server."""
    choice_ids = payload.get("choice_ids")
    if choice_ids is None and payload.get("choice_id") is not None:
        choice_ids = [payload["choice_id"]]
    if isinstance(choice_ids, (int, str)):
        choice_ids = [int(choice_ids)] if str(choice_ids).isdigit() else []
    elif isinstance(choice_ids, list):
        choice_ids = [int(c) for c in choice_ids if str(c).isdigit()]
    else:
        choice_ids = []

    text_answer = str(payload.get("text_answer") or payload.get("text") or "").strip()
    gap_answers = payload.get("gap_answers") if isinstance(payload.get("gap_answers"), dict) else {}
    matching = payload.get("matching") if isinstance(payload.get("matching"), dict) else {}

    correct_choice_ids = set(
        question.choices.filter(is_correct=True).values_list("id", flat=True)
    )
    gaps_by_pos: dict[int, list[str]] = {}
    if question.question_type in (Question.QuestionType.GAP_FILL, Question.QuestionType.INLINE_GAP_FILL):
        for b in question.gap_blanks.all():
            gaps_by_pos.setdefault(b.position, []).append(b.answer_text)

    correct_pairs: dict[int, int | None] = {}
    if question.question_type in (Question.QuestionType.MATCHING, Question.QuestionType.LEGACY_MATCHING):
        for p in question.matching_prompts.select_related("correct_pair").all():
            correct_pairs[p.id] = p.correct_pair.correct_option_id if hasattr(p, "correct_pair") else None

    snapshot = build_answer_snapshot(
        choice_ids=choice_ids,
        text_answer=text_answer,
        gap_answers=gap_answers,
        matching=matching,
    )
    verdict = evaluate_snapshot_correct(
        question,
        snapshot,
        correct_choice_ids=correct_choice_ids,
        gaps_by_pos=gaps_by_pos,
        correct_pairs=correct_pairs,
    )
    return {
        "is_correct": bool(verdict),
        "correct_choice_ids": sorted(correct_choice_ids),
        "correct_text": question.correct_text or "",
        "accepted_variants": extract_accepted_text_variants(question),
        "explanation": question.explanation or "",
    }


def build_cognitive_diagnostics(attempt: TestAttempt | None) -> dict[str, Any]:
    """Compute per-attempt cognitive pacing & second-guessing telemetry for Results."""
    if attempt is None:
        return {
            "answered_with_timing": 0,
            "avg_time_ms": 0,
            "avg_time_seconds": 0.0,
            "total_tracked_ms": 0,
            "slowest_questions": [],
            "right_to_wrong_count": 0,
            "wrong_to_right_count": 0,
            "total_answer_changes": 0,
            "coaching_hint_key": "cog_hint_balanced",
        }

    answers = list(
        attempt.answers.select_related("question").order_by("question__position", "id")
    )
    timed = [a for a in answers if (a.time_spent_ms or 0) > 0]
    total_ms = sum(int(a.time_spent_ms or 0) for a in timed)
    avg_ms = int(round(total_ms / len(timed))) if timed else 0
    total_changes = sum(int(a.change_count or 0) for a in answers)

    right_to_wrong = 0
    wrong_to_right = 0
    for a in answers:
        if a.first_choice_correct is True and a.is_correct is False:
            right_to_wrong += 1
        elif a.first_choice_correct is False and a.is_correct is True:
            wrong_to_right += 1

    slowest_sorted = sorted(
        timed,
        key=lambda a: (int(a.time_spent_ms or 0), a.question.position or 0),
        reverse=True,
    )[:3]
    slowest_questions = [
        {
            "question_id": a.question_id,
            "question_number": a.question.position or 0,
            "text_preview": (a.question.text or "").strip()[:110],
            "time_spent_ms": int(a.time_spent_ms or 0),
            "time_spent_seconds": round(int(a.time_spent_ms or 0) / 1000.0, 1),
            "change_count": int(a.change_count or 0),
            "is_correct": a.is_correct,
        }
        for a in slowest_sorted
    ]

    if right_to_wrong >= 2 or (right_to_wrong > 0 and right_to_wrong > wrong_to_right):
        hint_key = "cog_hint_second_guess"
    elif avg_ms >= 90_000:
        hint_key = "cog_hint_pacing_slow"
    elif wrong_to_right >= 2:
        hint_key = "cog_hint_strong_recovery"
    else:
        hint_key = "cog_hint_balanced"

    return {
        "answered_with_timing": len(timed),
        "avg_time_ms": avg_ms,
        "avg_time_seconds": round(avg_ms / 1000.0, 1),
        "total_tracked_ms": total_ms,
        "slowest_questions": slowest_questions,
        "right_to_wrong_count": right_to_wrong,
        "wrong_to_right_count": wrong_to_right,
        "total_answer_changes": total_changes,
        "coaching_hint_key": hint_key,
    }


def build_teacher_item_analysis(test: Test) -> dict[str, Any]:
    """Psychometric per-question item analysis computed from real non-preview attempts."""
    questions = list(test.questions.prefetch_related("choices").order_by("position", "id"))
    q_ids = [q.id for q in questions]

    valid_attempt_statuses = (
        TestAttempt.Status.COMPLETED,
        TestAttempt.Status.TIMEOUT,
        TestAttempt.Status.PENDING_GRADING,
    )
    ans_base = StudentAnswer.objects.filter(
        attempt__test=test,
        attempt__is_preview=False,
        attempt__voided_at__isnull=True,
        attempt__status__in=valid_attempt_statuses,
        question_id__in=q_ids,
    )

    stats_by_q: dict[int, dict[str, Any]] = {}
    if q_ids:
        agg_rows = ans_base.values("question_id").annotate(
            attempt_count=Count("id"),
            correct_count=Count("id", filter=Q(is_correct=True)),
            avg_time_ms=Avg("time_spent_ms", filter=Q(time_spent_ms__gt=0)),
            avg_changes=Avg("change_count"),
        )
        for row in agg_rows:
            stats_by_q[int(row["question_id"])] = row

    choice_counts: dict[int, int] = {}
    if q_ids:
        through = StudentAnswer.selected_choices.through
        valid_answer_ids = ans_base.values("id")
        for row in (
            through.objects.filter(studentanswer_id__in=valid_answer_ids)
            .values("choice_id")
            .annotate(c=Count("id"))
        ):
            choice_counts[int(row["choice_id"])] = int(row["c"])

    total_attempts_on_test = TestAttempt.objects.filter(
        test=test,
        is_preview=False,
        voided_at__isnull=True,
        status__in=valid_attempt_statuses,
    ).count()

    items: list[dict[str, Any]] = []
    flagged_count = 0
    for idx, q in enumerate(questions, start=1):
        row = stats_by_q.get(q.id, {})
        att_cnt = int(row.get("attempt_count") or 0)
        corr_cnt = int(row.get("correct_count") or 0)
        accuracy = round((corr_cnt / att_cnt) * 100.0, 1) if att_cnt > 0 else 0.0
        p_value = round(corr_cnt / att_cnt, 3) if att_cnt > 0 else 0.0
        avg_ms = int(round(float(row.get("avg_time_ms") or 0.0)))
        avg_changes = round(float(row.get("avg_changes") or 0.0), 2)

        choices_list = list(q.choices.all().order_by("position", "id"))
        distractors: list[dict[str, Any]] = []
        max_wrong_picks = 0
        correct_picks = 0
        for c_idx, ch in enumerate(choices_list):
            picks = choice_counts.get(ch.id, 0)
            pct = round((picks / att_cnt) * 100.0, 1) if att_cnt > 0 else 0.0
            label = chr(65 + c_idx) if c_idx < 26 else str(c_idx + 1)
            if ch.is_correct:
                correct_picks += picks
            else:
                max_wrong_picks = max(max_wrong_picks, picks)
            distractors.append(
                {
                    "choice_id": ch.id,
                    "label": label,
                    "text": (ch.text or "")[:120],
                    "is_correct": bool(ch.is_correct),
                    "count": picks,
                    "percentage": pct,
                }
            )

        flagged_low = att_cnt > 0 and accuracy < 20.0
        potentially_miskeyed = bool(
            att_cnt >= 3 and accuracy < 20.0 and max_wrong_picks > correct_picks
        )
        if flagged_low:
            flagged_count += 1

        items.append(
            {
                "question_id": q.id,
                "question_number": q.position or idx,
                "text": (q.text or "").strip(),
                "question_type": q.question_type,
                "attempt_count": att_cnt,
                "correct_count": corr_cnt,
                "accuracy_rate": accuracy,
                "p_value": p_value,
                "avg_time_ms": avg_ms,
                "avg_time_seconds": round(avg_ms / 1000.0, 1),
                "avg_changes": avg_changes,
                "distractor_distribution": distractors,
                "flagged_low_accuracy": flagged_low,
                "potentially_miskeyed": potentially_miskeyed,
            }
        )

    return {
        "test_id": test.id,
        "test_title": test.title,
        "total_attempts": total_attempts_on_test,
        "total_questions": len(items),
        "flagged_count": flagged_count,
        "items": items,
    }


def enroll_attempt_errors_to_notebook(attempt: TestAttempt) -> int:
    """Idempotently enroll wrong objective questions from ``attempt`` into ``ErrorNotebookEntry``.

    Uses a single batched SELECT FOR UPDATE + bulk_update + bulk_create so submitting
    a 45–90 question exam stays O(1) in SQL queries.
    """
    if attempt is None or attempt.is_preview or attempt.voided_at is not None:
        return 0
    now = timezone.now()
    wrong_qids = list(
        attempt.answers.filter(is_correct=False)
        .exclude(
            question__question_type__in=(
                Question.QuestionType.WRITTEN,
                Question.QuestionType.SPEAKING_PROMPT,
            )
        )
        .values_list("question_id", flat=True)
        .distinct()
    )
    if not wrong_qids:
        return 0

    with transaction.atomic():
        existing_map = {
            e.question_id: e
            for e in ErrorNotebookEntry.objects.select_for_update(of=("self",)).filter(
                user=attempt.student,
                question_id__in=wrong_qids,
            )
        }
        to_update: list[ErrorNotebookEntry] = []
        to_create: list[ErrorNotebookEntry] = []
        for qid in wrong_qids:
            existing = existing_map.get(qid)
            if existing is not None:
                if existing.last_attempt_id == attempt.pk:
                    continue
                existing.source_test = attempt.test
                existing.last_attempt = attempt
                existing.wrong_count = int(existing.wrong_count or 0) + 1
                existing.mastery_stage = 0
                existing.is_mastered = False
                existing.next_review_at = now
                existing.updated_at = now
                to_update.append(existing)
            else:
                to_create.append(
                    ErrorNotebookEntry(
                        user=attempt.student,
                        question_id=qid,
                        source_test=attempt.test,
                        last_attempt=attempt,
                        wrong_count=1,
                        mastery_stage=0,
                        next_review_at=now,
                        is_mastered=False,
                    )
                )

        if to_update:
            ErrorNotebookEntry.objects.bulk_update(
                to_update,
                [
                    "source_test",
                    "last_attempt",
                    "wrong_count",
                    "mastery_stage",
                    "is_mastered",
                    "next_review_at",
                    "updated_at",
                ],
            )
        if to_create:
            ErrorNotebookEntry.objects.bulk_create(to_create, ignore_conflicts=True)

    return len(to_update) + len(to_create)


def _serialize_notebook_entry(entry: ErrorNotebookEntry, *, now=None) -> dict[str, Any]:
    now = now or timezone.now()
    q = entry.question
    choices = [
        {"id": c.id, "text": c.text, "position": c.position}
        for c in q.choices.all().order_by("position", "id")
    ]
    prompts = (
        [{"id": p.id, "text": p.text, "position": p.position} for p in q.matching_prompts.all()]
        if q.question_type in (Question.QuestionType.MATCHING, Question.QuestionType.LEGACY_MATCHING)
        else []
    )
    options = (
        [{"id": o.id, "text": o.text, "position": o.position} for o in q.matching_options.all()]
        if q.question_type in (Question.QuestionType.MATCHING, Question.QuestionType.LEGACY_MATCHING)
        else []
    )
    return {
        "id": entry.pk,
        "question_id": q.pk,
        "question_text": q.text,
        "question_type": q.question_type,
        "choices": choices,
        "matching_prompts": prompts,
        "matching_options": options,
        "source_test_id": entry.source_test_id,
        "source_test_title": entry.source_test.title if entry.source_test_id and entry.source_test else "",
        "subject": (entry.source_test.subject if entry.source_test_id and entry.source_test else "uzbek") or "uzbek",
        "wrong_count": int(entry.wrong_count or 0),
        "mastery_stage": int(entry.mastery_stage or 0),
        "is_mastered": bool(entry.is_mastered),
        "is_due": bool(not entry.is_mastered and entry.next_review_at <= now),
        "next_review_at": entry.next_review_at.isoformat() if entry.next_review_at else None,
        "updated_at": entry.updated_at.isoformat() if entry.updated_at else None,
    }


def list_error_notebook(
    user: Any,
    *,
    subject: str | None = None,
    include_upcoming: bool = False,
) -> dict[str, Any]:
    """Return due ErrorNotebookEntry items plus counts by subject and mastery stage."""
    now = timezone.now()
    base_qs = (
        ErrorNotebookEntry.objects.filter(user=user)
        .select_related("question", "source_test")
        .prefetch_related(
            "question__choices",
            "question__matching_prompts",
            "question__matching_options",
        )
    )
    if subject and subject.strip().lower() not in ("", "all"):
        base_qs = base_qs.filter(source_test__subject=subject.strip().lower())

    all_entries = list(base_qs)
    due_entries = [e for e in all_entries if not e.is_mastered and e.next_review_at <= now]
    active_entries = [e for e in all_entries if not e.is_mastered]
    mastered_count = sum(1 for e in all_entries if e.is_mastered)

    counts_by_subject: dict[str, int] = {}
    counts_by_stage: dict[str, int] = {"0": 0, "1": 0, "2": 0, "3": 0}
    for e in all_entries:
        subj = (e.source_test.subject if e.source_test_id and e.source_test else "uzbek") or "uzbek"
        if not e.is_mastered and e.next_review_at <= now:
            counts_by_subject[subj] = counts_by_subject.get(subj, 0) + 1
        stage_key = str(min(3, max(0, int(e.mastery_stage or 0))))
        counts_by_stage[stage_key] = counts_by_stage.get(stage_key, 0) + 1

    visible = active_entries if include_upcoming else due_entries
    return {
        "due_count": len(due_entries),
        "total_active": len(active_entries),
        "mastered_count": mastered_count,
        "counts_by_subject": counts_by_subject,
        "counts_by_stage": counts_by_stage,
        "items": [_serialize_notebook_entry(e, now=now) for e in visible[:100]],
    }


def practice_error_notebook_entry(
    user: Any,
    entry_id: int,
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    """Atomically evaluate one Error Notebook drill attempt and advance/reset SM-2-lite stage."""
    now = timezone.now()
    with transaction.atomic():
        entry = (
            ErrorNotebookEntry.objects.select_for_update(of=("self",))
            .select_related("question", "source_test")
            .filter(pk=entry_id, user=user)
            .first()
        )
        if entry is None:
            return None

        graded = evaluate_single_question_submission(entry.question, payload)
        is_correct = bool(graded["is_correct"])

        if is_correct:
            next_stage = min(3, int(entry.mastery_stage or 0) + 1)
            interval_days = STAGE_INTERVAL_DAYS.get(next_stage, 7)
            entry.mastery_stage = next_stage
            entry.next_review_at = now + timedelta(days=interval_days)
            entry.is_mastered = next_stage >= 3
        else:
            entry.mastery_stage = 0
            entry.wrong_count = int(entry.wrong_count or 0) + 1
            entry.next_review_at = now + timedelta(days=1)
            entry.is_mastered = False

        entry.save(
            update_fields=[
                "mastery_stage",
                "wrong_count",
                "next_review_at",
                "is_mastered",
                "updated_at",
            ]
        )

        return {
            "id": entry.pk,
            "question_id": entry.question_id,
            "is_correct": is_correct,
            "mastery_stage": entry.mastery_stage,
            "is_mastered": entry.is_mastered,
            "wrong_count": entry.wrong_count,
            "next_review_at": entry.next_review_at.isoformat(),
            "explanation": graded["explanation"],
            "correct_choice_ids": graded["correct_choice_ids"],
            "correct_text": graded["correct_text"],
        }
