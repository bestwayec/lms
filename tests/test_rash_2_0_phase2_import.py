"""Phase 2A tests — Universal Import 3.0 & Intelligent Converter (Unified Pipeline)."""

from __future__ import annotations

import io
import json
import time
import uuid
import zipfile
from copy import deepcopy
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont
from rest_framework.test import APIClient

from apps.essays import ocr
from apps.tests.ai_converter import (
    convert_document_to_test_data,
    save_converted_test,
)
from apps.tests.bulk_import import BulkTestImportService
from apps.tests.converter_batch import answer_key_detailed, combine_converted
from apps.tests.import_extract import ImportError_, extract_docx, extract_pdf, extract_xlsx
from apps.tests.models import Choice, ConversionJob, ConversionSource, Question, Test
from apps.tests.rash_universal_import import (
    UniversalImportError,
    preview_universal_rash_import,
)
from apps.tests.tasks import process_conversion_source, recover_conversion_jobs
from apps.tests.universal_import import (
    MAX_SCANNED_PAGES,
    parse_unified_answer_key,
    validate_mode_for_sources,
)

User = get_user_model()
JOBS_URL = "/api/v1/tests/conversion-jobs/"

# Real Tesseract is required only for the local-OCR tests; skip them when the
# binary is not installed (e.g. local dev without Docker) while CI runs them.
HAS_TESSERACT = ocr.get_provider("tesseract").is_available()
skip_without_tesseract = pytest.mark.skipif(
    not HAS_TESSERACT, reason="tesseract-ocr binary is not installed"
)


def _make_docx(xml_body: str) -> bytes:
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        f"<w:body>{xml_body}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="xml" ContentType="application/xml"/></Types>',
        )
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def _make_text_pdf(pages: list[list[tuple[int, int, str]]]) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setFont("Helvetica", 10)
    for items in pages:
        for x, y, text in items:
            c.drawString(x, y, text)
        c.showPage()
    c.save()
    return buf.getvalue()


def _load_crisp_font(size_px: int) -> ImageFont.FreeTypeFont:
    """Load a crisp, scalable TrueType font at the requested size.

    Tries common system font locations so the rendered PNG is legible to
    real Tesseract on any CI image (DejaVu, Liberation, FreeSans). Falls back
    to PIL's default bitmap font only as a last resort, but the callers
    prefer a scalable font so OCR characters are not misread.
    """
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size_px)
        except OSError:
            continue
    # Last resort: scalable font unavailable. The tiny default bitmap font
    # is unreliable for real Tesseract, so we still return it but callers
    # should not depend on it in CI where a system font is expected.
    return ImageFont.load_default()


def _render_exam_png(lines: list[str]) -> bytes:
    img = Image.new("RGB", (1100, 420), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = _load_crisp_font(28)
    pad_x, pad_y = 40, 36
    line_gap = 46
    y = pad_y
    for line in lines:
        draw.text((pad_x, y), line, fill=(0, 0, 0), font=font)
        y += line_gap
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_mixed_digital_and_scanned_pdf() -> bytes:
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setFont("Helvetica", 10)
    c.drawString(40, 750, "1. Raqamli sahifadagi birinchi savol nima?")
    c.drawString(40, 735, "A) Birinchi variant")
    c.drawString(40, 720, "B) Ikkinchi variant")
    c.drawString(40, 700, "ANSWER: A")
    c.showPage()

    # Page 2: pure image (scanned page) with tiny page number footer (< MIN_TEXT_CHARS_PER_PAGE)
    img = Image.new("RGB", (200, 120), color=(240, 240, 240))
    img_buf = io.BytesIO()
    img.save(img_buf, format="PNG")
    img_buf.seek(0)
    c.drawImage(ImageReader(img_buf), 40, 500, width=200, height=120)
    c.drawString(280, 30, "2")
    c.showPage()
    c.save()
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. Mode validation & deterministic quick parsing (<100ms)
# ---------------------------------------------------------------------------


def test_validate_mode_for_sources_rules():
    validate_mode_for_sources("quick", ["exam.pdf", "notes.docx"])
    validate_mode_for_sources("ocr", ["scan.pdf", "page1.png"])
    validate_mode_for_sources("vision", ["page1.jpg"])
    validate_mode_for_sources("auto", [], has_text=True, key_filename="keys.xlsx")

    with pytest.raises(ImportError_) as exc_img:
        validate_mode_for_sources("quick", ["photo.png"])
    assert exc_img.value.code == "mode_requires_text"

    with pytest.raises(ImportError_) as exc_txt:
        validate_mode_for_sources("ocr", ["exam.docx"])
    assert exc_txt.value.code == "mode_requires_scan"

    with pytest.raises(ImportError_) as exc_pasted:
        validate_mode_for_sources("vision", [], has_text=True)
    assert exc_pasted.value.code == "mode_requires_scan"

    with pytest.raises(ImportError_) as exc_bad_mode:
        validate_mode_for_sources("turbo", ["exam.txt"])
    assert exc_bad_mode.value.code == "invalid_mode"


def test_quick_mode_deterministic_under_100ms_and_never_invents_keys():
    raw = "\n".join(
        f"{i}. Savol raqami {i}?\nA) Variant A\nB) Variant B\nC) Variant C\nD) Variant D"
        for i in range(1, 21)
    ).encode("utf-8")
    t0 = time.perf_counter()
    out = convert_document_to_test_data(raw, "pasted.txt", "text/plain", "uzbek", mode="quick")
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 100.0
    assert out["questions_count"] == 20
    assert out["detected_answers"] == 0
    assert out["ocr_used"] is False
    assert out["ai_used"] is False
    assert out["review_required"] is True  # missing answer keys require teacher review


# ---------------------------------------------------------------------------
# 2. Local OCR (real Tesseract) + Vision adapter hardening (mocked)
# ---------------------------------------------------------------------------


@skip_without_tesseract
def test_local_ocr_mode_real_tesseract_on_rendered_png(settings):
    settings.CONVERTER_OCR_PROVIDER = "tesseract"
    png = _render_exam_png([
        "1. What is the capital of Uzbekistan?",
        "A) Tashkent",
        "B) Samarkand",
        "ANSWER: A",
    ])
    out = convert_document_to_test_data(png, "scan.png", "image/png", "english", mode="ocr")
    assert out["ocr_used"] is True
    assert out["ai_used"] is False
    assert out["review_required"] is True
    assert out["questions_count"] == 1
    assert out["blocks"][0]["questions"][0]["answer"] == "A"


def test_vision_provider_rejects_length_truncation_and_strips_fences(settings):
    settings.OPENROUTER_API_KEY = "sk-or-test-key"
    settings.CONVERTER_VISION_MODEL = "google/gemini-2.0-flash-001"
    png = _render_exam_png(["1. Test?"])
    provider = ocr.OpenRouterVisionProvider()

    # 1. Truncated response (finish_reason == "length") MUST raise OCRFailed, never silently truncate
    mock_truncated = MagicMock()
    mock_truncated.__enter__.return_value.read.return_value = json.dumps({
        "choices": [{"finish_reason": "length", "message": {"content": "1. Partial question..."}}]
    }).encode("utf-8")
    with patch("urllib.request.urlopen", return_value=mock_truncated):
        with pytest.raises(ocr.OCRFailed):
            provider.extract([png], languages=("uz-Latn",))

    # 2. Normal response strips markdown fences cleanly and preserves exact text
    mock_ok = MagicMock()
    mock_ok.__enter__.return_value.read.return_value = json.dumps({
        "choices": [{
            "finish_reason": "stop",
            "message": {"content": "```text\n1. H₂SO₄ formulasi?\nA) Kislota\nB) Tuz\n```"},
        }]
    }).encode("utf-8")
    with patch("urllib.request.urlopen", return_value=mock_ok):
        res = provider.extract([png], languages=("uz-Latn",))
    assert res.text.startswith("1. H₂SO₄")
    assert "```" not in res.text

    # 3. GIF/BMP MIME spoofing rejected by validate_image_bytes
    with pytest.raises(ocr.OCRValidationError):
        ocr.validate_image_bytes(b"GIF89a" + b"\x00" * 40)


@skip_without_tesseract
def test_auto_mode_vision_failure_falls_back_to_local_tesseract(settings):
    settings.CONVERTER_OCR_PROVIDER = "openrouter_vision"
    settings.OPENROUTER_API_KEY = "sk-or-test-key"
    png = _render_exam_png(["1. Capital of France?", "A) Paris", "B) Rome", "ANSWER: A"])
    with patch("apps.essays.ocr.OpenRouterVisionProvider.extract", side_effect=ocr.OCRFailed("timeout")):
        out = convert_document_to_test_data(png, "photo.png", "image/png", "english", mode="auto")
    assert out["ocr_used"] is True
    assert out["provider_used"] == "tesseract"
    assert out["questions_count"] == 1
    assert out["blocks"][0]["questions"][0]["answer"] == "A"


# ---------------------------------------------------------------------------
# 3. DOCX OMML/sub-sup, XLSX XXE/zip-bomb, 2-col PDF+footer, mixed PDF, JSON manifest
# ---------------------------------------------------------------------------


def test_docx_omml_formulas_vertalign_and_prose_with_table():
    docx_bytes = _make_docx(
        "<w:p><w:r><w:t>1. </w:t></w:r>"
        "<m:oMath><m:sSub><m:e><m:t>H</m:t></m:e><m:sub><m:t>2</m:t></m:sub></m:sSub>"
        "<m:sSub><m:e><m:t>SO</m:t></m:e><m:sub><m:t>4</m:t></m:sub></m:sSub>"
        "<m:t> va </m:t><m:f><m:num><m:sSup><m:e><m:t>x</m:t></m:e><m:sup><m:t>2</m:t></m:sup></m:sSup></m:num><m:den><m:t>2</m:t></m:den></m:f></m:oMath>"
        "<w:r><w:t> hamda Fe</w:t></w:r><w:r><w:rPr><w:vertAlign w:val=\"superscript\"/></w:rPr><w:t>3+</w:t></w:r>"
        "<w:r><w:t>?</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>A) To'g'ri</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>B) Noto'g'ri</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Question</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Val</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>Mass</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>98</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
    )
    ex = extract_docx(docx_bytes)
    assert ex.rows is None  # prose questions preserved, not hijacked by embedded reference table
    assert "H₂SO₄" in ex.text
    assert "(x²)/(2)" in ex.text
    assert "Fe³⁺" in ex.text
    assert "Mass 98" in ex.text


def test_xlsx_rejects_xxe_dtd_payload():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><workbook/>',
        )
    with pytest.raises(ImportError_) as exc:
        extract_xlsx(buf.getvalue())
    assert exc.value.code == "file_corrupt"


def test_two_column_pdf_with_footer_and_mixed_digital_scanned_warning():
    pdf_2col = _make_text_pdf([[
        (40, 750, "1. Left first?"),
        (40, 735, "A) One"),
        (40, 720, "B) Two"),
        (40, 695, "2. Left second?"),
        (40, 680, "A) Three"),
        (40, 665, "B) Four"),
        (330, 750, "3. Right third?"),
        (330, 735, "A) Five"),
        (330, 720, "B) Six"),
        (270, 40, "Sahifa 1 / 2"),
    ]])
    out = convert_document_to_test_data(pdf_2col, "cols.pdf", "application/pdf", "chemistry", mode="quick")
    assert [q["number"] for b in out["blocks"] for q in b["questions"]] == [1, 2, 3]

    mixed_pdf = _make_mixed_digital_and_scanned_pdf()
    ex_mixed = extract_pdf(mixed_pdf, layout=True)
    assert any(w.get("code") == "scanned_pages_skipped" and 2 in w.get("pages", []) for w in ex_mixed.warnings)


def test_rash_manifest_json_converter_review_supports_multipart():
    manifest = {
        "schema_version": "rash-manifest-1.0",
        "title": "Ona tili RASH Draft",
        "mode": "practice",
        "passages": [{"identifier": "matn-1", "text": "Badiiy matn namunasi."}],
        "questions": [
            {"number": 1, "text": "Birinchi savol?", "options": ["A opt", "B opt"], "answers": [["B"]], "page": 1},
            {
                "number": 40,
                "text": "Tahlil qiling",
                "subparts": ["a) Muallif", "b) G'oya"],
                "answers": [["Navoiy"], ["adolat"]],
                "page": 2,
            },
        ],
    }
    out = convert_document_to_test_data(
        json.dumps(manifest).encode("utf-8"),
        "rash.json",
        "application/json",
        "uzbek",
        mode="quick",
    )
    assert [b["type"] for b in out["blocks"]] == ["mcq", "multipart"]
    mp = out["blocks"][1]["questions"][0]
    assert mp["subparts"] == ["a) Muallif", "b) G'oya"]
    assert mp["answers"] == ["Navoiy", "adolat"]


# ---------------------------------------------------------------------------
# 4. Unified answer-key parsing (space-separated, decimals, Cyrillic, conflicts) & Bulk CSV
# ---------------------------------------------------------------------------


def test_unified_answer_key_parsing_edge_cases():
    parsed = parse_unified_answer_key(b"1. A 2. B 3. 12.5, 4. 3.14; 40a: o'zbek tili | muqobil", "keys.txt")
    assert parsed["answers"]["1"] == "A"
    assert parsed["answers"]["2"] == "B"
    assert parsed["answers"]["3"] == "12.5"
    assert parsed["answers"]["4"] == "3.14"
    assert parsed["multi_answers"]["40a"] == ["o'zbek tili", "muqobil"]

    cyr = answer_key_detailed("1-А, 2-Б, 3-В, 4-Г".encode(), "cyr.txt")
    assert cyr["russian_order"] is True
    assert cyr["int_answers"] == {1: "A", 2: "B", 3: "C", 4: "D"}

    doc = convert_document_to_test_data(
        b"1. Q1?\nA) One\nB) Two\n2. Q2?\nA) Three\nB) Four\n",
        "doc.txt",
        "text/plain",
        "uzbek",
        mode="quick",
    )
    conflict_key = answer_key_detailed(b"1-A\n1-B\n2-B", "conflict.txt")
    combined = combine_converted([doc], key_info=conflict_key)
    q1, q2 = combined["blocks"][0]["questions"]
    assert q1["answer"] == ""  # conflicting key cleared, NEVER guessed
    assert q2["answer"] == "B"
    assert any(w["code"] == "conflicting_answer" and w["number"] == 1 for w in combined["warnings"])


@pytest.mark.django_db
def test_bulk_csv_cp1251_empty_cd_guard_and_positions():
    from apps.courses.models import Course

    teacher = User.objects.create_user(email="bulk_p2@example.test", role="teacher")
    course = Course.objects.create(title="Bulk Course", teacher=teacher)
    csv_text = (
        "question,choice_a,choice_b,choice_c,choice_d,correct,points\n"
        "\"Столица Узбекистана?\",Ташкент,Самарканд,,,A,1\n"
        "\"Пустой вариант?\",Да,Нет,,,C,1\n"
    )
    cp1251_bytes = csv_text.encode("cp1251")

    val = BulkTestImportService.validate_csv(cp1251_bytes)
    assert val["valid"] is False
    assert any("C" in err for err in val["errors"])

    bad_cols = BulkTestImportService.validate_csv(b"question,choice_a,choice_b,correct,type\nQ,A,B,A,written\n")
    assert bad_cols["valid"] is False

    res = BulkTestImportService.import_test(
        cp1251_bytes,
        test_title="CP1251 Test",
        course_id=course.pk,
        created_by=teacher,
    )
    assert res["success"] is True
    assert res["questions_created"] == 1
    assert len(res["errors"]) == 1
    q = Question.objects.get(test_id=res["test_id"])
    positions = list(Choice.objects.filter(question=q).order_by("position").values_list("position", flat=True))
    assert positions == [1, 2]


# ---------------------------------------------------------------------------
# 5. ConversionJob checkpoints, per-page retry/mode override, quota refund, recovery & review handoff gate
# ---------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_conversion_job_checkpoints_reprocess_failed_quota_refund_and_review_handoff():
    cache.clear()
    teacher = User.objects.create_user(email="p2a_jobs@example.test", role="teacher")
    client = APIClient()
    client.force_authenticate(teacher)

    pdf_2p = _make_text_pdf([
        [(40, 750, "1. Page one?"), (40, 735, "A) One"), (40, 720, "B) Two")],
        [(40, 750, "2. Page two?"), (40, 735, "A) Three"), (40, 720, "B) Four")],
    ])

    # Preflight mode incompatibility fails with 400 BEFORE consuming quota
    with patch("apps.tests.views_conversion_jobs.consume_feature_cap") as cap_mock:
        bad = client.post(
            JOBS_URL,
            {"request_key": str(uuid.uuid4()), "mode": "quick", "file": SimpleUploadedFile("p.png", _render_exam_png(["1. X"]))},
            format="multipart",
        )
    assert bad.status_code == 400
    assert bad.data["code"] == "mode_requires_text"
    cap_mock.assert_not_called()

    # Run 2-page OCR job where page 2 fails on first pass -> refunds quota on retries==0, then reprocess_page on FAILED job recovers!
    with (
        patch("apps.tests.views_conversion_jobs.consume_feature_cap", return_value=(True, None)),
        patch("apps.tests.tasks.refund_feature_cap") as refund_mock,
        patch("apps.tests.views_conversion_jobs.enqueue_conversion"),
        patch("apps.tests.tasks.enqueue_conversion"),
        patch(
            "apps.tests.converter_pdf._scan_pdf",
            side_effect=[
                ["1. First OCR question?\nA) One\nB) Two\nANSWER: A"],
                ocr.OCRFailed("transient scan error"),
                ["2. Second OCR question?\nA) Three\nB) Four\nANSWER: B"],
            ],
        ),
    ):
        created = client.post(
            JOBS_URL,
            {"request_key": str(uuid.uuid4()), "mode": "ocr", "file": SimpleUploadedFile("exam.pdf", pdf_2p)},
            format="multipart",
        )
        assert created.status_code == 202
        job_id = created.data["id"]
        job_url = f"{JOBS_URL}{job_id}/"

        for _ in range(3):
            process_conversion_source(job_id)

        failed = client.get(job_url).data
        assert failed["status"] == "failed"
        assert failed["progress_percent"] == 50
        assert len(failed["sources"][0]["pages"]) == 2
        assert failed["sources"][0]["pages"][0]["status"] == "completed"
        assert failed["sources"][0]["pages"][1]["status"] == "pending"
        refund_mock.assert_called_once()

        # Reprocess page 2 directly on FAILED job with page_mode override
        reproc = client.post(
            job_url,
            {
                "action": "reprocess_page",
                "source_id": failed["sources"][0]["id"],
                "page": 2,
                "page_mode": "ocr",
            },
            format="json",
        )
        assert reproc.status_code == 200
        for _ in range(3):
            process_conversion_source(job_id)

        done = client.get(job_url).data
        assert done["status"] == "complete"
        assert done["progress_percent"] == 100
        assert done["review_required"] is True
        assert done["review_confirmed"] is False

        # Handoff MUST block until teacher confirms review (never auto-publish/promote unreviewed OCR)
        handoff_url = f"{job_url}handoff/"
        blocked = client.post(handoff_url, {"title": "Reviewed OCR"}, format="json")
        assert blocked.status_code == 400
        assert blocked.data["code"] == "review_confirmation_required"

        # Save edited review draft with review_confirmed=True
        blocks = deepcopy(done["output"]["blocks"])
        blocks[0]["questions"][0]["text"] = "Teacher verified question 1?"
        put_rev = client.put(
            f"{job_url}review/",
            {
                "blocks": blocks,
                "revision": 0,
                "based_on_retry": 1,
                "extraction_retry": 1,
                "review_confirmed": True,
            },
            format="json",
        )
        assert put_rev.status_code == 200
        assert put_rev.data == {"revision": 1, "review_confirmed": True}

        # Handoff now succeeds into DRAFT Studio Test and is idempotent on repeat
        promoted = client.post(handoff_url, {"title": "Reviewed OCR Test", "subject": "uzbek"}, format="json")
        assert promoted.status_code == 201
        assert promoted.data["status"] == Test.Status.DRAFT
        test_id = promoted.data["test_id"]

        reused = client.post(handoff_url, {"title": "Reviewed OCR Test"}, format="json")
        assert reused.status_code == 200
        assert reused.data["reused"] is True
        assert reused.data["test_id"] == test_id


@pytest.mark.django_db
def test_save_converted_test_blocks_unreviewed_ocr_and_allows_draft_or_confirmed():
    teacher = User.objects.create_user(email="p2a_save@example.test", role="teacher")
    payload = {
        "test_title": "OCR Publish Gate",
        "subject": "uzbek",
        "ocr_used": True,
        "questions": [{
            "text": "Q1?",
            "choices": [{"code": "A", "text": "A1"}, {"code": "B", "text": "B1"}],
            "correct_answer": "A",
        }],
    }
    with pytest.raises(ValueError, match="review_confirmed"):
        save_converted_test(teacher, payload)

    draft_res = save_converted_test(teacher, {**payload, "save_as_draft": True})
    draft = Test.objects.get(pk=draft_res["test_id"])
    assert draft.status == Test.Status.DRAFT
    assert draft.is_active is False

    pub_res = save_converted_test(teacher, {**payload, "review_confirmed": True})
    published = Test.objects.get(pk=pub_res["test_id"])
    assert published.status == Test.Status.PUBLISHED
    assert published.is_active is True


@pytest.mark.django_db
def test_recover_conversion_jobs_rotates_past_25_stale_jobs_and_enforces_job_scan_cap():
    teacher = User.objects.create_user(email="p2a_rec@example.test", role="teacher")
    old_ts = timezone.now() - timezone.timedelta(minutes=10)
    jobs = []
    for idx in range(28):
        j = ConversionJob.objects.create(
            owner=teacher,
            request_key=uuid.uuid4(),
            input_digest=f"digest-{idx}",
            status=ConversionJob.Status.QUEUED,
            mode="quick",
            total_sources=1,
        )
        jobs.append(j.pk)
    ConversionJob.objects.filter(pk__in=jobs).update(updated_at=old_ts)

    enqueued: list[int] = []
    with patch("apps.tests.tasks.enqueue_conversion", side_effect=enqueued.append):
        recover_conversion_jobs()
        recover_conversion_jobs()
    assert len(set(enqueued)) == 28

    # Multi-source job exceeding MAX_SCANNED_PAGES across 2 PDFs fails cleanly
    pdf_5p = _make_text_pdf([[(40, 750, f"{i}. Q")] for i in range(1, 6)])
    cap_job = ConversionJob.objects.create(
        owner=teacher,
        request_key=uuid.uuid4(),
        input_digest="cap-digest",
        status=ConversionJob.Status.QUEUED,
        mode="ocr",
        total_sources=2,
    )
    ConversionSource.objects.create(job=cap_job, position=0, filename="a.pdf", size=len(pdf_5p), content=pdf_5p)
    ConversionSource.objects.create(job=cap_job, position=1, filename="b.pdf", size=len(pdf_5p), content=pdf_5p)
    with patch("apps.tests.tasks.enqueue_conversion"), patch("apps.tests.tasks.refund_feature_cap"):
        process_conversion_source(cap_job.pk)  # prepare a.pdf (5 scan pages <= 8)
        # mark a.pdf extracted so worker advances to b.pdf (5 + 5 = 10 > MAX_SCANNED_PAGES)
        src0 = cap_job.sources.get(position=0)
        src0.extraction = {"blocks": [], "questions_count": 0}
        src0.save(update_fields=["extraction"])
        process_conversion_source(cap_job.pk)
    cap_job.refresh_from_db()
    assert MAX_SCANNED_PAGES == 8
    assert cap_job.status == ConversionJob.Status.FAILED
    assert cap_job.error_code == "too_many_scan_pages"


@pytest.mark.django_db
def test_rash_universal_import_processing_modes_and_cyrillic_conflicts():
    admin = User.objects.create_user(email="p2a_rash@example.test", role="teacher", is_superuser=True)
    cyr_source = (
        "1. Биринчи савол?\nА) Бир\nБ) Икки\nВ) Уч\nГ) Тўрт\n"
        "2. Иккинчи савол?\nА) Беш\nБ) Олти\nВ) Етти\nГ) Саккиз\n"
    )
    preview = preview_universal_rash_import(
        admin,
        pasted_text=cyr_source,
        answer_key_bytes="1-Б\n1-Г\n2-Г".encode(),
        answer_key_filename="key.txt",
        processing_mode="quick",
    )
    assert preview["processing_mode"] == "quick"
    assert preview["ocr_used"] is False
    assert "1" in preview["key_reconciliation"]["conflicts"]
    qs = {q["number"]: q for q in preview["manifest"]["questions"]}
    assert qs[1]["answers"] == [[]]  # conflict not silently filled
    assert qs[2]["answers"] == [["D"]]  # Cyrillic Г -> Latin D in Russian order

    with pytest.raises(UniversalImportError) as exc:
        preview_universal_rash_import(admin, pasted_text=cyr_source, processing_mode="vision")
    assert exc.value.code == "mode_requires_scan"
