"""Superadmin attempt and result administration.

Voiding, regrading and answer-key correction never delete answers or results.
Every change stores the previous result values in an append-only
AdministrativeAuditEvent and notifies the student through the outbox when the
outcome they can see changes.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.results.models import VOIDED, Result
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt

FINISHED = (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT, TestAttempt.Status.PENDING_GRADING)
_RESULT_FIELDS = (
    "total_questions", "correct_answers", "wrong_answers", "unanswered", "score", "max_score",
    "percentage", "is_passed", "grading_status", "time_taken_seconds",
)


class AttemptAdminError(ValueError):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _plain(value):
    return str(value) if isinstance(value, Decimal) else value


def result_snapshot(result: Result | None) -> dict[str, Any] | None:
    if result is None:
        return None
    return {field: _plain(getattr(result, field)) for field in _RESULT_FIELDS}


def _result_for(attempt: TestAttempt) -> Result | None:
    return Result.all_objects.filter(attempt=attempt).first()


def attempt_review(attempt: TestAttempt) -> dict[str, Any]:
    """Answers, current result and administrative history for one attempt."""
    answers = (
        StudentAnswer.objects.filter(attempt=attempt)
        .select_related("question")
        .prefetch_related("selected_choices")
        .order_by("question__position", "question_id")
    )
    history = AdministrativeAuditEvent.objects.filter(
        subject_id=attempt.pk, action__startswith="attempt.",
    ).order_by("-created_at")[:50]
    return {
        "attempt": {
            "id": attempt.pk,
            "status": attempt.status,
            "is_preview": attempt.is_preview,
            "started_at": attempt.started_at,
            "completed_at": attempt.completed_at,
            "voided_at": attempt.voided_at,
            "void_reason": attempt.void_reason,
            "student": {"id": attempt.student_id, "name": attempt.student.get_full_name() or attempt.student.email},
            "test": {"id": attempt.test_id, "title": attempt.test.title, "subject": attempt.test.subject},
        },
        "result": result_snapshot(_result_for(attempt)),
        "answers": [
            {
                "question_id": a.question_id,
                "position": a.question.position,
                "question": a.question.text[:300],
                "type": a.question.question_type,
                "selected": [c.text for c in a.selected_choices.all()],
                "text_answer": (a.text_answer or "")[:500],
                "is_correct": a.is_correct,
            }
            for a in answers
        ],
        "history": [
            {"action": e.action, "reason": e.reason, "actor_id": e.actor_id, "created_at": e.created_at, "details": e.details}
            for e in history
        ],
        "can_void": attempt.voided_at is None and not attempt.is_preview and attempt.status != TestAttempt.Status.IN_PROGRESS,
        "can_regrade": attempt.voided_at is None and not attempt.is_preview and attempt.status in FINISHED,
    }


def _notify(attempt: TestAttempt, kind: str) -> None:
    from apps.notifications.models import OutboxMessage
    from apps.notifications.outbox import enqueue

    stamp = timezone.now().strftime("%Y%m%d%H%M%S%f")
    # Transactional outbox: the message commits or rolls back with the change.
    enqueue(
        attempt.student, OutboxMessage.Event.RESULT_CORRECTED,
        f"result-corrected:{attempt.pk}:{kind}:{stamp}",
        {"attempt_id": attempt.pk, "kind": kind},
    )


def _lock_attempt(attempt_id: int) -> TestAttempt:
    return TestAttempt.objects.select_for_update().select_related("test", "student").get(pk=attempt_id)


@transaction.atomic
def void_attempt(attempt_id: int, actor, *, reason: str, notify: bool = True) -> dict[str, Any]:
    attempt = _lock_attempt(attempt_id)
    if attempt.is_preview:
        raise AttemptAdminError("preview", "Ustoz/administrator sinov urinishini bekor qilish shart emas.")
    if attempt.voided_at:
        raise AttemptAdminError("already_voided", "Urinish allaqachon bekor qilingan.")
    if attempt.status == TestAttempt.Status.IN_PROGRESS:
        raise AttemptAdminError("in_progress", "Davom etayotgan urinishni avval yakunlash kerak.")
    result = Result.all_objects.select_for_update().filter(attempt=attempt).first()
    before = result_snapshot(result)
    previous_status = attempt.status
    now = timezone.now()
    TestAttempt.objects.filter(pk=attempt.pk).update(
        status=TestAttempt.Status.CANCELLED, voided_at=now, void_reason=reason[:500], is_passed=False,
    )
    if result is not None:
        Result.all_objects.filter(pk=result.pk).update(grading_status=VOIDED, is_passed=False)
    from apps.tests.reconciliation import reconcile_academic_change

    reconcile = reconcile_academic_change(
        attempt_ids=[attempt.pk],
        test_ids=[attempt.test_id],
        student_ids=[attempt.student_id],
        actor=actor,
        reason=reason,
    )
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=attempt.pk, action="attempt.voided", reason=reason,
        details={"test_id": attempt.test_id, "student_id": attempt.student_id,
                 "previous_status": previous_status, "result_before": before, "reconcile": reconcile},
    )
    if notify:
        _notify(attempt, "voided")
    return {"voided": True, "result_before": before, "reconcile": reconcile}


def _regrade_locked(attempt: TestAttempt) -> tuple[dict | None, dict | None]:
    """Re-run the standard grading pipeline, keeping timing and suppressing rewards."""
    from apps.tests.services import SubmitAttemptService

    result = Result.all_objects.select_for_update().filter(attempt=attempt).first()
    before = result_snapshot(result)
    status, completed_at = attempt.status, attempt.completed_at
    time_taken = result.time_taken_seconds if result else None
    # An in-memory preview flag makes the pipeline skip XP, certificates and
    # result notifications, which the student already received once.
    attempt.is_preview = True
    try:
        outcome = SubmitAttemptService._grade_attempt(attempt)
    finally:
        attempt.is_preview = False
    updates: dict[str, Any] = {}
    if completed_at is not None:
        updates["completed_at"] = completed_at
    elif outcome.grading_status == "graded":
        updates["completed_at"] = timezone.now()
    # Keep attempt.status and result.grading_status strictly aligned:
    # never force COMPLETED/TIMEOUT if written grading is still pending.
    if outcome.grading_status == "pending_grading":
        updates["status"] = TestAttempt.Status.PENDING_GRADING
    elif status == TestAttempt.Status.TIMEOUT:
        updates["status"] = TestAttempt.Status.TIMEOUT
    else:
        updates["status"] = TestAttempt.Status.COMPLETED
    TestAttempt.objects.filter(pk=attempt.pk).update(**updates)
    if time_taken is not None:
        Result.all_objects.filter(attempt=attempt).update(time_taken_seconds=time_taken)
    from apps.tests.rash_policy import package_for

    if package_for(attempt.test) is not None:
        from apps.tests.rash_results import update_rash_result

        update_rash_result(attempt.pk)
    return before, result_snapshot(_result_for(attempt))


@transaction.atomic
def regrade_attempt(attempt_id: int, actor, *, reason: str, notify: bool = True) -> dict[str, Any]:
    attempt = _lock_attempt(attempt_id)
    if attempt.voided_at or attempt.is_preview or attempt.status not in FINISHED:
        raise AttemptAdminError("not_regradable", "Faqat yakunlangan, bekor qilinmagan urinishni qayta baholash mumkin.")
    before, after = _regrade_locked(attempt)
    from apps.tests.reconciliation import reconcile_academic_change

    reconcile = reconcile_academic_change(
        attempt_ids=[attempt.pk],
        test_ids=[attempt.test_id],
        student_ids=[attempt.student_id],
        actor=actor,
        reason=reason,
    )
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=attempt.pk, action="attempt.regraded", reason=reason,
        details={"test_id": attempt.test_id, "student_id": attempt.student_id, "result_before": before, "result_after": after},
    )
    changed = before != after
    if notify and changed:
        _notify(attempt, "regraded")
    return {"changed": changed, "result_before": before, "result_after": after, "reconcile": reconcile}


@transaction.atomic
def correct_answer_key(question_id: int, actor, *, reason: str, correct_choice_ids=None, correct_text=None,
                       notify: bool = True) -> dict[str, Any]:
    """Fix a wrong key in place (no rows deleted) and regrade every finished attempt."""
    question = Question.objects.select_for_update().select_related("test").get(pk=question_id)
    test = Test.objects.select_for_update().get(pk=question.test_id)
    if TestAttempt.objects.filter(test=test, is_preview=False, status=TestAttempt.Status.IN_PROGRESS).exists():
        raise AttemptAdminError("active_attempts", "Faol urinishlar tugaguncha javob kalitini o'zgartirib bo'lmaydi.")
    before = {
        "correct_choice_ids": sorted(question.choices.filter(is_correct=True).values_list("pk", flat=True)),
        "correct_text": question.correct_text,
    }
    if correct_choice_ids is not None:
        ids = {int(pk) for pk in correct_choice_ids}
        valid = set(question.choices.values_list("pk", flat=True))
        if not ids or not ids <= valid:
            raise AttemptAdminError("invalid_choices", "To'g'ri variant(lar)ni shu savoldan tanlang.")
        if question.question_type in ("single", "MULTIPLE_CHOICE") and len(ids) != 1:
            raise AttemptAdminError("invalid_choices", "Bitta javobli savolda faqat bitta to'g'ri variant bo'ladi.")
        Choice.objects.filter(question=question).update(is_correct=False)
        Choice.objects.filter(question=question, pk__in=ids).update(is_correct=True)
    if correct_text is not None:
        text = str(correct_text).strip()
        if not text or len(text) > 255:
            raise AttemptAdminError("invalid_text", "To'g'ri javob matni 1–255 belgidan iborat bo'lishi kerak.")
        question.correct_text = text
        question.save(update_fields=["correct_text"])
    if correct_choice_ids is None and correct_text is None:
        raise AttemptAdminError("no_change", "Yangi javob kalitini kiriting.")
    after = {
        "correct_choice_ids": sorted(question.choices.filter(is_correct=True).values_list("pk", flat=True)),
        "correct_text": question.correct_text,
    }
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=question.pk, action="question.key_corrected", reason=reason,
        details={"test_id": test.pk, "key_before": before, "key_after": after},
    )
    attempts = list(TestAttempt.objects.select_for_update().filter(
        test=test, is_preview=False, voided_at__isnull=True, status__in=FINISHED,
    ).select_related("test", "student").order_by("pk"))
    changed = 0
    for attempt in attempts:
        result_before, result_after = _regrade_locked(attempt)
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk, subject_id=attempt.pk, action="attempt.regraded", reason=reason,
            details={"test_id": test.pk, "student_id": attempt.student_id, "question_id": question.pk,
                     "result_before": result_before, "result_after": result_after},
        )
        if result_before != result_after:
            changed += 1
            if notify:
                _notify(attempt, "regraded")
    from apps.tests.reconciliation import reconcile_academic_change

    reconcile = reconcile_academic_change(
        attempt_ids=[a.pk for a in attempts],
        test_ids=[test.pk],
        student_ids=[a.student_id for a in attempts],
        actor=actor,
        reason=reason,
    )
    return {"regraded": len(attempts), "changed": changed, "key_before": before, "key_after": after, "reconcile": reconcile}
