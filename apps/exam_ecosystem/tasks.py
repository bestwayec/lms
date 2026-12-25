"""Celery tasks for server-authoritative exam lifecycle management."""

from __future__ import annotations

import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(name="exam_ecosystem.auto_finish_expired_attempts")
def auto_finish_expired_attempts(batch_size: int = 50) -> dict[str, int]:
    """Finish expired, unpaused, timed IN_PROGRESS attempts using SKIP LOCKED."""
    from apps.tests.models import TestAttempt
    from apps.tests.services import SubmitAttemptService

    now = timezone.now()
    finished = 0
    errors = 0

    with transaction.atomic():
        locked = list(
            TestAttempt.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("student")
            .filter(
                status=TestAttempt.Status.IN_PROGRESS,
                is_untimed=False,
                paused_at__isnull=True,
                deadline_at__isnull=False,
                deadline_at__lte=now,
                voided_at__isnull=True,
                is_preview=False,
            )
            .order_by("deadline_at")[: max(1, min(int(batch_size or 50), 200))]
        )
        targets = [(att.pk, att.student) for att in locked]

    for attempt_id, student in targets:
        try:
            SubmitAttemptService.execute(attempt_id, student)
            finished += 1
        except Exception:
            errors += 1
            logger.exception("auto_finish_expired_attempts failed for attempt=%s", attempt_id)

    return {"checked": len(targets), "finished": finished, "errors": errors}
