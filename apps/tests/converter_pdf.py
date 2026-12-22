"""Persistent page preparation for converter jobs. Parse across page boundaries."""

import time

from apps.essays.ocr import OCRFailed
from apps.tests.ai_converter import MAX_SCANNED_PAGES, _scan_pdf, assemble_conversion, converter_ocr_provider
from apps.tests.import_extract import Extracted, ImportError_, MIN_TEXT_CHARS_PER_PAGE, read_pdf_pages, sniff
from apps.tests.studio_parser import MAX_TEXT_CHARS
from apps.tests.universal_import import build_page_metadata_entry

PROVIDERS = {"ocr": "tesseract", "vision": "openrouter_vision"}


def _check_text_limit(pages):
    if sum(len(page["text"] or "") + 1 for page in pages) > MAX_TEXT_CHARS:
        raise ImportError_("import_text_too_long", limit=MAX_TEXT_CHARS)


def page_metadata_from_pages(pages, mode: str) -> list[dict]:
    meta = []
    for idx, page in enumerate(pages, start=1):
        text = page.get("text")
        is_ocr = bool(page.get("ocr"))
        default_status = "completed" if text is not None else "pending"
        meta.append(
            build_page_metadata_entry(
                idx,
                ocr_used=is_ocr,
                status=page.get("status") or default_status,
                mode=page.get("page_mode") or mode,
                provider=page.get("provider") or ("" if is_ocr else "digital"),
                chars=len(text or ""),
                elapsed_ms=int(page.get("elapsed_ms") or 0),
                error_code=page.get("error_code") or "",
                retries=int(page.get("retries") or 0),
            )
        )
    return meta


def prepare_pages(data, filename, mode):
    if sniff(data, filename, max_bytes=len(data)) != "pdf":
        raise ImportError_("extension_mismatch")
    source = read_pdf_pages(data, layout=mode not in PROVIDERS, text_limit=MAX_TEXT_CHARS if mode not in PROVIDERS else None)
    if not source:
        raise ImportError_("file_empty")
    pages = []
    for text, has_content in source:
        needs_ocr = mode != "quick" and has_content and (mode in PROVIDERS or len(text.strip()) < MIN_TEXT_CHARS_PER_PAGE)
        pages.append({
            "text": None if needs_ocr else text,
            "ocr": needs_ocr,
            "status": "pending" if needs_ocr else "completed",
            "page_mode": mode,
            "provider": "" if needs_ocr else "digital",
            "chars": 0 if needs_ocr else len(text or ""),
            "elapsed_ms": 0,
            "error_code": "",
            "retries": 0,
        })
    if sum(page["ocr"] for page in pages) > MAX_SCANNED_PAGES:
        raise ImportError_("too_many_scan_pages", limit=MAX_SCANNED_PAGES)
    _check_text_limit(pages)
    return pages


def recognize_page(data, pages, index, mode, *, subject: str = "uzbek"):
    effective_mode = pages[index].get("page_mode") or mode
    provider = PROVIDERS.get(effective_mode)
    started = time.perf_counter()
    text = _scan_pdf(data, [index], provider=provider)[0]
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    resolved_provider = provider or converter_ocr_provider() or "tesseract"
    cleaned = text.strip()
    pages[index]["text"] = text if cleaned else ""
    pages[index]["provider"] = resolved_provider
    pages[index]["elapsed_ms"] = elapsed_ms
    pages[index]["chars"] = len(cleaned)
    if not cleaned:
        pages[index]["status"] = "skipped"
        pages[index]["error_code"] = "blank_page"
    else:
        pages[index]["status"] = "completed"
        pages[index]["error_code"] = ""
    _check_text_limit(pages)


def assemble_pdf(data, source, job, pages):
    texts = [page["text"] or "" for page in pages]
    ocr = any(page["ocr"] for page in pages)
    if ocr and not any(t.strip() for t in texts):
        raise OCRFailed("OCR returned no usable text for any scanned page.")
    if not ocr and sum(len(text.strip()) for text in texts) < MIN_TEXT_CHARS_PER_PAGE * len(texts):
        raise ImportError_("scanned_pdf")
    warnings = [{"code": "ocr_review"}] if ocr else []
    skipped_pages = [
        idx + 1 for idx, page in enumerate(pages)
        if page.get("status") == "skipped" or (not page.get("ocr") and not (page.get("text") or "").strip())
    ]
    if skipped_pages and not ocr:
        warnings.append({"code": "scanned_pages_skipped", "pages": skipped_pages})
    extracted = Extracted(kind="pdf", text="\n".join(texts), page_text=texts, warnings=warnings)
    providers = [page.get("provider") for page in pages if page.get("ocr") and page.get("provider")]
    provider_used = providers[0] if providers else ""
    return assemble_conversion(
        data,
        source.filename,
        extracted=extracted,
        subject=job.subject,
        mode=job.mode,
        provider_used=provider_used,
    )
