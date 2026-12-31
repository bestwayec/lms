"""Unified Post-Exam 1PL+PCM Rasch + AI Essay Grading + Live Leaderboard Engine.

Finalizes Live PIN & Group exams atomically:
1. Locks the LivePinSession row with ``select_for_update(of=("self",))`` (never locks outer joins).
2. Auto-submits any remaining ``IN_PROGRESS`` participant attempts.
3. Grades any ungraded essay submissions (question type ``essay`` / ``written`` / #45 or
   ``linked_essay_topic``) via ``grade_essay_with_rubric_safe`` so one slow/failed AI call
   never crashes the Rasch batch.
4. Calibrates the cohort via ``calibrate_pcm_jmle`` (with anchored small-cohort fallback
   when N < 30, including 2..4 student groups) and combines test + essay scores onto the
   official ``A+`` / ``A`` / ``B+`` / ``B`` / ``C+`` / ``C`` scale.
5. Persists ``rasch_score``, ``rasch_grade``, ``writing_score`` (essay score), and rank,
   builds a strictly PII-free leaderboard (ZERO ``.tma`` emails or phones), and queues
   idempotent automatic Telegram report delivery for the assigned teacher.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent
from apps.exam_ecosystem.models import (
    LivePinEvent,
    LivePinParticipant,
    LivePinSession,
    UnifiedExamResult,
)
from apps.exam_ecosystem.rasch_pcm import (
    calibrate_pcm_jmle,
    combine_test_and_essay_tscore,
    compute_dtm_scores,
)
from apps.exam_ecosystem.services import sync_attempt_to_unified_result
from apps.results.models import Result
from apps.tests.models import (
    Choice,
    ExamWrittenBridge,
    Question,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.national_mock import format_date_dmy, safe_public_display_name

logger = logging.getLogger(__name__)

ESSAY_QUESTION_TYPES = frozenset({"essay", "written", "ESSAY", "WRITTEN"})
GRADE_BUCKETS = ("A+", "A", "B+", "B", "C+", "C", "NO_CERT")


def _is_admin(user: Any) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(
        is_platform_admin(user)
        or getattr(user, "is_superuser", False)
        or getattr(user, "role", "") == "admin"
    )


def can_manage_session(user: Any, session: LivePinSession) -> bool:
    """Strict teacher/admin RBAC for session finalization & host controls."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if _is_admin(user):
        return True
    if session.host_teacher_id == user.pk:
        return True
    test = getattr(session, "test", None)
    if test is not None:
        if getattr(test, "assigned_teacher_id", None) == user.pk:
            return True
        if getattr(test, "created_by_id", None) == user.pk:
            return True
        if getattr(getattr(test, "course", None), "teacher_id", None) == user.pk:
            return True
    if session.group_id and getattr(session.group, "teacher_id", None) == user.pk:
        return True
    return False


def can_view_session_leaderboard(user: Any, session: LivePinSession) -> bool:
    """Host/admin always allowed; enrolled participants allowed after finalization."""
    if can_manage_session(user, session):
        return True
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if session.status not in (LivePinSession.Status.ENDED, LivePinSession.Status.CALIBRATED):
        return False
    return (
        LivePinParticipant.objects.filter(session=session, user=user)
        .exclude(status=LivePinParticipant.Status.KICKED)
        .exists()
    )


def _test_has_essay(test: Test) -> bool:
    if getattr(test, "linked_essay_topic_id", None):
        return True
    return test.questions.filter(question_type__in=list(ESSAY_QUESTION_TYPES)).exists()


def _resolve_essay_rubric(test: Test) -> Any | None:
    from apps.essays.models import EssayRubric

    subj = (getattr(test, "subject", "") or "uzbek").strip().lower()
    rubric = (
        EssayRubric.objects.filter(is_active=True, subject__iexact=subj)
        .order_by("-id")
        .first()
    )
    if rubric is None:
        rubric = EssayRubric.objects.filter(is_active=True).order_by("-id").first()
    return rubric


def _grade_attempt_essay_if_needed(
    attempt: TestAttempt,
    test: Test,
    *,
    force_regrade: bool = False,
) -> tuple[float | None, str]:
    """Ensure any submitted essay response on ``attempt`` is graded via AI rubric grader.

    Returns ``(essay_score_24, essay_status)`` where status is one of:
    ``"graded"``, ``"pending_regrade"``, or ``"none"``.
    """
    from apps.essays.rubric_grader import grade_essay_with_rubric_safe

    # 1. Check existing graded ExamWrittenBridge / EssaySubmission
    bridge = (
        ExamWrittenBridge.objects.select_related("essay_submission")
        .filter(attempt=attempt)
        .order_by("-id")
        .first()
    )
    if bridge is not None and bridge.essay_submission_id:
        sub = bridge.essay_submission
        existing_score = getattr(sub, "final_score", None) or getattr(sub, "ai_score", None)
        if existing_score is not None and float(existing_score) > 0 and not force_regrade:
            return round(float(existing_score), 2), "graded"

    # 2. Check existing Result.writing_score if already graded and not forcing regrade
    res = Result.all_objects.filter(attempt=attempt).first()
    if res is not None and res.writing_score and float(res.writing_score) > 0 and not force_regrade:
        return round(float(res.writing_score), 2), "graded"

    # 3. Locate student essay answer (essay/written question or question #45 with written text)
    essay_ans = (
        StudentAnswer.objects.select_related("question")
        .filter(attempt=attempt)
        .filter(question__question_type__in=list(ESSAY_QUESTION_TYPES))
        .order_by("question__position", "id")
        .first()
    )
    if essay_ans is None:
        essay_ans = (
            StudentAnswer.objects.select_related("question")
            .filter(attempt=attempt, question__position=45)
            .exclude(written_text="")
            .first()
        )

    essay_text = ""
    if essay_ans is not None:
        if isinstance(essay_ans.ai_feedback, dict) and not force_regrade:
            fb_score = essay_ans.ai_feedback.get("total_score")
            if fb_score is not None:
                try:
                    return round(float(fb_score), 2), "graded"
                except (TypeError, ValueError):
                    pass
        essay_text = (essay_ans.written_text or essay_ans.text_answer or "").strip()
    elif bridge is not None and bridge.essay_submission_id:
        essay_text = (getattr(bridge.essay_submission, "essay_text", "") or "").strip()

    if not essay_text or len(essay_text) < 20:
        return None, "none"

    rubric = _resolve_essay_rubric(test)
    if rubric is None:
        return None, "pending_regrade"

    topic_title = ""
    if getattr(test, "linked_essay_topic", None) is not None:
        topic_title = str(test.linked_essay_topic.title or "")
    elif essay_ans is not None:
        topic_title = str(essay_ans.question.text or "")[:200]

    graded = grade_essay_with_rubric_safe(
        essay_text,
        rubric,
        topic_title=topic_title,
        user=attempt.student,
        include_corrected_essay=False,
    )
    if not graded.get("ok") or graded.get("total_score") is None:
        if essay_ans is not None:
            essay_ans.ai_feedback = {
                **(essay_ans.ai_feedback if isinstance(essay_ans.ai_feedback, dict) else {}),
                "status": "pending_regrade",
                "error_code": graded.get("error_code", "grading_failed_retryable"),
            }
            essay_ans.save(update_fields=["ai_feedback"])
        return None, "pending_regrade"

    raw_total = float(graded["total_score"])
    raw_max = float(graded.get("max_total_score") or getattr(rubric, "max_score", 24) or 24.0)
    score_24 = round(max(0.0, min(24.0, (raw_total / max(raw_max, 1.0)) * 24.0)), 2)

    if essay_ans is not None:
        essay_ans.ai_feedback = {
            "status": "graded",
            "total_score": score_24,
            "max_score": 24.0,
            "overall_feedback": str(graded.get("overall_feedback") or "")[:2000],
            "criteria_scores": graded.get("criteria_scores") or [],
        }
        essay_ans.save(update_fields=["ai_feedback"])

    if bridge is not None and bridge.essay_submission_id:
        sub = bridge.essay_submission
        sub.ai_score = Decimal(f"{score_24:.2f}")
        if hasattr(sub, "status"):
            sub.status = "graded"
            sub.save(update_fields=["ai_score", "status"])
        else:
            sub.save(update_fields=["ai_score"])

    return score_24, "graded"


def _resolve_session_teacher(session: LivePinSession) -> Any:
    test = getattr(session, "test", None)
    if test is not None and getattr(test, "assigned_teacher", None) is not None:
        return test.assigned_teacher
    if getattr(session, "host_teacher", None) is not None:
        return session.host_teacher
    if getattr(session, "group", None) is not None and getattr(session.group, "teacher", None) is not None:
        return session.group.teacher
    if test is not None and getattr(test, "created_by", None) is not None:
        return test.created_by
    return None


def _evaluate_objective_matrix(
    test: Test,
    parts: list[LivePinParticipant],
) -> tuple[list[str], list[int], list[list[int]], list[list[str]], list[int]]:
    """Build objective item score matrix supporting MCQ, short-answer, and dual_open_calc a/b."""
    from apps.tests.group_rasch_service import _evaluate_attempt_item_vector, _extract_scorable_items

    objective_questions = [
        q
        for q in test.questions.prefetch_related("choices").order_by("position", "id")
        if (q.question_type or "") not in ESSAY_QUESTION_TYPES
    ]
    all_items = _extract_scorable_items(test)
    obj_qids = {q.pk for q in objective_questions}
    items = [it for it in all_items if it.question_id in obj_qids]

    correct_choice_ids_by_qid: dict[int, set[int]] = {}
    for qid, cid in Choice.objects.filter(
        question__test=test,
        question_id__in=obj_qids,
        is_correct=True,
    ).values_list("question_id", "id"):
        correct_choice_ids_by_qid.setdefault(qid, set()).add(cid)

    labels = [it.key for it in items]
    max_scores = [1] * len(items)
    matrix: list[list[int]] = []
    missed_per_part: list[list[str]] = []
    correct_counts: list[int] = []

    for part in parts:
        ans_map = {
            a.question_id: a
            for a in StudentAnswer.objects.filter(attempt_id=part.attempt_id).prefetch_related("selected_choices")
        }
        vec, missed, _picked = _evaluate_attempt_item_vector(items, ans_map, correct_choice_ids_by_qid)
        row = [1 if vec.get(k) else 0 for k in labels]
        matrix.append(row)
        missed_per_part.append(missed)
        correct_counts.append(sum(row))

    return labels, max_scores, matrix, missed_per_part, correct_counts


def finalize_session_rasch_and_essays(
    session: LivePinSession,
    actor: Any,
    *,
    lang: str = "uz",
    force_regrade_essays: bool = False,
    auto_deliver_telegram: bool = True,
) -> dict[str, Any]:
    """Atomically auto-submit open attempts, grade essays, run 1PL+PCM Rasch, and queue Telegram report."""
    from apps.exam_ecosystem.live_pin import _append_event
    from apps.tests.services import SubmitAttemptService

    now = timezone.now()

    # Step 1: Lock the LivePinSession row with of=("self",) (no outer join locks!)
    with transaction.atomic():
        locked = LivePinSession.objects.select_for_update(of=("self",)).get(pk=session.pk)
        test = Test.objects.select_related("assigned_teacher", "created_by", "course", "linked_essay_topic").get(
            pk=locked.test_id
        )

        if locked.ended_at is None:
            locked.ended_at = now
            locked.paused_at = None
            if locked.status in LivePinSession.ACTIVE_STATUSES:
                locked.status = LivePinSession.Status.ENDED
            locked.save(update_fields=["status", "ended_at", "paused_at", "updated_at"])

        parts = list(
            locked.participants.exclude(status=LivePinParticipant.Status.KICKED)
            .select_related("user", "attempt")
            .order_by("id")
        )

        # Auto-submit any remaining IN_PROGRESS attempts safely
        for part in parts:
            if part.attempt is not None and part.attempt.status == TestAttempt.Status.IN_PROGRESS:
                try:
                    SubmitAttemptService.execute(part.attempt_id, part.user)
                    part.attempt.refresh_from_db()
                except Exception:
                    logger.exception("Finalize auto-submit failed for attempt=%s", part.attempt_id)
            if part.status != LivePinParticipant.Status.SUBMITTED:
                part.status = LivePinParticipant.Status.SUBMITTED
                part.submitted_at = part.submitted_at or now
                part.save(update_fields=["status", "submitted_at"])

        scored_parts = [p for p in parts if p.attempt_id is not None]
        has_essay = _test_has_essay(test)

        # Step 2: AI Essay Grading (safe fallback per participant so batch never crashes)
        essay_results: dict[int, tuple[float | None, str]] = {}
        if has_essay:
            for part in scored_parts:
                try:
                    essay_results[part.pk] = _grade_attempt_essay_if_needed(
                        part.attempt,
                        test,
                        force_regrade=force_regrade_essays,
                    )
                except Exception:
                    logger.exception("Essay AI grading failed for attempt=%s", part.attempt_id)
                    essay_results[part.pk] = (None, "pending_regrade")

        # Step 3: 1PL+PCM Rasch cohort calibration (handles N >= 1 cleanly via anchored fallback)
        labels, max_scores, matrix, missed_per_part, correct_counts = _evaluate_objective_matrix(
            test, scored_parts
        )
        total_items = len(labels)

        if scored_parts and total_items >= 1:
            cal = calibrate_pcm_jmle(matrix, max_scores, item_labels=labels, lang=lang)
        else:
            cal = {
                "calibration_mode": "anchored_preliminary",
                "mu": 0.0,
                "sigma": 1.0,
                "persons": [],
                "item_diagnostics": [],
                "broken_key_items": [],
            }

        grade_distribution: dict[str, int] = {g: 0 for g in GRADE_BUCKETS}
        leaderboard: list[dict[str, Any]] = []

        for idx, part in enumerate(scored_parts):
            p = cal["persons"][idx] if idx < len(cal["persons"]) else {
                "raw_score": correct_counts[idx],
                "max_score": max(total_items, 1),
                "score_pct": round((correct_counts[idx] / max(total_items, 1)) * 100.0, 1),
                "t_score_75": 0.0,
                "grade_label": "NO_CERT",
                "theta": 0.0,
                "se": 1.0,
                "why_this_grade": {},
            }
            essay_score, essay_status = essay_results.get(part.pk, (None, "none"))
            t_test = float(p["t_score_75"])

            if has_essay and essay_score is not None:
                combined = combine_test_and_essay_tscore(t_test, essay_score, essay_status="graded")
                final_score = float(combined["combined_t_score"] or t_test)
                final_grade = str(combined["grade_label"] or p["grade_label"] or "NO_CERT")
            else:
                final_score = round(t_test, 2)
                final_grade = str(p["grade_label"] or "NO_CERT")

            grade_distribution[final_grade] = grade_distribution.get(final_grade, 0) + 1
            trust_score = int(getattr(part.attempt, "integrity_score", 100) or 100)
            clean_name = safe_public_display_name(part.user)

            # Sync Attempt, Result & UnifiedExamResult
            att = part.attempt
            att.rasch_score = Decimal(f"{final_score:.2f}")
            att.rasch_grade = final_grade
            att.rasch_mode = "official" if cal["calibration_mode"] == "full_pcm_jmle" else "practice"
            att.raw_score = correct_counts[idx]
            att.save(update_fields=["rasch_score", "rasch_grade", "rasch_mode", "raw_score"])

            res = Result.all_objects.filter(attempt_id=att.pk).first()
            if res is not None:
                res.rasch_score = Decimal(f"{final_score:.2f}")
                res.max_rasch_score = Decimal("75.00")
                res.rasch_grade = final_grade
                res.rasch_mode = att.rasch_mode
                res.correct_answers = correct_counts[idx]
                res.total_questions = max(total_items, 1)
                res.wrong_answers = max(total_items - correct_counts[idx], 0)
                res.percentage = Decimal(f"{p['score_pct']:.2f}")
                if essay_score is not None:
                    res.writing_score = Decimal(f"{essay_score:.2f}")
                    res.grading_status = "graded"
                elif essay_status == "pending_regrade":
                    res.grading_status = "pending_grading"
                res.save(
                    update_fields=[
                        "rasch_score",
                        "max_rasch_score",
                        "rasch_grade",
                        "rasch_mode",
                        "correct_answers",
                        "total_questions",
                        "wrong_answers",
                        "percentage",
                        "writing_score",
                        "grading_status",
                    ]
                )
            else:
                res = Result.objects.create(
                    attempt=att,
                    student=part.user,
                    test=test,
                    course=test.course,
                    total_questions=max(total_items, 1),
                    correct_answers=correct_counts[idx],
                    wrong_answers=max(total_items - correct_counts[idx], 0),
                    unanswered=0,
                    score=Decimal(str(correct_counts[idx])),
                    max_score=Decimal(str(max(total_items, 1))),
                    percentage=Decimal(f"{p['score_pct']:.2f}"),
                    is_passed=final_score >= 46.0,
                    rasch_score=Decimal(f"{final_score:.2f}"),
                    max_rasch_score=Decimal("75.00"),
                    rasch_grade=final_grade,
                    rasch_mode=att.rasch_mode,
                    writing_score=Decimal(f"{essay_score:.2f}") if essay_score is not None else Decimal("0.00"),
                    grading_status="pending_grading" if essay_status == "pending_regrade" else "graded",
                )

            uni = sync_attempt_to_unified_result(part.attempt_id)
            if uni is not None:
                uni.source_mode = UnifiedExamResult.SourceMode.PIN_LIVE
                uni.rasch_theta = p["theta"]
                uni.rasch_se = p["se"]
                uni.t_score_75 = final_score
                uni.grade_label = final_grade
                uni.calibration_mode = cal["calibration_mode"]
                uni.explanation_json = p.get("why_this_grade") or {}
                uni.save(
                    update_fields=[
                        "source_mode",
                        "rasch_theta",
                        "rasch_se",
                        "t_score_75",
                        "grade_label",
                        "calibration_mode",
                        "explanation_json",
                        "updated_at",
                    ]
                )

            leaderboard.append(
                {
                    "participant_id": part.pk,
                    "user_id": part.user_id,
                    "attempt_id": part.attempt_id,
                    "display_name": clean_name,
                    "student_name": clean_name,
                    "raw_score": correct_counts[idx],
                    "correct_count": correct_counts[idx],
                    "max_score": max(total_items, 1),
                    "total_questions": total_items,
                    "score_pct": round(float(p["score_pct"]), 1),
                    "accuracy_pct": round(float(p["score_pct"]), 1),
                    "essay_score": essay_score,
                    "essay_status": essay_status,
                    "rasch_score": round(t_test, 2),
                    "t_score_75": round(final_score, 2),
                    "combined_score": round(final_score, 2),
                    "rasch_grade": final_grade,
                    "grade_label": final_grade,
                    "theta": p["theta"],
                    "trust_score": trust_score,
                    "missed_questions": missed_per_part[idx],
                    "dtm_scores": compute_dtm_scores(final_score),
                }
            )

        leaderboard.sort(
            key=lambda r: (
                -(r["combined_score"] or 0.0),
                -r["raw_score"],
                -r["trust_score"],
                r["display_name"].lower(),
            )
        )
        for rank, row in enumerate(leaderboard, start=1):
            row["rank"] = rank

        teacher = _resolve_session_teacher(locked)
        teacher_name = safe_public_display_name(teacher) if teacher is not None else ""
        group_name = locked.group.name if locked.group_id and getattr(locked, "group", None) else ""

        summary = {
            "session_id": locked.pk,
            "pin_code": locked.pin_code,
            "test_id": test.pk,
            "title": locked.title or test.title,
            "subject": test.subject,
            "teacher_name": teacher_name,
            "group_id": locked.group_id,
            "group_name": group_name,
            "date_dmy": format_date_dmy(now),
            "has_essay": has_essay,
            "calibration_mode": cal["calibration_mode"],
            "n_participants": len(scored_parts),
            "mu": cal["mu"],
            "sigma": cal["sigma"],
            "grade_distribution": grade_distribution,
            "leaderboard": leaderboard,
            "item_diagnostics": cal["item_diagnostics"],
            "broken_key_items": cal["broken_key_items"],
            "finalized_at": now.isoformat(),
        }

        locked.status = LivePinSession.Status.CALIBRATED
        locked.calibration_summary_json = summary
        locked.save(update_fields=["status", "calibration_summary_json", "updated_at"])

        _append_event(
            locked,
            LivePinEvent.EventType.SESSION_CALIBRATED,
            {"n_participants": len(scored_parts), "calibration_mode": cal["calibration_mode"]},
        )
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=locked.pk,
            action="live_session_finalize_rasch",
            reason=f"Finalized PIN {locked.pin_code} ({len(scored_parts)} participants)",
            details={
                "calibration_mode": cal["calibration_mode"],
                "has_essay": has_essay,
                "broken_keys": len(cal["broken_key_items"]),
            },
        )

        # Queue automatic Telegram report delivery to the assigned teacher (if linked)
        if auto_deliver_telegram and teacher is not None:
            has_tg = bool(getattr(teacher, "telegram_chat_id", None) or getattr(teacher, "telegram_id", None))
            if has_tg:
                dedup_key = f"session_finalize_report:{locked.pk}:{teacher.pk}"
                t_id = test.pk
                u_id = teacher.pk
                g_id = locked.group_id
                s_id = locked.pk

                def _enqueue_delivery() -> None:
                    try:
                        from apps.results.tasks import send_teacher_exam_report_telegram_task

                        send_teacher_exam_report_telegram_task.delay(
                            t_id,
                            u_id,
                            fmt="both",
                            group_id=g_id,
                            session_id=s_id,
                            lang=lang,
                            dedup_key=dedup_key,
                        )
                    except Exception:
                        logger.warning("Could not enqueue auto Telegram report for session=%s", s_id)

                transaction.on_commit(_enqueue_delivery)

    return summary


def build_session_leaderboard_payload(session: LivePinSession, viewer: Any) -> dict[str, Any]:
    """Return strictly PII-free leaderboard payload for a finalized or active Live PIN session."""
    cal = session.calibration_summary_json if isinstance(session.calibration_summary_json, dict) else {}
    raw_board = cal.get("leaderboard") or []
    teacher = _resolve_session_teacher(session)
    teacher_name = cal.get("teacher_name") or (safe_public_display_name(teacher) if teacher else "")
    group_name = cal.get("group_name") or (
        session.group.name if session.group_id and getattr(session, "group", None) else ""
    )

    # Defensively sanitize every leaderboard row so zero PII (email/.tma/phone) can ever appear
    safe_rows: list[dict[str, Any]] = []
    for row in raw_board:
        safe_rows.append(
            {
                "rank": row.get("rank"),
                "participant_id": row.get("participant_id"),
                "user_id": row.get("user_id"),
                "display_name": row.get("display_name") or row.get("student_name") or "Ishtirokchi",
                "raw_score": row.get("raw_score", 0),
                "correct_count": row.get("correct_count", row.get("raw_score", 0)),
                "max_score": row.get("max_score", 0),
                "total_questions": row.get("total_questions", row.get("max_score", 0)),
                "score_pct": row.get("score_pct", 0.0),
                "accuracy_pct": row.get("accuracy_pct", row.get("score_pct", 0.0)),
                "essay_score": row.get("essay_score"),
                "essay_status": row.get("essay_status", "none"),
                "rasch_score": row.get("rasch_score", row.get("t_score_75", 0.0)),
                "combined_score": row.get("combined_score", row.get("t_score_75", 0.0)),
                "rasch_grade": row.get("rasch_grade") or row.get("grade_label") or "",
                "trust_score": row.get("trust_score", 100),
                "is_me": bool(viewer and getattr(viewer, "pk", None) == row.get("user_id")),
            }
        )

    return {
        "session_id": session.pk,
        "pin_code": session.pin_code,
        "test_id": session.test_id,
        "title": cal.get("title") or session.title,
        "status": session.status,
        "teacher_name": teacher_name,
        "group_id": session.group_id,
        "group_name": group_name,
        "date_dmy": cal.get("date_dmy") or format_date_dmy(session.ended_at or session.created_at),
        "has_essay": bool(cal.get("has_essay", False)),
        "calibration_mode": cal.get("calibration_mode", ""),
        "n_participants": len(safe_rows),
        "grade_distribution": cal.get("grade_distribution") or {g: 0 for g in GRADE_BUCKETS},
        "leaderboard": safe_rows,
    }
