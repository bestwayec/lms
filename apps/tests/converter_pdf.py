"""Persistent page preparation for converter jobs. Parse across page boundaries."""

from apps.essays.ocr import OCRFailed
from apps.tests.ai_converter import MAX_SCANNED_PAGES, _scan_pdf, assemble_conversion
from apps.tests.import_extract import Extracted, ImportError_, MIN_TEXT_CHARS_PER_PAGE, read_pdf_pages, sniff
from apps.tests.studio_parser import MAX_TEXT_CHARS

PROVIDERS = {"ocr": "tesseract", "vision": "openrouter_vision"}


def _check_text_limit(pages):
    if sum(len(page["text"] or "") + 1 for page in pages) > MAX_TEXT_CHARS:
        raise ImportError_("import_text_too_long", limit=MAX_TEXT_CHARS)


def prepare_pages(data, filename, mode):
    if sniff(data, filename, max_bytes=len(data)) != "pdf":
        raise ImportError_("extension_mismatch")
    source = read_pdf_pages(data, layout=mode not in PROVIDERS, text_limit=MAX_TEXT_CHARS if mode not in PROVIDERS else None)
    if not source:
        raise ImportError_("file_empty")
    pages = []
    for text, has_content in source:
        needs_ocr = mode != "quick" and has_content and (mode in PROVIDERS or len(text.strip()) < MIN_TEXT_CHARS_PER_PAGE)
        pages.append({"text": None if needs_ocr else text, "ocr": needs_ocr})
    if sum(page["ocr"] for page in pages) > MAX_SCANNED_PAGES:
        raise ImportError_("too_many_scan_pages", limit=MAX_SCANNED_PAGES)
    _check_text_limit(pages)
    return pages


def recognize_page(data, pages, index, mode):
    text = _scan_pdf(data, [index], provider=PROVIDERS.get(mode))[0]
    if not text.strip():
        raise OCRFailed("OCR returned no usable text for this page.")
    pages[index]["text"] = text
    _check_text_limit(pages)


def assemble_pdf(data, source, job, pages):
    texts = [page["text"] for page in pages]
    ocr = any(page["ocr"] for page in pages)
    if not ocr and sum(len(text.strip()) for text in texts) < MIN_TEXT_CHARS_PER_PAGE * len(texts):
        raise ImportError_("scanned_pdf")
    extracted = Extracted(kind="pdf", text="\n".join(texts), page_text=texts, warnings=[{"code": "ocr_review"}] if ocr else [])
    return assemble_conversion(data, source.filename, extracted=extracted, subject=job.subject, mode=job.mode)
