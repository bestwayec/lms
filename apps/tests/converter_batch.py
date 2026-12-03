"""Combine independently extracted documents and reconcile a separate answer key."""

from collections import Counter
from pathlib import Path

from apps.tests.ai_converter import _legacy_questions
from apps.tests.import_extract import ImportError_, build_report, extract
from apps.tests.studio_parser import KEY_PAIR_RE, apply_answer_key, latin_answer
from apps.tests.studio_service import MAX_BLOCKS, MAX_QUESTIONS

MAX_SOURCES = 6
MAX_KEY_BYTES = 2 * 1024 * 1024


def answer_key(data, filename):
    if Path(filename).suffix.lower() not in {".txt", ".pdf", ".docx", ".csv", ".tsv", ".xlsx"}:
        raise ImportError_("unsupported_key_format")
    source = extract(data, filename, max_bytes=MAX_KEY_BYTES)
    if any(warning["code"] == "xlsx_first_sheet_only" for warning in source.warnings):
        raise ImportError_("key_multiple_sheets")
    if source.rows is not None:
        pairs = [
            (int(row[0].strip()), row[1].strip()) for row in source.rows
            if len(row) >= 2 and row[0].strip().isdigit() and row[1].strip()
        ]
    else:
        pairs = [
            (int(match[1]), match[2].strip().strip(",;").strip())
            for line in source.text.splitlines() for match in KEY_PAIR_RE.finditer(line)
        ]
    if not pairs:
        raise ImportError_("empty_answer_key")
    russian_order = any(any(letter in raw.upper() for letter in "БГДЖ") for _, raw in pairs)
    answers, ambiguous, duplicate = {}, set(), set()
    for number, raw in pairs:
        value = latin_answer(raw, russian_order)
        if number in answers:
            duplicate.add(number)
            if answers[number].casefold() != value.casefold():
                ambiguous.add(number)
        else:
            answers[number] = value
    return answers, ambiguous, duplicate


def combine_converted(sources, *, key=None):
    """Keep original numbering and provenance even when numbers repeat."""
    blocks, warnings = [], []
    for order, result in enumerate(sources, 1):
        for block in result["blocks"]:
            block["source_document"] = order
            for question in block["questions"]:
                question["source_document"] = order
            blocks.append(block)
        warnings.extend({**warning, "source_document": order} for warning in result["warnings"])

    questions = [question for block in blocks for question in block["questions"]]
    if len(blocks) > MAX_BLOCKS or len(questions) > MAX_QUESTIONS:
        raise ImportError_("import_too_many_questions", limit=MAX_QUESTIONS)
    numbers = Counter(question["number"] for question in questions)
    warnings.extend({"code": "duplicate_number", "number": number} for number, count in numbers.items() if count > 1)
    if key is not None:
        answers, conflicts, duplicate = key
        ambiguous = {number for number in answers if numbers[number] > 1}
        warnings.extend({"code": "duplicate_key", "number": n} for n in sorted(duplicate))
        warnings.extend({"code": "ambiguous_key", "number": n} for n in sorted(ambiguous))
        safe = {number: value for number, value in answers.items() if number not in conflicts | ambiguous}
        for question in questions:
            if question["number"] in conflicts:
                question["answer"] = ""
                question["conflicting_answer"] = True
        unmatched = apply_answer_key(blocks, safe)
        warnings.extend({"code": "key_unmatched", "number": n} for n in unmatched)
        for question in questions:
            if question.pop("conflicting_answer", False):
                warnings.append({"code": "conflicting_answer", "number": question["number"]})

    first = sources[0]
    return {
        **first,
        "blocks": blocks,
        "sources": [result["source"] for result in sources],
        "warnings": warnings,
        "report": build_report(blocks, warnings),
        "questions_count": len(questions),
        "detected_answers": sum(bool(question["answer"]) for question in questions),
        "questions": _legacy_questions(blocks),
    }
