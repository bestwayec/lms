"""Persistent conversion work and recovery. Each task processes one source."""

from datetime import timedelta
import logging
from uuid import uuid4

from celery import shared_task
from celery.exceptions import SoftTimeLimitExceeded
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.ai_health import record_ai_failure, record_ai_success
from apps.essays.ocr import OCRFailed, OCRUnavailable, OCRValidationError
from apps.tests.ai_converter import convert_document_to_test_data
from apps.tests.converter_batch import answer_key, combine_converted
from apps.tests.import_extract import ImportError_
from apps.tests.models import ConversionJob, ConversionSource
from apps.tests.studio_service import StudioError

logger = logging.getLogger(__name__)
Status = ConversionJob.Status
ACTIVE_STATES = (Status.QUEUED, Status.RUNNING)
MAX_LEASE_RECOVERIES = 2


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


def _complete(job, *, source=None, extraction=None, output=None, failure=""):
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
            source.extraction = extraction
            source.save(update_fields=["extraction"])
            locked.completed_sources += 1
            locked.lease_recoveries = 0
        if failure:
            locked.status = Status.FAILED
        elif output is not None:
            locked.status = Status.COMPLETE
            locked.output = output
            ConversionSource.objects.filter(job=locked).update(extraction={})
        else:
            locked.status = Status.QUEUED
            transaction.on_commit(lambda: enqueue_conversion(locked.pk))
        locked.save()


@shared_task(name="tests.process_conversion_source", acks_late=True, reject_on_worker_lost=True,
             soft_time_limit=95, time_limit=105)
def process_conversion_source(job_id):
    job = _claim(job_id)
    if not job:
        return
    try:
        source = job.sources.filter(is_key=False, position=job.completed_sources).first()
        # The first source can have a position equal to completed_sources after a retry.
        if source:
            if source.content is None:
                raise ImportError_("source_expired")
            result = convert_document_to_test_data(bytes(source.content), source.filename, "", job.subject, mode=job.mode)
            _complete(job, source=source, extraction=result)
            return
        extracted = list(job.sources.filter(is_key=False).values_list("extraction", flat=True))
        key_source = job.sources.filter(is_key=True).first()
        if key_source and key_source.content is None:
            raise ImportError_("source_expired")
        key = answer_key(bytes(key_source.content), key_source.filename) if key_source else None
        output = combine_converted(extracted, key=key)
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
    for job_id in stale.values_list("id", flat=True)[:25]:
        enqueue_conversion(job_id)
    # Raw uploaded sources are short-lived. Completed drafts are independent.
    expired = ConversionJob.objects.exclude(status__in=ACTIVE_STATES).filter(updated_at__lt=now - timedelta(days=1))
    ConversionSource.objects.filter(job__in=expired).exclude(content=None).update(content=None)
    expired.filter(updated_at__lt=now - timedelta(days=30)).delete()
