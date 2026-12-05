"""The authenticated, teacher-owned Converter job API."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.accounts.models import User
from apps.payments.ai_quota import consume_feature_cap, refund_feature_cap
from apps.essays.ocr import OCRValidationError, normalize_image, validate_image_bytes
from apps.tests.ai_converter import CONVERTER_MODES, DOCUMENT_FORMATS, IMAGE_FORMATS, MAX_SCANNED_PAGES, MAX_UPLOAD_BYTES
from apps.tests.converter_batch import MAX_KEY_BYTES, MAX_SOURCES
from apps.tests.import_extract import MAX_PDF_PAGES
from apps.tests.models import ConversionJob, ConversionSource
from apps.tests.studio_service import MAX_BLOCKS, MAX_OPTIONS, MAX_QUESTIONS, StudioError, normalize_blocks
from apps.tests.tasks import ACTIVE_STATES, enqueue_conversion
from apps.tests.views_studio import IsStudioTeacher

MAX_ACTIVE = 2
MAX_RETRIES = 2
MAX_REVIEW_BYTES = 1024 * 1024
Status = ConversionJob.Status


class ConversionJobThrottle(UserRateThrottle):
    rate = "20/minute"

    def allow_request(self, request, view):
        return request.method == "GET" or super().allow_request(request, view)


class ConversionPreviewThrottle(UserRateThrottle):
    scope = "conversion_preview"
    rate = "60/minute"


class ConversionReviewThrottle(UserRateThrottle):
    scope = "conversion_review"
    rate = "45/minute"


def _job(job, *, detail=False):
    record = {
        "id": job.pk, "status": job.status, "subject": job.subject, "mode": job.mode,
        "completed_sources": job.completed_sources, "total_sources": job.total_sources,
        "error_code": job.error_code, "updated_at": job.updated_at, "retries": job.retries,
    }
    if detail:
        record["sources"] = []
        for source in job.sources.values("id", "position", "filename", "is_key", "size", "pdf_pages"):
            pages = source.pop("pdf_pages")
            source["total_pages"] = len(pages)
            source["completed_pages"] = sum(page["text"] is not None for page in pages)
            source["pending_page"] = next((i + 1 for i, page in enumerate(pages) if page["text"] is None), None)
            source["can_reprocess"] = bool(pages and job.mode != "quick")
            record["sources"].append(source)
        record["output"] = job.output if job.status == Status.COMPLETE else None
        if job.status == Status.COMPLETE:
            record["review"] = job.review_draft or None
        if job.status != Status.COMPLETE and job.completed_sources:
            record["partial"] = [
                {"position": row["position"], "questions_count": row["extraction"]["questions_count"]}
                for row in job.sources.exclude(extraction={}).values("position", "extraction")
            ]
    return record


@api_view(["GET", "POST"])
@permission_classes([IsStudioTeacher])
@throttle_classes([ConversionJobThrottle])
def converter_jobs_view(request):
    if request.method == "GET":
        jobs = ConversionJob.objects.filter(owner=request.user).defer("output", "review_draft").order_by("-pk")[:30]
        return Response({"jobs": [_job(job) for job in jobs]})

    try:
        request_key = UUID(str(request.data.get("request_key", "")))
    except ValueError:
        return Response({"code": "invalid_request_key"}, status=400)
    mode = request.data.get("mode", "auto")
    subject = request.data.get("subject", "uzbek")
    if not isinstance(mode, str) or mode not in CONVERTER_MODES or not isinstance(subject, str) or subject not in (
        "uzbek", "english", "chemistry", "biology", "law",
    ):
        return Response({"code": "invalid_mode"}, status=400)

    files = request.FILES.getlist("file")
    key_file = request.FILES.get("answer_key")
    pasted = request.data.get("text", "")
    if not isinstance(pasted, str):
        return Response({"code": "invalid_text"}, status=400)
    text = pasted.strip().encode("utf-8")
    source_count = len(files) + bool(text)
    if not 1 <= source_count <= MAX_SOURCES:
        return Response({"code": "too_many_sources", "limit": MAX_SOURCES}, status=400)
    total = sum(file.size for file in files) + len(text) + (key_file.size if key_file else 0)
    if total > MAX_UPLOAD_BYTES or (key_file and key_file.size > MAX_KEY_BYTES):
        return Response({"code": "file_too_large"}, status=413)
    if any(Path(file.name).suffix.lower() not in {*DOCUMENT_FORMATS, *IMAGE_FORMATS} or not file.size for file in files):
        return Response({"code": "unsupported_format"}, status=400)
    sources = [(file.name, file.read(), False) for file in files]
    if text:
        sources.append(("pasted-exam.txt", text, False))
    if key_file:
        sources.append((key_file.name, key_file.read(), True))
    digest = sha256(f"{mode}:{subject}".encode())
    for name, content, is_key in sources:
        digest.update(f"{is_key}:{name}:{len(content)}:".encode())
        digest.update(content)
    signature = digest.hexdigest()

    charged = False
    try:
        with transaction.atomic():
            owner = User.objects.select_for_update().get(pk=request.user.pk)
            job = ConversionJob.objects.filter(owner=owner, request_key=request_key).first()
            if job:
                if job.input_digest != signature:
                    return Response({"code": "request_conflict"}, status=409)
                return Response(_job(job, detail=True))
            if ConversionJob.objects.filter(owner=owner, status__in=ACTIVE_STATES).count() >= MAX_ACTIVE:
                return Response({"code": "conversion_concurrency"}, status=429)
            allowed, limit = consume_feature_cap(owner, "converter")
            if not allowed:
                return Response({"code": "daily_limit", "limit": limit}, status=429)
            charged = True
            job = ConversionJob.objects.create(
                owner=owner, request_key=request_key, input_digest=signature, subject=subject, mode=mode, total_sources=source_count,
            )
            ConversionSource.objects.bulk_create([
                ConversionSource(job=job, position=index, filename=name[:200], size=len(content), content=content, is_key=is_key)
                for index, (name, content, is_key) in enumerate(sources)
            ])
            transaction.on_commit(lambda: enqueue_conversion(job.pk))
    except Exception:
        if charged:
            refund_feature_cap(request.user, "converter")
        raise
    job.refresh_from_db()
    return Response(_job(job, detail=True), status=status.HTTP_202_ACCEPTED)


@api_view(["GET", "POST"])
@permission_classes([IsStudioTeacher])
@throttle_classes([ConversionJobThrottle])
def converter_job_view(request, job_id):
    owned = ConversionJob.objects.filter(owner=request.user)
    if request.method == "GET":
        return Response(_job(get_object_or_404(owned, pk=job_id), detail=True))
    action = request.data.get("action")
    with transaction.atomic():
        owner = User.objects.select_for_update().get(pk=request.user.pk)
        job = get_object_or_404(owned.select_for_update(), pk=job_id)
        if action == "cancel" and job.status in ACTIVE_STATES:
            job.status = Status.CANCELLED
            job.run_id = None
            job.expires_at = None
        elif (
            (action == "retry" and job.status in {Status.FAILED, Status.CANCELLED})
            or (action == "reprocess_page" and job.status == Status.COMPLETE)
        ):
            if job.retries >= MAX_RETRIES or job.sources.filter(content=None).exists():
                return Response({"code": "conversion_retry_unavailable"}, status=409)
            if ConversionJob.objects.filter(owner=owner, status__in=ACTIVE_STATES).count() >= MAX_ACTIVE:
                return Response({"code": "conversion_concurrency"}, status=429)
            if action == "reprocess_page":
                source_id, page = request.data.get("source_id"), request.data.get("page")
                if type(source_id) is not int or type(page) is not int or not 0 < source_id < 2**63 or page < 1:
                    return Response({"code": "page_out_of_range"}, status=400)
                source = job.sources.filter(pk=source_id, is_key=False).only("pdf_pages").first()
                if not source or job.mode == "quick" or page > len(source.pdf_pages):
                    return Response({"code": "page_out_of_range"}, status=400)
                selected = source.pdf_pages[page - 1]
                if not selected["ocr"] and sum(item["ocr"] for item in source.pdf_pages) >= MAX_SCANNED_PAGES:
                    return Response({"code": "too_many_scan_pages"}, status=409)
                selected.update(text=None, ocr=True)
                source.pdf_pages[page - 1] = selected
                source.extraction = {}
                source.save(update_fields=["pdf_pages", "extraction"])
                job.completed_sources -= 1
            job.status = Status.QUEUED
            job.error_code = ""
            job.retries += 1
            job.lease_recoveries = 0
            transaction.on_commit(lambda: enqueue_conversion(job_id))
        else:
            return Response({"code": "invalid_job_state"}, status=409)
        job.save()
    job.refresh_from_db()
    return Response(_job(job, detail=True))


@api_view(["PUT"])
@permission_classes([IsStudioTeacher])
@throttle_classes([ConversionReviewThrottle])
def converter_review_view(request, job_id):
    """Save editable review data independently of the worker's extracted output."""
    owned = ConversionJob.objects.filter(owner=request.user).only("review_draft", "status", "retries")
    get_object_or_404(owned, pk=job_id)
    revision = request.data.get("revision")
    based_on_retry = request.data.get("based_on_retry")
    extraction_retry = request.data.get("extraction_retry")
    blocks = request.data.get("blocks")
    if (type(revision) is not int or revision < 0 or type(based_on_retry) is not int
            or type(extraction_retry) is not int or not 0 <= based_on_retry <= extraction_retry <= MAX_RETRIES
            or not isinstance(blocks, list) or len(blocks) > MAX_BLOCKS):
        return Response({"code": "invalid_review"}, status=400)
    question_count = 0
    for block in blocks:
        if not isinstance(block, dict) or not isinstance(block.get("questions"), list):
            return Response({"code": "invalid_review"}, status=400)
        question_count += len(block["questions"])
        if question_count > MAX_QUESTIONS:
            return Response({"code": "too_many_questions"}, status=400)
        for question in block["questions"]:
            if (not isinstance(question, dict) or not isinstance(question.get("options"), list)
                    or len(question["options"]) > MAX_OPTIONS or type(question.get("number")) is not int
                    or not isinstance(question.get("text"), str) or not isinstance(question.get("answer"), str)
                    or not all(isinstance(option, str) for option in question["options"])):
                return Response({"code": "invalid_review"}, status=400)
    try:
        # Keep the original editable strings and source coordinates. Studio validates again on handoff.
        if len(json.dumps(blocks, ensure_ascii=False).encode("utf-8")) > MAX_REVIEW_BYTES:
            return Response({"code": "review_too_large"}, status=413)
        normalize_blocks(blocks)
    except (StudioError, TypeError, ValueError, OverflowError, RecursionError):
        return Response({"code": "invalid_review"}, status=400)
    with transaction.atomic():
        job = get_object_or_404(owned.select_for_update(), pk=job_id)
        if job.status != Status.COMPLETE or extraction_retry != job.retries:
            return Response({"code": "review_conflict"}, status=409)
        saved = job.review_draft
        current_revision = saved.get("revision", 0)
        if saved.get("blocks") == blocks and saved.get("based_on_retry") == based_on_retry:
            return Response({"revision": current_revision})
        if revision != current_revision:
            return Response({"code": "review_conflict"}, status=409)
        job.review_draft = {"revision": current_revision + 1, "based_on_retry": based_on_retry, "blocks": blocks}
        job.save(update_fields=["review_draft"])
    return Response({"revision": current_revision + 1})


@api_view(["GET"])
@permission_classes([IsStudioTeacher])
def converter_source_view(request, job_id, source_id):
    source = get_object_or_404(ConversionSource, job_id=job_id, job__owner=request.user, pk=source_id)
    if source.content is None:
        return Response({"code": "source_expired"}, status=410)
    response = HttpResponse(bytes(source.content), content_type="application/octet-stream")
    response["Content-Disposition"] = "attachment"
    response["Cache-Control"] = "private, no-store"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_view(["GET"])
@permission_classes([IsStudioTeacher])
@throttle_classes([ConversionPreviewThrottle])
def converter_source_preview_view(request, job_id, source_id, page):
    source = get_object_or_404(ConversionSource, job_id=job_id, job__owner=request.user, pk=source_id)
    if source.content is None:
        return Response({"code": "source_expired"}, status=410)
    if not 1 <= page <= MAX_PDF_PAGES:
        return Response({"code": "page_out_of_range"}, status=400)
    content = bytes(source.content)
    suffix = Path(source.filename).suffix.lower()
    if suffix == ".pdf" and content.startswith(b"%PDF-"):
        with TemporaryDirectory(prefix="grandec-source-preview-") as directory:
            path = Path(directory, "source.pdf")
            path.write_bytes(content)
            try:
                result = subprocess.run(  # nosec B603 B607
                    ["pdftoppm", "-f", str(page), "-l", str(page), "-scale-to", "1200",
                     "-singlefile", "-jpeg", str(path)],
                    check=True, capture_output=True, timeout=6,
                )
            except (OSError, subprocess.SubprocessError):
                return Response({"code": "source_preview_failed"}, status=422)
        content = result.stdout
    elif suffix in IMAGE_FORMATS and page == 1:
        try:
            validate_image_bytes(content)
            content, _ = normalize_image(content)
        except OCRValidationError:
            return Response({"code": "source_preview_failed"}, status=422)
    else:
        return Response({"code": "unsupported_preview"}, status=422)
    if not content.startswith(b"\xff\xd8"):
        return Response({"code": "source_preview_failed"}, status=422)
    response = HttpResponse(content, content_type="image/jpeg")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@api_view(["GET"])
@permission_classes([IsStudioTeacher])
@throttle_classes([ConversionPreviewThrottle])
def converter_diagram_view(request, job_id, source_id, diagram_id):
    from pypdf.errors import PyPdfError

    from apps.tests.converter_diagrams import image_preview

    source = get_object_or_404(ConversionSource, job_id=job_id, job__owner=request.user, pk=source_id, is_key=False)
    if source.content is None:
        return Response({"code": "source_expired"}, status=410)
    candidates = source.extraction.get("source", {}).get("diagrams", [])
    candidate = next((row for row in candidates if row["id"] == diagram_id), None)
    if not candidate:
        return Response({"code": "diagram_not_found"}, status=404)
    try:
        content = image_preview(bytes(source.content), candidate)
    except (PyPdfError, ValueError, TypeError, IndexError, KeyError, AttributeError, OSError, RecursionError):
        return Response({"code": "source_preview_failed"}, status=422)
    response = HttpResponse(content, content_type="image/jpeg")
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response
