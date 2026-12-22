"""Teacher Fast Paster Engine — Deterministic <100ms Word/Telegram test parser & validator.

Reuses Phase 2A canonical primitives (`apps.tests.universal_import` and
`apps.tests.studio_parser`) so Fast Paster, Universal Import 3.0, and
Smart Builder 3.0 always share one parsing and key-reconciliation contract.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from typing import Any

from apps.tests.chemistry_formatter import format_chemistry_blocks
from apps.tests.import_extract import ImportError_
from apps.tests.studio_parser import (
    MAX_TEXT_CHARS,
    SECTIONS,
    TF_LABELS,
    normalize_choices,
    normalize_letter,
    normalize_tf,
    parse_smart_paste,
)
from apps.tests.universal_import import parse_unified_answer_key, reconcile_source_blocks

VALID_SUBJECTS = frozenset({"uzbek", "chemistry", "biology", "law", "english"})

_KEY_HEADER_SKIP_RE = re.compile(
    r"^\s*(?:answer\s*keys?|answers?|keys?|javoblar|javob\s*kaliti|kalitlar|kalit|"
    r"жавоблар|жавоб\s*калити|ответы|ключи?)\s*[:\-–—]?\s*$",
    re.IGNORECASE,
)


def parse_bulk_answer_key(text: str) -> dict[str, Any]:
    """Parse dedicated teacher bulk answer-key text without ever guessing missing/conflicting keys.

    Supports ``1-A, 2-C, 3-B``, ``1.A 2.B``, ``1) A``, newline tables (``1\\tA`` / ``1 A``),
    Cyrillic option keys (``1-А, 2-Б, 3-В, 4-Г``), and multipart keys (``40a: ...``).
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return {
            "provided": False,
            "answers": {},
            "multi_answers": {},
            "int_answers": {},
            "multipart_answers": {},
            "conflicts": [],
            "int_conflicts": set(),
            "duplicates": [],
            "int_duplicates": set(),
            "russian_order": False,
            "invalid_entries": [],
        }

    # Pre-scan non-empty lines to detect completely unparseable noise lines honestly
    invalid_entries: list[str] = []
    valid_lines: list[str] = []
    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line or _KEY_HEADER_SKIP_RE.match(line):
            continue
        try:
            parse_unified_answer_key(line.encode("utf-8"), "bulk_key.txt")
            valid_lines.append(line)
        except ImportError_:
            # Check if it's the second row of a 2-row numeric table ("1 2 3\nA B C")
            valid_lines.append(line)

    try:
        parsed = parse_unified_answer_key("\n".join(valid_lines).encode("utf-8"), "bulk_key.txt")
    except ImportError_:
        # Nothing valid could be parsed — report every non-header line as invalid
        invalid_entries = [ln for ln in valid_lines if ln]
        return {
            "provided": True,
            "answers": {},
            "multi_answers": {},
            "int_answers": {},
            "multipart_answers": {},
            "conflicts": [],
            "int_conflicts": set(),
            "duplicates": [],
            "int_duplicates": set(),
            "russian_order": False,
            "invalid_entries": invalid_entries[:30],
        }

    # Check individual lines that neither belong to a 2-row table nor parse on their own
    lines = valid_lines
    skip_idx: set[int] = set()
    for idx, line in enumerate(lines):
        if idx in skip_idx:
            continue
        if idx + 1 < len(lines) and re.fullmatch(r"\d{1,3}(?:\s+\d{1,3})+", line):
            if len(line.split()) == len(lines[idx + 1].split()):
                skip_idx.add(idx + 1)
                continue
        try:
            parse_unified_answer_key(line.encode("utf-8"), "bulk_key.txt")
        except ImportError_:
            invalid_entries.append(line)

    return {
        "provided": True,
        "answers": parsed["answers"],
        "multi_answers": parsed["multi_answers"],
        "int_answers": parsed["int_answers"],
        "multipart_answers": parsed.get("multipart_answers", {}),
        "conflicts": sorted(parsed["conflicts"]),
        "int_conflicts": set(parsed["int_conflicts"]),
        "duplicates": sorted(parsed["duplicates"]),
        "int_duplicates": set(parsed["int_duplicates"]),
        "russian_order": bool(parsed["russian_order"]),
        "invalid_entries": invalid_entries[:30],
    }


def _issue_entry(
    *,
    error_code: str,
    message: str,
    field: str,
    block_index: int,
    question_index: int | None = None,
    item_index: int | None = None,
    question_number: int | None = None,
    question_id: int | None = None,
    option_index: int | None = None,
    severity: str = "error",
) -> dict[str, Any]:
    return {
        "error_code": error_code,
        "code": error_code,
        "severity": severity,
        "field": field,
        "message": message,
        "block_index": block_index,
        "question_index": question_index,
        "item_index": item_index,
        "question_number": question_number,
        "question_id": question_id,
        "option_index": option_index,
    }


def build_validation_diagnostics(
    blocks: list[dict[str, Any]],
    *,
    extra_issues: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build structured per-question validation diagnostics with 1-click UI jump targets."""
    issues: list[dict[str, Any]] = []
    seen_numbers: dict[int, int] = {}
    flat_index = 0
    total_questions = 0
    question_has_error: dict[int, bool] = {}

    def _record(entry: dict[str, Any]) -> None:
        issues.append(entry)
        if entry["severity"] == "error" and entry["item_index"] is not None:
            question_has_error[entry["item_index"]] = True

    if not blocks:
        _record(
            _issue_entry(
                error_code="no_blocks",
                message="Kamida bitta savollar bloki kerak.",
                field="blocks",
                block_index=-1,
            )
        )

    for bi, block in enumerate(blocks or []):
        btype = block.get("type") or "mcq"
        section = block.get("section") or "GENERAL"
        b_opts = block.get("options") or []
        questions = block.get("questions") or []

        if not questions:
            code = "gap_no_markers" if btype == "gap" else "no_questions"
            _record(
                _issue_entry(
                    error_code=code,
                    message="Blokda savollar topilmadi.",
                    field="questions",
                    block_index=bi,
                )
            )
        if section == "LISTENING" and not (block.get("audio_path") or block.get("audio_url")):
            _record(
                _issue_entry(
                    error_code="audio_missing",
                    message="Listening bloki uchun audio fayl yuklanmagan.",
                    field="audio",
                    block_index=bi,
                )
            )
        if btype == "matching":
            if len(b_opts) < 2:
                _record(
                    _issue_entry(
                        error_code="insufficient_options",
                        message="Moslashtirish bloki uchun kamida 2 ta variant kerak.",
                        field="options",
                        block_index=bi,
                    )
                )
            for oi, opt in enumerate(b_opts):
                if not str(opt or "").strip():
                    _record(
                        _issue_entry(
                            error_code="empty_option",
                            message=f"{oi + 1}-variant matni bo'sh.",
                            field="options",
                            block_index=bi,
                            option_index=oi,
                        )
                    )
            non_empty_b = [str(o).strip().lower() for o in b_opts if str(o or "").strip()]
            if len(non_empty_b) != len(set(non_empty_b)):
                _record(
                    _issue_entry(
                        error_code="duplicate_option",
                        message="Moslashtirish variantlari orasida takroriy matn bor.",
                        field="options",
                        block_index=bi,
                    )
                )

        for qi, q in enumerate(questions):
            idx = flat_index
            flat_index += 1
            total_questions += 1
            question_has_error[idx] = False
            num = q.get("number")
            qid = q.get("id")
            text = str(q.get("text") or "").strip()
            answer = str(q.get("answer") or "").strip()

            if num is not None:
                if num in seen_numbers:
                    _record(
                        _issue_entry(
                            error_code="duplicate_number",
                            message=f"{num}-savol raqami takrorlangan.",
                            field="number",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
                seen_numbers[num] = bi

            if btype != "gap" and not text:
                _record(
                    _issue_entry(
                        error_code="missing_question_text",
                        message="Savol matni kiritilmagan.",
                        field="text",
                        block_index=bi,
                        question_index=qi,
                        item_index=idx,
                        question_number=num,
                        question_id=qid,
                    )
                )

            if btype == "written":
                min_w = int(q.get("min_words") or 0)
                max_w = int(q.get("max_words") or 0)
                if min_w and max_w and min_w > max_w:
                    _record(
                        _issue_entry(
                            error_code="word_limits",
                            message="Minimal so'z soni maksimal so'z sonidan katta.",
                            field="word_limits",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
                continue

            if btype == "mcq":
                q_opts = q.get("options") or []
                if len(q_opts) < 2:
                    _record(
                        _issue_entry(
                            error_code="insufficient_options",
                            message="Kamida 2 ta javob varianti bo'lishi kerak.",
                            field="options",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
                for oi, opt in enumerate(q_opts):
                    if not str(opt or "").strip():
                        _record(
                            _issue_entry(
                                error_code="empty_option",
                                message=f"{oi + 1}-variant matni bo'sh.",
                                field="options",
                                block_index=bi,
                                question_index=qi,
                                item_index=idx,
                                question_number=num,
                                question_id=qid,
                                option_index=oi,
                            )
                        )
                non_empty = [str(o).strip().lower() for o in q_opts if str(o or "").strip()]
                if len(non_empty) != len(set(non_empty)):
                    _record(
                        _issue_entry(
                            error_code="duplicate_option",
                            message="Variantlar orasida bir xil matnli variant bor.",
                            field="options",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
                if not answer:
                    _record(
                        _issue_entry(
                            error_code="missing_answer",
                            message="To'g'ri javob belgilanmagan.",
                            field="answer",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
                elif not normalize_choices(answer, len(q_opts)):
                    _record(
                        _issue_entry(
                            error_code="invalid_answer_option",
                            message=f"Belgilangan javob ({answer}) mavjud variantlarga mos emas.",
                            field="answer",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
            elif btype == "matching":
                if not answer:
                    _record(
                        _issue_entry(
                            error_code="missing_answer",
                            message="Mos variant harfi belgilanmagan.",
                            field="answer",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
                elif not normalize_letter(answer, len(b_opts)):
                    _record(
                        _issue_entry(
                            error_code="invalid_answer_option",
                            message=f"Mos variant ({answer}) diapazondan tashqarida.",
                            field="answer",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
            elif btype == "tfng":
                labels = b_opts or TF_LABELS
                if not answer:
                    _record(
                        _issue_entry(
                            error_code="missing_answer",
                            message="To'g'ri/Noto'g'ri javobi belgilanmagan.",
                            field="answer",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
                elif not normalize_tf(answer, labels):
                    _record(
                        _issue_entry(
                            error_code="invalid_answer_option",
                            message=f"'{answer}' qiymati TFNG variantlariga mos emas.",
                            field="answer",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
            elif btype == "multipart":
                subparts = q.get("subparts") or []
                if len(subparts) < 2 or any(not str(sp or "").strip() for sp in subparts[:2]):
                    _record(
                        _issue_entry(
                            error_code="empty_subpart",
                            message="Ko'p qismli savolning a/b qismlari to'liq emas.",
                            field="subparts",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )
                ans_pair = q.get("answers") or []
                has_both_pair = len(ans_pair) >= 2 and all(str(a or "").strip() for a in ans_pair[:2])
                if not has_both_pair:
                    sep = "/" if "/" in answer else "|"
                    fallback_parts = [p.strip() for p in answer.split(sep, 1) if p.strip()]
                    if len(fallback_parts) < 2:
                        _record(
                            _issue_entry(
                                error_code="missing_answer",
                                message="Ko'p qismli savol javobi kiritilmagan.",
                                field="answer",
                                block_index=bi,
                                question_index=qi,
                                item_index=idx,
                                question_number=num,
                                question_id=qid,
                            )
                        )
            else:
                if not [p.strip() for p in answer.split("|") if p.strip()]:
                    _record(
                        _issue_entry(
                            error_code="missing_answer",
                            message="Qisqa javob kaliti kiritilmagan.",
                            field="answer",
                            block_index=bi,
                            question_index=qi,
                            item_index=idx,
                            question_number=num,
                            question_id=qid,
                        )
                    )

    for extra in extra_issues or []:
        _record(extra)

    ready_count = sum(1 for has_err in question_has_error.values() if not has_err)
    blocking_count = sum(1 for item in issues if item["severity"] == "error")
    warning_count = sum(1 for item in issues if item["severity"] != "error")
    return {
        "total_questions": total_questions,
        "ready_count": ready_count,
        "issue_count": len(issues),
        "blocking_issue_count": blocking_count,
        "warning_count": warning_count,
        "ready_to_publish": total_questions > 0 and blocking_count == 0,
        "issues": issues,
    }


def fast_paste_preview(
    raw_text: str,
    *,
    answer_key_text: str = "",
    subject: str = "uzbek",
    section: str = "GENERAL",
    auto_format_chemistry: bool = False,
    rash_mode: bool = False,
) -> dict[str, Any]:
    """Parse messy Word/Telegram text + optional bulk answer key deterministically (<100ms, 0 AI calls)."""
    from apps.tests.studio_service import StudioError

    if not isinstance(raw_text, str) or not raw_text.strip():
        raise StudioError("text_required")
    if len(raw_text) > MAX_TEXT_CHARS:
        raise StudioError("text_too_long", max=MAX_TEXT_CHARS)

    started = time.perf_counter()
    resolved_subject = (subject or "uzbek").strip().lower()
    if resolved_subject not in VALID_SUBJECTS:
        resolved_subject = "uzbek"
    resolved_section = section if section in SECTIONS else "GENERAL"

    parsed = parse_smart_paste(raw_text, default_section=resolved_section, rash_mode=rash_mode)
    blocks = parsed["blocks"]
    warnings = list(parsed.get("warnings") or [])

    # Build flat index map by question number for exact 1-click UI jump targets
    num_to_coords: dict[int, tuple[int, int, int]] = {}
    num_counts: Counter[int] = Counter()
    flat_idx = 0
    for bi, block in enumerate(blocks):
        for qi, q in enumerate(block.get("questions") or []):
            num = q.get("number")
            if isinstance(num, int):
                num_counts[num] += 1
                num_to_coords.setdefault(num, (bi, qi, flat_idx))
            flat_idx += 1

    key_info = parse_bulk_answer_key(answer_key_text)
    mp_answers: dict[int, tuple[str, str]] = dict(key_info.get("multipart_answers") or {})
    supplied_nums = set(key_info["int_answers"].keys()) | set(mp_answers.keys())
    extra_issues: list[dict[str, Any]] = []
    key_reconciliation: dict[str, Any] = {
        "provided": key_info["provided"],
        "supplied_count": len(supplied_nums),
        "matched_count": 0,
        "missing_questions": [],
        "conflicting_questions": [],
        "unmatched_keys": [],
        "invalid_key_options": [],
        "invalid_entries": key_info["invalid_entries"],
        "russian_order": key_info["russian_order"],
    }

    if key_info["provided"]:
        # Detect invalid option letters against MCQ/matching option count BEFORE reconciliation
        invalid_opt_nums: set[int] = set()
        for bi, block in enumerate(blocks):
            btype = block.get("type")
            for qi, q in enumerate(block.get("questions") or []):
                num = q.get("number")
                if num in key_info["int_answers"] and num not in key_info["int_conflicts"]:
                    raw_val = key_info["int_answers"][num]
                    if btype == "mcq" and not normalize_choices(raw_val, len(q.get("options") or []), key_info["russian_order"]):
                        invalid_opt_nums.add(num)
                    elif btype == "matching" and not normalize_letter(raw_val, len(block.get("options") or [])):
                        invalid_opt_nums.add(num)

        filtered_key_info = {
            **key_info,
            "int_answers": {k: v for k, v in key_info["int_answers"].items() if k not in invalid_opt_nums},
        }
        warnings = reconcile_source_blocks(blocks, key_info=filtered_key_info, warnings=warnings)

        conflicting_nums = sorted(
            {
                w["number"]
                for w in warnings
                if isinstance(w, dict) and w.get("code") == "conflicting_answer" and w.get("number") is not None
            }
            | set(key_info["int_conflicts"])
        )
        unmatched_nums = sorted(
            {
                w["number"]
                for w in warnings
                if isinstance(w, dict) and w.get("code") == "key_unmatched" and w.get("number") is not None
            }
        )
        for num in conflicting_nums:
            coords = num_to_coords.get(num)
            extra_issues.append(
                _issue_entry(
                    error_code="conflicting_key",
                    message=f"{num}-savol uchun bir-biriga zid javob kalitlari berilgan (avtomatik tanlanmadi).",
                    field="answer",
                    block_index=coords[0] if coords else -1,
                    question_index=coords[1] if coords else None,
                    item_index=coords[2] if coords else None,
                    question_number=num,
                )
            )
        for num in sorted(invalid_opt_nums):
            coords = num_to_coords.get(num)
            raw_val = key_info["int_answers"].get(num, "")
            extra_issues.append(
                _issue_entry(
                    error_code="invalid_key_option",
                    message=f"{num}-savol kaliti ({raw_val}) mavjud variantlarga mos emas.",
                    field="answer",
                    block_index=coords[0] if coords else -1,
                    question_index=coords[1] if coords else None,
                    item_index=coords[2] if coords else None,
                    question_number=num,
                )
            )

        all_parsed_nums = sorted(num_to_coords.keys())
        filtered_supplied = set(filtered_key_info["int_answers"].keys()) | set(mp_answers.keys())
        matched_nums = [
            n for n in all_parsed_nums
            if n in filtered_supplied and n not in conflicting_nums and num_counts[n] == 1
        ]

        def _q_missing_key(btype: str, q_obj: dict[str, Any]) -> bool:
            if btype == "written":
                return False
            if btype == "multipart":
                pair = q_obj.get("answers") or []
                if len(pair) >= 2 and all(str(a or "").strip() for a in pair[:2]):
                    return False
                ans = str(q_obj.get("answer") or "").strip()
                sep = "/" if "/" in ans else "|"
                return len([p.strip() for p in ans.split(sep, 1) if p.strip()]) < 2
            return not str(q_obj.get("answer") or "").strip()

        missing_nums = [
            q.get("number")
            for b in blocks
            for q in (b.get("questions") or [])
            if _q_missing_key(b.get("type") or "mcq", q) and q.get("number") not in conflicting_nums
        ]
        key_reconciliation.update(
            {
                "matched_count": len(matched_nums),
                "missing_questions": missing_nums,
                "conflicting_questions": conflicting_nums,
                "unmatched_keys": unmatched_nums,
                "invalid_key_options": sorted(invalid_opt_nums),
            }
        )
    else:
        # Surface inline conflicts from parse_smart_paste too (e.g., *A and bottom key 1-B)
        for w in warnings:
            if isinstance(w, dict) and w.get("code") == "conflicting_answer" and w.get("number") is not None:
                num = w["number"]
                coords = num_to_coords.get(num)
                extra_issues.append(
                    _issue_entry(
                        error_code="conflicting_key",
                        message=f"{num}-savol uchun bir-biriga zid javob kalitlari topildi.",
                        field="answer",
                        block_index=coords[0] if coords else -1,
                        question_index=coords[1] if coords else None,
                        item_index=coords[2] if coords else None,
                        question_number=num,
                    )
                )

    chem_meta = {"applied": False, "replacements": 0}
    if auto_format_chemistry:
        formatted = format_chemistry_blocks(blocks)
        blocks = formatted["blocks"]
        chem_meta = {"applied": True, "replacements": formatted["replacements"]}

    diagnostics = build_validation_diagnostics(blocks, extra_issues=extra_issues)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    detected_answers = sum(
        1
        for b in blocks
        for q in (b.get("questions") or [])
        if str(q.get("answer") or "").strip()
        or (len(q.get("answers") or []) >= 2 and all(str(a or "").strip() for a in q["answers"][:2]))
    )

    return {
        "blocks": blocks,
        "subject": resolved_subject,
        "warnings": warnings,
        "diagnostics": diagnostics,
        "ready_count": diagnostics["ready_count"],
        "issue_count": diagnostics["issue_count"],
        "key_reconciliation": key_reconciliation,
        "chemistry_formatting": chem_meta,
        "stats": {
            "total_questions": diagnostics["total_questions"],
            "ready_count": diagnostics["ready_count"],
            "issue_count": diagnostics["issue_count"],
            "detected_answers": detected_answers,
            "elapsed_ms": elapsed_ms,
            "ai_used": False,
        },
    }


__all__ = [
    "build_validation_diagnostics",
    "fast_paste_preview",
    "parse_bulk_answer_key",
]
