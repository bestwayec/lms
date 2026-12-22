"""Universal RASH Import Infrastructure (schema rash-manifest-1.0).

Supports authorized import of RASH examinations from:
- Structured JSON manifests (``rash-manifest-1.0`` and private manifest format)
- Selectable-text PDFs (with per-page references)
- Scanned PDFs (delegating to GRANDEC OCR/AI Converter when available, or flagging OCR issues safely)
- DOCX documents
- Plain text question sets
- Separate answer key files (.txt, .csv, .json)

Never fabricates missing answer keys, never imports owner Premium 1/2/5/6
without explicit manifest provenance, and supports dry-run, duplicate detection,
transactional draft import, import history, and safe rollback.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.essays.models import EssayTopic
from apps.tests.import_extract import (
    ImportError_,
    decode_text,
    extract,
    extract_docx,
    extract_pdf,
    sniff,
)
from apps.tests.models import (
    Choice,
    ExamPart,
    ExamSection,
    Question,
    QuestionGroup,
    RashExamPackage,
    RashImportRecord,
    ReadingPassage,
    Test,
    TestAttempt,
)
from apps.tests.rash_import import FRAGMENT, LIBRARY
from apps.tests.rash_policy import RUBRIC_VERSION, normalize_short_answer
from apps.tests.studio_parser import (
    KEY_PAIR_RE as STUDIO_KEY_PAIR_RE,
    latin_answer,
    split_inline_options,
)

logger = logging.getLogger(__name__)

MANIFEST_SCHEMA_VERSION = "rash-manifest-1.0"
RESERVED_PREMIUM_IDS = frozenset(LIBRARY.keys())
MAX_RASH_SCANNED_PAGES = 24
KEY_PAIR_RE = re.compile(r"\b(\d{1,2}[abAB]?)\s*[:=\-.)]\s*([^\n,;]+)")
QUESTION_START_RE = re.compile(
    r"^\s*(?:Q(?:uestion)?\s*|#|№\s*|(?:Savol|Савол)\s+)?(\d{1,2})\s*(?:[-–]?\s*(?:savol|савол))?\s*[.)]\s+(.+)$",
    re.IGNORECASE,
)
OPTION_LINE_RE = re.compile(r"^\s*([A-Fa-fА-Еа-е])\s*[.)]\s+(.+)$")
SUBPART_LINE_RE = re.compile(r"^\s*([abABабАБ])\s*[.)]\s+(.+)$")
PASSAGE_HEADER_RE = re.compile(
    r"^\s*(?:\d+\s*[-–.]?\s*(?:MATN|МАТН)|MATN|PASSAGE|G['ʻ’‘]?AZAL|ADABIY\s+MATN|BADIIY\s+MATN|"
    r"ILMIY(?:-OMMABOP)?\s+MATN|МАТН|БАДИИЙ\s+МАТН|ИЛМИЙ\s+МАТН|ҒАЗАЛ)\s*[:#\-–.]?\s*(.*)$",
    re.IGNORECASE,
)
RANGE_HEADER_RE = re.compile(
    r"^\s*(?:topshiriqlar|savollar|топшириқлар|саволлар)?\s*[\(\[]?\d{1,2}\s*[-–—]\s*\d{1,2}[\)\]]?\s*[-–—]?\s*"
    r"(?:savol|topshiriq|савол|топшириқ|va\s+javob)",
    re.IGNORECASE,
)
ESSAY_HEADER_RE = re.compile(r"^\s*(?:45\s*[.)]?\s*)?(?:ESSE|YOZMA ISH|ESSAY|ЭССЕ|ЁЗМА ИШ)\s*[:\-]?\s*(.*)$", re.IGNORECASE)
SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _rash_label_sort_key(label: str) -> tuple[int, str, str]:
    """Sort RASH field labels numerically: 1, 2, ..., 9, 10, ..., 39, 40a, 40b, ..., 44b."""
    m = re.fullmatch(r"(\d+)([ab]?)", str(label).strip().lower())
    if m:
        return (int(m.group(1)), m.group(2), "")
    return (10**9, "", str(label))


def _is_bare_passage_header(line: str) -> bool:
    """True only for a short heading line, not a passage body sentence.

    Body lines can start with the same words ("Ilmiy matn matni ..."), so a
    bare heading must be short and must not end as a sentence.
    """
    stripped = line.strip()
    if not stripped or len(stripped) > 80 or "[" in stripped:
        return False
    if stripped.endswith((".", "!", "?")):
        return False
    return bool(PASSAGE_HEADER_RE.match(stripped))


def _scan_rash_pdf(
    data: bytes,
    indices: list[int],
    *,
    provider: str | None = None,
    meta_out: dict[str, Any] | None = None,
) -> list[str]:
    """OCR scanned RASH PDF pages (up to 24 pages) with 2-column sorting & Vision->Tesseract fallback."""
    from apps.tests import ai_converter

    return ai_converter._scan_pdf(
        data,
        indices,
        provider=provider,
        max_pages=MAX_RASH_SCANNED_PAGES,
        two_column=True,
        allow_blank_pages=True,
        scale_to=2000,
        meta_out=meta_out,
    )


class UniversalImportError(ValueError):
    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.extra = extra


def parse_separate_answer_key_detailed(raw: bytes, filename: str = "") -> dict[str, Any]:
    """Parse separate answer key files (.json, .csv, .tsv, .xlsx, .docx, .pdf, .txt)."""
    from apps.tests.universal_import import MAX_KEY_BYTES, parse_unified_answer_key

    if not raw:
        return {"answers": {}, "conflicts": set(), "duplicates": set(), "russian_order": False}
    if len(raw) > MAX_KEY_BYTES:
        raise UniversalImportError("key_too_large", "Javob kaliti fayli juda katta.")
    try:
        parsed = parse_unified_answer_key(raw, filename)
    except ImportError_ as exc:
        if exc.code == "invalid_key_json":
            raise UniversalImportError("invalid_key_json", "Javob kaliti JSON formati noto'g'ri.") from exc
        if exc.code == "file_too_large":
            raise UniversalImportError("key_too_large", "Javob kaliti fayli juda katta.") from exc
        if exc.code == "empty_answer_key":
            return {"answers": {}, "conflicts": set(), "duplicates": set(), "russian_order": False}
        raise UniversalImportError(exc.code, "Javob kaliti faylini o'qib bo'lmadi.", **exc.extra) from exc
    conflicts = set(parsed["conflicts"])
    safe_answers = {k: v for k, v in parsed["multi_answers"].items() if k not in conflicts}
    return {
        "answers": safe_answers,
        "conflicts": conflicts,
        "duplicates": parsed["duplicates"],
        "russian_order": parsed["russian_order"],
    }


def parse_separate_answer_key(raw: bytes, filename: str = "") -> dict[str, list[str]]:
    """Parse separate answer key files (.json, .csv, .txt, etc.) into label -> accepted answers."""
    return parse_separate_answer_key_detailed(raw, filename)["answers"]


def _extract_structured_from_pages(
    pages: list[str],
    *,
    title: str,
    identifier: str,
    key_map: dict[str, list[str]],
    source_digest: str,
) -> dict[str, Any]:
    """Turn page-indexed text into an editable rash-manifest-1.0 draft payload."""
    passages: list[dict[str, Any]] = []
    questions: list[dict[str, Any]] = []
    issues: list[str] = []
    essay_title = f"{title} — Esse"
    essay_prompt = ""

    current_passage: dict[str, Any] | None = None
    current_q: dict[str, Any] | None = None
    in_essay = False
    inner_list_last = 0
    russian_order = any(
        any(ch in "БГДЖбгдж" for ch in str(val or ""))
        for vals in key_map.values()
        for val in vals
    )

    def flush_passage():
        nonlocal current_passage
        if current_passage is not None:
            current_passage["text"] = "\n".join(current_passage["_lines"]).strip()
            del current_passage["_lines"]
            if current_passage["text"]:
                passages.append(current_passage)
            current_passage = None

    def flush_question():
        nonlocal current_q, inner_list_last
        if current_q is not None:
            questions.append(current_q)
            current_q = None
            inner_list_last = 0

    for page_no, page_text in enumerate(pages, start=1):
        page_lines = [raw.rstrip() for raw in page_text.splitlines()]
        for line_idx, line in enumerate(page_lines):
            stripped = line.strip()
            if not stripped:
                if current_passage is not None:
                    current_passage["_lines"].append("")
                continue

            essay_m = ESSAY_HEADER_RE.match(stripped)
            if essay_m:
                flush_passage()
                flush_question()
                in_essay = True
                if essay_m.group(1).strip():
                    essay_title = essay_m.group(1).strip()[:250]
                continue

            if in_essay:
                essay_prompt = (essay_prompt + "\n" + stripped).strip()
                continue

            if RANGE_HEADER_RE.match(stripped) and not QUESTION_START_RE.match(stripped):
                flush_question()
                continue

            pass_m = PASSAGE_HEADER_RE.match(stripped)
            if _is_bare_passage_header(stripped) and not QUESTION_START_RE.match(stripped):
                flush_question()
                flush_passage()
                pid = f"text-{len(passages) + 1}"
                ptitle = pass_m.group(1).strip() or stripped[:255] or f"Matn {len(passages) + 1}"
                current_passage = {
                    "identifier": pid,
                    "title": ptitle[:255],
                    "kind": "literary" if any(w in stripped.lower() for w in ("adabiy", "badiiy", "бадиий")) else ("ghazal" if ("azal" in stripped.lower() or "ғазал" in stripped.lower()) else "informational"),
                    "page": page_no,
                    "_lines": [],
                }
                continue

            q_m = QUESTION_START_RE.match(stripped)
            if q_m:
                num = int(q_m.group(1))
                # Monotonic/context-aware guard: keep inner numbered lists (1. ... 4.) inside current stem
                is_inner = False
                if (
                    current_q is not None
                    and not current_q["options"]
                    and not current_q["subparts"]
                    and not re.match(r"^\s*(?:Q(?:uestion)?\s*\d|#|№\s*\d|\d{1,2}\s*[-–]?\s*(?:savol|савол)\b)", stripped, re.IGNORECASE)
                ):
                    cur_num = current_q["number"]
                    if num <= cur_num:
                        is_inner = True
                    elif inner_list_last > 0 and num == inner_list_last + 1:
                        # Check if A) or a) follows after this inner list before next real question
                        for ahead_raw in page_lines[line_idx + 1 : line_idx + 15]:
                            ahead = ahead_raw.strip()
                            if not ahead:
                                continue
                            if OPTION_LINE_RE.match(ahead) or SUBPART_LINE_RE.match(ahead):
                                is_inner = True
                                break
                            aqm = QUESTION_START_RE.match(ahead)
                            if aqm and int(aqm.group(1)) != num + 1:
                                break
                if is_inner and current_q is not None:
                    current_q["text"] = f"{current_q['text']}\n{stripped}"
                    inner_list_last = num
                    continue
                if 1 <= num <= 44:
                    flush_passage()
                    flush_question()
                    passage_id = passages[-1]["identifier"] if (18 <= num <= 32 and passages) else None
                    raw_body = q_m.group(2).strip()
                    inline_opts: list[str] = []
                    if num <= 35:
                        head_text, parsed_inline = split_inline_options(raw_body)
                        if parsed_inline:
                            raw_body = head_text
                            inline_opts = [opt_text for _, opt_text, _ in parsed_inline]
                    frag_matches = FRAGMENT.findall(raw_body)
                    current_q = {
                        "number": num,
                        "page": page_no,
                        "text": raw_body,
                        "topic": "aralash",
                        "options": inline_opts,
                        "subparts": [],
                        "answers": [[], []] if num >= 40 else [[]],
                        "explanation": "",
                        "editorial_notes": [],
                        **({"passage": passage_id} if passage_id else {}),
                        **({"fragment": frag_matches[0]} if frag_matches and passage_id else {}),
                    }
                    continue

            if current_q is not None:
                # A passage header line belongs to the passage, not the stem.
                pass_m2 = PASSAGE_HEADER_RE.match(stripped)
                if _is_bare_passage_header(stripped) and not QUESTION_START_RE.match(stripped):
                    flush_question()
                    flush_passage()
                    pid = f"text-{len(passages) + 1}"
                    ptitle = pass_m2.group(1).strip() or stripped[:255] or f"Matn {len(passages) + 1}"
                    current_passage = {
                        "identifier": pid,
                        "title": ptitle[:255],
                        "kind": "literary" if any(w in stripped.lower() for w in ("adabiy", "badiiy", "бадиий")) else ("ghazal" if ("azal" in stripped.lower() or "ғазал" in stripped.lower()) else "informational"),
                        "page": page_no,
                        "_lines": [],
                    }
                    continue
                if current_q["number"] <= 35 and not current_q["options"]:
                    head_inline, parsed_inline = split_inline_options(stripped)
                    if not head_inline and parsed_inline:
                        current_q["options"].extend(opt_text for _, opt_text, _ in parsed_inline)
                        inner_list_last = 0
                        continue
                opt_m = OPTION_LINE_RE.match(stripped)
                if opt_m and current_q["number"] <= 35:
                    label = opt_m.group(1).upper()
                    if label in "БГДЖ":
                        russian_order = True
                    current_q["options"].append(opt_m.group(2).strip())
                    inner_list_last = 0
                    continue
                sub_m = SUBPART_LINE_RE.match(stripped)
                if sub_m and current_q["number"] >= 40:
                    current_q["subparts"].append(sub_m.group(2).strip())
                    inner_list_last = 0
                    continue
                if stripped.lower().startswith(("javob:", "жавоб:", "answer:")):
                    raw_val = stripped.split(":", 1)[1].strip()
                    vals = [
                        latin_answer(p.strip(), russian_order) if len(p.strip().strip(".)")) == 1 else p.strip()
                        for p in raw_val.split("|")
                        if p.strip()
                    ]
                    if current_q["number"] >= 40 and len(vals) == 2 and not current_q["answers"][0]:
                        current_q["answers"] = [[vals[0]], [vals[1]]]
                    elif vals:
                        current_q["answers"][0] = vals
                    continue
                current_q["text"] = f"{current_q['text']}\n{stripped}"
                continue

            if current_passage is not None:
                current_passage["_lines"].append(stripped)

    flush_passage()
    flush_question()

    # Propagate shared A-F matching options when written once after Q35 (Q33-34 empty, Q35 has 6 options)
    q_by_num = {q["number"]: q for q in questions}
    q35 = q_by_num.get(35)
    if q35 and len(q35.get("options") or []) >= 5:
        for match_num in (33, 34):
            mq = q_by_num.get(match_num)
            if mq is not None and not mq.get("options"):
                mq["options"] = list(q35["options"])

    # Merge separate answer keys
    for q in questions:
        num = q["number"]
        if num >= 40:
            if f"{num}a" in key_map:
                q["answers"][0] = key_map[f"{num}a"]
            if f"{num}b" in key_map:
                q["answers"][1] = key_map[f"{num}b"]
            if (not q["answers"][0] and not q["answers"][1]) and str(num) in key_map:
                first_val = key_map[str(num)][0]
                if "/" in first_val:
                    p0, p1 = first_val.split("/", 1)
                    q["answers"][0] = [p0.strip()] if p0.strip() else []
                    q["answers"][1] = [p1.strip()] if p1.strip() else []
        elif str(num) in key_map:
            if num <= 35:
                q["answers"][0] = [latin_answer(v, russian_order) for v in key_map[str(num)]]
            else:
                q["answers"][0] = key_map[str(num)]

    if not essay_prompt:
        essay_prompt = "Mavzu bo'yicha o'z fikringizni izchil, dalillar bilan yozma bayon qiling."
        issues.append("Essay prompt (question 45) was not detected in source; default placeholder attached.")

    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "identifier": identifier,
        "revision": "import-v1",
        "source_sha256": source_digest,
        "source_pages": max(1, len(pages)),
        "attribution": "Imported RASH draft",
        "title": title[:255],
        "time_limit_minutes": 180,
        "editorial_issues": issues,
        "rights_confirmed": False,
        "classroom_rights_confirmed": False,
        "review_confirmed": False,
        "essay_title": essay_title[:250],
        "essay_prompt": essay_prompt[:10000],
        "passages": passages,
        "questions": questions,
    }


def validate_universal_manifest(
    payload: dict[str, Any],
    *,
    allow_reserved_premium: bool = False,
    require_complete_44: bool = True,
) -> dict[str, Any]:
    """Validate an editable RASH manifest without writing to the database.

    Returns ``{"valid": bool, "blocking_errors": [...], "editorial_issues": [...],
    "duplicates": [...], "summary": {...}}``.
    """
    blocking: list[str] = []
    issues: list[str] = list(payload.get("editorial_issues") or [])
    duplicates: list[dict[str, Any]] = []

    if not isinstance(payload, dict):
        return {
            "valid": False,
            "blocking_errors": ["Manifest must be a JSON object."],
            "editorial_issues": [],
            "duplicates": [],
            "summary": {},
        }

    schema = str(payload.get("schema_version") or MANIFEST_SCHEMA_VERSION)
    if schema != MANIFEST_SCHEMA_VERSION:
        blocking.append(f"Unsupported schema_version '{schema}'. Expected '{MANIFEST_SCHEMA_VERSION}'.")

    identifier = str(payload.get("identifier") or "").strip().lower()
    if not identifier or not SLUG_RE.match(identifier) or len(identifier) > 64:
        blocking.append("Identifier must be a lowercase slug (letters, digits, hyphens).")
    elif identifier in RESERVED_PREMIUM_IDS and not allow_reserved_premium:
        blocking.append(
            f"Identifier '{identifier}' is reserved for verified owner Premium manifests. Use a distinct identifier."
        )

    title = str(payload.get("title") or "").strip()
    if not title:
        blocking.append("Examination title is required.")

    revision = str(payload.get("revision") or "v1").strip()
    if not revision or len(revision) > 64:
        blocking.append("Revision label is required (max 64 chars).")

    try:
        duration = int(payload.get("time_limit_minutes", 180) or 180)
        if not 10 <= duration <= 360:
            blocking.append("Examination duration must be between 10 and 360 minutes.")
    except (TypeError, ValueError):
        blocking.append("Examination duration must be an integer.")
        duration = 180

    raw_passages = payload.get("passages") or []
    if not isinstance(raw_passages, list):
        blocking.append("Passages must be a list.")
        raw_passages = []
    passages_by_id: dict[str, dict[str, Any]] = {}
    for idx, p in enumerate(raw_passages, start=1):
        if not isinstance(p, dict):
            blocking.append(f"Passage #{idx} must be an object.")
            continue
        pid = str(p.get("identifier") or "").strip()
        if not pid:
            blocking.append(f"Passage #{idx} is missing an identifier.")
        elif pid in passages_by_id:
            blocking.append(f"Duplicate passage identifier '{pid}'.")
        else:
            passages_by_id[pid] = p
        if not str(p.get("text") or "").strip():
            issues.append(f"Passage '{pid or idx}' has empty text.")

    raw_questions = payload.get("questions") or []
    if not isinstance(raw_questions, list) or not raw_questions:
        blocking.append("At least one question is required.")
        raw_questions = []

    seen_numbers: set[int] = set()
    objective_fields = 0
    missing_keys = 0
    source_pages = int(payload.get("source_pages") or 1)

    for idx, q in enumerate(raw_questions, start=1):
        if not isinstance(q, dict):
            blocking.append(f"Question row #{idx} must be an object.")
            continue
        try:
            num = int(q.get("number"))
        except (TypeError, ValueError):
            blocking.append(f"Question row #{idx} has an invalid number.")
            continue
        if not 1 <= num <= 44:
            blocking.append(f"Question number {num} is outside 1–44.")
            continue
        if num in seen_numbers:
            blocking.append(f"Duplicate question number {num}.")
            continue
        seen_numbers.add(num)

        page = q.get("page", 1)
        if not isinstance(page, int) or page < 1 or page > max(source_pages, 100):
            blocking.append(f"Question {num} has an invalid source page reference.")

        if not str(q.get("text") or "").strip():
            issues.append(f"Question {num} is missing question text.")

        expected_fields = 2 if num >= 40 else 1
        objective_fields += expected_fields
        expected_choices = 4 if num <= 32 else (6 if num <= 35 else 0)
        options = q.get("options") or []
        subparts = q.get("subparts") or []
        answers = q.get("answers") or ([[]] * expected_fields)

        if len(options) != expected_choices:
            msg = f"Question {num} expects {expected_choices} options (found {len(options)})."
            if require_complete_44:
                blocking.append(msg)
            else:
                issues.append(msg)

        if expected_fields == 2:
            if len(subparts) != 2 or any(not str(s or "").strip() for s in subparts):
                msg = f"Question {num} requires both a) and b) subparts."
                if require_complete_44:
                    blocking.append(msg)
                else:
                    issues.append(msg)

        if len(answers) != expected_fields:
            blocking.append(f"Question {num} has incorrect answer field count (expected {expected_fields}).")
        else:
            for sub_idx, accepted in enumerate(answers):
                if not isinstance(accepted, list) or not accepted:
                    missing_keys += 1
                    issues.append(f"Question {num}{'ab'[sub_idx] if expected_fields == 2 else ''} is missing an answer key.")
                    continue
                if expected_choices:
                    if len(accepted) != 1 or str(accepted[0]).strip().upper() not in tuple("ABCDEF"[:expected_choices]):
                        blocking.append(f"Question {num} option key must be a single letter in A–{'ABCDEF'[expected_choices - 1]}.")
                else:
                    for ans in accepted:
                        if "|" in str(ans) or not normalize_short_answer(str(ans)):
                            blocking.append(f"Question {num} contains an invalid short-answer entry.")

        pid = q.get("passage")
        if pid:
            if pid not in passages_by_id:
                blocking.append(f"Question {num} references unknown passage '{pid}'.")
            else:
                frag = str(q.get("fragment") or "").strip()
                if frag:
                    matches = FRAGMENT.findall(str(passages_by_id[pid].get("text") or ""))
                    if matches.count(frag) != 1:
                        issues.append(f"Question {num} points to ambiguous or missing fragment [{frag}] in passage '{pid}'.")
        elif 18 <= num <= 32 or q.get("fragment"):
            msg = f"Question {num} must be associated with a shared passage."
            if require_complete_44:
                blocking.append(msg)
            else:
                issues.append(msg)

    if require_complete_44:
        if sorted(seen_numbers) != list(range(1, 45)):
            blocking.append(f"Standard RASH exam requires numbered questions 1–44 (found {len(seen_numbers)}).")
        if len(passages_by_id) < 3:
            blocking.append("Standard RASH exam requires at least 3 shared passages.")

    # Duplicate detection against existing packages & import history
    manifest_digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    source_digest = str(payload.get("source_sha256") or manifest_digest)
    mode = str(payload.get("mode") or RashExamPackage.Mode.PRACTICE)
    for pkg in RashExamPackage.objects.filter(
        superseded_at__isnull=True,
    ).filter(identifier=identifier, mode=mode)[:5]:
        duplicates.append({
            "kind": "active_package",
            "package_id": pkg.pk,
            "test_id": pkg.test_id,
            "identifier": pkg.identifier,
            "revision": pkg.revision,
            "exact_manifest_match": pkg.manifest_digest == manifest_digest,
        })
    for pkg in RashExamPackage.objects.filter(source_digest=source_digest).exclude(identifier=identifier)[:5]:
        duplicates.append({
            "kind": "source_digest_match",
            "package_id": pkg.pk,
            "test_id": pkg.test_id,
            "identifier": pkg.identifier,
            "revision": pkg.revision,
        })

    dedup_issues = list(dict.fromkeys(issues))
    return {
        "valid": len(blocking) == 0,
        "blocking_errors": blocking,
        "editorial_issues": dedup_issues,
        "duplicates": duplicates,
        "manifest_digest": manifest_digest,
        "source_digest": source_digest,
        "summary": {
            "questions": len(seen_numbers),
            "objective_fields": objective_fields,
            "passages": len(passages_by_id),
            "missing_keys": missing_keys,
            "editorial_issues_count": len(dedup_issues),
            "time_limit_minutes": duration,
            "has_essay": bool(str(payload.get("essay_prompt") or "").strip()),
        },
    }


def inspect_rash_manifest(payload: dict[str, Any], *, allow_reserved_premium: bool = False) -> dict[str, Any]:
    """Actionable Examination Validation Inspector for Smart RASH Builder 2.1.

    Categorizes every structural, key, subpart, passage/fragment, and configuration
    finding with exact question numbers so teachers can jump straight to each issue.
    """
    base = validate_universal_manifest(payload, allow_reserved_premium=allow_reserved_premium, require_complete_44=True)
    categories: dict[str, list[dict[str, Any]]] = {
        "missing_questions": [],
        "incomplete_keys": [],
        "duplicate_numbers": [],
        "invalid_subparts": [],
        "broken_references": [],
        "missing_passages": [],
        "invalid_config": [],
    }
    raw_questions = payload.get("questions") if isinstance(payload, dict) else []
    raw_passages = payload.get("passages") if isinstance(payload, dict) else []
    passages_by_id = {
        str(p.get("identifier") or "").strip(): p
        for p in (raw_passages if isinstance(raw_passages, list) else [])
        if isinstance(p, dict) and str(p.get("identifier") or "").strip()
    }
    if len(passages_by_id) < 3:
        categories["missing_passages"].append({
            "question": None,
            "message": f"Standart RASH uchun kamida 3 ta matn kerak (hozir: {len(passages_by_id)}).",
        })
    for pid, p in passages_by_id.items():
        if not str(p.get("text") or "").strip():
            categories["missing_passages"].append({
                "question": None,
                "message": f"'{pid}' matni bo‘sh.",
            })

    seen: set[int] = set()
    for q in (raw_questions if isinstance(raw_questions, list) else []):
        if not isinstance(q, dict):
            continue
        try:
            num = int(q.get("number"))
        except (TypeError, ValueError):
            categories["invalid_config"].append({"question": None, "message": "Savol raqami noto‘g‘ri."})
            continue
        if num in seen:
            categories["duplicate_numbers"].append({"question": num, "message": f"{num}-savol takrorlangan."})
            continue
        seen.add(num)
        expected_fields = 2 if num >= 40 else 1
        expected_choices = 4 if num <= 32 else (6 if num <= 35 else 0)
        options = q.get("options") or []
        subparts = q.get("subparts") or []
        answers = q.get("answers") or ([[]] * expected_fields)
        if len(options) != expected_choices:
            categories["invalid_config"].append({
                "question": num,
                "message": f"{num}-savol uchun {expected_choices} ta variant kutiladi (hozir: {len(options)}).",
            })
        if expected_fields == 2 and (len(subparts) != 2 or any(not str(s or "").strip() for s in subparts)):
            categories["invalid_subparts"].append({
                "question": num,
                "message": f"{num}-savolda ham a), ham b) kichik topshiriqlari to‘ldirilishi shart.",
            })
        for sub_idx, accepted in enumerate(answers[:expected_fields]):
            label = f"{num}{'ab'[sub_idx] if expected_fields == 2 else ''}"
            if not isinstance(accepted, list) or not accepted:
                categories["incomplete_keys"].append({
                    "question": num,
                    "field": label,
                    "message": f"{label}-maydon javob kaliti kiritilmagan.",
                })
        pid = q.get("passage")
        if pid:
            if pid not in passages_by_id:
                categories["broken_references"].append({
                    "question": num,
                    "message": f"{num}-savol mavjud bo‘lmagan '{pid}' matniga bog‘langan.",
                })
            elif q.get("fragment"):
                frag = str(q.get("fragment")).strip()
                matches = FRAGMENT.findall(str(passages_by_id[pid].get("text") or ""))
                if matches.count(frag) != 1:
                    categories["broken_references"].append({
                        "question": num,
                        "message": f"{num}-savol '{pid}' matnidagi [{frag}] parchasiga aniq mos kelmadi.",
                    })
        elif 18 <= num <= 32 or q.get("fragment"):
            categories["broken_references"].append({
                "question": num,
                "message": f"{num}-savol umumiy matnga bog‘lanishi kerak.",
            })

    missing_nums = [n for n in range(1, 45) if n not in seen]
    for n in missing_nums:
        categories["missing_questions"].append({"question": n, "message": f"{n}-savol mavjud emas."})

    if not str(payload.get("title") or "").strip():
        categories["invalid_config"].append({"question": None, "message": "Imtihon sarlavhasi kiritilmagan."})
    if payload.get("mode") == RashExamPackage.Mode.FULL and not str(payload.get("essay_prompt") or "").strip():
        categories["invalid_config"].append({"question": 45, "message": "To‘liq RASH sinov uchun 45-esse topshirig‘i shart."})

    total_findings = sum(len(v) for v in categories.values())
    blocking_cats = {"missing_questions", "incomplete_keys", "duplicate_numbers", "invalid_subparts", "broken_references", "invalid_config"}
    flat_items: list[dict[str, Any]] = []
    for cat, entries in categories.items():
        sev = "blocking" if cat in blocking_cats else "warning"
        for entry in entries:
            flat_items.append({
                "category": cat,
                "severity": sev,
                "question_number": entry.get("question"),
                "message": entry.get("message", ""),
            })
    blocking_count = sum(1 for it in flat_items if it["severity"] == "blocking")
    warning_count = sum(1 for it in flat_items if it["severity"] != "blocking")
    return {
        "valid": bool(base["valid"] and blocking_count == 0),
        "publish_ready": bool(base["valid"] and not base["editorial_issues"] and total_findings == 0),
        "blocking_count": blocking_count,
        "warning_count": warning_count,
        "total_findings": total_findings,
        "summary": base["summary"],
        "categories": categories,
        "items": flat_items,
        "validation": base,
    }


def _reconcile_key_map(
    manifest: dict[str, Any],
    key_map: dict[str, list[str]],
    *,
    conflicts: list[str] | set[str] | None = None,
) -> dict[str, Any]:
    """Compute transparent reconciliation stats between extracted questions and separate answer keys."""
    conflict_set = {str(c) for c in conflicts or []}
    conflict_list = sorted(conflict_set, key=_rash_label_sort_key)
    # Embedded manifest answers count as supplied keys when no separate file is
    # given, so a complete manifest reports 49/49 instead of 0/49.
    if not key_map and not conflict_list:
        embedded: dict[str, list[str]] = {}
        for q in manifest.get("questions") or []:
            num = q.get("number")
            if not isinstance(num, int) or not 1 <= num <= 44:
                continue
            answers = q.get("answers") or []
            if num >= 40:
                for idx, sub in enumerate("ab"):
                    if idx < len(answers) and answers[idx]:
                        embedded[f"{num}{sub}"] = list(answers[idx])
            elif answers and answers[0]:
                embedded[str(num)] = list(answers[0])
        if embedded:
            key_map = embedded
    if not key_map and not conflict_list:
        return {
            "provided": False,
            "total_keys_in_file": 0,
            "total_keys_supplied": 0,
            "matched_fields": 0,
            "matched": 0,
            "orphan_keys": [],
            "unmatched_keys": [],
            "unmatched_fields": [],
            "missing_keys": [],
            "conflicts": [],
            "expected_fields": 0,
            "embedded_keys": False,
        }
    expected: set[str] = set()
    for q in manifest.get("questions") or []:
        num = q.get("number")
        if isinstance(num, int):
            if num >= 40:
                expected.update((f"{num}a", f"{num}b"))
            else:
                expected.add(str(num))
    matched = sorted(expected & set(key_map), key=_rash_label_sort_key)
    # Conflicting labels are surfaced via ``conflicts`` but are NOT hidden from
    # the orphan/missing lists: a conflicting key that has no matching question
    # is still an orphan, and an expected field with no usable key is still
    # missing (v5.10.0 reconciliation contract).
    orphan = sorted(set(key_map) - expected, key=_rash_label_sort_key)
    unmatched = sorted(expected - set(key_map), key=_rash_label_sort_key)
    return {
        "provided": True,
        "total_keys_in_file": len(key_map),
        "total_keys_supplied": len(key_map),
        "matched_fields": len(matched),
        "matched": len(matched),
        "orphan_keys": orphan[:60],
        "unmatched_keys": orphan[:60],
        "unmatched_fields": unmatched[:60],
        "missing_keys": unmatched[:60],
        "conflicts": conflict_list[:60],
        "expected_fields": len(expected),
        "embedded_keys": expected.issubset(set(key_map)),
    }


def preview_universal_rash_import(
    actor,
    *,
    file_bytes: bytes | None = None,
    filename: str = "",
    pasted_text: str = "",
    json_payload: dict[str, Any] | None = None,
    answer_key_bytes: bytes | None = None,
    answer_key_filename: str = "",
    identifier: str = "",
    title: str = "",
    mode: str = RashExamPackage.Mode.PRACTICE,
    processing_mode: str = "auto",
    allow_reserved_premium: bool = False,
) -> dict[str, Any]:
    """Extract, validate, and preview a RASH exam source without writing Test/Question rows."""
    from functools import partial

    from apps.tests.universal_import import (
        MAX_RASH_UPLOAD_BYTES,
        validate_mode_for_sources,
    )

    if json_payload is None and (file_bytes is not None or pasted_text.strip()):
        try:
            validate_mode_for_sources(
                processing_mode,
                [filename] if (file_bytes is not None and filename) else [],
                has_text=(file_bytes is None),
                key_filename=answer_key_filename,
            )
        except ImportError_ as exc:
            raise UniversalImportError(
                exc.code,
                "Tanlangan qayta ishlash rejimi fayl turiga mos kelmadi.",
                **exc.extra,
            ) from exc

    key_info = parse_separate_answer_key_detailed(answer_key_bytes, answer_key_filename) if answer_key_bytes else None
    key_map = key_info["answers"] if key_info else {}
    key_conflicts = sorted(key_info["conflicts"], key=_rash_label_sort_key) if key_info else []
    source_format = "json"
    source_pages_preview: list[dict[str, Any]] = []
    ocr_required = False
    ocr_status = "not_needed"
    ocr_provider = ""
    extra_issues: list[str] = []

    if key_conflicts:
        extra_issues.append(
            f"Answer key conflicts detected (kept blank for manual review): {', '.join(key_conflicts[:20])}."
        )

    if json_payload is not None:
        raw_bytes = json.dumps(json_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        source_digest = hashlib.sha256(raw_bytes).hexdigest()
        manifest = {
            **json_payload,
            "schema_version": json_payload.get("schema_version") or MANIFEST_SCHEMA_VERSION,
            "source_sha256": json_payload.get("source_sha256") or source_digest,
            "mode": mode,
        }
        if key_map and isinstance(manifest.get("questions"), list):
            for q in manifest["questions"]:
                num = q.get("number")
                if isinstance(num, int):
                    if num >= 40:
                        ans = list(q.get("answers") or [[], []])
                        if len(ans) < 2:
                            ans = [[], []]
                        if f"{num}a" in key_map:
                            ans[0] = key_map[f"{num}a"]
                        if f"{num}b" in key_map:
                            ans[1] = key_map[f"{num}b"]
                        q["answers"] = ans
                    elif str(num) in key_map:
                        q["answers"] = [key_map[str(num)]]
        if extra_issues:
            manifest["editorial_issues"] = list(manifest.get("editorial_issues") or []) + extra_issues
    else:
        raw = file_bytes if file_bytes is not None else pasted_text.encode("utf-8")
        if not raw.strip():
            raise UniversalImportError("source_required", "Fayl yuklang yoki matn kiriting.")
        source_digest = hashlib.sha256(raw).hexdigest()
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

        if ext == "json" or (file_bytes is not None and raw.lstrip().startswith(b"{")):
            try:
                parsed_json = json.loads(decode_text(raw))
            except json.JSONDecodeError as exc:
                raise UniversalImportError("invalid_json", "JSON fayl formati noto'g'ri.") from exc
            return preview_universal_rash_import(
                actor,
                json_payload=parsed_json,
                answer_key_bytes=answer_key_bytes,
                answer_key_filename=answer_key_filename,
                identifier=identifier,
                title=title,
                mode=mode,
                processing_mode=processing_mode,
                allow_reserved_premium=allow_reserved_premium,
            )

        try:
            kind = sniff(raw, filename, max_bytes=MAX_RASH_UPLOAD_BYTES) if file_bytes is not None else "text"
        except ImportError_ as exc:
            raise UniversalImportError(exc.code, "Fayl formati qo'llab-quvvatlanmaydi.", **exc.extra) from exc

        pages: list[str] = []
        if kind == "pdf":
            from apps.essays import ocr as ocr_mod
            from apps.tests.ai_converter import converter_ocr_provider
            from pypdf import PdfReader

            def _safe_page_count() -> int:
                try:
                    return max(1, len(PdfReader(io.BytesIO(raw)).pages))
                except Exception:
                    return 1

            forced_provider = {"ocr": "tesseract", "vision": "openrouter_vision"}.get(processing_mode)
            scan_meta: dict[str, Any] = {}
            scan_cb = partial(_scan_rash_pdf, provider=forced_provider, meta_out=scan_meta)

            if processing_mode in ("ocr", "vision"):
                source_format = "pdf_scan"
                try:
                    extracted = extract_pdf(raw, scan_pages=scan_cb, force_scan=True, layout=True)
                    pages = extracted.page_text or [extracted.text]
                    ocr_status = "ocr_extracted"
                    ocr_provider = scan_meta.get("provider") or forced_provider or converter_ocr_provider()
                    ocr_required = False
                    if scan_meta.get("low_pages"):
                        extra_issues.append(
                            f"OCR returned very little text on page(s) {', '.join(str(p) for p in scan_meta['low_pages'])}; please verify those pages manually."
                        )
                except ImportError_ as exc:
                    if exc.code in ("pdf_encrypted", "pdf_too_many_pages", "too_many_scan_pages", "file_corrupt", "scan_render_failed"):
                        raise UniversalImportError(exc.code, "PDF faylni o'qib bo'lmadi.", **exc.extra) from exc
                    logger.warning("Forced OCR import error on RASH PDF (%s): %s", filename, exc)
                    ocr_required = True
                    ocr_status = "ocr_unavailable"
                    pages = [""] * _safe_page_count()
                except (ocr_mod.OCRUnavailable, ocr_mod.OCRFailed, Exception) as exc:
                    logger.warning("Forced OCR failed on RASH PDF (%s): %s", filename, exc)
                    ocr_required = True
                    ocr_status = "ocr_unavailable"
                    pages = [""] * _safe_page_count()
            else:
                try:
                    extracted = extract_pdf(raw, layout=True)
                    source_format = "pdf_text"
                    pages = extracted.page_text or [extracted.text]
                    skipped_warn = next(
                        (w for w in extracted.warnings if isinstance(w, dict) and w.get("code") == "scanned_pages_skipped"),
                        None,
                    )
                    if skipped_warn:
                        if processing_mode == "quick":
                            extra_issues.append(
                                f"Skipped scanned/low-text pages in digital PDF ({skipped_warn.get('pages')}); re-run with Auto or OCR/Vision mode to extract those pages."
                            )
                        else:
                            try:
                                scan_meta.clear()
                                extracted = extract_pdf(raw, scan_pages=scan_cb, layout=True)
                                pages = extracted.page_text or [extracted.text]
                                ocr_status = "ocr_extracted"
                                ocr_provider = scan_meta.get("provider") or converter_ocr_provider()
                                ocr_required = False
                                if scan_meta.get("low_pages"):
                                    extra_issues.append(
                                        f"OCR returned very little text on page(s) {', '.join(str(p) for p in scan_meta['low_pages'])}; please verify those pages manually."
                                    )
                            except (ImportError_, ocr_mod.OCRUnavailable, ocr_mod.OCRFailed, Exception) as exc:
                                logger.warning("Mixed PDF automatic OCR failed on RASH PDF (%s): %s", filename, exc)
                                extra_issues.append(
                                    f"Skipped scanned/low-text pages in digital PDF ({skipped_warn.get('pages')}); automatic OCR could not extract those pages."
                                )
                except ImportError_ as exc:
                    if exc.code == "scanned_pdf":
                        source_format = "pdf_scan"
                        if processing_mode == "quick":
                            ocr_required = True
                            ocr_status = "skipped_quick_mode"
                            pages = [""] * _safe_page_count()
                        else:
                            try:
                                scan_meta.clear()
                                extracted = extract_pdf(raw, scan_pages=scan_cb, layout=True)
                                pages = extracted.page_text or [extracted.text]
                                ocr_status = "ocr_extracted"
                                ocr_provider = scan_meta.get("provider") or converter_ocr_provider()
                                ocr_required = False
                                if scan_meta.get("low_pages"):
                                    extra_issues.append(
                                        f"OCR returned very little text on page(s) {', '.join(str(p) for p in scan_meta['low_pages'])}; please verify those pages manually."
                                    )
                            except ImportError_ as ocr_exc:
                                logger.warning("Scanned RASH PDF OCR import error (%s): %s", filename, ocr_exc.code)
                                ocr_required = True
                                ocr_status = "ocr_unavailable"
                                if ocr_exc.code == "too_many_scan_pages":
                                    limit = ocr_exc.extra.get("limit", MAX_RASH_SCANNED_PAGES)
                                    extra_issues.append(
                                        f"Scanned PDF exceeds the {limit}-page automatic OCR limit; split the PDF or supply a reviewed JSON manifest."
                                    )
                                pages = [""] * _safe_page_count()
                            except (ocr_mod.OCRUnavailable, ocr_mod.OCRFailed, Exception) as ocr_exc:
                                logger.warning("Automatic OCR failed for scanned RASH PDF (%s): %s", filename, ocr_exc)
                                ocr_required = True
                                ocr_status = "ocr_unavailable"
                                pages = [""] * _safe_page_count()
                    else:
                        raise UniversalImportError(exc.code, "PDF faylni o'qib bo'lmadi.", **exc.extra) from exc
        elif kind == "image":
            from apps.essays import ocr as ocr_mod
            from apps.tests.ai_converter import _transcribe_pages, converter_ocr_provider

            source_format = "image"
            forced_provider = {"ocr": "tesseract", "vision": "openrouter_vision"}.get(processing_mode)
            try:
                ocr_mod.validate_image_bytes(raw, max_bytes=MAX_RASH_UPLOAD_BYTES)
                res = _transcribe_pages([raw]) if forced_provider is None else _transcribe_pages([raw], provider=forced_provider)
                pages = [res.text]
                ocr_status = "ocr_extracted"
                ocr_provider = getattr(res, "provider", "") or forced_provider or converter_ocr_provider()
                ocr_required = False
            except ocr_mod.OCRValidationError as exc:
                raise UniversalImportError("invalid_image", str(exc)) from exc
            except (ocr_mod.OCRUnavailable, ocr_mod.OCRFailed, Exception):
                ocr_required = True
                ocr_status = "ocr_unavailable"
                pages = [""]
        elif kind == "docx":
            source_format = "docx"
            extracted = extract_docx(raw)
            pages = [extracted.text]
        elif kind in ("csv", "xlsx", "pptx"):
            source_format = kind
            try:
                extracted = extract(raw, filename, max_bytes=MAX_RASH_UPLOAD_BYTES)
            except ImportError_ as exc:
                raise UniversalImportError(exc.code, "Faylni o'qib bo'lmadi.", **exc.extra) from exc
            if extracted.rows:
                pages = ["\n".join(" ".join(c for c in r if c) for r in extracted.rows)]
            else:
                pages = extracted.page_text or [extracted.text]
        else:
            source_format = "text"
            pages = [decode_text(raw)]

        source_pages_preview = [
            {"page": i, "chars": len(p), "excerpt": p[:400]}
            for i, p in enumerate(pages, start=1)
        ]
        slug = re.sub(r"[^a-z0-9]+", "-", (identifier or filename.rsplit(".", 1)[0] or "rash-import").lower()).strip("-") or "rash-import"
        manifest = _extract_structured_from_pages(
            pages,
            title=title or filename or "Imported RASH Exam",
            identifier=slug[:60],
            key_map=key_map,
            source_digest=source_digest,
        )
        manifest["mode"] = mode
        manifest["editorial_issues"].extend(extra_issues)
        if ocr_status == "ocr_extracted":
            manifest["editorial_issues"].append(
                f"OCR extraction ({ocr_provider}) was applied to scanned pages; manual proofreading of all extracted text and keys is mandatory before publication."
            )
        elif ocr_required:
            manifest["editorial_issues"].append(
                "Scanned PDF/image detected and OCR extraction was not performed in this mode/environment. Configure OCR/Vision or supply a reviewed JSON manifest."
            )

    require_complete = source_format == "json"
    validation = validate_universal_manifest(
        manifest,
        allow_reserved_premium=allow_reserved_premium,
        require_complete_44=require_complete,
    )
    key_reconciliation = _reconcile_key_map(manifest, key_map, conflicts=key_conflicts)
    inspection = inspect_rash_manifest(manifest, allow_reserved_premium=allow_reserved_premium)

    record = RashImportRecord.objects.create(
        actor=actor,
        source_format=source_format,
        filename=(filename or "manifest.json")[:255],
        source_digest=validation["source_digest"],
        manifest_digest=validation["manifest_digest"],
        mode=mode,
        dry_run=True,
        status=RashImportRecord.Status.PREVIEWED,
        summary={
            **validation["summary"],
            "processing_mode": processing_mode,
            "ocr_used": ocr_status == "ocr_extracted",
            "ocr_required": ocr_required,
            "ocr_status": ocr_status,
            "ocr_provider": ocr_provider,
            "key_reconciliation": key_reconciliation,
        },
        issues=validation["blocking_errors"] + validation["editorial_issues"],
    )

    return {
        "import_record_id": record.pk,
        "source_format": source_format,
        "processing_mode": processing_mode,
        "ocr_used": ocr_status == "ocr_extracted",
        "ocr_required": ocr_required,
        "ocr_status": ocr_status,
        "ocr_provider": ocr_provider,
        "key_reconciliation": key_reconciliation,
        "pages_preview": source_pages_preview,
        "manifest": manifest,
        "validation": validation,
        "inspection": inspection,
    }


@transaction.atomic
def commit_universal_rash_import(
    actor,
    manifest: dict[str, Any],
    *,
    mode: str = RashExamPackage.Mode.PRACTICE,
    dry_run: bool = False,
    course=None,
    filename: str = "manifest.json",
    source_format: str = "json",
    allow_reserved_premium: bool = False,
    supersede_unreleased: bool = False,
) -> dict[str, Any]:
    """Transactionally validate and import an editable RASH manifest as a draft examination."""
    if mode not in (RashExamPackage.Mode.PRACTICE, RashExamPackage.Mode.FULL):
        raise UniversalImportError("invalid_mode", "RASH rejimi 'practice' yoki 'full' bo'lishi kerak.")

    payload = {**manifest, "mode": mode, "schema_version": manifest.get("schema_version") or MANIFEST_SCHEMA_VERSION}
    validation = validate_universal_manifest(
        payload,
        allow_reserved_premium=allow_reserved_premium,
        require_complete_44=True,
    )
    if not validation["valid"]:
        raise UniversalImportError(
            "manifest_invalid",
            validation["blocking_errors"][0],
            blocking_errors=validation["blocking_errors"],
            editorial_issues=validation["editorial_issues"],
        )

    if dry_run:
        record = RashImportRecord.objects.create(
            actor=actor,
            source_format=source_format,
            filename=filename[:255],
            source_digest=validation["source_digest"],
            manifest_digest=validation["manifest_digest"],
            mode=mode,
            dry_run=True,
            status=RashImportRecord.Status.PREVIEWED,
            summary=validation["summary"],
            issues=validation["editorial_issues"],
        )
        return {"dry_run": True, "created": False, "import_record_id": record.pk, "validation": validation}

    if course is None:
        from apps.tests.mock_service import _get_or_create_mock_course

        course = _get_or_create_mock_course(actor)

    type(course).objects.select_for_update().get(pk=course.pk)
    identifier = str(payload["identifier"]).strip().lower()
    digest = validation["manifest_digest"]

    existing = RashExamPackage.objects.select_for_update().filter(
        identifier=identifier, mode=mode, superseded_at__isnull=True,
    ).first()
    if existing is not None:
        if existing.manifest_digest == digest:
            record = RashImportRecord.objects.create(
                actor=actor,
                source_format=source_format,
                filename=filename[:255],
                source_digest=validation["source_digest"],
                manifest_digest=digest,
                mode=mode,
                dry_run=False,
                status=RashImportRecord.Status.IMPORTED,
                package=existing,
                summary={**validation["summary"], "reused_existing": True},
                issues=validation["editorial_issues"],
            )
            return {
                "dry_run": False,
                "created": False,
                "reused": True,
                "test_id": existing.test_id,
                "package_id": existing.pk,
                "import_record_id": record.pk,
                "validation": validation,
            }
        if not supersede_unreleased or existing.revision == payload["revision"]:
            raise UniversalImportError(
                "duplicate_package",
                "Bu identifikator uchun faol RASH paketi mavjud. Yangi revision ko'rsating va supersede_unreleased=True yuboring.",
            )
        original = Test.objects.select_for_update().get(pk=existing.test_id)
        from apps.courses.models import Homework

        if (
            existing.published_at
            or original.status != Test.Status.DRAFT
            or TestAttempt.objects.filter(test=original).exists()
            or Homework.objects.filter(test=original).exists()
        ):
            raise UniversalImportError(
                "cannot_supersede_active",
                "Faqat urinish va topshiriqsiz qoralama paketni almashtirish mumkin.",
            )
        existing.superseded_at = timezone.now()
        existing.save(update_fields=["superseded_at"])
        original.status = Test.Status.ARCHIVED
        original.is_active = False
        original.save(update_fields=["status", "is_active"])

    is_full = mode == RashExamPackage.Mode.FULL
    mode_suffix = " · RASH to‘liq sinov" if is_full else " · RASH mashq"
    raw_title = str(payload["title"]).strip()
    test_title = raw_title if raw_title.endswith(mode_suffix) else raw_title[: 255 - len(mode_suffix)] + mode_suffix
    duration = int(payload.get("time_limit_minutes", 180) or 180)

    test = Test.objects.create(
        title=test_title,
        course=course,
        created_by=actor,
        subject="uzbek",
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=Test.AssessmentCategory.FULL_MOCK if is_full else Test.AssessmentCategory.NATIONAL_CERT,
        status=Test.Status.DRAFT,
        access_type=Test.AccessType.PRO_ONLY,
        audience_mode="GROUP_AND_SUBSCRIBERS",
        time_limit_minutes=duration,
        shuffle_questions=False,
        shuffle_choices=False,
        show_results_immediately=True,
    )
    essay = EssayTopic.objects.create(
        title=str(payload.get("essay_title") or f"{raw_title} — Esse")[:250],
        description=str(payload.get("essay_prompt") or "Mavzu bo'yicha esse yozing.")[:10000],
        subject="uzbek",
        created_by=actor,
        is_active=False,
    )
    package = RashExamPackage.objects.create(
        identifier=identifier,
        test=test,
        mode=mode,
        source_origin=RashExamPackage.SourceOrigin.UNIVERSAL_IMPORT,
        revision=str(payload["revision"])[:64],
        source_digest=validation["source_digest"],
        manifest_digest=digest,
        attribution=str(payload.get("attribution") or "Imported RASH exam")[:255],
        library_order=LIBRARY.get(identifier, 100),
        editorial_issues=validation["editorial_issues"],
        scoring_policy=dict(payload.get("scoring_policy") or {}),
        distribution_confirmed=bool(payload.get("rights_confirmed", False)),
        classroom_distribution_confirmed=bool(payload.get("classroom_rights_confirmed", False))
        and bool(payload.get("rights_confirmed", False)),
        review_confirmed=bool(payload.get("review_confirmed", False)) and not validation["editorial_issues"],
        supersedes=existing,
        essay_topic=essay,
    )

    section = ExamSection.objects.create(test=test, name="Ona tili va adabiyot", code=ExamSection.LANGUAGE, order=1)
    passages = {
        row["identifier"]: ReadingPassage.objects.create(
            test=test,
            section=section,
            title=str(row.get("title") or row["identifier"])[:255],
            content=str(row.get("text") or ""),
            source=package.attribution,
            order=idx,
            stimulus_ref=row["identifier"],
        )
        for idx, row in enumerate(payload["passages"], start=1)
    }

    groups: dict[tuple[str | None, int], QuestionGroup] = {}
    field_index = 0
    for row in sorted(payload["questions"], key=lambda item: int(item["number"])):
        num = int(row["number"])
        passage = passages.get(row.get("passage"))
        group_key = (row.get("passage"), next(v for v in (17, 22, 27, 32, 35, 39, 44) if num <= v))
        if group_key not in groups:
            part = ExamPart.objects.create(section=section, number=str(len(groups) + 1), order=len(groups) + 1)
            groups[group_key] = QuestionGroup.objects.create(part=part, passage=passage)
        options = list(row.get("options") or [])
        subparts = list(row.get("subparts") or [])
        answers = list(row.get("answers") or ([[]] * (2 if num >= 40 else 1)))
        topic = str(row.get("topic") or "aralash")[:120]

        for sub_idx, accepted in enumerate(answers):
            field_index += 1
            suffix = "ab"[sub_idx] if subparts else ""
            label = f"{num}{suffix}"
            text = "\n".join((row["text"], f"{suffix}) {subparts[sub_idx]}")) if suffix else row["text"]
            q_cfg = {
                "number": num,
                "rash_label": label,
                "rash_revision": package.revision,
                "source_page": int(row.get("page") or 1),
                "rash_fragment": str(row.get("fragment") or ""),
                "topic": topic,
            }
            for extra_key in ("extraction_status", "answer_status", "rich_content", "editorial_notes"):
                if extra_key in row:
                    q_cfg[extra_key] = row[extra_key]
            question = Question.objects.create(
                test=test,
                section=section,
                group=groups[group_key],
                reading_passage=passage,
                position=field_index,
                text=text,
                explanation=str(row.get("explanation") or ""),
                skill_tags=[topic],
                question_type=Question.QuestionType.SINGLE_CHOICE if options else Question.QuestionType.TEXT_MATCH,
                correct_text="" if options else "|".join(str(a).strip() for a in accepted),
                config=q_cfg,
            )
            if options:
                Choice.objects.bulk_create([
                    Choice(
                        question=question,
                        text=choice,
                        position=opt_idx + 1,
                        is_correct=bool(accepted) and str(accepted[0]).strip().upper() == "ABCDEF"[opt_idx],
                    )
                    for opt_idx, choice in enumerate(options)
                ])

    if is_full:
        writing = ExamSection.objects.create(test=test, name="Esse", code=ExamSection.WRITING, order=2)
        part = ExamPart.objects.create(section=writing, number="1", order=1)
        group = QuestionGroup.objects.create(part=part)
        Question.objects.create(
            test=test,
            section=writing,
            group=group,
            position=field_index + 1,
            text=essay.description,
            question_type=Question.QuestionType.WRITTEN,
            points=24,
            config={"number": 45, "rash_label": "45", "rash_revision": package.revision, "rubric_version": RUBRIC_VERSION},
        )

    record = RashImportRecord.objects.create(
        actor=actor,
        source_format=source_format,
        filename=filename[:255],
        source_digest=validation["source_digest"],
        manifest_digest=digest,
        mode=mode,
        dry_run=False,
        status=RashImportRecord.Status.IMPORTED,
        package=package,
        summary=validation["summary"],
        issues=validation["editorial_issues"],
    )

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=package.pk,
        action="rash.universal_import",
        reason=f"Imported RASH draft {identifier} ({mode}, {package.revision})",
        details={"import_record_id": record.pk, "test_id": test.pk, "source_format": source_format},
    )

    return {
        "dry_run": False,
        "created": True,
        "reused": False,
        "test_id": test.pk,
        "package_id": package.pk,
        "import_record_id": record.pk,
        "validation": validation,
    }


@transaction.atomic
def rollback_universal_rash_import(record_id: int, actor, *, reason: str = "") -> dict[str, Any]:
    """Safely roll back an unreleased imported RASH draft with zero attempts or assignments."""
    record = RashImportRecord.objects.select_for_update(of=("self",)).select_related("package", "package__test").get(pk=record_id)
    if record.status != RashImportRecord.Status.IMPORTED or record.package is None:
        raise UniversalImportError("not_rollbackable", "Faqat import qilingan qoralama paketni bekor qilish mumkin.")
    package = RashExamPackage.objects.select_for_update().get(pk=record.package_id)
    test = Test.objects.select_for_update().get(pk=package.test_id)
    from apps.courses.models import Homework

    if (
        package.published_at is not None
        or test.status != Test.Status.DRAFT
        or TestAttempt.objects.filter(test=test, is_preview=False).exists()
        or Homework.objects.filter(test=test).exists()
    ):
        raise UniversalImportError(
            "rollback_blocked",
            "Nashr qilingan, biriktirilgan yoki urinishlari mavjud paketni orqaga qaytarib bo'lmaydi.",
        )

    now = timezone.now()
    package.superseded_at = now
    package.save(update_fields=["superseded_at"])
    test.status = Test.Status.ARCHIVED
    test.is_active = False
    test.save(update_fields=["status", "is_active"])
    record.status = RashImportRecord.Status.ROLLED_BACK
    record.rolled_back_at = now
    record.save(update_fields=["status", "rolled_back_at"])

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=package.pk,
        action="rash.import_rolled_back",
        reason=(reason or f"Rolled back unreleased import record #{record.pk}")[:500],
        details={"import_record_id": record.pk, "test_id": test.pk},
    )
    return {"rolled_back": True, "import_record_id": record.pk, "package_id": package.pk, "test_id": test.pk}


def export_rash_manifest(test: Test) -> dict[str, Any]:
    """Export a RASH examination into the versioned rash-manifest-1.0 JSON format."""
    pkg = getattr(test, "rash_package", None)
    passages = [
        {
            "identifier": p.stimulus_ref or f"text-{p.order or p.pk}",
            "title": p.title,
            "text": p.content,
        }
        for p in test.passages.order_by("order", "pk")
    ]
    passage_ref_by_id = {p.pk: (p.stimulus_ref or f"text-{p.order or p.pk}") for p in test.passages.all()}

    grouped: dict[int, list[Question]] = {}
    for q in test.questions.exclude(question_type=Question.QuestionType.WRITTEN).prefetch_related("choices").order_by("position", "pk"):
        num = int((q.config or {}).get("number") or q.position)
        grouped.setdefault(num, []).append(q)

    questions_out = []
    for num in sorted(grouped):
        rows = grouped[num]
        first = rows[0]
        cfg = first.config or {}
        choices = list(first.choices.order_by("position", "pk"))
        options = [c.text for c in choices]
        subparts: list[str] = []
        answers: list[list[str]] = []

        if len(rows) == 2:
            base_text = first.text.split("\na) ", 1)[0]
            for idx, sub_q in enumerate(rows):
                marker = f"\n{'ab'[idx]}) "
                sub_text = sub_q.text.split(marker, 1)[1] if marker in sub_q.text else sub_q.text
                subparts.append(sub_text)
                answers.append([a.strip() for a in (sub_q.correct_text or "").split("|") if a.strip()])
        else:
            base_text = first.text
            if choices:
                correct_letters = ["ABCDEF"[i] for i, c in enumerate(choices) if c.is_correct and i < 6]
                answers.append(correct_letters[:1])
            else:
                answers.append([a.strip() for a in (first.correct_text or "").split("|") if a.strip()])

        item: dict[str, Any] = {
            "number": num,
            "page": int(cfg.get("source_page") or 1),
            "text": base_text,
            "topic": str(cfg.get("topic") or "aralash"),
            "options": options,
            "answers": answers,
            "explanation": first.explanation or "",
        }
        if subparts:
            item["subparts"] = subparts
        if first.reading_passage_id and first.reading_passage_id in passage_ref_by_id:
            item["passage"] = passage_ref_by_id[first.reading_passage_id]
        if cfg.get("rash_fragment"):
            item["fragment"] = str(cfg["rash_fragment"])
        if cfg.get("rich_content"):
            item["rich_content"] = cfg["rich_content"]
        questions_out.append(item)

    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "identifier": pkg.identifier if pkg else f"rash-{test.pk}",
        "mode": pkg.mode if pkg else RashExamPackage.Mode.PRACTICE,
        "revision": pkg.revision if pkg else "v1",
        "source_sha256": pkg.source_digest if pkg else "",
        "source_pages": max((q["page"] for q in questions_out), default=1),
        "attribution": pkg.attribution if pkg else "GRANDEC Teacher Authoring",
        "title": test.title,
        "time_limit_minutes": test.time_limit_minutes,
        "editorial_issues": list(pkg.editorial_issues or []) if pkg else [],
        "rights_confirmed": bool(pkg.distribution_confirmed) if pkg else True,
        "classroom_rights_confirmed": bool(pkg.classroom_distribution_confirmed) if pkg else False,
        "review_confirmed": bool(pkg.review_confirmed) if pkg else True,
        "essay_title": pkg.essay_topic.title if pkg and pkg.essay_topic_id else f"{test.title} — Esse",
        "essay_prompt": pkg.essay_topic.description if pkg and pkg.essay_topic_id else "",
        "passages": passages,
        "questions": questions_out,
    }
