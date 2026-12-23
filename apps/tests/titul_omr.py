"""Hardened Titul Varaq OMR / PDF Batch Scanning & Roster Matching (apps/tests/titul_omr.py).

Features & Safeguards:
  1. Orientation-agnostic document warp (``1.15 <= max/min <= 1.75``) with per-edge
     ``is_clean_full_scan`` detector so clean flat scans keep native sharpness.
  2. Header crop ``0%..36%`` (automatic retry ``0%..46%`` if student name is empty)
     + CIE-LAB CLAHE contrast enhancement + max ``1.5x`` QR upscale ceiling.
  3. ``normalize_ocr_student_name()`` mapping ``null``, ``N/A``, ``—``, blank -> ``"Noma'lum"``
     and safe roster fuzzy matcher that NEVER matches ``"Noma'lum"`` / ``"unknown"`` to a student.
  4. Multi-page PDF rendering via ``pypdfium2`` (``PDF_MAX_PAGES = 100``), Telegram album
     (up to 10 photos), per-exam concurrency lock, live progress callback (``⏳ done/total``),
     Zero-Disk temp cleanup in ``finally``, and automatic cohort-wide 1PL Rasch recalculation.
"""

from __future__ import annotations

import contextlib
import difflib
import io
import logging
import os
import re
import threading
import uuid
from typing import Any, Callable, Mapping, Sequence

import numpy as np
from django.core.cache import cache
from PIL import Image, ImageOps

from apps.core.validators import (
    MAX_IMAGE_PIXELS,
    MAX_IMAGE_SIZE,
    UploadTooLargeError,
    configure_pillow_safety,
    read_uploaded_bytes_capped,
    validate_safe_image_bytes,
)
from apps.tests.titul_rasch import (
    MODE_DTM_100,
    MODE_MILLIY_45,
    score_titul_cohort,
)

logger = logging.getLogger(__name__)

# Document / OMR hard bounds
WARP_MIN_ASPECT = 1.15
WARP_MAX_ASPECT = 1.75
HEADER_CROP_PRIMARY_RATIO = 0.36
HEADER_CROP_RETRY_RATIO = 0.46
MAX_QR_UPSCALE = 1.5
PDF_MAX_PAGES = 100
ALBUM_MAX_PHOTOS = 10
MAX_PDF_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB for multi-page PDF batches

UNKNOWN_STUDENT_LABEL = "Noma'lum"

_UNKNOWN_NAME_TOKENS = frozenset(
    {
        "",
        "null",
        "none",
        "nil",
        "nan",
        "undefined",
        "n/a",
        "na",
        "-",
        "--",
        "—",
        "–",
        "...",
        "unknown",
        "anonymous",
        "unnamed",
        "noma'lum",
        "nomalum",
        "noma`lum",
        "nomaʻlum",
        "ism yo'q",
        "ism yoq",
    }
)

_EXAM_LOCAL_LOCKS_GUARD = threading.Lock()
_EXAM_LOCAL_LOCKS: dict[str, threading.Lock] = {}

BATCH_CACHE_TTL = 6 * 3600  # 6 hours


# ---------------------------------------------------------------------------
# 1. Image Preprocessing: Per-edge clean scan, Orientation-agnostic Warp,
#    Header Crop (0..36% -> 0..46%), LAB CLAHE, Max 1.5x QR Upscale
# ---------------------------------------------------------------------------


def is_clean_full_scan(img: Image.Image, *, edge_frac: float = 0.04, bright_thresh: int = 165) -> bool:
    """Inspect all 4 edges independently to decide if the image is already a clean full-page scan.

    Returns True only when top, bottom, left, AND right border strips all have >= 75%
    bright paper pixels (meaning no dark desk/shadow border requiring perspective crop).
    """
    gray = np.asarray(img.convert("L"), dtype=np.uint8)
    h, w = gray.shape
    if h < 40 or w < 40:
        return False
    eh = max(2, int(h * edge_frac))
    ew = max(2, int(w * edge_frac))

    edges = (
        gray[:eh, :],        # top edge
        gray[h - eh :, :],   # bottom edge
        gray[:, :ew],        # left edge
        gray[:, w - ew :],   # right edge
    )
    for strip in edges:
        bright_ratio = float(np.mean(strip >= bright_thresh))
        if bright_ratio < 0.75:
            return False
    return True


def warp_titul_document(img: Image.Image) -> tuple[Image.Image, dict[str, Any]]:
    """Orientation-agnostic document crop/warp (``1.15 <= max/min <= 1.75``).

    - Respects EXIF orientation first.
    - If ``is_clean_full_scan(img)`` is True, keeps full frame without destructive warp.
    - Otherwise isolates the bright paper bounding box; accepts the crop only if its
      orientation-agnostic aspect ratio satisfies ``1.15 <= max(w, h)/min(w, h) <= 1.75``.
    - If landscape (width > height) with valid paper aspect, rotates 90° CCW to portrait.
    """
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    clean_scan = is_clean_full_scan(img)
    meta: dict[str, Any] = {
        "clean_full_scan": clean_scan,
        "warped": False,
        "rotated": False,
        "aspect_ratio": round(max(w, h) / max(1, min(w, h)), 3),
    }

    if not clean_scan:
        gray = np.asarray(img.convert("L"), dtype=np.uint8)
        # Paper mask: pixels brighter than adaptive midpoint
        thresh = max(110, min(195, int(np.percentile(gray, 55))))
        mask = gray >= thresh
        ys, xs = np.where(mask)
        if len(xs) > 100 and len(ys) > 100:
            x0, x1 = int(np.percentile(xs, 1)), int(np.percentile(xs, 99))
            y0, y1 = int(np.percentile(ys, 1)), int(np.percentile(ys, 99))
            cw, ch = x1 - x0, y1 - y0
            if cw >= 100 and ch >= 100:
                crop_aspect = max(cw, ch) / max(1, min(cw, ch))
                if WARP_MIN_ASPECT <= crop_aspect <= WARP_MAX_ASPECT:
                    img = img.crop((x0, y0, x1, y1))
                    meta["warped"] = True
                    meta["aspect_ratio"] = round(crop_aspect, 3)

    w2, h2 = img.size
    aspect2 = max(w2, h2) / max(1, min(w2, h2))
    if w2 > h2 and WARP_MIN_ASPECT <= aspect2 <= WARP_MAX_ASPECT:
        img = img.rotate(90, expand=True)
        meta["rotated"] = True
        meta["aspect_ratio"] = round(aspect2, 3)

    return img, meta


def apply_lab_clahe(
    img: Image.Image,
    *,
    clip_limit: float = 2.0,
    tile_grid_size: tuple[int, int] = (8, 8),
) -> Image.Image:
    """Enhance local contrast on the CIE-LAB luminance channel (L*).

    Uses OpenCV ``cv2.createCLAHE`` if available, else a pure-NumPy tile-clipped
    histogram equalization on CIE luminance (L*) so the container never requires
    heavy native OpenCV builds.
    """
    rgb_img = img.convert("RGB")
    arr = np.asarray(rgb_img, dtype=np.uint8)

    try:
        import cv2  # type: ignore

        lab = cv2.cvtColor(arr, cv2.COLOR_RGB2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid_size)
        l_eq = clahe.apply(l_ch)
        merged = cv2.merge((l_eq, a_ch, b_ch))
        return Image.fromarray(cv2.cvtColor(merged, cv2.COLOR_LAB2RGB), mode="RGB")
    except ImportError:
        pass

    # Pure-NumPy CIE luminance CLAHE fallback
    f = arr.astype(np.float32) / 255.0
    # Rec.709 luminance scaled to [0, 255]
    lum = np.clip((0.2126 * f[:, :, 0] + 0.7152 * f[:, :, 1] + 0.0722 * f[:, :, 2]) * 255.0, 0, 255).astype(np.uint8)
    h, w = lum.shape
    rows, cols = max(1, tile_grid_size[0]), max(1, tile_grid_size[1])
    out_lum = np.empty_like(lum)
    th = max(1, (h + rows - 1) // rows)
    tw = max(1, (w + cols - 1) // cols)

    for r in range(rows):
        y0, y1 = r * th, min(h, (r + 1) * th)
        if y0 >= y1:
            continue
        for c in range(cols):
            x0, x1 = c * tw, min(w, (c + 1) * tw)
            if x0 >= x1:
                continue
            tile = lum[y0:y1, x0:x1]
            hist = np.bincount(tile.ravel(), minlength=256).astype(np.float32)
            # Clip and redistribute excess counts (CLAHE)
            limit = max(1.0, clip_limit * (tile.size / 256.0))
            excess = np.maximum(hist - limit, 0.0).sum()
            hist = np.minimum(hist, limit) + (excess / 256.0)
            cdf = np.cumsum(hist)
            cdf_min = cdf[cdf > 0][0] if np.any(cdf > 0) else 0.0
            denom = max(float(cdf[-1] - cdf_min), 1.0)
            lut = np.clip(np.round(((cdf - cdf_min) / denom) * 255.0), 0, 255).astype(np.uint8)
            out_lum[y0:y1, x0:x1] = lut[tile]

    # Re-scale RGB channels proportionally to enhanced luminance
    ratio = (out_lum.astype(np.float32) + 1.0) / (lum.astype(np.float32) + 1.0)
    ratio = np.clip(ratio, 0.5, 2.0)[:, :, None]
    enhanced = np.clip(arr.astype(np.float32) * ratio, 0, 255).astype(np.uint8)
    return Image.fromarray(enhanced, mode="RGB")


def crop_header_region(img: Image.Image, *, retry: bool = False, enhance: bool = True) -> Image.Image:
    """Crop the student-name/QR header band: ``0%..36%`` initially, ``0%..46%`` on retry."""
    w, h = img.size
    ratio = HEADER_CROP_RETRY_RATIO if retry else HEADER_CROP_PRIMARY_RATIO
    crop_h = max(1, int(round(h * ratio)))
    header = img.crop((0, 0, w, crop_h))
    return apply_lab_clahe(header) if enhance else header


def upscale_qr_region(img: Image.Image, *, scale: float = 1.5) -> Image.Image:
    """Upscale a QR code region capped strictly at ``MAX_QR_UPSCALE = 1.5``."""
    safe_scale = max(1.0, min(float(scale), MAX_QR_UPSCALE))
    w, h = img.size
    new_w = max(1, int(round(w * safe_scale)))
    new_h = max(1, int(round(h * safe_scale)))
    if new_w * new_h > MAX_IMAGE_PIXELS:
        return img
    return img.resize((new_w, new_h), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# 2. OCR Student Name Normalization & Safe Roster Fuzzy Matcher
# ---------------------------------------------------------------------------


def normalize_ocr_student_name(raw_name: Any) -> str:
    """Normalize raw OCR student name: ``null``, ``N/A``, ``—``, blank -> ``"Noma'lum"``."""
    if raw_name is None:
        return UNKNOWN_STUDENT_LABEL
    text = str(raw_name).strip()
    text = re.sub(r"[\t\r\n]+", " ", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    # Strip decorative punctuation-only artifacts
    stripped = text.strip(" _-–—.:;|/\\")
    if not stripped or stripped.casefold() in _UNKNOWN_NAME_TOKENS or text.casefold() in _UNKNOWN_NAME_TOKENS:
        return UNKNOWN_STUDENT_LABEL
    return stripped[:120]


def _name_match_key(name: str) -> str:
    s = name.casefold()
    s = s.replace("ʻ", "'").replace("ʼ", "'").replace("`", "'").replace("’", "'")
    s = re.sub(r"[^a-z0-9а-яёўқғҳ'\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def match_student_in_roster(
    ocr_name: Any,
    roster: Sequence[Mapping[str, Any]],
    *,
    min_ratio: float = 0.72,
) -> dict[str, Any] | None:
    """Safely fuzzy-match an OCR name against a class roster.

    CRITICAL SAFETY INVARIANT:
    NEVER matches ``"Noma'lum"`` / ``"unknown"`` / empty tokens to any real student,
    even if a student's name happens to share substrings!
    """
    normalized = normalize_ocr_student_name(ocr_name)
    if normalized == UNKNOWN_STUDENT_LABEL or normalized.casefold() in _UNKNOWN_NAME_TOKENS:
        return None
    if not roster:
        return None

    target_key = _name_match_key(normalized)
    if not target_key or target_key in _UNKNOWN_NAME_TOKENS:
        return None
    target_sorted = " ".join(sorted(target_key.split()))

    best_entry: dict[str, Any] | None = None
    best_score = 0.0

    for entry in roster:
        full_name = str(entry.get("full_name") or entry.get("name") or "").strip()
        if not full_name:
            continue
        cand_key = _name_match_key(full_name)
        if not cand_key:
            continue
        cand_sorted = " ".join(sorted(cand_key.split()))
        score = max(
            difflib.SequenceMatcher(None, target_key, cand_key).ratio(),
            difflib.SequenceMatcher(None, target_sorted, cand_sorted).ratio(),
        )
        if score > best_score:
            best_score = score
            best_entry = dict(entry)

    if best_entry is not None and best_score >= min_ratio:
        best_entry["match_confidence"] = round(best_score, 4)
        return best_entry
    return None


# ---------------------------------------------------------------------------
# 3. Multi-Page PDF Rendering (pypdfium2, PDF_MAX_PAGES=100) + Per-Exam Lock
# ---------------------------------------------------------------------------


def render_pdf_pages(
    pdf_bytes: bytes,
    *,
    max_pages: int = PDF_MAX_PAGES,
    dpi: int = 150,
) -> list[bytes]:
    """Render a multi-page PDF into in-memory PNG page bytes via ``pypdfium2``.

    Enforces ``PDF_MAX_PAGES = 100`` and closes all PDF handles in ``finally``
    (Zero-Disk: no temporary files left behind).
    """
    if not pdf_bytes or not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Haqiqiy PDF fayl yuklang.")
    if len(pdf_bytes) > MAX_PDF_UPLOAD_BYTES:
        raise UploadTooLargeError(MAX_PDF_UPLOAD_BYTES, "PDF fayl hajmi 25 MB dan oshmasligi kerak.")

    import pypdfium2 as pdfium  # type: ignore

    configure_pillow_safety(MAX_IMAGE_PIXELS)
    scale = max(1.0, min(dpi / 72.0, 2.5))
    doc = pdfium.PdfDocument(pdf_bytes)
    rendered: list[bytes] = []
    try:
        n_pages = len(doc)
        if n_pages == 0:
            raise ValueError("PDF faylda sahifalar topilmadi.")
        if n_pages > max_pages:
            raise ValueError(
                f"PDF sahifalar soni ({n_pages}) maksimal limitdan ({max_pages}) oshib ketdi."
            )
        for idx in range(n_pages):
            page = doc[idx]
            try:
                bitmap = page.render(scale=scale)
                try:
                    pil_img = bitmap.to_pil()
                    if pil_img.size[0] * pil_img.size[1] > MAX_IMAGE_PIXELS:
                        pil_img.thumbnail((3500, 3500), Image.Resampling.LANCZOS)
                    out = io.BytesIO()
                    pil_img.save(out, format="PNG")
                    rendered.append(out.getvalue())
                finally:
                    if hasattr(bitmap, "close"):
                        bitmap.close()
            finally:
                if hasattr(page, "close"):
                    page.close()
    finally:
        if hasattr(doc, "close"):
            doc.close()
    return rendered


@contextlib.contextmanager
def titul_exam_lock(exam_key: str | int, *, timeout: int = 180):
    """Per-exam distributed + in-process lock preventing duplicate/raced batch scans."""
    key_str = f"grandec:titul:exam_lock:{exam_key}"
    with _EXAM_LOCAL_LOCKS_GUARD:
        local_lock = _EXAM_LOCAL_LOCKS.setdefault(key_str, threading.Lock())

    acquired_local = local_lock.acquire(blocking=False)
    if not acquired_local:
        raise RuntimeError("Bu imtihon uchun skanerlash jarayoni allaqachon ketmoqda. Biroz kuting.")

    token = uuid.uuid4().hex
    acquired_cache = False
    try:
        acquired_cache = bool(cache.add(key_str, token, timeout=timeout))
        if not acquired_cache:
            raise RuntimeError("Bu imtihon uchun skanerlash jarayoni allaqachon ketmoqda. Biroz kuting.")
        yield
    finally:
        if acquired_cache:
            try:
                if cache.get(key_str) == token:
                    cache.delete(key_str)
            except Exception:
                pass
        local_lock.release()


def cleanup_temp_paths(paths: Sequence[str | os.PathLike[str]]) -> None:
    """Zero-Disk helper: safely unlink any temporary local paths in ``finally``."""
    for p in paths:
        if not p:
            continue
        try:
            if os.path.exists(p):
                os.unlink(p)
        except OSError as exc:
            logger.debug("Temp file cleanup skipped for %s: %s", p, exc)


# ---------------------------------------------------------------------------
# 4. Batch Scan Orchestrator + Automatic Rasch Recalibration + 1-Tap Override
# ---------------------------------------------------------------------------


def _batch_cache_key(batch_id: str) -> str:
    return f"grandec:titul:batch:{batch_id}"


def save_titul_batch_state(batch_id: str, payload: dict[str, Any]) -> None:
    cache.set(_batch_cache_key(batch_id), payload, timeout=BATCH_CACHE_TTL)


def load_titul_batch_state(batch_id: str) -> dict[str, Any] | None:
    data = cache.get(_batch_cache_key(batch_id))
    return data if isinstance(data, dict) else None


def extract_uploaded_batch_pages(
    uploaded_files: Sequence[Any],
    *,
    max_album_photos: int = ALBUM_MAX_PHOTOS,
    max_pdf_pages: int = PDF_MAX_PAGES,
) -> list[dict[str, Any]]:
    """Expand uploaded files (single photo, album <=10 photos, or multi-page PDF) into page entries.

    Enforces chunked upload caps (raising ``UploadTooLargeError`` for HTTP 413),
    magic-byte validation (blocking TIFF), and ``PDF_MAX_PAGES = 100``.
    """
    if not uploaded_files:
        raise ValueError("Kamida bitta titul varaq rasmi yoki PDF fayl yuklang.")

    pages: list[dict[str, Any]] = []
    photo_count = 0

    for f in uploaded_files:
        fname = str(getattr(f, "name", "") or "sheet.jpg")
        is_pdf_hint = fname.lower().endswith(".pdf") or str(getattr(f, "content_type", "") or "").lower() == "application/pdf"
        cap = MAX_PDF_UPLOAD_BYTES if is_pdf_hint else MAX_IMAGE_SIZE
        raw = read_uploaded_bytes_capped(f, max_bytes=cap)

        if raw[:5] == b"%PDF-":
            pdf_pages = render_pdf_pages(raw, max_pages=max_pdf_pages)
            for p_idx, png_bytes in enumerate(pdf_pages, start=1):
                pages.append(
                    {
                        "source_name": f"{fname}#p{p_idx}",
                        "image_bytes": png_bytes,
                        "mime_type": "image/png",
                        "telegram_file_id": "",
                    }
                )
        else:
            photo_count += 1
            if photo_count > max_album_photos:
                raise ValueError(
                    f"Bir martada ko'pi bilan {max_album_photos} ta rasm (albom) yuborish mumkin. "
                    "Ko'proq varaqlar uchun PDF yuklang."
                )
            fmt = validate_safe_image_bytes(raw, max_bytes=MAX_IMAGE_SIZE)
            mime = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}[fmt]
            pages.append(
                {
                    "source_name": fname,
                    "image_bytes": raw,
                    "mime_type": mime,
                    "telegram_file_id": "",
                }
            )

    if len(pages) > max_pdf_pages:
        raise ValueError(f"Jami sahifalar soni ({len(pages)}) maksimal limitdan ({max_pdf_pages}) oshdi.")
    return pages


def preprocess_titul_page(image_bytes: bytes) -> tuple[bytes, bytes, bytes, dict[str, Any]]:
    """Run orientation-agnostic warp, primary header crop (0..36%), and retry crop (0..46%) + LAB CLAHE.

    Returns ``(warped_png_bytes, header_36_png_bytes, header_46_png_bytes, meta)``.
    """
    configure_pillow_safety(MAX_IMAGE_PIXELS)
    with Image.open(io.BytesIO(image_bytes)) as raw_img:
        warped, meta = warp_titul_document(raw_img)
        enhanced = apply_lab_clahe(warped)
        header_primary = crop_header_region(warped, retry=False, enhance=True)
        header_retry = crop_header_region(warped, retry=True, enhance=True)

        def _to_png(im: Image.Image) -> bytes:
            b = io.BytesIO()
            im.save(b, format="PNG")
            return b.getvalue()

        return _to_png(enhanced), _to_png(header_primary), _to_png(header_retry), meta


def process_titul_batch(
    *,
    exam_id: str | int,
    owner_user_id: int,
    pages: Sequence[Mapping[str, Any]],
    answer_key: Mapping[str, str],
    mode: str = MODE_MILLIY_45,
    subject: str = "uzbek",
    roster: Sequence[Mapping[str, Any]] = (),
    variant_keys: Mapping[str, Mapping[str, str]] | None = None,
    reader_fn: Callable[[bytes, bytes, bytes, Sequence[str]], dict[str, Any]] | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    previous_scores_by_name: Mapping[str, float] | None = None,
    temp_paths_to_clean: Sequence[str] = (),
) -> dict[str, Any]:
    """Process a batch of Titul pages under a per-exam lock with Zero-Disk cleanup & Rasch recalibration.

    - ``reader_fn(warped_bytes, header36_bytes, header46_bytes, item_keys) -> dict`` returns
      ``{"student_name": str, "variant": "1"|"2", "answers": {key: val}}``.
      If omitted, falls back to ``apps.tests.omr_service.read_marks`` when configured.
    - Progress updates call ``on_progress(done, total)`` (for Telegram ``⏳ done/total``).
    - Automatically runs cohort-wide 1PL Rasch JMLE (or DTM 100%) at batch end and
      persists the batch in cache keyed by ``batch_id`` with ``owner_user_id`` for strict IDOR checks.
    """
    batch_id = uuid.uuid4().hex[:16]
    ordered_keys = list(answer_key.keys())
    total = len(pages)
    submissions: list[dict[str, Any]] = []
    scan_errors: list[dict[str, Any]] = []

    try:
        with titul_exam_lock(exam_id):
            for idx, page in enumerate(pages, start=1):
                try:
                    raw_bytes = page["image_bytes"]
                    warped_b, hdr36_b, hdr46_b, pre_meta = preprocess_titul_page(raw_bytes)
                    if reader_fn is not None:
                        extracted = reader_fn(warped_b, hdr36_b, hdr46_b, ordered_keys)
                    else:
                        from apps.tests.omr_service import read_marks

                        extracted = read_marks(warped_b, "image/png", ordered_keys)

                    raw_name = extracted.get("student_name")
                    normalized_name = normalize_ocr_student_name(raw_name)
                    matched = match_student_in_roster(normalized_name, roster)
                    final_name = (
                        str(matched.get("full_name") or matched.get("name"))
                        if matched
                        else normalized_name
                    )

                    # Flatten list answers (e.g. ["A"] -> "A") safely
                    raw_ans = extracted.get("answers") or {}
                    clean_ans: dict[str, str] = {}
                    for k, v in raw_ans.items():
                        if isinstance(v, list):
                            clean_ans[str(k)] = str(v[0]).strip() if len(v) == 1 else ""
                        elif v is not None:
                            clean_ans[str(k)] = str(v).strip()

                    submissions.append(
                        {
                            "student_id": matched.get("id") if matched else None,
                            "student_name": final_name,
                            "ocr_student_name": normalized_name,
                            "roster_matched": matched is not None,
                            "variant": str(extracted.get("variant") or "1").strip() or "1",
                            "answers": clean_ans,
                            "source_name": str(page.get("source_name") or f"page_{idx}"),
                            "telegram_file_id": str(page.get("telegram_file_id") or ""),
                            "preprocess": pre_meta,
                        }
                    )
                except Exception as exc:
                    logger.warning("Titul page %s/%s failed: %s", idx, total, exc)
                    scan_errors.append(
                        {
                            "page": idx,
                            "source_name": str(page.get("source_name") or f"page_{idx}"),
                            "error": str(exc),
                        }
                    )
                finally:
                    if on_progress is not None:
                        on_progress(idx, total)

            scored = (
                score_titul_cohort(
                    submissions,
                    answer_key,
                    mode=mode,
                    subject=subject,
                    variant_keys=variant_keys,
                )
                if submissions
                else {
                    "mode": mode,
                    "subject": subject,
                    "cohort_size": 0,
                    "total_items": len(ordered_keys),
                    "small_group_stabilized": False,
                    "difficulties": {},
                    "results": [],
                    "item_stats": [],
                    "summary": {
                        "total_students": 0,
                        "average": 0.0,
                        "highest": 0.0,
                        "median": 0.0,
                        "grade_distribution": {},
                    },
                }
            )

            # Compute progress_delta on RAW unsanitized student names BEFORE any Excel safe_cell()!
            prev_map = {str(k).strip().casefold(): float(v) for k, v in (previous_scores_by_name or {}).items()}
            for rec in scored["results"]:
                raw_key = str(rec.get("student_name") or "").strip().casefold()
                if raw_key in prev_map:
                    curr = rec["rasch_score"] if mode == MODE_MILLIY_45 else rec["percentage"]
                    rec["progress_delta"] = round(curr - prev_map[raw_key], 2)
                else:
                    rec["progress_delta"] = None

            state = {
                "batch_id": batch_id,
                "exam_id": str(exam_id),
                "owner_user_id": owner_user_id,
                "mode": mode,
                "subject": subject,
                "answer_key": dict(answer_key),
                "variant_keys": {k: dict(v) for k, v in (variant_keys or {}).items()},
                "roster": [dict(r) for r in roster],
                "submissions": submissions,
                "previous_scores_by_name": dict(previous_scores_by_name or {}),
                "scored": scored,
                "errors": scan_errors,
                "progress": {"done": total, "total": total, "label": f"⏳ {total}/{total}"},
            }
            save_titul_batch_state(batch_id, state)
            return state
    finally:
        cleanup_temp_paths(temp_paths_to_clean)


def update_titul_batch_submission(
    *,
    batch_id: str,
    owner_user_id: int,
    item_index: int,
    student_name: str | None = None,
    answers: Mapping[str, Any] | None = None,
    variant: str | None = None,
    is_admin: bool = False,
) -> dict[str, Any]:
    """1-tap manual student name / answer edit followed by immediate group-wide Rasch recalibration.

    Enforces strict teacher ownership (no cross-teacher IDOR).
    """
    state = load_titul_batch_state(batch_id)
    if state is None:
        raise KeyError("Titul partiyasi topilmadi yoki muddati tugagan.")
    if not is_admin and int(state.get("owner_user_id") or -1) != int(owner_user_id):
        raise PermissionError("Bu titul partiyasini tahrirlash huquqingiz yo'q.")

    subs = state.get("submissions") or []
    if not (0 <= item_index < len(subs)):
        raise IndexError("Noto'g'ri varaq indeksi.")

    target = subs[item_index]
    if student_name is not None:
        cleaned = normalize_ocr_student_name(student_name)
        matched = match_student_in_roster(cleaned, state.get("roster") or [])
        target["student_name"] = str(matched.get("full_name") or matched.get("name")) if matched else cleaned
        target["student_id"] = matched.get("id") if matched else None
        target["roster_matched"] = matched is not None
    if variant is not None and str(variant).strip():
        target["variant"] = str(variant).strip()
    if answers is not None:
        merged = dict(target.get("answers") or {})
        for k, v in answers.items():
            merged[str(k)] = "" if v is None else str(v).strip()
        target["answers"] = merged

    # Recalculate full cohort 1PL Rasch / DTM scores immediately
    scored = score_titul_cohort(
        subs,
        state["answer_key"],
        mode=state.get("mode", MODE_MILLIY_45),
        subject=state.get("subject", "uzbek"),
        variant_keys=state.get("variant_keys") or None,
    )
    prev_map = {
        str(k).strip().casefold(): float(v)
        for k, v in (state.get("previous_scores_by_name") or {}).items()
    }
    mode = state.get("mode", MODE_MILLIY_45)
    for rec in scored["results"]:
        raw_key = str(rec.get("student_name") or "").strip().casefold()
        if raw_key in prev_map:
            curr = rec["rasch_score"] if mode == MODE_MILLIY_45 else rec["percentage"]
            rec["progress_delta"] = round(curr - prev_map[raw_key], 2)
        else:
            rec["progress_delta"] = None

    state["scored"] = scored
    save_titul_batch_state(batch_id, state)
    return state
