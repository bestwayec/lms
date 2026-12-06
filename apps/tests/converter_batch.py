"""Combine independently extracted documents and reconcile a separate answer key."""

from apps.tests.ai_converter import _legacy_questions
from apps.tests.import_extract import ImportError_, build_report
from apps.tests.studio_service import MAX_BLOCKS, MAX_QUESTIONS
from apps.tests.universal_import import (
    MAX_KEY_BYTES,
    MAX_SOURCES,
    parse_unified_answer_key,
    reconcile_source_blocks,
)

__all__ = ["MAX_KEY_BYTES", "MAX_SOURCES", "answer_key", "answer_key_detailed", "combine_converted"]


def answer_key_detailed(data, filename):
    return parse_unified_answer_key(data, filename)


def answer_key(data, filename):
    parsed = parse_unified_answer_key(data, filename)
    return parsed["int_answers"], parsed["int_conflicts"], parsed["int_duplicates"]


def combine_converted(sources, *, key=None, key_info=None):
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

    if key_info is None and key is not None:
        answers, conflicts, duplicate = key
        russian_order = any(
            any(ch in "БГДЖбгдж" for ch in str(v or ""))
            for v in answers.values()
        )
        key_info = {
            "int_answers": answers,
            "int_conflicts": conflicts,
            "int_duplicates": duplicate,
            "russian_order": russian_order,
        }

    warnings = reconcile_source_blocks(blocks, key_info=key_info, warnings=warnings)

    first = sources[0]
    ocr_used = any(bool(s.get("ocr_used")) for s in sources)
    ai_used = any(bool(s.get("ai_used")) for s in sources)
    review_required = bool(
        ocr_used
        or ai_used
        or any(bool(s.get("review_required")) for s in sources)
        or any(not q.get("answer") for q in questions)
    )
    return {
        **first,
        "blocks": blocks,
        "sources": [result["source"] for result in sources],
        "warnings": warnings,
        "report": build_report(blocks, warnings),
        "questions_count": len(questions),
        "detected_answers": sum(bool(question["answer"]) for question in questions),
        "ocr_used": ocr_used,
        "ai_used": ai_used,
        "review_required": review_required,
        "questions": _legacy_questions(blocks),
    }
