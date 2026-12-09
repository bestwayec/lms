"""Regression tests for 44-question Uzbek RASH FastPaster & Universal Import fixes.

Covers:
- Monotonic / context-aware question boundary detection (inner numbered lists 1..4 / 1)..6) / 1..2 inside stems)
- RASH structural ranges: MCQ 1-32 (A-D), Matching 33-35 (A-F), Short-answer 36-39, Multipart a/b 40-44
- Boundary-aware Answer Key parser: standard pairs, compact letter strings, punctuation keys (37-:":-:,-:".),
  leading-hyphen affix keys (38--ish), and multipart keys (40a-.../40b-... and 44. a/b slash syntax)
- API endpoint /api/v1/teacher/studio/fast-paste/preview/ with rash_mode=True
- Universal RASH text extractor (_extract_structured_from_pages) with inner numbered lists
"""

from __future__ import annotations

import time

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.tests.fast_paster import fast_paste_preview, parse_bulk_answer_key
from apps.tests.rash_universal_import import _extract_structured_from_pages, parse_separate_answer_key

User = get_user_model()


def _build_realistic_rash_44_text() -> str:
    parts: list[str] = []
    for n in range(1, 33):
        if n == 18:
            parts.append("1-matn (Ilmiy matn)\n[1] Ilmiy matnning birinchi parchasi.\n[2] Ikkinchi parcha.")
        elif n == 23:
            parts.append("2-matn (Badiiy matn)\n[1] Badiiy matnning birinchi parchasi.\n[2] Ikkinchi parcha.")
        elif n == 28:
            parts.append("3-matn (G'azal)\n[1] Ey ko'ngil, ilm istab yurgin mudom.\n[2] Ikkinchi bayt.")

        if n in (3, 4, 12, 17):
            parts.append(
                f"{n}. Quyidagi hukmlardan qaysilari to'g'ri ({n}-savol)?\n"
                "1. Unli va undosh tovushlar farqlanadi.\n"
                "2. Bosh harflar imlosi qoidaga bo'ysunadi.\n"
                "3. Tutuq belgisi cho'ziqlik beradi.\n"
                "4. Qo'shma so'zlar ajratib yoziladi.\n"
                "A) 1, 2\nB) 2, 3\nC) 1, 3, 4\nD) 1, 4"
            )
        elif n in (8, 10):
            parts.append(
                f"{n}. Berilgan jumlalardagi imlo xatolarini aniqlang ({n}-savol):\n"
                "1) Birinchi jumla.\n"
                "2) Ikkinchi jumla.\n"
                "3) Uchinchi jumla.\n"
                "4) To'rtinchi jumla.\n"
                "5) Beshinchi jumla.\n"
                "6) Oltinchi jumla.\n"
                "A) 1, 3, 5\nB) 2, 4, 6\nC) 1, 2, 4\nD) 3, 5, 6"
            )
        else:
            parts.append(
                f"{n}. Ona tili bo'yicha {n}-savol matni?\n"
                f"A) {n}-birinchi variant\n"
                f"B) {n}-ikkinchi variant\n"
                f"C) {n}-uchinchi variant\n"
                f"D) {n}-to'rtinchi variant"
            )

    parts.append(
        "33-35-topshiriqlar. Gaplar va grammatik ma'nolar mosligini toping.\n"
        "33. Birinchi moslashtirish gapi.\n"
        "34. Ikkinchi moslashtirish gapi.\n"
        "35. Uchinchi moslashtirish gapi.\n"
        "A) Aniqlovchi ergash gap\n"
        "B) To'ldiruvchi ergash gap\n"
        "C) Sabab ergash gap\n"
        "D) Maqsad ergash gap\n"
        "E) Payt ergash gap\n"
        "F) Shart ergash gap"
    )

    parts.append(
        "36-39-topshiriqlar. Qisqa javob yozing.\n"
        "36. Gapdagi qaysi so'z ko'chma ma'noda qo'llangan?\n"
        "37. Tinish belgilarini ketma-ketlikda yozing:\n"
        "Ustoz dedi Men ertaga kelaman dedi u\n"
        "38. Harakat nomi yasovchi qo'shimchani yozing.\n"
        "39. Ajratib ko'rsatilgan bo'lakning sintaktik vazifasini yozing."
    )

    parts.append(
        "40-44-topshiriqlar. Ikki qismli ochiq topshiriqlar.\n"
        "40. Qo'shma gapni tahlil qiling.\n"
        "a) Bog'lanish vositasini yozing.\n"
        "b) Bo'lakning sintaktik vazifasini yozing.\n\n"
        "41. Quyidagi gaplarni tahlil qiling:\n"
        "1. Bahorda bog'lar chiroy ochadi.\n"
        "2. Yozda mevalar pishib yetiladi.\n"
        "a) 1-gapdagi holning ma'no turini yozing.\n"
        "b) 2-gapdagi kesimning ifodalanishini yozing.\n\n"
        "42. She'riy parchadagi badiiy san'atlarni aniqlang.\n"
        "a) Birinchi baytdagi san'at nomini yozing.\n"
        "b) Ikkinchi baytdagi qofiya turini yozing.\n\n"
        "43. Uslubiy xatoni aniqlang.\n"
        "a) Xato qo'llangan so'zni yozing.\n"
        "b) To'g'ri muqobilini yozing.\n\n"
        "44. Matn xulosasini tahlil qiling.\n"
        "a) Asosiy g'oyani yozing.\n"
        "b) Tayanch tushunchani yozing."
    )
    return "\n\n".join(parts)


def _build_realistic_rash_44_keys() -> str:
    letters = "BACD"
    mcq = [f"{n}-{letters[(n - 1) % 4]}" for n in range(1, 33)]
    mcq.extend(["33-E", "34-F", "35-A"])
    open_keys = [
        "36-nozik",
        '37-:":-:,-:".',
        "38--ish",
        "39-aniqlovchi",
        "40a-Bog'liq, 40b-o'rin holi",
        "41a-payt holi, 41b-fe'l kesim",
        "42a-tashbeh, 42b-mutlaq qofiya",
        "43a-ko'p sonli, 43b-ko'plab",
        "44. Bog'liq/o'rin holi",
    ]
    return ", ".join(mcq) + "\n" + ", ".join(open_keys)


@pytest.mark.parametrize("rash_mode", [True, False])
def test_fast_paster_rash_44_with_inner_lists_and_all_question_types(rash_mode):
    raw_text = _build_realistic_rash_44_text()
    key_text = _build_realistic_rash_44_keys()

    t0 = time.perf_counter()
    res = fast_paste_preview(raw_text, answer_key_text=key_text, subject="uzbek", rash_mode=rash_mode)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    assert elapsed_ms < 250.0
    assert res["stats"]["total_questions"] == 44
    assert res["ready_count"] == 44
    assert res["issue_count"] == 0
    assert res["diagnostics"]["ready_to_publish"] is True
    assert res["key_reconciliation"]["missing_questions"] == []
    assert res["key_reconciliation"]["conflicting_questions"] == []
    assert res["key_reconciliation"]["invalid_key_options"] == []

    all_qs = [(b["type"], b, q) for b in res["blocks"] for q in b["questions"]]
    assert [q["number"] for _, _, q in all_qs] == list(range(1, 45))
    by_num = {q["number"]: (btype, block, q) for btype, block, q in all_qs}

    # Inner numbered lists preserved inside stems (Q3, Q4, Q8, Q10, Q12, Q17, Q41)
    for num in (3, 4, 12, 17):
        btype, _, q = by_num[num]
        assert btype == "mcq"
        assert len(q["options"]) == 4
        assert "1. Unli va undosh" in q["text"]
        assert "4. Qo'shma so'zlar" in q["text"]
    for num in (8, 10):
        btype, _, q = by_num[num]
        assert btype == "mcq"
        assert len(q["options"]) == 4
        assert "1) Birinchi jumla." in q["text"]
        assert "6) Oltinchi jumla." in q["text"]

    # Matching 33-35 (6 options A-F)
    for num, expected_ans in ((33, "E"), (34, "F"), (35, "A")):
        btype, block, q = by_num[num]
        assert btype == "matching"
        assert len(block["options"]) == 6
        assert q["answer"] == expected_ans

    # Short-answer 36-39 (punctuation + leading hyphen preserved)
    assert by_num[36][0] == "short" and by_num[36][2]["answer"] == "nozik"
    assert by_num[37][0] == "short" and by_num[37][2]["answer"] == ':":-:,-:".'
    assert by_num[38][0] == "short" and by_num[38][2]["answer"] == "-ish"
    assert by_num[39][0] == "short" and by_num[39][2]["answer"] == "aniqlovchi"

    # Multipart 40-44 (a/b subparts + inner list on Q41 + slash key on Q44)
    for num in range(40, 45):
        btype, _, q = by_num[num]
        assert btype == "multipart"
        assert q["options"] == []
        assert len(q["subparts"]) == 2
        assert len(q["answers"]) == 2
        assert all(q["answers"])
    assert "1. Bahorda bog'lar" in by_num[41][2]["text"]
    assert "2. Yozda mevalar" in by_num[41][2]["text"]
    assert by_num[40][2]["answers"] == ["Bog'liq", "o'rin holi"]
    assert by_num[44][2]["answers"] == ["Bog'liq", "o'rin holi"]


def test_bulk_answer_key_compact_prefix_punctuation_and_multipart():
    compact_35 = "BAADDBCACBBAADCBABDCCADBCBACCAABCDF"
    key_text = (
        f"{compact_35}\n"
        '36-nozik, 37-:":-:,-:"., 38--ish, 39-aniqlovchi\n'
        "40a-Bog'liq, 40b-o'rin holi, 44. Birinchi/Ikkinchi"
    )
    parsed = parse_bulk_answer_key(key_text)
    assert parsed["invalid_entries"] == []
    assert parsed["int_answers"][1] == "B"
    assert parsed["int_answers"][2] == "A"
    assert parsed["int_answers"][35] == "F"
    assert parsed["int_answers"][36] == "nozik"
    assert parsed["int_answers"][37] == ':":-:,-:".'
    assert parsed["int_answers"][38] == "-ish"
    assert parsed["int_answers"][39] == "aniqlovchi"
    assert parsed["multipart_answers"][40] == ("Bog'liq", "o'rin holi")
    assert parsed["int_answers"][44] == "Birinchi/Ikkinchi"


def test_rash_universal_import_extract_structured_handles_inner_lists():
    raw_text = _build_realistic_rash_44_text()
    key_map = parse_separate_answer_key(_build_realistic_rash_44_keys().encode("utf-8"), "keys.txt")
    manifest = _extract_structured_from_pages(
        [raw_text],
        title="RASH 44 Test",
        identifier="rash-44-test",
        key_map=key_map,
        source_digest="deadbeef",
    )
    nums = [q["number"] for q in manifest["questions"]]
    assert nums == list(range(1, 45))
    by_num = {q["number"]: q for q in manifest["questions"]}
    assert "1. Unli va undosh" in by_num[3]["text"]
    assert "4. Qo'shma so'zlar" in by_num[3]["text"]
    assert "1. Bahorda bog'lar" in by_num[41]["text"]
    assert by_num[37]["answers"] == [[':":-:,-:".']]
    assert by_num[38]["answers"] == [["-ish"]]
    assert by_num[40]["answers"] == [["Bog'liq"], ["o'rin holi"]]
    assert by_num[44]["answers"] == [["Bog'liq"], ["o'rin holi"]]


@pytest.mark.django_db
def test_fast_paste_preview_endpoint_rash_mode():
    teacher = User.objects.create_user(
        email="rash44_fp_teacher@example.test",
        password="StrongPassword123!",
        role="teacher",
    )
    client = APIClient()
    client.force_authenticate(teacher)
    resp = client.post(
        "/api/v1/teacher/studio/fast-paste/preview/",
        {
            "text": _build_realistic_rash_44_text(),
            "answer_key": _build_realistic_rash_44_keys(),
            "subject": "uzbek",
            "section": "GENERAL",
            "rash_mode": True,
        },
        format="json",
    )
    assert resp.status_code == 200
    assert resp.data["stats"]["total_questions"] == 44
    assert resp.data["ready_count"] == 44
    assert resp.data["issue_count"] == 0
    assert resp.data["diagnostics"]["ready_to_publish"] is True
