"""Centralized upload validation — images, attachments.

Prevents stored XSS via uploaded HTML/SVG/scriptable files served from /media/.
Validates extension + size; MIME is checked where reliable but never trusted alone.
"""

from __future__ import annotations

import os
import re

from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible


ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
ALLOWED_ATTACHMENT_EXTENSIONS = {
    "jpg",
    "jpeg",
    "png",
    "webp",
    "pdf",
    "doc",
    "docx",
    "ppt",
    "pptx",
    "xls",
    "xlsx",
    "txt",
    "zip",
}

# Block active content that browsers may execute same-origin from /media/.
BLOCKED_EXTENSIONS = {
    "html",
    "htm",
    "svg",
    "js",
    "xhtml",
    "xml",
    "swf",
    "php",
    "exe",
    "sh",
    "bat",
}

MAX_IMAGE_SIZE = 5 * 1024 * 1024  # 5 MB
MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024  # 10 MB


def _ext(name: str) -> str:
    return os.path.splitext(name or "")[1].lower().lstrip(".")


@deconstructible
class UploadValidator:
    """Reusable validator for FileField/ImageField."""

    def __init__(
        self,
        allowed: set[str] | frozenset | None = None,
        max_size: int = MAX_IMAGE_SIZE,
    ):
        self.allowed = set(allowed) if allowed else set(ALLOWED_IMAGE_EXTENSIONS)
        self.max_size = max_size

    def __call__(self, value) -> None:
        name = getattr(value, "name", "") or ""
        ext = _ext(name)
        if not ext:
            raise ValidationError("Fayl kengaytmasi aniqlanmadi.")
        if ext in BLOCKED_EXTENSIONS:
            raise ValidationError(
                f".{ext} fayllar xavfsizlik uchun bloklangan (aktiv kontent)."
            )
        if ext not in self.allowed:
            raise ValidationError(
                f".{ext} ruxsat etilmagan. Ruxsat: {', '.join(sorted(self.allowed))}."
            )
        size = getattr(value, "size", None)
        if size is not None and size > self.max_size:
            raise ValidationError(
                f"Fayl juda katta ({size} bayt). Maksimal {self.max_size} bayt."
            )


validate_image_upload = UploadValidator(ALLOWED_IMAGE_EXTENSIONS, MAX_IMAGE_SIZE)
validate_attachment_upload = UploadValidator(
    ALLOWED_ATTACHMENT_EXTENSIONS, MAX_ATTACHMENT_SIZE
)

_XSS_SCRIPT_BLOCK_RE = re.compile(
    r"<\s*script\b[^>]*>.*?<\s*/\s*script\s*>",
    re.IGNORECASE | re.DOTALL,
)
_XSS_TAG_RE = re.compile(
    r"<\s*/?\s*(?:script|iframe|object|embed|applet|meta|link|style|form|base|img|svg|body|input|video|audio|details|marquee)\b[^>]*>",
    re.IGNORECASE,
)
_XSS_EVENT_ATTR_RE = re.compile(
    r"\bon[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)",
    re.IGNORECASE,
)
_XSS_JS_URI_RE = re.compile(
    r"(?:javascript|vbscript|data\s*:\s*text/html)\s*:",
    re.IGNORECASE,
)


def sanitize_text_xss(value: str | None) -> str:
    """Strip executable XSS payloads (<script>, <iframe>, event handlers, javascript: URIs)
    while preserving plain text, Uzbek apostrophes (o', g'), and math expressions."""
    if not value or not isinstance(value, str):
        return value or ""
    cleaned = _XSS_SCRIPT_BLOCK_RE.sub("", value)
    cleaned = _XSS_TAG_RE.sub("", cleaned)
    cleaned = _XSS_EVENT_ATTR_RE.sub("", cleaned)
    cleaned = _XSS_JS_URI_RE.sub("", cleaned)
    return cleaned


MAX_IMAGE_PIXELS = 25_000_000  # 25 megapixels — prevents decompression bombs

# TIFF headers (little-endian II*\\0, big-endian MM\\0*, BigTIFF) are rejected
# before Pillow ever opens the stream (defense-in-depth for CVE-2026-137940).
_TIFF_MAGIC_PREFIXES = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
_SAFE_RASTER_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})


def configure_pillow_safety(max_pixels: int = MAX_IMAGE_PIXELS) -> None:
    """Apply process-wide Pillow pixel ceiling against decompression bombs."""
    try:
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = max_pixels
    except ImportError:  # pragma: no cover
        pass


def has_safe_raster_magic(raw_bytes: bytes) -> bool:
    """Verify raw bytes start with JPEG, PNG, or WEBP magic signatures (never TIFF)."""
    if not raw_bytes or len(raw_bytes) < 12:
        return False
    if raw_bytes[:4] in _TIFF_MAGIC_PREFIXES:
        return False
    is_jpeg = raw_bytes[:3] == b"\xff\xd8\xff"
    is_png = raw_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    is_webp = raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP"
    return is_jpeg or is_png or is_webp


class UploadTooLargeError(ValueError):
    """Raised when an uploaded file exceeds its configured byte limit (HTTP 413)."""

    def __init__(self, max_bytes: int, message: str | None = None):
        self.max_bytes = max_bytes
        mb = max(1, max_bytes // (1024 * 1024))
        super().__init__(message or f"Fayl hajmi {mb} MB dan oshmasligi kerak.")


def read_uploaded_bytes_capped(
    uploaded_file,
    *,
    max_bytes: int = MAX_IMAGE_SIZE,
    chunk_size: int = 64 * 1024,
) -> bytes:
    """Read an uploaded Django file in chunks, aborting immediately if size > max_bytes.

    Prevents memory exhaustion from spoofed or missing Content-Length headers.
    Rewinds the file pointer back to 0 when seekable so downstream storage works.
    Raises ``UploadTooLargeError`` (suitable for HTTP 413) if the cap is exceeded.
    """
    declared_size = getattr(uploaded_file, "size", None)
    if declared_size is not None and declared_size > max_bytes:
        raise UploadTooLargeError(max_bytes)

    if hasattr(uploaded_file, "seek"):
        try:
            uploaded_file.seek(0)
        except (OSError, ValueError):
            pass

    buf = bytearray()
    total = 0
    try:
        if hasattr(uploaded_file, "chunks"):
            for chunk in uploaded_file.chunks(chunk_size=chunk_size):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise UploadTooLargeError(max_bytes)
                buf.extend(chunk)
        else:
            while True:
                chunk = uploaded_file.read(chunk_size)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise UploadTooLargeError(max_bytes)
                buf.extend(chunk)
    finally:
        if hasattr(uploaded_file, "seek"):
            try:
                uploaded_file.seek(0)
            except (OSError, ValueError):
                pass
    return bytes(buf)


def validate_safe_image_bytes(
    raw_bytes: bytes,
    *,
    max_bytes: int = MAX_IMAGE_SIZE,
    max_pixels: int = MAX_IMAGE_PIXELS,
    allow_pdf: bool = False,
) -> str:
    """Validate uploaded image bytes strictly before Pillow decodes pixels.

    Enforces:
      1. Non-empty and byte-size ceiling.
      2. Explicit magic-byte allowlist (JPEG/PNG/WEBP, optional PDF; blocks TIFF).
      3. Pillow ``MAX_IMAGE_PIXELS`` + ``verify()`` + format allowlist.
    Returns detected format name (e.g. ``"JPEG"``, ``"PNG"``, ``"WEBP"``, ``"PDF"``).
    Raises ``UploadTooLargeError`` on size overflow or ``ValueError`` on format failure.
    """
    if not raw_bytes:
        raise ValueError("Rasm fayli bo'sh bo'lishi mumkin emas.")
    if len(raw_bytes) > max_bytes:
        raise UploadTooLargeError(max_bytes)
    if raw_bytes[:4] in _TIFF_MAGIC_PREFIXES:
        raise ValueError("TIFF formati xavfsizlik sababli qabul qilinmaydi. JPG, PNG yoki WEBP yuklang.")
    if allow_pdf and raw_bytes[:5] == b"%PDF-":
        return "PDF"
    if not has_safe_raster_magic(raw_bytes):
        raise ValueError("Faqat haqiqiy JPG, PNG yoki WEBP rasm fayllari qabul qilinadi.")

    import io
    from PIL import Image, UnidentifiedImageError

    configure_pillow_safety(max_pixels)
    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            fmt = (probe.format or "").upper()
            width, height = probe.size
            probe.verify()
    except (Image.DecompressionBombError, UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ValueError("Rasm fayli buzuq yoki ruxsat etilmagan o'lchamda.") from exc

    if fmt not in _SAFE_RASTER_FORMATS:
        raise ValueError("Faqat JPG, PNG yoki WEBP formatidagi rasmlar qabul qilinadi.")
    if width <= 0 or height <= 0 or width * height > max_pixels:
        raise ValueError("Rasm o'lchami ruxsat etilgan maksimal pikseldan oshib ketdi.")
    return fmt



