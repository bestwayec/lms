"""Comprehensive tests for Checkpoint 2: Titul Varaq OMR/PDF batch, 1PL Rasch JMLE,
open-answer equivalence, 2-page Uzbek PDF report, hardened 2-sheet Excel, and strict teacher IDOR."""

from __future__ import annotations

import io
import json
import math
import tempfile
from unittest.mock import patch

import openpyxl
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw
from pypdf import PdfReader
from reportlab.pdfgen import canvas as rl_canvas
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.core.spreadsheet import safe_cell
from apps.courses.group_service import export_group_to_pdf
from apps.courses.models import Course, StudentGroup
from apps.tests.models import Choice, Question, Test
from apps.tests.titul_omr import (
    MAX_QR_UPSCALE,
    PDF_MAX_PAGES,
    UNKNOWN_STUDENT_LABEL,
    apply_lab_clahe,
    crop_header_region,
    is_clean_full_scan,
    match_student_in_roster,
    normalize_ocr_student_name,
    process_titul_batch,
    render_pdf_pages,
    titul_exam_lock,
    upscale_qr_region,
    warp_titul_document,
)
from apps.tests.titul_rasch import (
    MILLIY_45_ITEM_KEYS,
    MODE_DTM_100,
    MODE_MILLIY_45,
    _cached_open_answer_match,
    _safe_finite_float,
    are_open_answers_equivalent,
    score_titul_cohort,
    validate_cross_variant_keys,
)
from apps.tests.titul_reports import (
    generate_titul_excel_report,
    generate_titul_pdf_report,
)


def _make_pdf_bytes(num_pages: int = 2) -> bytes:
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf)
    for i in range(1, num_pages + 1):
        c.drawString(72, 720, f"Titul Sheet Page {i}")
        c.showPage()
    c.save()
    return buf.getvalue()


def _make_paper_image(size: tuple[int, int] = (600, 840), dark_border: bool = False) -> Image.Image:
    bg = (20, 20, 20) if dark_border else (245, 245, 245)
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    if dark_border:
        w, h = size
        draw.rectangle([w * 0.12, h * 0.10, w * 0.88, h * 0.90], fill=(248, 248, 248))
    # Draw crisp dark bubbles/text so stddev is non-zero
    for y in range(120, 700, 40):
        draw.ellipse([100, y, 120, y + 20], fill=(30, 30, 30))
    return img


def _img_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _milliy_55_key(shift: int = 0) -> dict[str, str]:
    letters = ["A", "B", "C", "D"]
    key: dict[str, str] = {}
    for idx, k in enumerate(MILLIY_45_ITEM_KEYS):
        if idx < 35:
            key[k] = letters[(idx + shift) % 4]
        else:
            key[k] = str((idx + shift) % 9 + 1)
    return key


class TestTitulRaschAndOpenAnswerEquivalence:
    def test_safe_finite_float_guards_non_finite(self):
        assert _safe_finite_float(math.nan, 1.5) == 1.5
        assert _safe_finite_float(math.inf, 0.0) == 0.0
        assert _safe_finite_float(-math.inf, -1.0) == -1.0
        assert _safe_finite_float("not-a-float", 2.0) == 2.0
        assert _safe_finite_float(64.5) == 64.5

    def test_open_answer_equivalence_cache_fractions_and_intervals(self):
        _cached_open_answer_match.cache_clear()
        # Numeric & fraction short-circuit
        assert are_open_answers_equivalent("0.5", "1/2") is True
        assert are_open_answers_equivalent("0,50", "1/2") is True
        assert are_open_answers_equivalent("1 1/2", "1.5") is True
        assert are_open_answers_equivalent("-3/4", "-0.75") is True
        assert are_open_answers_equivalent("2/3", "0.5") is False

        # Interval & union parser
        assert are_open_answers_equivalent("[1; 3)", "[1, 3.0)") is True
        assert are_open_answers_equivalent("(0; 5]", "(0; 5]") is True
        assert are_open_answers_equivalent("(0; 5]", "[0; 5]") is False
        assert are_open_answers_equivalent("(-inf; 0) U [2; 5]", "(-∞; 0) ∪ [2, 5]") is True

        # Repeat call hits @lru_cache(maxsize=4096)
        assert are_open_answers_equivalent("0.5", "1/2") is True
        info = _cached_open_answer_match.cache_info()
        assert info.maxsize == 4096
        assert info.hits >= 1

    def test_milliy_45_55_items_all_4_rash_subjects_small_group_and_score_zero_guard(self):
        v1_key = _milliy_55_key(shift=0)
        v2_key = _milliy_55_key(shift=1)
        assert len(MILLIY_45_ITEM_KEYS) == 55
        check = validate_cross_variant_keys(v1_key, v2_key)
        assert check["valid"] is True
        assert check["warnings"] == []

        # Identical V2 copy triggers cross-variant warning
        dup_check = validate_cross_variant_keys(v1_key, v1_key)
        assert dup_check["valid"] is True
        assert len(dup_check["warnings"]) == 1

        for subj in ("uzbek", "chemistry", "biology", "law"):
            # Build cohort of 5 students (N < 20 stabilizer) including score == 0 & perfect score
            subs = [
                {"student_name": "Zero Student", "variant": "1", "answers": {}},
                {
                    "student_name": "Mid Student",
                    "variant": "1",
                    "answers": {k: v1_key[k] for k in MILLIY_45_ITEM_KEYS[:28]},
                },
                {
                    "student_name": "Strong Student V2",
                    "variant": "2",
                    "answers": {k: v2_key[k] for k in MILLIY_45_ITEM_KEYS[:45]},
                },
                {
                    "student_name": "Top Student",
                    "variant": "1",
                    "answers": dict(v1_key),
                },
            ]
            out = score_titul_cohort(
                subs, v1_key, mode=MODE_MILLIY_45, subject=subj, variant_keys={"1": v1_key, "2": v2_key}
            )
            assert out["small_group_stabilized"] is True
            assert out["total_items"] == 55
            assert len(out["item_stats"]) == 55

            by_name = {r["student_name"]: r for r in out["results"]}
            zero = by_name["Zero Student"]
            # score == 0 must have COMPLETE 55 wrong items (never empty/incomplete)
            assert zero["raw_correct"] == 0
            assert len(zero["wrong_items"]) == 55
            assert zero["rasch_score"] == 0.0
            assert zero["grade"] == "NC"
            assert zero["why_grade"]["title"] == "Nima uchun NC?"
            assert math.isfinite(zero["rasch_score"])

            top = by_name["Top Student"]
            assert top["raw_correct"] == 55
            assert top["wrong_items"] == []
            assert top["rank"] == 1
            assert top["rasch_score"] > by_name["Mid Student"]["rasch_score"] > zero["rasch_score"]

    def test_dtm_100_30_question_linear_mode(self):
        key_30 = {str(i): "A" for i in range(1, 31)}
        subs = [
            {"student_name": "Student 1", "answers": {str(i): "A" for i in range(1, 25)}},  # 24/30 = 80%
            {"student_name": "Student 2", "answers": {str(i): "A" for i in range(1, 16)}},  # 15/30 = 50%
        ]
        out = score_titul_cohort(subs, key_30, mode=MODE_DTM_100, subject="chemistry")
        assert out["mode"] == MODE_DTM_100
        assert out["difficulties"] == {}
        assert out["results"][0]["percentage"] == 80.0
        assert out["results"][1]["percentage"] == 50.0


class TestTitulOmrHardeningAndZeroDisk:
    def test_clean_scan_warp_header_crop_clahe_and_qr_upscale(self):
        clean_img = _make_paper_image((600, 840), dark_border=False)
        assert is_clean_full_scan(clean_img) is True
        warped_clean, meta_clean = warp_titul_document(clean_img)
        assert meta_clean["clean_full_scan"] is True
        assert meta_clean["warped"] is False

        # Landscape photo with dark desk border gets orientation-agnostic warp & rotated to portrait
        bordered = _make_paper_image((900, 620), dark_border=True)
        assert is_clean_full_scan(bordered) is False
        warped, meta = warp_titul_document(bordered)
        assert meta["warped"] is True
        assert meta["rotated"] is True
        assert warped.size[1] > warped.size[0]
        assert 1.15 <= meta["aspect_ratio"] <= 1.75

        # Header crop 0..36% vs retry 0..46% + LAB CLAHE
        hdr36 = crop_header_region(warped_clean, retry=False)
        hdr46 = crop_header_region(warped_clean, retry=True)
        assert abs(hdr36.size[1] - round(840 * 0.36)) <= 2
        assert abs(hdr46.size[1] - round(840 * 0.46)) <= 2
        assert apply_lab_clahe(hdr36).size == hdr36.size

        # QR upscale strictly capped at 1.5x even if caller requests 4.0x
        qr_patch = Image.new("RGB", (100, 100), (255, 255, 255))
        up = upscale_qr_region(qr_patch, scale=4.0)
        assert up.size == (int(100 * MAX_QR_UPSCALE), int(100 * MAX_QR_UPSCALE))

    def test_ocr_name_normalization_and_safe_roster_fuzzy_matcher(self):
        for bad in (None, "", "  ", "null", "NULL", "N/A", "n/a", "—", "–", "-", "unknown", "Noma'lum"):
            assert normalize_ocr_student_name(bad) == UNKNOWN_STUDENT_LABEL

        roster = [
            {"id": 1, "full_name": "Nomalumov Jasur"},
            {"id": 2, "full_name": "Alisher Karimov"},
        ]
        # CRITICAL: "Noma'lum" and "unknown" MUST NEVER match any real student (even "Nomalumov Jasur")
        assert match_student_in_roster("Noma'lum", roster) is None
        assert match_student_in_roster("unknown", roster) is None
        assert match_student_in_roster("null", roster) is None
        assert match_student_in_roster("—", roster) is None

        # Valid noisy OCR name DOES match
        hit = match_student_in_roster("Alisherr Karimov", roster)
        assert hit is not None and hit["id"] == 2

    def test_pdf_batch_rendering_max_pages_per_exam_lock_and_zero_disk_cleanup(self):
        pdf_2 = _make_pdf_bytes(num_pages=2)
        rendered = render_pdf_pages(pdf_2, max_pages=PDF_MAX_PAGES)
        assert len(rendered) == 2
        assert all(p.startswith(b"\x89PNG\r\n\x1a\n") for p in rendered)

        # Exceeding PDF_MAX_PAGES raises ValueError cleanly
        with pytest.raises(ValueError, match="maksimal limitdan"):
            render_pdf_pages(_make_pdf_bytes(num_pages=3), max_pages=2)

        # Per-exam lock blocks concurrent scan on same exam
        with titul_exam_lock("exam_lock_test_1"):
            with pytest.raises(RuntimeError, match="allaqachon ketmoqda"):
                with titul_exam_lock("exam_lock_test_1"):
                    pass

        # Zero-Disk temp cleanup runs in finally even on success
        tmp = tempfile.NamedTemporaryFile(delete=False)
        tmp.write(b"temp-image")
        tmp.close()
        progress_events: list[tuple[int, int]] = []
        key = {"1": "A", "2": "B", "3": "C"}
        pages = [
            {
                "source_name": "p1.png",
                "image_bytes": _img_to_png_bytes(_make_paper_image()),
                "telegram_file_id": "AgACAgIAAxkBA123",
            }
        ]
        state = process_titul_batch(
            exam_id="zero_disk_exam",
            owner_user_id=7,
            pages=pages,
            answer_key=key,
            mode=MODE_MILLIY_45,
            subject="chemistry",
            reader_fn=lambda _w, _h36, _h46, _k: {
                "student_name": "Ali Valiyev",
                "variant": "1",
                "answers": {"1": "A", "2": "B", "3": "D"},
            },
            on_progress=lambda d, t: progress_events.append((d, t)),
            temp_paths_to_clean=[tmp.name],
        )
        assert progress_events == [(1, 1)]
        assert state["submissions"][0]["telegram_file_id"] == "AgACAgIAAxkBA123"
        import os

        assert not os.path.exists(tmp.name)


class TestTwoPagePdfAndHardenedTwoSheetExcel:
    def test_2_page_uzbek_pdf_and_hardened_2_sheet_excel_with_raw_name_progress_delta(self):
        # Include malicious formula-injection student name + NaN/Inf values
        results = [
            {
                "rank": 1,
                "student_name": "=CMD|' /C calc'!A0",
                "variant": "1",
                "raw_correct": 48,
                "total_items": 55,
                "percentage": 87.3,
                "rasch_score": 71.5,
                "grade": "A+",
            },
            {
                "rank": 2,
                "student_name": "\t+Dilshod",
                "variant": "2",
                "raw_correct": 20,
                "total_items": 55,
                "percentage": math.nan,  # must be sanitized to finite 0.0
                "rasch_score": math.inf,  # must be sanitized to finite 0.0
                "grade": "NC",
            },
        ]
        item_stats = [
            {"key": "1", "correct": 2, "wrong": 0, "total": 2, "accuracy_pct": 100.0},  # green (70%+)
            {"key": "2", "correct": 1, "wrong": 1, "total": 2, "accuracy_pct": 50.0},   # blue (40-70%)
            {"key": "3", "correct": 1, "wrong": 4, "total": 5, "accuracy_pct": 20.0},   # orange (15-40%)
            {"key": "4", "correct": 0, "wrong": 2, "total": 2, "accuracy_pct": 0.0},    # red (<15%)
        ]

        # 1. Verify 2-Page Uzbek PDF
        pdf_bytes = generate_titul_pdf_report(
            title="GRAND EDUCATION — KIMYO GURUHI",
            subtitle="1PL Rasch JMLE",
            results=results,
            item_stats=item_stats,
        )
        assert pdf_bytes.startswith(b"%PDF-")
        reader = PdfReader(io.BytesIO(pdf_bytes))
        assert len(reader.pages) >= 2
        page2_text = reader.pages[-1].extract_text() or ""
        assert "O'quvchilar" in page2_text
        assert "Mediana" in page2_text
        assert "Eng qiyin" in page2_text
        assert "O'rtachadan ustun" in page2_text

        # 2. Verify Hardened 2-Sheet Excel
        # progress_delta computed on RAW unsanitized name "=CMD|' /C calc'!A0" (71.5 - 65.0 = +6.5)
        xlsx_bytes = generate_titul_excel_report(
            title="GRAND EDUCATION — KIMYO",
            subtitle="1PL Rasch",
            results=results,
            item_stats=item_stats,
            previous_scores_by_name={"=CMD|' /C calc'!A0": 65.0},
        )
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), data_only=False)
        assert wb.sheetnames == ["Natijalar", "Savollar tahlili"]

        ws1 = wb["Natijalar"]
        # Formula-injection names escaped with leading apostrophe
        assert str(ws1["B5"].value).startswith("'")
        assert str(ws1["B6"].value).startswith("'")
        # progress_delta matched on raw unsanitized name BEFORE safe_cell()!
        assert ws1["I5"].value == 6.5
        # NaN/Inf sanitized to finite 0.0
        assert ws1["F6"].value == 0.0
        assert ws1["G6"].value == 0.0
        # Live AVERAGE / MAX / MIN formulas present
        formulas = [str(ws1.cell(row=r, column=7).value) for r in (7, 8, 9)]
        assert any("=AVERAGE(" in f for f in formulas)
        assert any("=MAX(" in f for f in formulas)
        assert any("=MIN(" in f for f in formulas)

        ws2 = wb["Savollar tahlili"]
        assert len(ws2._charts) == 1
        assert safe_cell("   =HYPERLINK()") == "'   =HYPERLINK()"
        assert safe_cell(float("nan")) == 0.0
        assert safe_cell(float("inf")) == 0.0


@pytest.mark.django_db
class TestTitulBatchApiAndTeacherIdor:
    def test_batch_scan_1tap_override_reports_and_strict_teacher_ownership(self):
        teacher_a = User.objects.create_user(
            email="titul_ta@example.test", password="Password123!", role="teacher"
        )
        teacher_b = User.objects.create_user(
            email="titul_tb@example.test", password="Password123!", role="teacher"
        )
        from apps.accounts.models import TeacherFeatureGrant

        for t_user in (teacher_a, teacher_b):
            TeacherFeatureGrant.objects.create(
                teacher=t_user,
                feature=TeacherFeatureGrant.Feature.TITUL_OMR,
                is_active=True,
            )
        student = User.objects.create_user(
            email="titul_stu@example.test", password="Password123!", role="student"
        )
        course = Course.objects.create(teacher=teacher_a, title="Chem", slug="chem-titul-1", subject="chemistry")
        test = Test.objects.create(
            course=course,
            created_by=teacher_a,
            title="Kimyo Titul Mock",
            subject="chemistry",
            status=Test.Status.PUBLISHED,
        )
        for idx, ans in enumerate(("A", "B", "C", "D"), start=1):
            q = Question.objects.create(test=test, position=idx, text=f"Q{idx}", points=1)
            for c_idx, let in enumerate(("A", "B", "C", "D"), start=1):
                Choice.objects.create(question=q, text=let, is_correct=(let == ans), position=c_idx)

        group_a = StudentGroup.objects.create(name="Kimyo-A", teacher=teacher_a, subject="chemistry")
        group_b = StudentGroup.objects.create(name="Kimyo-B", teacher=teacher_b, subject="chemistry")

        # 2-page PDF export on group works
        group_pdf = export_group_to_pdf(group_a)
        assert group_pdf.startswith(b"%PDF-")
        assert len(PdfReader(io.BytesIO(group_pdf)).pages) >= 2

        client_a = APIClient()
        client_a.force_authenticate(user=teacher_a)
        client_b = APIClient()
        client_b.force_authenticate(user=teacher_b)
        client_s = APIClient()
        client_s.force_authenticate(user=student)

        pdf_upload = SimpleUploadedFile("sheets.pdf", _make_pdf_bytes(2), content_type="application/pdf")

        # Student cannot call teacher batch endpoint
        assert client_s.post("/api/v1/tests/scan-omr/batch/", {"test_id": test.id, "files": pdf_upload}, format="multipart").status_code == 403

        # Teacher B cannot scan Teacher A's test (IDOR blocked)
        pdf_upload.seek(0)
        assert client_b.post("/api/v1/tests/scan-omr/batch/", {"test_id": test.id, "files": pdf_upload}, format="multipart").status_code == 403

        # Teacher A cannot attach Teacher B's group (IDOR blocked)
        pdf_upload.seek(0)
        assert client_a.post(
            "/api/v1/tests/scan-omr/batch/",
            {"test_id": test.id, "group_id": group_b.id, "files": pdf_upload},
            format="multipart",
        ).status_code == 403

        # Teacher A scans 2-page PDF successfully
        pdf_upload.seek(0)
        mock_extracted = {
            "is_answer_sheet": True,
            "student_name": "null",
            "answers": {"1": ["A"], "2": ["B"], "3": ["C"], "4": ["D"]},
        }
        with patch("apps.tests.omr_service.read_marks", return_value=mock_extracted):
            resp = client_a.post(
                "/api/v1/tests/scan-omr/batch/",
                {"test_id": test.id, "group_id": group_a.id, "mode": MODE_MILLIY_45, "files": pdf_upload},
                format="multipart",
            )
        assert resp.status_code == 200
        body = resp.json()
        batch_id = body["batch_id"]
        assert body["scored"]["cohort_size"] == 2
        assert body["scored"]["results"][0]["student_name"] == UNKNOWN_STUDENT_LABEL

        # Cross-teacher IDOR blocked on 1-tap override & PDF/Excel reports!
        assert (
            client_b.patch(
                f"/api/v1/tests/scan-omr/batch/{batch_id}/item/0/",
                {"student_name": "Hacked"},
                format="json",
            ).status_code
            == 403
        )
        assert client_b.get(f"/api/v1/tests/scan-omr/batch/{batch_id}/report/pdf/").status_code == 403
        assert client_b.get(f"/api/v1/tests/scan-omr/batch/{batch_id}/report/xlsx/").status_code == 403

        # Teacher A performs 1-tap manual student name & answer edit -> Rasch recalculates
        patch_resp = client_a.patch(
            f"/api/v1/tests/scan-omr/batch/{batch_id}/item/0/",
            {"student_name": "Dilnoza Sobirova", "answers": {"1": "A", "2": "A", "3": "A", "4": "A"}},
            format="json",
        )
        assert patch_resp.status_code == 200
        names = {r["student_name"] for r in patch_resp.json()["scored"]["results"]}
        assert "Dilnoza Sobirova" in names

        # Teacher A downloads 2-page PDF & 2-sheet Excel
        r_pdf = client_a.get(f"/api/v1/tests/scan-omr/batch/{batch_id}/report/pdf/")
        assert r_pdf.status_code == 200
        assert r_pdf["Content-Type"] == "application/pdf"
        assert len(PdfReader(io.BytesIO(r_pdf.content)).pages) >= 2

        r_xlsx = client_a.get(f"/api/v1/tests/scan-omr/batch/{batch_id}/report/xlsx/")
        assert r_xlsx.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
        assert wb.sheetnames == ["Natijalar", "Savollar tahlili"]
        assert len(wb["Savollar tahlili"]._charts) == 1
        assert json.loads(patch_resp.content)["ok"] is True
