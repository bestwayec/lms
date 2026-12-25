"""Server-authoritative flexible exam timer & live time control service."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent

ALLOWED_DURATION_PRESETS: tuple[int, ...] = (30, 45, 60, 90, 120, 150, 180)
MIN_CUSTOM_DURATION = 5
MAX_CUSTOM_DURATION = 360
DEFAULT_RASCH_DURATION = 120
GRACE_SECONDS = 15

VALID_TIME_ACTIONS: frozenset[str] = frozenset(
    {"pause", "resume", "add_minutes", "set_remaining_minutes", "force_finish"}
)


def validate_duration_minutes(
    duration_minutes: Any,
    *,
    is_untimed: bool = False,
) -> tuple[int | None, bool]:
    """Validate presets (30..180), custom (5..360), or untimed mode."""
    if is_untimed or duration_minutes is None or duration_minutes == "" or str(duration_minutes).lower() == "unlimited":
        return None, True
    try:
        minutes = int(duration_minutes)
    except (TypeError, ValueError) as exc:
        raise ValueError("Duration must be an integer between 5 and 360, or untimed.") from exc
    if minutes < MIN_CUSTOM_DURATION or minutes > MAX_CUSTOM_DURATION:
        raise ValueError(f"Duration must be between {MIN_CUSTOM_DURATION} and {MAX_CUSTOM_DURATION} minutes.")
    return minutes, False


def compute_attempt_deadline(
    started_at: datetime,
    duration_minutes: int | None,
    *,
    available_until: datetime | None = None,
    is_untimed: bool = False,
) -> datetime | None:
    """Compute server-authoritative deadline_at for a new TestAttempt."""
    if is_untimed or duration_minutes is None or duration_minutes <= 0:
        return None
    candidates = [started_at + timedelta(minutes=int(duration_minutes))]
    if available_until is not None:
        candidates.append(available_until)
    return min(candidates)


def get_remaining_seconds(attempt: Any, *, now: datetime | None = None) -> int | None:
    """Pure server-clock remaining seconds calculator."""
    if getattr(attempt, "is_untimed", False):
        return None
    deadline = getattr(attempt, "deadline", None) or getattr(attempt, "deadline_at", None)
    if deadline is None:
        return None
    paused_at = getattr(attempt, "paused_at", None)
    anchor = paused_at if paused_at is not None else (now or timezone.now())
    return max(0, int((deadline - anchor).total_seconds()))


def check_attempt_mutation_allowed(
    attempt: Any,
    *,
    now: datetime | None = None,
    grace_seconds: int = GRACE_SECONDS,
) -> tuple[bool, str | None, int | None]:
    """Verify whether draft/answer saves are permitted on ``attempt``.

    Returns ``(allowed, error_code, remaining_seconds)``.
    """
    current = now or timezone.now()
    remaining = get_remaining_seconds(attempt, now=current)
    if getattr(attempt, "paused_at", None) is not None:
        return False, "ATTEMPT_PAUSED", remaining
    if getattr(attempt, "is_untimed", False):
        return True, None, None
    deadline = getattr(attempt, "deadline", None) or getattr(attempt, "deadline_at", None)
    if deadline is not None and current > (deadline + timedelta(seconds=grace_seconds)):
        return False, "ATTEMPT_EXPIRED", 0
    return True, None, remaining


def can_control_exam_time(user: Any, test: Any) -> bool:
    """Superadmin: FULL control on all exams. Teacher: owned tests/groups only."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False) or is_platform_admin(user):
        return True
    if getattr(user, "role", "") != "teacher":
        return False
    course = getattr(test, "course", None)
    if course is not None and getattr(course, "teacher_id", None) == user.pk:
        return True
    if getattr(test, "created_by_id", None) == user.pk:
        return True
    from apps.courses.models import Homework

    return Homework.objects.filter(test=test, group__teacher_id=user.pk).exists()


def _serialize_timer_state(attempt: Any, *, now: datetime | None = None) -> dict[str, Any]:
    current = now or timezone.now()
    return {
        "attempt_id": attempt.pk,
        "status": attempt.status,
        "is_untimed": bool(attempt.is_untimed),
        "is_paused": attempt.paused_at is not None,
        "paused_at": attempt.paused_at.isoformat() if attempt.paused_at else None,
        "deadline_at": attempt.deadline_at.isoformat() if attempt.deadline_at else None,
        "total_paused_seconds": int(attempt.total_paused_seconds or 0),
        "extra_seconds": int(attempt.extra_seconds or 0),
        "remaining_seconds": get_remaining_seconds(attempt, now=current),
        "server_time": current.isoformat(),
    }


def apply_time_control(
    attempt_id: int,
    action: str,
    *,
    actor: Any,
    minutes: int | None = None,
    reason: str = "",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Atomically apply pause / resume / add_minutes / set_remaining_minutes / force_finish."""
    from apps.tests.models import TestAttempt
    from apps.tests.services import SubmitAttemptService

    if action not in VALID_TIME_ACTIONS:
        raise ValueError("INVALID_TIME_ACTION")
    if action in ("add_minutes", "set_remaining_minutes"):
        if minutes is None or int(minutes) < 1 or int(minutes) > 180:
            raise ValueError("INVALID_MINUTES")
        minutes = int(minutes)

    current = now or timezone.now()
    force_submit = False

    with transaction.atomic():
        attempt = (
            TestAttempt.objects.select_for_update(of=("self",))
            .select_related("test", "student")
            .get(pk=attempt_id)
        )
        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            return _serialize_timer_state(attempt, now=current)

        before = _serialize_timer_state(attempt, now=current)
        if action == "pause":
            if attempt.paused_at is None:
                attempt.paused_at = current
                if attempt.deadline_at is None and not attempt.is_untimed:
                    attempt.deadline_at = attempt.deadline
                attempt.save(update_fields=["paused_at", "deadline_at"])
        elif action == "resume":
            if attempt.paused_at is not None:
                paused_delta = max(0, int((current - attempt.paused_at).total_seconds()))
                attempt.total_paused_seconds = int(attempt.total_paused_seconds or 0) + paused_delta
                if attempt.deadline_at is not None:
                    attempt.deadline_at = attempt.deadline_at + timedelta(seconds=paused_delta)
                attempt.paused_at = None
                attempt.save(update_fields=["paused_at", "total_paused_seconds", "deadline_at"])
        elif action == "add_minutes":
            delta_sec = minutes * 60
            base_dl = attempt.deadline_at or attempt.deadline or current
            attempt.deadline_at = base_dl + timedelta(seconds=delta_sec)
            attempt.extra_seconds = int(attempt.extra_seconds or 0) + delta_sec
            attempt.is_untimed = False
            attempt.save(update_fields=["deadline_at", "extra_seconds", "is_untimed"])
        elif action == "set_remaining_minutes":
            delta_sec = minutes * 60
            attempt.deadline_at = current + timedelta(seconds=delta_sec)
            attempt.is_untimed = False
            ms = dict(attempt.media_state or {})
            ms["time_control_override"] = True
            attempt.media_state = ms
            attempt.save(update_fields=["deadline_at", "is_untimed", "media_state"])
        elif action == "force_finish":
            force_submit = True

        if not force_submit:
            after = _serialize_timer_state(attempt, now=current)
            AdministrativeAuditEvent.objects.create(
                actor_id=actor.pk,
                subject_id=attempt.pk,
                action=f"time_{action}"[:40],
                reason=(reason or "")[:500],
                details={"test_id": attempt.test_id, "before": before, "after": after},
            )
            return after

    # force_finish runs idempotent transactional submit outside the lock block above
    SubmitAttemptService.execute(attempt_id, attempt.student)
    attempt.refresh_from_db()
    after = _serialize_timer_state(attempt, now=current)
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=attempt.pk,
        action="time_force_finish",
        reason=(reason or "")[:500],
        details={"test_id": attempt.test_id, "after": after},
    )
    return after


def apply_bulk_time_control(
    test: Any,
    action: str,
    *,
    actor: Any,
    group_id: int | None = None,
    minutes: int | None = None,
    reason: str = "",
) -> dict[str, Any]:
    """Apply a live time-control action to all active attempts of an exam."""
    from apps.tests.models import TestAttempt

    qs = TestAttempt.objects.filter(
        test=test,
        status=TestAttempt.Status.IN_PROGRESS,
        voided_at__isnull=True,
        is_preview=False,
    )
    if group_id is not None:
        qs = qs.filter(classroom_group_id=group_id)

    attempt_ids = list(qs.values_list("id", flat=True))
    results: list[dict[str, Any]] = []
    for aid in attempt_ids:
        results.append(
            apply_time_control(aid, action, actor=actor, minutes=minutes, reason=reason)
        )

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=test.pk,
        action=f"bulk_time_{action}"[:40],
        reason=(reason or "")[:500],
        details={
            "test_id": test.pk,
            "group_id": group_id,
            "minutes": minutes,
            "affected_count": len(results),
        },
    )
    return {
        "action": action,
        "test_id": test.pk,
        "group_id": group_id,
        "affected_count": len(results),
        "attempts": results,
    }


def list_active_attempts_for_exam(test: Any, *, group_id: int | None = None) -> list[dict[str, Any]]:
    from django.db.models import Count
    from apps.tests.models import TestAttempt

    total_questions = test.questions.count()
    qs = (
        TestAttempt.objects.filter(
            test=test,
            status=TestAttempt.Status.IN_PROGRESS,
            voided_at__isnull=True,
            is_preview=False,
        )
        .select_related("student")
        .annotate(answered_count=Count("answers"))
        .order_by("started_at")
    )
    if group_id is not None:
        qs = qs.filter(classroom_group_id=group_id)

    now = timezone.now()
    rows: list[dict[str, Any]] = []
    for att in qs:
        rows.append(
            {
                "attempt_id": att.pk,
                "user_id": att.student_id,
                "full_name": att.student.get_full_name() or att.student.email,
                "started_at": att.started_at.isoformat() if att.started_at else None,
                "deadline_at": att.deadline_at.isoformat() if att.deadline_at else None,
                "remaining_seconds": get_remaining_seconds(att, now=now),
                "is_paused": att.paused_at is not None,
                "is_untimed": bool(att.is_untimed),
                "extra_seconds": int(att.extra_seconds or 0),
                "answered_count": int(getattr(att, "answered_count", 0) or 0),
                "total_questions": total_questions,
            }
        )
    return rows
