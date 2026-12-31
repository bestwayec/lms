"""
Results Celery tasks — certificate generation and result processing.

Lifecycle:
    1. generate_certificate_task(result_id) — PDF sertifikat yaratish
    2. These are called from notifications.tasks.process_test_result_task

Architecture:
    - Single Responsibility: only generates PDF, does NOT send notifications.
    - Uses @shared_task for loose coupling (no hard dependency on celery app).
    - Retry policy: max 3 retries, 30s delay between retries.
    - Every task logs its progress for debugging.
"""

from __future__ import annotations

import logging
from typing import Any

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(
    bind=True,
    name="results.generate_certificate",
    max_retries=3,
    default_retry_delay=30,
    acks_late=True,
)
def generate_certificate_task(
    self: Any,
    result_id: int,
) -> dict[str, Any]:
    """
    PDF sertifikat generatsiya qilish (mustaqil Celery task).

    Agar Certificate allaqachon mavjud va generated bo'lsa, qayta yaratmaydi.

    Args:
        result_id: Result model ID.

    Returns:
        {
            "status": "completed" | "error",
            "certificate_number": str | None,
            "file_size": int | None,
        }
    """
    from apps.results.models import Result

    try:
        result = Result.objects.select_related(
            "student",
            "test",
            "test__rash_package",
            "course",
        ).get(id=result_id)

        logger.info(
            "Generating certificate: result_id=%d, student=%s, passed=%s",
            result_id,
            result.student.email,
            result.is_passed,
        )

        if not result.is_passed and not result.scoring_version.startswith("rash:"):
            logger.info("Student did not pass — no certificate generated.")
            return {
                "status": "skipped",
                "reason": "not_passed",
                "certificate_number": None,
            }

        from apps.certificates.services.generation import generate_certificate as _gen

        cert, generated = _gen(result)
        if cert is None:
            return {"status": "skipped", "reason": "not_eligible", "certificate_number": None}

        file_size = cert.file.size if cert.file else 0
        logger.info(
            "Certificate generated: %s, file=%s, size=%d bytes",
            cert.certificate_number,
            cert.file.name,
            file_size,
        )

        return {
            "status": "completed" if generated else "already_exists",
            "certificate_number": cert.certificate_number,
            "file_size": file_size,
        }

    except Result.DoesNotExist:
        logger.error("Result not found: id=%d", result_id)
        return {
            "status": "error",
            "message": "Result not found",
            "certificate_number": None,
        }

    except Exception as exc:
        logger.exception(
            "Certificate generation failed: result_id=%d",
            result_id,
        )
        from apps.certificates.services.generation import mark_failed as _mark_failed

        _mark_failed(result_id)

        raise self.retry(exc=exc)


@shared_task(
    bind=True,
    name="results.send_teacher_exam_report_telegram",
    max_retries=2,
    default_retry_delay=30,
    acks_late=True,
)
def send_teacher_exam_report_telegram_task(
    self: Any,
    test_id: int,
    recipient_user_id: int,
    *,
    fmt: str = "both",
    group_id: int | None = None,
    session_id: int | None = None,
    lang: str = "uz",
    dedup_key: str = "",
) -> dict[str, Any]:
    """Automatically deliver PDF + Excel exam reports to a teacher via @grandec_uz_bot."""
    from django.contrib.auth import get_user_model
    from django.core.cache import cache

    from apps.courses.models import StudentGroup
    from apps.exam_ecosystem.models import LivePinSession
    from apps.notifications.management.commands.run_bot import sanitize_bot_error
    from apps.results.report_export import send_teacher_exam_report_telegram
    from apps.tests.models import Test

    if dedup_key:
        cache_key = f"grandec:tg_report_dedup:{dedup_key}"
        if not cache.add(cache_key, "1", timeout=3600):
            return {"sent": True, "deduplicated": True, "code": "DEDUPLICATED"}

    User = get_user_model()
    test = Test.objects.select_related("assigned_teacher", "created_by", "course").filter(pk=test_id).first()
    recipient = User.objects.filter(pk=recipient_user_id, is_active=True).first()
    if test is None or recipient is None:
        return {"sent": False, "code": "NOT_FOUND"}

    group = StudentGroup.objects.filter(pk=group_id).first() if group_id else None
    session = (
        LivePinSession.objects.select_related("host_teacher", "group").filter(pk=session_id).first()
        if session_id
        else None
    )

    try:
        return send_teacher_exam_report_telegram(
            test,
            recipient_user=recipient,
            fmt=fmt,
            group=group,
            session=session,
            lang=lang,
            dedup_key=dedup_key,
        )
    except Exception as exc:
        safe_err = sanitize_bot_error(exc)
        logger.error("Teacher Telegram report task failed: test_id=%s err=%s", test_id, safe_err)
        return {"sent": False, "code": "DELIVERY_FAILED", "error": safe_err}
