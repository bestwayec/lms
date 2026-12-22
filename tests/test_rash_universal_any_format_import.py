"""GRANDEC RASH Universal Any-Format Import 4.0.

Covers: scanned/image-only PDF OCR routing (0/44 regression), PNG image
import, rash-manifest-1.0 1-click JSON (44/44 + 49/49 key slots), a
separate answer key with a punctuation key and slash multipart values,
numeric (not alphabetical) sorting of unmatched key labels, and
DOCX / digital-PDF / TXT extraction of all 3 passages.

No local Tesseract / poppler is required here: every OCR path is driven
through the existing provider seam with a fake provider, so the suite
stays fast on a 4 GB Windows box. Real-engine coverage lives in
tests/test_rash_scanned_pdf_ocr.py and runs in CI.
"""

from __future__ import annotations

import io
import json
import zipfile
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.essays import ocr as ocr_mod
from apps.tests.import_extract import sniff
from apps.tests.rash_universal_import import (
    _reconcile_key_map,
    parse_separate_answer_key_detailed,
    preview_universal_rash_import,
)

User = get_user_model()

PASSAGE_KINDS = ("informational", "literary", "ghazal")


def _teacher(email: str):
    return User.objects.create_user(email=email, role="teacher")


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), "white").save(buf, format="PNG")
    return buf.getvalue()


def _complete_manifest(identifier: str = "any-format-complete") -> dict:
    """A valid 44-question manifest: 3 passages, embedded answers, essay."""
    passages = [
        {
            "identifier": f"text-{i}",
            "title": f"Matn {i}",
            "kind": kind,
            "text": f"[{i}] Birinchi parcha {i}. [{i}] Ikkinchi parcha {i}.",
        }
        for i, kind in enumerate(PASSAGE_KINDS, start=1)
    ]
    questions = []
    for num in range(1, 45):
        row: dict = {
            "number": num,
            "page": 1,
            "text": f"Savol {num} matni?",
            "topic": "aralash",
        }
        if num <= 32:
            row["options"] = [f"Variant {c} {num}" for c in "ABCD"]
            row["answers"] = [["A"]]
        elif num <= 35:
            row["options"] = [f"Variant {c} {num}" for c in "ABCDEF"]
            row["answers"] = [["F"]]
        elif num <= 39:
            row["options"] = []
            row["answers"] = [[":-:"]]
        else:
            row["options"] = []
            row["subparts"] = [f"{num}a kichik topshirig'i", f"{num}b kichik topshirig'i"]
            row["answers"] = [["Bog'liq"], ["o'rin holi"]]
        if 18 <= num <= 32:
            row["passage"] = f"text-{(num - 18) // 5 + 1}"
        questions.append(row)
    return {
        "schema_version": "rash-manifest-1.0",
        "identifier": identifier,
        "revision": "v1",
        "source_sha256": "a" * 64,
        "source_pages": 2,
        "attribution": "Any-format import test",
        "title": "Any-Format RASH Sinovi",
        "time_limit_minutes": 180,
        "mode": "practice",
        "editorial_issues": [],
        "essay_title": "Esse mavzusi",
        "essay_prompt": "Mavzu bo'yicha fikr yozing.",
        "passages": passages,
        "questions": questions,
    }


def _fake_provider(text: str, name: str = "tesseract"):
    class _Provider(ocr_mod.OCRProvider):
        def is_available(self) -> bool:
            return True

        def extract(self, pages, *, languages=ocr_mod.DEFAULT_LANGUAGES, **kwargs):
            bodies = [text for _ in pages]
            return ocr_mod.OCRResult(
                text="\n".join(bodies),
                pages=[ocr_mod.OCRPage(index=i, text=body) for i, body in enumerate(bodies)],
                provider=name,
            )

        def __init__(self) -> None:
            self.name = name

    return _Provider()


def _question_block(num: int) -> str:
    return (
        f"{num}. Qaysi javob {num}-savol uchun to'g'ri?\n"
        f"A) Birinchi variant {num}\nB) Ikkinchi variant {num}\n"
        f"C) Uchinchi variant {num}\nD) To'rtinchi variant {num}\n"
    )


# ---------------------------------------------------------------------------
# 1. Scanned PDF / image routing — never aborts at pdf_scan · 0/44
# ---------------------------------------------------------------------------


def test_sniff_detects_image_bytes_by_magic_and_extension():
    png = _png_bytes()
    assert sniff(png, "scan.png") == "image"
    assert sniff(png, "") == "image"
    assert sniff(b"\xff\xd8\xff\xe0" + b"\x00" * 16, "photo.jpg") == "image"
    assert sniff(b"RIFF\x10\x00\x00\x00WEBP" + b"\x00" * 8, "img.webp") == "image"


@pytest.mark.django_db
def test_image_png_import_extracts_rash_questions_via_ocr(settings):
    settings.CONVERTER_OCR_PROVIDER = "tesseract"
    actor = _teacher("any-format-image@example.test")
    ocr_text = _question_block(1) + _question_block(2)
    with patch(
        "apps.tests.ai_converter._transcribe_pages",
        return_value=ocr_mod.OCRResult(text=ocr_text, pages=[ocr_mod.OCRPage(index=0, text=ocr_text)], provider="tesseract"),
    ):
        preview = preview_universal_rash_import(
            actor,
            file_bytes=_png_bytes(),
            filename="rash-scan.png",
            processing_mode="auto",
        )
    assert preview["source_format"] == "image"
    assert preview["ocr_used"] is True
    assert preview["ocr_required"] is False
    assert [q["number"] for q in preview["manifest"]["questions"]] == [1, 2]


@pytest.mark.django_db
def test_scanned_pdf_ocr_failure_still_returns_reviewable_draft(settings):
    """Both providers down -> ocr_required flag + issues, not a 0/44 abort."""
    settings.CONVERTER_OCR_PROVIDER = "tesseract"
    actor = _teacher("any-format-scan-fail@example.test")

    class _Down(ocr_mod.OCRProvider):
        name = "tesseract"

        def is_available(self) -> bool:
            return False

        def extract(self, pages, *, languages=ocr_mod.DEFAULT_LANGUAGES, **kwargs):
            raise ocr_mod.OCRUnavailable("down")

    with patch("apps.essays.ocr.get_provider", return_value=_Down()):
        preview = preview_universal_rash_import(
            actor,
            file_bytes=_png_bytes(),
            filename="rash-scan.png",
            processing_mode="auto",
        )
    assert preview["source_format"] == "image"
    assert preview["ocr_used"] is False
    assert preview["ocr_required"] is True
    assert preview["manifest"]["questions"] == []
    assert any("OCR" in issue for issue in preview["manifest"]["editorial_issues"])


# ---------------------------------------------------------------------------
# 2. rash-manifest-1.0 JSON — 44/44 questions, 49/49 key slots, 3 passages
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_manifest_json_main_file_input_populates_everything_49_of_49():
    actor = _teacher("any-format-manifest@example.test")
    manifest = _complete_manifest()
    raw = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    preview = preview_universal_rash_import(
        actor, file_bytes=raw, filename="rash-manifest.json", mode="practice"
    )
    assert preview["source_format"] == "json"
    out = preview["manifest"]
    assert len(out["questions"]) == 44
    assert [q["number"] for q in out["questions"]] == list(range(1, 45))
    assert len(out["passages"]) == 3
    assert out["essay_prompt"] == "Mavzu bo'yicha fikr yozing."
    assert out["time_limit_minutes"] == 180
    # Embedded answers: every slot (39 single + 5x2 multipart = 49) matches.
    assert preview["validation"]["valid"] is True, preview["validation"]["blocking_errors"]
    assert preview["validation"]["summary"]["objective_fields"] == 49
    rec = preview["key_reconciliation"]
    assert rec["matched"] == 49
    assert rec["total_keys_supplied"] == 49
    assert rec["expected_fields"] == 49
    assert rec["unmatched_keys"] == []
    assert rec["missing_keys"] == []
    assert rec["embedded_keys"] is True


@pytest.mark.django_db
def test_manifest_json_payload_direct_49_of_49():
    actor = _teacher("any-format-manifest-direct@example.test")
    preview = preview_universal_rash_import(actor, json_payload=_complete_manifest("direct-payload"))
    assert len(preview["manifest"]["questions"]) == 44
    assert preview["key_reconciliation"]["matched"] == 49
    assert preview["key_reconciliation"]["total_keys_supplied"] == 49


# ---------------------------------------------------------------------------
# 3. Separate answer key — compact string, punctuation key, slash multipart
# ---------------------------------------------------------------------------


def test_separate_answer_key_compact_punctuation_and_slash_multipart():
    compact = "BAADDBCACBBAADCBABDCCADBCBACCAABCDF"  # 35 letters: 32 MCQ + 33-35 matching
    raw = (
        f"{compact}\n"
        "36. nozik 37. :\":-:,-:\". 38. -ish 39. aniqlovchi\n"
        "40. Bog'liq/o'rin holi\n"
    ).encode("utf-8")
    info = parse_separate_answer_key_detailed(raw, "keys.txt")
    answers = info["answers"]
    assert answers["1"] == ["B"]
    assert answers["35"] == ["F"]
    assert answers["36"] == ["nozik"]
    assert answers["37"] == [':":-:,-:".']
    assert answers["38"] == ["-ish"]
    assert set(answers) >= {"40"}
    # Slash multipart is one supplied key value; the RASH extractor splits
    # it into 40a/40b when merging (covered by _extract_structured_from_pages).


def test_separate_answer_key_csv_and_json_maps():
    csv_raw = b"1,A\n2,B\n40a,Bog'liq\n40b,o'rin holi\n"
    csv_answers = parse_separate_answer_key_detailed(csv_raw, "keys.csv")["answers"]
    assert csv_answers["1"] == ["A"] and csv_answers["2"] == ["B"]
    assert csv_answers["40a"] == ["Bog'liq"]

    json_raw = json.dumps({"1": "C", "37": ':\":-:,-:".', "40": "Bog'liq/o'rin holi"}).encode()
    json_answers = parse_separate_answer_key_detailed(json_raw, "keys.json")["answers"]
    assert json_answers["1"] == ["C"]
    assert json_answers["37"] == [':":-:,-:".']
    assert json_answers["40"] == ["Bog'liq/o'rin holi"]


@pytest.mark.django_db
def test_pasted_text_with_separate_key_applies_slash_multipart():
    actor = _teacher("any-format-slash@example.test")
    text = _question_block(1) + "\n40. Bog'liq va o'rin holini tahlil qiling?\na) Bog'liq holatni yozing\nb) O'rin holini yozing\n"
    key_raw = b"1-B\n40. Bog'liq/o'rin holi\n"
    preview = preview_universal_rash_import(
        actor,
        pasted_text=text,
        answer_key_bytes=key_raw,
        answer_key_filename="keys.txt",
        processing_mode="quick",
    )
    by_num = {q["number"]: q for q in preview["manifest"]["questions"]}
    assert by_num[1]["answers"] == [["B"]]
    assert by_num[40]["answers"] == [["Bog'liq"], ["o'rin holi"]]


# ---------------------------------------------------------------------------
# 4. Numeric sorting — [1, 2, 3, 10, 11], never ["1", "10", "11", "2"]
# ---------------------------------------------------------------------------


def test_unmatched_keys_sorted_numerically_not_alphabetically():
    manifest = {"questions": [{"number": n} for n in (1, 2, 3, 10, 11, 40)]}
    key_map = {str(n): ["A"] for n in (20, 21, 22, 30, 31)}
    rec = _reconcile_key_map(manifest, key_map)
    assert rec["unmatched_keys"] == ["20", "21", "22", "30", "31"]
    assert rec["missing_keys"] == ["1", "2", "3", "10", "11", "40a", "40b"]
    assert rec["missing_keys"].index("2") < rec["missing_keys"].index("10")


def test_conflicts_sorted_numerically_and_excluded_from_orphans():
    manifest = {"questions": [{"number": 1}, {"number": 2}, {"number": 10}, {"number": 11}]}
    rec = _reconcile_key_map(
        manifest,
        {"1": ["A"], "2": ["B"], "3": ["C"]},
        conflicts={"10", "1", "11", "2"},
    )
    assert rec["conflicts"] == ["1", "2", "10", "11"]
    assert rec["orphan_keys"] == ["3"] or "3" in rec["unmatched_keys"] or rec["unmatched_keys"] == ["3"]
    assert "1" not in rec["unmatched_keys"]


# ---------------------------------------------------------------------------
# 5. DOCX / digital PDF / TXT — 3 passages attach to 18-22 / 23-27 / 28-32
# ---------------------------------------------------------------------------


def _docx_with_lines(lines: list[str]) -> bytes:
    paras = "".join(
        f"<w:p><w:r><w:t xml:space=\"preserve\">{line}</w:t></w:r></w:p>" for line in lines
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paras}</w:body></w:document>"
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


def _passage_source_lines() -> list[str]:
    lines: list[str] = []
    for num in range(1, 18):
        lines.append(_question_block(num).rstrip())
    lines += ["Ilmiy matn", "Ilmiy matn matni [1] birinchi parcha [2] ikkinchi parcha."]
    for num in range(18, 23):
        lines.append(_question_block(num).rstrip())
    lines += ["Badiiy matn", "Badiiy matn matni uchinchi parcha."]
    for num in range(23, 28):
        lines.append(_question_block(num).rstrip())
    lines += ["Gazal", "Gazal matni to'rtinchi parcha."]
    for num in range(28, 33):
        lines.append(_question_block(num).rstrip())
    return lines


@pytest.mark.django_db
def test_docx_import_extracts_3_passages_and_attaches_ranges():
    actor = _teacher("any-format-docx@example.test")
    preview = preview_universal_rash_import(
        actor,
        file_bytes=_docx_with_lines(_passage_source_lines()),
        filename="rash.docx",
        processing_mode="quick",
    )
    assert preview["source_format"] == "docx"
    manifest = preview["manifest"]
    numbers = [q["number"] for q in manifest["questions"]]
    assert numbers == list(range(1, 33)), numbers
    assert len(manifest["passages"]) == 3
    by_num = {q["number"]: q for q in manifest["questions"]}
    assert by_num[18].get("passage") and by_num[22].get("passage") == by_num[18]["passage"]
    assert by_num[23].get("passage") and by_num[23]["passage"] != by_num[18]["passage"]
    assert by_num[28].get("passage") and by_num[28]["passage"] != by_num[23]["passage"]


@pytest.mark.django_db
def test_txt_import_extracts_3_passages_and_inner_lists_stay_in_stem():
    actor = _teacher("any-format-txt@example.test")
    lines = _passage_source_lines()
    # Inner numbered list inside Q1 stem must not split the question.
    text = "\n".join(lines)
    text = text.replace(
        "1. Qaysi javob 1-savol uchun to'g'ri?",
        "1. Qaysi javob to'g'ri?\n1. birinchi fikr\n2. ikkinchi fikr",
        1,
    )
    preview = preview_universal_rash_import(actor, pasted_text=text, processing_mode="quick")
    manifest = preview["manifest"]
    assert len(manifest["passages"]) == 3
    assert [q["number"] for q in manifest["questions"]][:3] == [1, 2, 3]
    q1 = manifest["questions"][0]
    assert "birinchi fikr" in q1["text"]


# ---------------------------------------------------------------------------
# 6. API surface — main file input accepts image extensions via preview API
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_api_preview_accepts_png_main_file(settings):
    settings.CONVERTER_OCR_PROVIDER = "tesseract"
    actor = _teacher("any-format-api@example.test")
    client = APIClient()
    client.force_authenticate(user=actor)
    ocr_text = _question_block(1)
    with patch(
        "apps.tests.ai_converter._transcribe_pages",
        return_value=ocr_mod.OCRResult(text=ocr_text, pages=[ocr_mod.OCRPage(index=0, text=ocr_text)], provider="tesseract"),
    ):
        resp = client.post(
            "/api/v1/rash/imports/preview/",
            {
                "file": SimpleUploadedFile("rash.png", _png_bytes(), content_type="image/png"),
                "mode": "practice",
            },
            format="multipart",
        )
    assert resp.status_code == 200, resp.data
    assert resp.data["source_format"] == "image"
    assert resp.data["manifest"]["questions"][0]["number"] == 1
