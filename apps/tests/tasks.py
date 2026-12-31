"""Persistent conversion work and recovery. A worker leases one source or PDF page."""

from datetime import timedelta
import logging
from pathlib import Path
from uuid import uuid4

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.ai_health import record_ai_failure, record_ai_success
from apps.essays.ocr import OCRFailed, OCRUnavailable, OCRValidationError
from apps.payments.ai_quota import refund_feature_cap
from apps.tests.ai_converter import MAX_SCANNED_PAGES, convert_document_to_test_data
from apps.tests.converter_batch import answer_key_detailed, combine_converted
from apps.tests.converter_pdf import assemble_pdf, page_metadata_from_pages, prepare_pages, recognize_page
from apps.tests.import_extract import ImportError_
from apps.tests.models import ConversionJob, ConversionSource
from apps.tests.studio_service import StudioError

logger = logging.getLogger(__name__)
Status = ConversionJob.Status
ACTIVE_STATES = (Status.QUEUED, Status.RUNNING)
MAX_LEASE_RECOVERIES = 2
REFUNDABLE_ERRORS = frozenset({
    "ocr_unavailable",
    "ocr_failed",
    "conversion_timeout",
    "invalid_image",
    "mode_requires_scan",
    "mode_requires_text",
    "file_corrupt",
    "unsupported_format",
    "unsupported_key_format",
    "too_many_scan_pages",
    "import_text_too_long",
    "extension_mismatch",
})


def enqueue_conversion(job_id):
    try:
        process_conversion_source.delay(job_id)
    except Exception:
        # Beat recovers queued work if the broker is temporarily unavailable.
        logger.warning("Conversion job %s remains queued", job_id)


def _claim(job_id):
    with transaction.atomic():
        job = ConversionJob.objects.select_for_update().filter(pk=job_id).first()
        now = timezone.now()
        if not job or (job.status != Status.QUEUED and not (
            job.status == Status.RUNNING and job.expires_at and job.expires_at <= now
        )):
            return None
        if not job.owner.is_active:
            job.status = Status.CANCELLED
            job.save(update_fields=["status", "updated_at"])
            return None
        if job.status == Status.RUNNING:
            if job.lease_recoveries >= MAX_LEASE_RECOVERIES:
                job.status = Status.FAILED
                job.error_code = "conversion_timeout"
                job.run_id = None
                job.expires_at = None
                job.save(update_fields=["status", "error_code", "run_id", "expires_at", "updated_at"])
                return None
            job.lease_recoveries += 1
        job.run_id = uuid4()
        job.status = Status.RUNNING
        job.expires_at = now + timedelta(minutes=4)
        job.save(update_fields=["run_id", "status", "expires_at", "lease_recoveries", "updated_at"])
        return job


def _complete(job, *, source=None, extraction=None, pages=None, page_metadata=None, output=None, failure=""):
    refund_owner = None
    with transaction.atomic():
        locked = ConversionJob.objects.select_for_update().filter(
            pk=job.pk, run_id=job.run_id, status=Status.RUNNING,
        ).first()
        if not locked:
            return
        locked.run_id = None
        locked.expires_at = None
        locked.error_code = failure
        if source is not None:
            update_source_fields = []
            if extraction is not None:
                source.extraction = extraction
                update_source_fields.append("extraction")
                locked.completed_sources += 1
            if pages is not None:
                source.pdf_pages = pages
                update_source_fields.append("pdf_pages")
            if page_metadata is not None:
                source.page_metadata = page_metadata
                update_source_fields.append("page_metadata")
            elif pages is not None:
                source.page_metadata = page_metadata_from_pages(pages, locked.mode)
                update_source_fields.append("page_metadata")
            if update_source_fields:
                source.save(update_fields=update_source_fields)
            locked.lease_recoveries = 0
        if failure:
            locked.status = Status.FAILED
            if locked.retries == 0 and failure in REFUNDABLE_ERRORS:
                refund_owner = locked.owner
        elif output is not None:
            locked.status = Status.COMPLETE
            locked.output = output
        else:
            locked.status = Status.QUEUED
            transaction.on_commit(lambda: enqueue_conversion(locked.pk))
        locked.save()
    if refund_owner is not None:
        try:
            refund_feature_cap(refund_owner, "converter")
        except Exception:
            logger.warning("Could not refund converter cap for job=%s", job.pk)


def _job_scanned_page_count(job: ConversionJob, current_pages: list[dict] | None = None, current_source_id: int | None = None) -> int:
    total = 0
    for src in job.sources.filter(is_key=False).only("id", "pdf_pages", "filename"):
        if current_pages is not None and src.pk == current_source_id:
            total += sum(1 for p in current_pages if p.get("ocr"))
        elif src.pdf_pages:
            total += sum(1 for p in src.pdf_pages if p.get("ocr"))
        elif Path(src.filename).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
            total += 1
    return total


@shared_task(name="tests.process_conversion_source", acks_late=True, reject_on_worker_lost=True,
             soft_time_limit=95, time_limit=105)
def process_conversion_source(job_id):
    job = _claim(job_id)
    if not job:
        return
    try:
        source = job.sources.filter(is_key=False, extraction={}).order_by("position").first()
        if source:
            if source.content is None:
                raise ImportError_("source_expired")
            data = bytes(source.content)
            if Path(source.filename).suffix.lower() == ".pdf":
                if not source.pdf_pages:
                    pages = prepare_pages(data, source.filename, job.mode)
                    if _job_scanned_page_count(job, current_pages=pages, current_source_id=source.pk) > MAX_SCANNED_PAGES:
                        raise ImportError_("too_many_scan_pages", limit=MAX_SCANNED_PAGES)
                    _complete(job, source=source, pages=pages, page_metadata=page_metadata_from_pages(pages, job.mode))
                    return
                pending = next((i for i, page in enumerate(source.pdf_pages) if page["text"] is None), None)
                if pending is not None:
                    recognize_page(data, source.pdf_pages, pending, job.mode, subject=job.subject)
                    _complete(
                        job,
                        source=source,
                        pages=source.pdf_pages,
                        page_metadata=page_metadata_from_pages(source.pdf_pages, job.mode),
                    )
                    return
                result = assemble_pdf(data, source, job, source.pdf_pages)
            else:
                result = convert_document_to_test_data(data, source.filename, "", job.subject, mode=job.mode)
            _complete(job, source=source, extraction=result)
            return
        extracted = list(job.sources.filter(is_key=False).order_by("position").values_list("extraction", flat=True))
        key_source = job.sources.filter(is_key=True).first()
        if key_source and key_source.content is None:
            raise ImportError_("source_expired")
        key_info = answer_key_detailed(bytes(key_source.content), key_source.filename) if key_source else None
        output = combine_converted(extracted, key_info=key_info)
    except (ImportError_, StudioError) as exc:
        _complete(job, failure=exc.code)
    except (OCRUnavailable, OCRFailed, OCRValidationError, SoftTimeLimitExceeded) as exc:
        error = {
            OCRUnavailable: "ocr_unavailable", OCRValidationError: "invalid_image",
            SoftTimeLimitExceeded: "conversion_timeout",
        }.get(type(exc), "ocr_failed")
        record_ai_failure("converter", error)
        _complete(job, failure=error)
    except Exception as exc:
        logger.warning("Conversion job %s failed (%s)", job_id, type(exc).__name__)
        _complete(job, failure="conversion_failed")
    else:
        record_ai_success("converter")
        _complete(job, output=output)


@shared_task(name="tests.recover_conversion_jobs")
def recover_conversion_jobs():
    now = timezone.now()
    stale = ConversionJob.objects.filter(
        Q(status=Status.QUEUED, updated_at__lt=now - timedelta(minutes=2))
        | Q(status=Status.RUNNING, expires_at__lt=now),
    ).order_by("updated_at")
    stale_ids = list(stale.values_list("id", flat=True)[:25])
    if stale_ids:
        ConversionJob.objects.filter(pk__in=stale_ids).update(updated_at=now)
    for job_id in stale_ids:
        enqueue_conversion(job_id)
    # Raw uploaded sources are short-lived. Completed drafts are independent.
    expired = ConversionJob.objects.exclude(status__in=ACTIVE_STATES).filter(updated_at__lt=now - timedelta(days=1))
    ConversionSource.objects.filter(job__in=expired).exclude(content=None).update(content=None, pdf_pages=[], extraction={})
    expired.filter(updated_at__lt=now - timedelta(days=30)).delete()


@shared_task(name="tests.finalize_national_mock")
def finalize_national_mock_task(event_id: int, force: bool = False) -> dict:
    """Idempotently finalize one National Mock event (auto-submit + 1PL+PCM Rasch + QR certs)."""
    from apps.tests.national_mock import finalize_national_mock_event

    return finalize_national_mock_event(event_id, force=force)


@shared_task(name="tests.finalize_ended_national_mocks")
def finalize_ended_national_mocks_task() -> dict:
    """Periodic Celery Beat task: finalize all National Mock events whose ends_at window has closed."""
    from apps.tests.models import NationalMockEvent
    from apps.tests.national_mock import finalize_national_mock_event

    now = timezone.now()
    due_ids = list(
        NationalMockEvent.objects.filter(
            ends_at__lte=now,
            status__in=[
                NationalMockEvent.Status.SCHEDULED,
                NationalMockEvent.Status.LIVE,
                NationalMockEvent.Status.GRADING,
            ],
        ).values_list("id", flat=True)[:20]
    )
    finalized: list[int] = []
    errors: list[dict] = []
    for event_id in due_ids:
        try:
            finalize_national_mock_event(event_id, force=False)
            finalized.append(event_id)
        except Exception as exc:
            logger.warning(
                "Auto-finalize national mock %s failed: %s",
                event_id,
                type(exc).__name__,
                exc_info=True,
            )
            errors.append({"event_id": event_id, "error": type(exc).__name__})
    return {"checked": len(due_ids), "finalized": finalized, "errors": errors}

