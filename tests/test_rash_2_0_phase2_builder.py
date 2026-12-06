"""Phase 2B tests — Teacher Fast Paster Engine & Smart Builder 3.0 (All 5 Subjects)."""

from __future__ import annotations

import io
import time
import uuid
from copy import deepcopy
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
from rest_framework.test import APIClient

from apps.courses.models import StudentGroup
from apps.tests.chemistry_formatter import format_chemistry_blocks, format_chemistry_text
from apps.tests.fast_paster import fast_paste_preview, parse_bulk_answer_key
from apps.tests.models import ReadingPassage, StudioDraftRevision, Test
from apps.tests.tasks import process_conversion_source

User = get_user_model()


def _make_png_bytes(width: int = 80, height: int = 60, color=(40, 120, 200)) -> bytes:
    img = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_jpeg_with_exif() -> bytes:
    img = Image.new("RGB", (64, 48), color=(180, 90, 50))
    exif = img.getexif()
    exif[0x010E] = "SECRET_CAMERA_EXIF_NOTE"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


@pytest.fixture
def teacher_client(db):
    teacher = User.objects.create_user(email="p2b_teacher@example.test", password="StrongPassword123!", role="teacher")
    client = APIClient()
    client.force_authenticate(teacher)
    return teacher, client


# ---------------------------------------------------------------------------
# 1. Deterministic Fast Paster Engine (<100ms, Word & Telegram messy fixtures)
# ---------------------------------------------------------------------------


def test_fast_paster_messy_word_copy_paste_mixed_numbering_inline_keys_under_100ms():
    messy_word = """
    1. O‘zbekiston poytaxti qaysi shahar?
    *A) Toshkent
    B) Samarqand
    C) Buxoro
    D) Xiva

    2) Alisher Navoiy qaysi asar muallifi?
    A) O‘tkan kunlar
    +B) Xamsa
    C) Mehrobdan chayon

    3-savol: Qaysi so‘zda tutuq belgisi to‘g‘ri qo‘yilgan?
    A) ma’no [to‘g‘ri]
    B) mano
    C) ma-no

    #4 Kimyoviy formula H2SO4 + 2NaOH -> Na2SO4 + 2H2O reaksiyasida suv koeffitsiyenti?
    A) 1
    B) 2 [correct]
    C) 3

    №5. Biologiyada energiya manbai qaysi organoid?
    a) Mitoxondriya (+)
    b) Ribosoma
    c) Lizosoma
    """
    t0 = time.perf_counter()
    res = fast_paste_preview(messy_word, subject="chemistry", auto_format_chemistry=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    assert elapsed_ms < 100.0
    assert res["stats"]["elapsed_ms"] < 100.0
    assert res["stats"]["ai_used"] is False
    assert res["stats"]["total_questions"] == 5
    assert res["ready_count"] == 5
    assert res["issue_count"] == 0
    assert res["diagnostics"]["ready_to_publish"] is True

    qs = [q for b in res["blocks"] for q in b["questions"]]
    assert [q["number"] for q in qs] == [1, 2, 3, 4, 5]
    assert [q["answer"] for q in qs] == ["A", "B", "A", "B", "A"]
    # Markers stripped cleanly from option texts
    assert "[to‘g‘ri]" not in qs[2]["options"][0]
    assert "[correct]" not in qs[3]["options"][1]
    assert "(+)" not in qs[4]["options"][0]
    # Chemistry auto-formatting applied to Q4
    assert "H₂SO₄" in qs[3]["text"]
    assert "→" in qs[3]["text"]
    assert "2H₂O" in qs[3]["text"]
    assert res["chemistry_formatting"]["applied"] is True
    assert res["chemistry_formatting"]["replacements"] >= 4


def test_fast_paster_messy_telegram_cyrillic_latin_uzbek_apostrophes_and_bulk_key():
    telegram_text = """
    1. Ўзбекистон Республикаси Конституцияси қачон қабул қилинган?
    А) 1991 йил
    Б) 1992 йил
    В) 1993 йил
    Г) 1994 йил

    2. O'zbek tilida nechta unli tovush bor?
    a. 5 ta
    b. 6 ta
    c. 8 ta
    d. 10 ta

    3-savol. G‘azal janrining asoschilaridan biri kim?
    A) Navoiy
    B) Pushkin
    C) Tolstoy

    4. Ushbu savolning javobi yo'q (missing key test)?
    A) Bir
    B) Ikki
    """
    bulk_key = "1-Б, 2.B 3-A\n99-C"
    res = fast_paste_preview(telegram_text, answer_key_text=bulk_key, subject="uzbek")

    assert res["stats"]["total_questions"] == 4
    qs = {q["number"]: q for b in res["blocks"] for q in b["questions"]}
    assert qs[1]["answer"] == "B"  # Cyrillic Б -> B in Russian order
    assert qs[2]["answer"] == "B"
    assert qs[3]["answer"] == "A"
    assert qs[4]["answer"] == ""  # Missing key NEVER guessed!

    rec = res["key_reconciliation"]
    assert rec["provided"] is True
    assert rec["matched_count"] == 3
    assert rec["missing_questions"] == [4]
    assert rec["unmatched_keys"] == [99]

    assert res["ready_count"] == 3
    assert res["issue_count"] == 1
    issue = res["diagnostics"]["issues"][0]
    assert issue["error_code"] == "missing_answer"
    assert issue["question_number"] == 4
    assert issue["item_index"] == 3  # 0-based flat index for 1-click UI jump
    assert issue["field"] == "answer"


def test_fast_paster_flags_conflicting_and_out_of_range_bulk_keys_without_guessing():
    text = """
    1. First question?
    A) Alpha
    B) Beta

    2. Second question?
    A) One
    B) Two

    3. Third question?
    *A) Inline says A
    B) Option B
    """
    # Q1 has duplicate conflict in bulk key; Q2 has out-of-range 'D'; Q3 conflicts with inline *A
    bulk_key = "1-A\n1-B\n2\tD\n3-B"
    res = fast_paste_preview(text, answer_key_text=bulk_key, subject="law")

    qs = {q["number"]: q for b in res["blocks"] for q in b["questions"]}
    assert qs[1]["answer"] == ""
    assert qs[2]["answer"] == ""
    assert qs[3]["answer"] == ""

    rec = res["key_reconciliation"]
    assert set(rec["conflicting_questions"]) == {1, 3}
    assert rec["invalid_key_options"] == [2]

    codes_by_num = {(it["question_number"], it["error_code"]) for it in res["diagnostics"]["issues"]}
    assert (1, "conflicting_key") in codes_by_num
    assert (2, "invalid_key_option") in codes_by_num
    assert (3, "conflicting_key") in codes_by_num
    assert res["ready_count"] == 0
    assert res["diagnostics"]["ready_to_publish"] is False


def test_parse_bulk_answer_key_tabular_and_invalid_noise():
    parsed = parse_bulk_answer_key("Javoblar:\n1 2 3\nA C B\n4-A, 5.D\nnot_a_valid_key_line")
    assert parsed["int_answers"] == {1: "A", 2: "C", 3: "B", 4: "A", 5: "D"}
    assert "not_a_valid_key_line" in parsed["invalid_entries"]


# ---------------------------------------------------------------------------
# 2. Chemistry Auto-Formatter Edge Cases
# ---------------------------------------------------------------------------


def test_chemistry_formatter_formulas_and_false_positive_protection():
    sample = (
        "2026 yilda 10-sinf 3-savol (Q15): CEFR B1, B2, C1, A2 darajalari va B+ bahosi hamda Vitamin B12 "
        "o'zgarmasligi kerak! 12.5 g H2SO4 + 2NaOH -> Na2SO4 + 2H2O; Fe3+ va SO4 2- hamda SO4^2- va "
        "Ca(OH)2, Al2(SO4)3, NH4+, N2 + 3H2 <=> 2NH3 <!-- comment -->."
    )
    out = format_chemistry_text(sample)
    txt = out["text"]
    assert out["changed"] is True
    # Formatted chemical formulas & arrows
    assert "H₂SO₄" in txt
    assert "Na₂SO₄" in txt
    assert "2H₂O" in txt
    assert "Fe³⁺" in txt
    assert "SO₄²⁻" in txt
    assert "Ca(OH)₂" in txt
    assert "Al₂(SO₄)₃" in txt
    assert "NH₄⁺" in txt
    assert "N₂ + 3H₂ ⇌ 2NH₃" in txt
    assert "→" in txt
    # Strictly protected non-chemistry prose/labels/numbers
    for protected in ("2026", "10-sinf", "3-savol", "Q15", "B1", "B2", "C1", "A2", "B+", "Vitamin B12", "12.5", "<!-- comment -->"):
        assert protected in txt

    blocks_res = format_chemistry_blocks([{"type": "mcq", "questions": [{"number": 1, "text": "CO2 + H2O <=> H2CO3", "options": ["Fe2+", "Cu2+"]}]}])
    q0 = blocks_res["blocks"][0]["questions"][0]
    assert q0["text"] == "CO₂ + H₂O ⇌ H₂CO₃"
    assert q0["options"] == ["Fe²⁺", "Cu²⁺"]


# ---------------------------------------------------------------------------
# 3. Direct Clipboard Image Upload (Validation, EXIF-strip, Teacher Isolation)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_clipboard_image_upload_validation_exif_strip_and_teacher_isolation(teacher_client):
    teacher, client = teacher_client
    student = User.objects.create_user(email="p2b_student@example.test", password="StrongPassword123!", role="student")
    other_teacher = User.objects.create_user(email="p2b_other@example.test", password="StrongPassword123!", role="teacher")

    # 1. Valid JPEG with EXIF -> uploaded, re-encoded, EXIF stripped, scoped under teacher path
    raw_jpg = _make_jpeg_with_exif()
    assert b"SECRET_CAMERA_EXIF_NOTE" in raw_jpg
    ok = client.post(
        "/api/v1/teacher/studio/clipboard-image/",
        {"file": SimpleUploadedFile("clip.jpg", raw_jpg, content_type="image/jpeg"), "target": "question"},
        format="multipart",
    )
    assert ok.status_code == 201, ok.data
    assert ok.data["mime"] == "image/jpeg"
    assert ok.data["width"] == 64 and ok.data["height"] == 48
    assert f"exams/images/clipboard/t{teacher.pk}/" in ok.data["path"]
    with default_storage.open(ok.data["path"], "rb") as fh:
        stored_bytes = fh.read()
    assert b"SECRET_CAMERA_EXIF_NOTE" not in stored_bytes

    # 2. Valid PNG for option attachment
    ok_png = client.post(
        "/api/v1/teacher/studio/clipboard-image/",
        {"file": SimpleUploadedFile("opt.png", _make_png_bytes(), content_type="image/png"), "target": "option"},
        format="multipart",
    )
    assert ok_png.status_code == 201
    assert ok_png.data["target"] == "option"

    # 3. Reject spoofed SVG/HTML disguised as PNG
    spoofed = client.post(
        "/api/v1/teacher/studio/clipboard-image/",
        {"file": SimpleUploadedFile("evil.png", b"<svg onload=alert(1)></svg>", content_type="image/png")},
        format="multipart",
    )
    assert spoofed.status_code == 400
    assert spoofed.data["code"] == "bad_media_type"

    # 4. Reject GIF
    gif_bad = client.post(
        "/api/v1/teacher/studio/clipboard-image/",
        {"file": SimpleUploadedFile("anim.png", b"GIF89a" + b"\x00" * 32, content_type="image/png")},
        format="multipart",
    )
    assert gif_bad.status_code == 400

    # 5. Reject oversized > 5MB
    huge_bytes = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (5 * 1024 * 1024 + 16))
    huge = SimpleUploadedFile("huge.png", huge_bytes, content_type="image/png")
    too_big = client.post("/api/v1/teacher/studio/clipboard-image/", {"file": huge}, format="multipart")
    assert too_big.status_code == 400
    assert too_big.data["code"] == "media_too_large"

    # 6. Student forbidden (403)
    s_client = APIClient()
    s_client.force_authenticate(student)
    denied = s_client.post(
        "/api/v1/teacher/studio/clipboard-image/",
        {"file": SimpleUploadedFile("clip.png", _make_png_bytes(), content_type="image/png")},
        format="multipart",
    )
    assert denied.status_code == 403

    # 7. Teacher isolation: passing another teacher's test_id returns 404
    other_client = APIClient()
    other_client.force_authenticate(other_teacher)
    other_test = other_client.post(
        "/api/v1/teacher/studio/tests/",
        {"title": "Other Teacher Biology", "subject": "biology", "blocks": [{"type": "mcq", "section": "GENERAL", "questions": [{"number": 1, "text": "Q?", "options": ["A", "B"], "answer": "A"}]}]},
        format="json",
    )
    assert other_test.status_code == 201
    foreign_id = other_test.data["test"]["id"]
    iso = client.post(
        "/api/v1/teacher/studio/clipboard-image/",
        {"file": SimpleUploadedFile("clip.png", _make_png_bytes(), content_type="image/png"), "test_id": foreign_id},
        format="multipart",
    )
    assert iso.status_code == 404


# ---------------------------------------------------------------------------
# 4. Atomic Shared Passage Linker (Uzbek Literary, IELTS Reading, Law Case)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_atomic_shared_passage_linker_across_subjects_and_rollback(teacher_client):
    teacher, client = teacher_client

    # Create a 6-question Law draft test
    create = client.post(
        "/api/v1/teacher/studio/tests/",
        {
            "title": "Huquq — Kazus Testi",
            "subject": "law",
            "time_limit_minutes": 45,
            "blocks": [{
                "type": "mcq",
                "section": "GENERAL",
                "questions": [
                    {"number": n, "text": f"Savol {n}?", "options": ["Ha", "Yo'q"], "answer": "A"}
                    for n in range(1, 7)
                ],
            }],
        },
        format="json",
    )
    assert create.status_code == 201
    test_id = create.data["test"]["id"]
    initial_version = create.data["test"]["content_version"]

    # Link ONE shared Law case scenario to Q3–Q5 atomically
    linked = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/link-passage/",
        {
            "title": "Kazus №1 — Ijara shartnomasi",
            "passage": "Fuqaro A. va B. o'rtasida notarial tasdiqlangan ijara shartnomasi tuzildi.",
            "from_question": 3,
            "to_question": 5,
            "stimulus_ref": "law-case-01",
            "section": "READING",
        },
        format="json",
    )
    assert linked.status_code == 200, linked.data
    assert linked.data["linked_numbers"] == [3, 4, 5]
    assert linked.data["passage_count"] == 1  # ONE ReadingPassage row, zero text duplication!
    assert linked.data["content_version"] > initial_version

    # Verify DB: exactly 1 ReadingPassage for stimulus_ref="law-case-01" shared by 3 questions
    passages = ReadingPassage.objects.filter(test_id=test_id, stimulus_ref="law-case-01")
    assert passages.count() == 1
    p = passages.first()
    assert Test.objects.get(pk=test_id).questions.filter(reading_passage=p).count() == 3
    # Non-target questions (Q1, Q2, Q6) stay unlinked
    assert Test.objects.get(pk=test_id).questions.filter(reading_passage__isnull=True).count() == 3
    # Undo snapshot recorded
    assert StudioDraftRevision.objects.filter(test_id=test_id).count() >= 2

    # Invalid range (Q5–Q99 where Q99 doesn't exist) fails cleanly with 400 and leaves DB intact
    bad = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/link-passage/",
        {"passage": "Broken range", "from_question": 5, "to_question": 99},
        format="json",
    )
    assert bad.status_code == 400
    assert bad.data["code"] == "invalid_question_range"
    assert ReadingPassage.objects.filter(test_id=test_id, stimulus_ref="law-case-01").count() == 1


# ---------------------------------------------------------------------------
# 5. Smart Builder 3.0 Full Lifecycle (All 5 Subjects, Templates, Reorder,
#    Duplicate, Bulk Edit, Undo/Redo, Inspector, Live Preview, Publish, Assign)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_smart_builder_3_0_all_5_subjects_templates_lifecycle_preview_and_publish(teacher_client):
    teacher, client = teacher_client

    # 1. All 5 subjects expose distinct templates & topic taxonomies
    all_tpls = client.get("/api/v1/teacher/studio/templates/")
    assert all_tpls.status_code == 200
    assert set(all_tpls.data["subjects"]) == {"uzbek", "chemistry", "biology", "law", "english"}
    for subj in ("uzbek", "chemistry", "biology", "law", "english"):
        r = client.get(f"/api/v1/teacher/studio/templates/?subject={subj}")
        assert r.status_code == 200
        assert len(r.data["templates"]) >= 1
        assert len(r.data["topics"]) >= 5

    # 2. Fast-paste preview API & Chemistry formatter API
    fp_resp = client.post(
        "/api/v1/teacher/studio/fast-paste/preview/",
        {
            "text": "1. H2SO4 kislota formulasida nechta kislorod?\nA) 2\nB) 4\n2. Fe3+ zaryadi?\nA) +2\nB) +3",
            "answer_key": "1-B, 2-B",
            "subject": "chemistry",
            "auto_format_chemistry": True,
        },
        format="json",
    )
    assert fp_resp.status_code == 200
    assert fp_resp.data["ready_count"] == 2
    assert fp_resp.data["issue_count"] == 0

    chem_api = client.post(
        "/api/v1/teacher/studio/format-chemistry/",
        {"text": "2H2 + O2 -> 2H2O (B2 level, 2026)"},
        format="json",
    )
    assert chem_api.status_code == 200
    assert chem_api.data["text"] == "2H₂ + O₂ → 2H₂O (B2 level, 2026)"

    # 3. Upload clipboard diagram & build rich Chemistry test (table, diagram, option image, multiple answers, multipart)
    clip = client.post(
        "/api/v1/teacher/studio/clipboard-image/",
        {"file": SimpleUploadedFile("diag.png", _make_png_bytes(), content_type="image/png"), "target": "question"},
        format="multipart",
    )
    assert clip.status_code == 201
    img_path = clip.data["path"]

    blocks = [
        {
            "type": "mcq",
            "section": "GENERAL",
            "title": "Kimyo asoslari",
            "topic": "stexiometriya",
            "questions": [
                {
                    "number": 1,
                    "text": "H₂SO₄ molyar massasini toping.",
                    "options": ["49 g/mol", "98 g/mol", "64 g/mol"],
                    "answer": "B",
                    "points": 1,
                    "image_path": img_path,
                    "option_images": [img_path, "", ""],
                    "table": {"headers": ["Element", "Ar"], "rows": [["H", "1"], ["S", "32"], ["O", "16"]]},
                },
                {
                    "number": 2,
                    "text": "Kuchli kislotalarni tanlang.",
                    "options": ["HCl", "H₂CO₃", "H₂SO₄"],
                    "answer": "A,C",
                    "multiple_answers": True,
                    "points": 2,
                },
            ],
        },
        {
            "type": "multipart",
            "section": "GENERAL",
            "title": "Ochiq masala",
            "topic": "kimyoviy_muvozanat",
            "questions": [
                {
                    "number": 3,
                    "text": "NH₄⁺ gidrolizini tahlil qiling.",
                    "subparts": ["a) Muhit", "b) Indikator rangi"],
                    "answers": ["kislotali", "qizil"],
                    "answer": "kislotali|qizil",
                    "points": 2,
                }
            ],
        },
    ]
    created = client.post(
        "/api/v1/teacher/studio/tests/",
        {"title": "Kimyo Smart Builder 3.0", "subject": "chemistry", "time_limit_minutes": 60, "blocks": blocks},
        format="json",
    )
    assert created.status_code == 201, created.data
    test_id = created.data["test"]["id"]
    v1 = created.data["test"]["content_version"]

    # 4. Duplicate question 1 -> becomes 4 total questions
    dup = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/duplicate-question/",
        {"question_number": 1},
        format="json",
    )
    assert dup.status_code == 200
    assert dup.data["question_count"] == 4
    assert dup.data["content_version"] > v1

    # 5. Reorder questions (move Q4 to position 1)
    reord = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/reorder-questions/",
        {"order": [4, 1, 2, 3]},
        format="json",
    )
    assert reord.status_code == 200
    reord_qs = [q for b in reord.data["blocks"] for q in b["questions"]]
    assert reord_qs[0]["text"] == "NH₄⁺ gidrolizini tahlil qiling."

    # 6. Bulk edit points & topic on Q2, Q3
    bulk = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/bulk-edit/",
        {"question_numbers": [2, 3], "updates": {"points": 3, "topic": "eritmalar"}},
        format="json",
    )
    assert bulk.status_code == 200
    assert bulk.data["affected_count"] == 2
    bqs = {q["number"]: q for b in bulk.data["blocks"] for q in b["questions"]}
    assert bqs[2]["points"] == 3 and bqs[3]["points"] == 3

    # 7. Undo via StudioDraftRevision history restore
    hist = client.get(f"/api/v1/teacher/studio/tests/{test_id}/draft-history/")
    assert hist.status_code == 200
    revs = hist.data["revisions"]
    assert len(revs) >= 3
    oldest_rev_id = revs[-1]["id"]
    detail_before_undo = client.get(f"/api/v1/teacher/studio/tests/{test_id}/").data
    restored = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/draft-history/",
        {"revision_id": oldest_rev_id, "expected_updated_at": detail_before_undo["test"]["updated_at"]},
        format="json",
    )
    assert restored.status_code == 200
    assert sum(len(b["questions"]) for b in restored.data["blocks"]) == 3

    # 8. Validation Inspector returns 1-click jump targets on invalid draft blocks
    val_resp = client.post(
        "/api/v1/teacher/studio/validate/",
        {
            "subject": "chemistry",
            "blocks": [{"type": "mcq", "section": "GENERAL", "questions": [{"number": 1, "text": "No key?", "options": ["A", "B"], "answer": ""}]}],
        },
        format="json",
    )
    assert val_resp.status_code == 200
    assert val_resp.data["issue_count"] == 1
    assert val_resp.data["diagnostics"]["issues"][0]["item_index"] == 0
    assert val_resp.data["diagnostics"]["issues"][0]["error_code"] == "missing_answer"

    # 9. Live Student Preview NEVER leaks answer keys or is_correct flags, while exposing table/image/subparts/multi_select
    preview = client.get(f"/api/v1/teacher/studio/tests/{test_id}/preview/")
    assert preview.status_code == 200
    assert preview.data["question_count"] == 3
    p_qs = preview.data["questions"]
    assert p_qs[0]["image_url"]
    assert p_qs[0]["option_images"][0]
    assert p_qs[0]["table"]["headers"] == ["Element", "Ar"]
    assert p_qs[1]["multi_select"] is True
    assert p_qs[2]["subparts"] == ["a) Muhit", "b) Indikator rangi"]
    for pq in p_qs:
        assert "correct_answer" not in pq
        assert "answer" not in pq
        assert "answers" not in pq
        for ch in pq.get("choices", []):
            assert "is_correct" not in ch

    # 10. Question Bank search + topic filter + multiple_answers flag
    bank = client.get("/api/v1/teacher/studio/bank/?subject=chemistry&topic=stexiometriya")
    assert bank.status_code == 200
    assert len(bank.data["results"]) >= 2
    assert any(item["question"]["multiple_answers"] is True for item in bank.data["results"])

    # 11. Versioned publish + classroom assignment
    v_pre_pub = Test.objects.get(pk=test_id).content_version
    pub = client.post(f"/api/v1/teacher/studio/tests/{test_id}/publish/", {}, format="json")
    assert pub.status_code == 200, pub.data
    assert pub.data["test"]["status"] == Test.Status.PUBLISHED
    assert pub.data["test"]["content_version"] == v_pre_pub + 1

    from datetime import timedelta
    from django.utils import timezone

    group = StudentGroup.objects.create(name="Kimyo Guruh 1", teacher=teacher)
    assign = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/assign/",
        {"group_id": group.pk, "due_at": (timezone.now() + timedelta(days=2)).isoformat()},
        format="json",
    )
    assert assign.status_code == 201, assign.data


# ---------------------------------------------------------------------------
# 6. End-to-End Phase 2A Converter Review Draft -> Smart Builder 3.0 Handoff
# ---------------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_converter_review_draft_handoff_opens_and_edits_in_smart_builder_3_0():
    cache.clear()
    teacher = User.objects.create_user(email="p2b_handoff@example.test", password="StrongPassword123!", role="teacher")
    client = APIClient()
    client.force_authenticate(teacher)

    raw_exam = (
        "1. Biologiyada DNK qayerda joylashgan?\nA) Yadroda\nB) Vakuolada\nANSWER: A\n"
        "2. Mitoxondriya vazifasi nima?\nA) ATF sintezi\nB) Suv saqlash\nANSWER: A\n"
    ).encode("utf-8")

    with (
        patch("apps.tests.views_conversion_jobs.consume_feature_cap", return_value=(True, None)),
        patch("apps.tests.views_conversion_jobs.enqueue_conversion"),
        patch("apps.tests.tasks.enqueue_conversion"),
    ):
        job_resp = client.post(
            "/api/v1/tests/conversion-jobs/",
            {
                "request_key": str(uuid.uuid4()),
                "mode": "quick",
                "subject": "biology",
                "file": SimpleUploadedFile("bio.txt", raw_exam, content_type="text/plain"),
            },
            format="multipart",
        )
        assert job_resp.status_code == 202
        job_id = job_resp.data["id"]
        for _ in range(3):
            process_conversion_source(job_id)

    job_detail = client.get(f"/api/v1/tests/conversion-jobs/{job_id}/").data
    assert job_detail["status"] == "complete"

    # Confirm review draft and hand off into Smart Builder 3.0 DRAFT
    blocks = deepcopy(job_detail["output"]["blocks"])
    put_rev = client.put(
        f"/api/v1/tests/conversion-jobs/{job_id}/review/",
        {"blocks": blocks, "revision": 0, "based_on_retry": 0, "extraction_retry": 0, "review_confirmed": True},
        format="json",
    )
    assert put_rev.status_code == 200

    handoff = client.post(
        f"/api/v1/tests/conversion-jobs/{job_id}/handoff/",
        {"title": "Biologiya Importdan Studio", "subject": "biology"},
        format="json",
    )
    assert handoff.status_code == 201
    test_id = handoff.data["test_id"]

    # Seamless Smart Builder 3.0 editing on handed-off DRAFT: link passage + bulk edit + preview + publish
    link = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/link-passage/",
        {"title": "Hujayra matni", "passage": "Eukariot hujayra yadro va organoidlardan iborat.", "from_question": 1, "to_question": 2},
        format="json",
    )
    assert link.status_code == 200
    assert link.data["linked_numbers"] == [1, 2]

    bulk = client.post(
        f"/api/v1/teacher/studio/tests/{test_id}/bulk-edit/",
        {"question_numbers": [1, 2], "updates": {"topic": "sitologiya", "points": 2}},
        format="json",
    )
    assert bulk.status_code == 200

    pub = client.post(f"/api/v1/teacher/studio/tests/{test_id}/publish/", {}, format="json")
    assert pub.status_code == 200
    assert pub.data["test"]["status"] == Test.Status.PUBLISHED
