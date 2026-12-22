"""Smart Builder import: Uzbek Latin/Cyrillic, apostrophes, keys and multiline stems."""

import pytest

from apps.tests.studio_parser import parse_smart_paste


def _questions(text):
    result = parse_smart_paste(text)
    return [q for block in result["blocks"] for q in block["questions"]], result


def test_header_less_dash_key_after_questions():
    qs, result = _questions(
        "1. Ot so'z turkumini toping.\nA) yugurmoq\nB) kitob\nC) chiroyli\nD) tez\n"
        "2. Sifatni toping.\nA) kitob\nB) yugurmoq\nC) chiroyli\nD) uch\n\n1-B\n2-C"
    )
    assert [(q["number"], q["answer"]) for q in qs] == [(1, "B"), (2, "C")]
    assert len(result["blocks"]) == 1


def test_key_lines_for_unknown_numbers_are_not_swallowed():
    qs, _ = _questions("1. Savol?\nA) bir\nB) ikki\n5-B")
    assert qs[0]["answer"] == ""


def test_tabular_key_under_header():
    text = "\n".join(f"{n}. q{n}?\nA) x\nB) y" for n in (1, 2, 3)) + "\nJavoblar:\n1 2 3\nB A B"
    qs, _ = _questions(text)
    assert [q["answer"] for q in qs] == ["B", "A", "B"]


def test_multiline_stem_with_quoted_passage_keeps_options():
    qs, result = _questions(
        "1. Quyidagi parchani o'qing:\n\"Bahor keldi, daraxtlar gulladi.\"\nParchadagi kesimlar sonini aniqlang.\n"
        "A) bitta\nB) ikkita\nC) uchta\nD) to'rtta\nJavob: B"
    )
    assert len(result["blocks"]) == 1 and result["blocks"][0]["type"] == "mcq"
    assert qs[0]["text"].count("\n") == 2 and len(qs[0]["options"]) == 4 and qs[0]["answer"] == "B"


def test_savol_numbering_prefix_is_removed():
    qs, _ = _questions("1-savol. Fonetika nimani o'rganadi?\nA) tovush\nB) so'z\nKalit: 1-A")
    assert qs[0]["number"] == 1 and qs[0]["text"].startswith("Fonetika")


def test_cyrillic_uzbek_with_cyrillic_key():
    qs, _ = _questions(
        "1. Ўзлаштирма сўзни топинг.\nА) мактаб\nБ) ота\nВ) она\nГ) уй\n"
        "2. Қайси сўз кўп маъноли?\nА) стол\nБ) кўз\nВ) дафтар\nГ) қалам\nЖавоблар: 1-А, 2-Б"
    )
    assert [q["answer"] for q in qs] == ["A", "B"]
    assert qs[0]["options"][0] == "мактаб"


@pytest.mark.parametrize("apostrophe", ["'", "’", "‘", "ʻ", "ʼ", "`"])
def test_every_apostrophe_variant_in_key_header(apostrophe):
    header = f"To{apostrophe}g{apostrophe}ri javoblar: 1-B"
    qs, _ = _questions(f"1. G{apostrophe}ayratli so{apostrophe}z?\nA) dangasa\nB) tirishqoq\n{header}")
    assert qs[0]["answer"] == "B"


def test_missing_answers_are_never_invented():
    qs, _ = _questions("1. Savol?\nA) bir\nB) ikki\n2. Savol ikki?\nA) bir\nB) ikki\nJavoblar: 1-A")
    assert [q["answer"] for q in qs] == ["A", ""]


@pytest.mark.parametrize("count", [10, 40, 100])
def test_large_uzbek_imports_with_separate_key(count):
    letters = "ABCD"
    body = "\n".join(
        f"{n}. {n}-savol: qaysi so‘z to‘g‘ri yozilgan?\nA) variant bir\nB) variant ikki\nC) variant uch\nD) variant to‘rt"
        for n in range(1, count + 1)
    )
    key = "Javoblar:\n" + "\n".join(f"{n}-{letters[n % 4]}" for n in range(1, count + 1))
    qs, result = _questions(f"{body}\n\n{key}")
    assert len(qs) == count
    assert all(q["answer"] == letters[q["number"] % 4] for q in qs)
    assert not [w for w in result["warnings"] if w["code"] == "key_unmatched"]
