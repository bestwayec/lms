"""Regression tests for scanned (image-only) RASH PDF automatic OCR & numeric key sorting."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from rest_framework.test import APIClient

from apps.essays import ocr as ocr_mod
from apps.tests.ai_converter import VISION_COOLDOWN_KEY
from apps.tests.rash_universal_import import (
    _rash_label_sort_key,
    _reconcile_key_map,
)

User = get_user_model()

_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    # Bundled fallback so the fixture renders real glyphs on Windows/macOS dev machines too.
    str(Path(__file__).resolve().parents[1] / "static" / "fonts" / "dejavu" / "DejaVuSans.ttf"),
)

# Real OCR needs the external Tesseract binary + traineddata; CI/Docker images provide it.
requires_tesseract = pytest.mark.skipif(
    not ocr_mod.TesseractProvider().is_available(),
    reason="Tesseract OCR engine (uzb/rus/eng traineddata) is not installed on this machine",
)


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _render_single_column_page(lines: list[str], *, width: int = 1654, height: int = 2339) -> Image.Image:
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font = _load_font(34)
    y = 110
    for line in lines:
        draw.text((110, y), line, fill="black", font=font)
        y += 54 if line.strip() else 36
    return img


def _render_two_column_page(
    left_lines: list[str],
    right_lines: list[str],
    *,
    header: str = "",
    width: int = 1654,
    height: int = 2339,
) -> Image.Image:
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    font = _load_font(30)
    header_font = _load_font(34)
    y_start = 110
    if header:
        draw.text((110, 70), header, fill="black", font=header_font)
        y_start = 160
    y = y_start
    for line in left_lines:
        draw.text((90, y), line, fill="black", font=font)
        y += 48 if line.strip() else 30
    y = y_start
    for line in right_lines:
        draw.text((880, y), line, fill="black", font=font)
        y += 48 if line.strip() else 30
    return img


def _images_to_scanned_pdf(images: list[Image.Image]) -> bytes:
    buf = io.BytesIO()
    rgb_pages = [img.convert("RGB") for img in images]
    rgb_pages[0].save(buf, format="PDF", resolution=150.0, save_all=True, append_images=rgb_pages[1:])
    return buf.getvalue()


def _question_lines(num: int) -> list[str]:
    return [
        f"{num}. Qaysi javob {num}-savol uchun to'g'ri?",
        f"A) Birinchi variant {num}",
        f"B) Ikkinchi variant {num}",
        f"C) Uchinchi variant {num}",
        f"D) To'rtinchi variant {num}",
        "",
    ]


def _make_digital_page_pdf(lines: list[str]) -> bytes:
    def _esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    stream_ops = ["BT", "/F1 12 Tf", "50 760 Td", "16 TL"]
    for idx, line in enumerate(lines):
        if idx > 0:
            stream_ops.append("T*")
        stream_ops.append(f"({_esc(line)}) Tj")
    stream_ops.append("ET")
    stream = "\n".join(stream_ops).encode("latin-1", "replace")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"5 0 obj << /Length " + str(len(stream)).encode() + b" >> stream\n" + stream + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    return bytes(out)


def _teacher_client(email: str) -> APIClient:
    teacher = User.objects.create_user(email=email, role="teacher")
    client = APIClient()
    client.force_authenticate(user=teacher)
    return client


def test_key_reconciliation_sorts_labels_numerically():
    manifest = {
        "questions": [
            {"number": 1},
            {"number": 5},
            {"number": 10},
            {"number": 40},
        ]
    }
    key_map = {str(n): ["A"] for n in range(1, 37)}
    key_map.update({"40a": ["alpha"], "41a": ["beta"], "41b": ["gamma"], "44b": ["omega"]})
    conflicts = {"10", "2", "40b", "40a", "1", "11"}

    rec = _reconcile_key_map(manifest, key_map, conflicts=conflicts)

    assert rec["unmatched_keys"] == sorted(rec["unmatched_keys"], key=_rash_label_sort_key)
    assert rec["unmatched_keys"][:10] == ["2", "3", "4", "6", "7", "8", "9", "11", "12", "13"]
    assert rec["unmatched_keys"][-4:] == ["36", "41a", "41b", "44b"]
    assert rec["missing_keys"] == ["40b"]
    assert rec["conflicts"] == ["1", "2", "10", "11", "40a", "40b"]


@requires_tesseract
@pytest.mark.django_db
def test_scanned_pdf_real_ocr_multipage_and_two_column_extracts_questions_and_sorts_keys(settings):
    """A 10-page (>8-page) image-only RASH PDF with a blank cover + 2-column pages extracts via real Tesseract OCR."""
    settings.CONVERTER_OCR_PROVIDER = "tesseract"
    api = _teacher_client("rash-scan-ocr@example.test")

    # Page 1: blank cover page (must not abort OCR!)
    # Pages 2-10: 9 scanned pages with 2 questions per page (page 2 uses 2-column layout) -> 18 questions total
    pages: list[Image.Image] = [Image.new("RGB", (1654, 2339), "white")]
    pages.append(
        _render_two_column_page(
            _question_lines(1),
            _question_lines(2),
            header="ONA TILI VA ADABIYOT - RASH SINOV",
        )
    )
    for page_idx in range(2, 10):
        q_first = (page_idx - 1) * 2 + 1
        q_second = q_first + 1
        pages.append(_render_single_column_page(_question_lines(q_first) + _question_lines(q_second)))

    pdf_bytes = _images_to_scanned_pdf(pages)

    # Confirm the fixture is genuinely image-only (0 embedded text chars across all 10 pages)
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == 10
    assert sum(len((p.extract_text() or "").strip()) for p in reader.pages) == 0

    # Supply keys 1..36 + 40a..40b so unmatched keys span single & double digits
    key_lines = [f"{n}-A" for n in range(1, 37)] + ["40a-ega", "40b-kesim"]
    key_bytes = "\n".join(key_lines).encode("utf-8")

    resp = api.post(
        "/api/v1/rash/imports/preview/",
        {
            "file": SimpleUploadedFile("rash_scanned_10p.pdf", pdf_bytes, content_type="application/pdf"),
            "answer_key": SimpleUploadedFile("keys.txt", key_bytes, content_type="text/plain"),
            "identifier": "scanned-10p-rash",
            "mode": "practice",
        },
        format="multipart",
    )

    assert resp.status_code == 200, resp.data
    assert resp.data["source_format"] == "pdf_scan"
    assert resp.data["ocr_used"] is True
    assert resp.data["ocr_required"] is False
    assert resp.data["ocr_status"] == "ocr_extracted"
    assert resp.data["ocr_provider"] == "tesseract"

    extracted_nums = [q["number"] for q in resp.data["manifest"]["questions"]]
    assert len(extracted_nums) >= 16, f"Expected >=16 OCR questions, got {extracted_nums}"
    # Both columns on page 2 and questions beyond page 8 (e.g. Q17, Q18 on page 10) must be extracted
    assert 1 in extracted_nums and 2 in extracted_nums
    assert 17 in extracted_nums and 18 in extracted_nums

    rec = resp.data["key_reconciliation"]
    assert rec["matched"] >= 16
    unmatched = rec["unmatched_keys"]
    assert unmatched == sorted(unmatched, key=_rash_label_sort_key)
    assert "19" in unmatched and "36" in unmatched and "40a" in unmatched and "40b" in unmatched
    assert unmatched.index("19") < unmatched.index("36") < unmatched.index("40a") < unmatched.index("40b")


@requires_tesseract
@pytest.mark.django_db
def test_scanned_pdf_auto_mode_vision_failure_falls_back_to_local_tesseract(settings):
    """When OpenRouter Vision fails in auto mode, RASH preview automatically falls back to local Tesseract."""
    settings.CONVERTER_OCR_PROVIDER = "openrouter_vision"
    cache.delete(VISION_COOLDOWN_KEY)
    api = _teacher_client("rash-vision-fallback@example.test")

    pdf_bytes = _images_to_scanned_pdf([
        _render_two_column_page(_question_lines(1), _question_lines(2)),
        _render_single_column_page(_question_lines(3) + _question_lines(4)),
    ])

    real_tesseract = ocr_mod.TesseractProvider()

    class _FailingVisionProvider(ocr_mod.OCRProvider):
        name = "openrouter_vision"

        def is_available(self) -> bool:
            return True

        def extract(self, pages, *, languages=ocr_mod.DEFAULT_LANGUAGES, **kwargs):
            raise ocr_mod.OCRFailed("Simulated Vision upstream timeout")

    def _fake_get_provider(name=None):
        if name == "openrouter_vision":
            return _FailingVisionProvider()
        return real_tesseract

    try:
        with patch("apps.essays.ocr.get_provider", side_effect=_fake_get_provider):
            resp = api.post(
                "/api/v1/rash/imports/preview/",
                {
                    "file": SimpleUploadedFile("rash_scan_fallback.pdf", pdf_bytes, content_type="application/pdf"),
                    "identifier": "scanned-vision-fallback",
                    "mode": "practice",
                },
                format="multipart",
            )
    finally:
        cache.delete(VISION_COOLDOWN_KEY)

    assert resp.status_code == 200, resp.data
    assert resp.data["source_format"] == "pdf_scan"
    assert resp.data["ocr_used"] is True
    assert resp.data["ocr_required"] is False
    assert resp.data["ocr_status"] == "ocr_extracted"
    assert resp.data["ocr_provider"] == "tesseract"
    extracted_nums = [q["number"] for q in resp.data["manifest"]["questions"]]
    assert {1, 2, 3, 4}.issubset(set(extracted_nums)), f"Got {extracted_nums}"


@pytest.mark.django_db
def test_scanned_pdf_both_vision_and_tesseract_unavailable_flags_ocr_required(settings):
    """Only when BOTH Vision and local Tesseract are unavailable should ocr_required=True be returned."""
    settings.CONVERTER_OCR_PROVIDER = "openrouter_vision"
    api = _teacher_client("rash-both-fail@example.test")

    pdf_bytes = _images_to_scanned_pdf([_render_single_column_page(_question_lines(1))])

    class _UnavailableProvider(ocr_mod.OCRProvider):
        name = "unavailable"

        def is_available(self) -> bool:
            return False

        def extract(self, pages, *, languages=ocr_mod.DEFAULT_LANGUAGES, **kwargs):
            raise ocr_mod.OCRUnavailable("Unavailable")

    with patch("apps.essays.ocr.get_provider", return_value=_UnavailableProvider()):
        resp = api.post(
            "/api/v1/rash/imports/preview/",
            {
                "file": SimpleUploadedFile("rash_unavail.pdf", pdf_bytes, content_type="application/pdf"),
                "identifier": "scanned-unavail",
                "mode": "practice",
            },
            format="multipart",
        )

    assert resp.status_code == 200, resp.data
    assert resp.data["source_format"] == "pdf_scan"
    assert resp.data["ocr_used"] is False
    assert resp.data["ocr_required"] is True
    assert resp.data["ocr_status"] == "ocr_unavailable"
    assert any("ocr" in issue.lower() for issue in resp.data["manifest"]["editorial_issues"])


@requires_tesseract
@pytest.mark.django_db
def test_mixed_digital_and_scanned_pdf_auto_ocrs_scanned_pages(settings):
    """In auto mode, a mixed PDF with digital page 1 and scanned image page 2 extracts questions from BOTH pages."""
    settings.CONVERTER_OCR_PROVIDER = "tesseract"
    api = _teacher_client("rash-mixed-pdf@example.test")

    digital_bytes = _make_digital_page_pdf(_question_lines(1) + _question_lines(2))
    scanned_bytes = _images_to_scanned_pdf([_render_single_column_page(_question_lines(3) + _question_lines(4))])

    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(digital_bytes)))
    writer.append(PdfReader(io.BytesIO(scanned_bytes)))
    mixed_buf = io.BytesIO()
    writer.write(mixed_buf)

    resp = api.post(
        "/api/v1/rash/imports/preview/",
        {
            "file": SimpleUploadedFile("rash_mixed.pdf", mixed_buf.getvalue(), content_type="application/pdf"),
            "identifier": "mixed-rash-pdf",
            "mode": "practice",
        },
        format="multipart",
    )

    assert resp.status_code == 200, resp.data
    assert resp.data["source_format"] == "pdf_text"
    assert resp.data["ocr_used"] is True
    assert resp.data["ocr_required"] is False
    assert resp.data["ocr_status"] == "ocr_extracted"
    extracted_nums = [q["number"] for q in resp.data["manifest"]["questions"]]
    assert {1, 2, 3, 4}.issubset(set(extracted_nums)), f"Got {extracted_nums}"
