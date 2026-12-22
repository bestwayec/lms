"""Universal Import 3.0 — Canonical ingestion, mode validation, key reconciliation & review handoff.

Unifies shared primitives across Universal Import 2.1, Intelligent Converter 4.0,
Smart RASH Builder import, and Teacher Studio Smart Import without weakening any
existing security caps or schema guarantees.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.essays import ocr
from apps.tests.import_extract import (
    MAX_PDF_PAGES,
    MAX_UPLOAD_BYTES as STUDIO_MAX_UPLOAD_BYTES,
    ImportError_,
    _csv_rows,
    decode_text,
    extract,
    sniff,
)
from apps.tests.models import ConversionJob, Test
from apps.tests.studio_parser import (
    KEY_NUMBERS_RE,
    KEY_PAIR_RE,
    apply_answer_key,
    latin_answer,
)

PROCESSING_MODES = ("quick", "ocr", "vision", "auto")
MAX_CONVERTER_UPLOAD_BYTES = 15 * 1024 * 1024
MAX_RASH_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_KEY_BYTES = 2 * 1024 * 1024
MAX_SCANNED_PAGES = 8
MAX_SOURCES = 6
MAX_REVIEW_BYTES = 1024 * 1024

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
DOCUMENT_EXTENSIONS = frozenset({".pdf", ".docx", ".pptx", ".txt", ".csv", ".tsv", ".xlsx", ".json"})
KEY_FILE_EXTENSIONS = frozenset({".txt", ".pdf", ".docx", ".csv", ".tsv", ".xlsx", ".json"})

_TABULAR_WHITESPACE_PAIR_RE = re.compile(
    r"^\s*(\d{1,3}[abAB]?)\s+([A-Ha-hА-Жа-ж](?:\s*,\s*[A-Ha-hА-Жа-ж])*|\S+)\s*$"
)
# Boundary-aware splitter: never splits commas/semicolons inside punctuation keys like 37-:":-:,-:".
_KEY_BOUNDARY_SPLIT_RE = re.compile(
    r"(?:,\s*|\s*;\s*|\n+|\s+)(?=\d{1,3}[abAB]?\s*(?:[-–—:=)]|\.(?!\d)))"
)
_SINGLE_KEY_PAIR_RE = re.compile(
    r"^\s*(\d{1,3}[abAB]?)\s*(?:[-–—:=)]|\.(?!\d))\s*(.+?)\s*$"
)
_COMPACT_KEY_LINE_RE = re.compile(
    r"^\s*(?:[A-F]{3,}(?:\s+[A-F]{3,})*|[А-Ж]{3,}(?:\s+[А-Ж]{3,})*|[a-f]{8,})\s*$"
)
_WORD_CHAR_RE = re.compile(r"[A-Za-z0-9\u0400-\u04FF]")


def ocr_languages_for_subject(subject: str | None) -> tuple[str, ...]:
    subj = (subject or "uzbek").strip().lower()
    if subj == "english":
        return ("en", "uz-Latn")
    return (*ocr.DEFAULT_LANGUAGES, "en")


def validate_mode_for_sources(
    mode: str,
    filenames: list[str],
    *,
    has_text: bool = False,
    key_filename: str = "",
) -> None:
    """Fail loudly before enqueuing or consuming quota on incompatible mode/file pairings."""
    if not isinstance(mode, str) or mode not in PROCESSING_MODES:
        raise ImportError_("invalid_mode")
    if key_filename and Path(key_filename).suffix.lower() not in KEY_FILE_EXTENSIONS:
        raise ImportError_("unsupported_key_format")
    suffixes = [Path(name).suffix.lower() for name in filenames if name]
    if any(suf not in (*DOCUMENT_EXTENSIONS, *IMAGE_EXTENSIONS) for suf in suffixes):
        raise ImportError_("unsupported_format")
    if mode == "quick" and any(suf in IMAGE_EXTENSIONS for suf in suffixes):
        raise ImportError_("mode_requires_text")
    if mode in ("ocr", "vision"):
        if has_text and not suffixes:
            raise ImportError_("mode_requires_scan")
        if any(suf not in (*IMAGE_EXTENSIONS, ".pdf") for suf in suffixes):
            raise ImportError_("mode_requires_scan")


def _detect_russian_order(values: list[str]) -> bool:
    return any(
        any(ch in "БГДЖбгдж" for ch in str(v or ""))
        for v in values
    )


def _norm_key_value(raw: str, russian_order: bool) -> str:
    cleaned = str(raw or "").strip()
    if not cleaned:
        return ""
    # Strip trailing list delimiters only on alphanumeric values, preserving literal punctuation keys like :":-:,-:".
    if _WORD_CHAR_RE.search(cleaned):
        cleaned = cleaned.rstrip(",;").strip()
    if not cleaned:
        return ""
    if "," in cleaned and all(
        len(part.strip().strip(".)")) == 1 and _WORD_CHAR_RE.fullmatch(part.strip().strip(".)"))
        for part in cleaned.split(",")
        if part.strip()
    ):
        parts = [latin_answer(part.strip(), russian_order) for part in cleaned.split(",") if part.strip()]
        return ",".join(parts)
    return latin_answer(cleaned, russian_order)


def _extract_pairs_from_key_line(line: str) -> list[tuple[str, str]]:
    """Extract (label, raw_value) pairs from one key line using boundary-aware splitting."""
    stripped = line.strip()
    if not stripped:
        return []
    if _COMPACT_KEY_LINE_RE.match(stripped):
        letters = re.sub(r"\s+", "", stripped)
        return [(str(idx), ch.upper()) for idx, ch in enumerate(letters, start=1)]

    chunks = [c.strip() for c in _KEY_BOUNDARY_SPLIT_RE.split(stripped) if c.strip()]
    out: list[tuple[str, str]] = []
    for idx, chunk in enumerate(chunks):
        if idx == 0 and _COMPACT_KEY_LINE_RE.match(chunk):
            letters = re.sub(r"\s+", "", chunk)
            out.extend((str(i), ch.upper()) for i, ch in enumerate(letters, start=1))
            continue
        m = _SINGLE_KEY_PAIR_RE.match(chunk)
        if m:
            val = m.group(2).strip()
            if _WORD_CHAR_RE.search(val):
                val = val.rstrip(",;").strip()
            if val:
                out.append((m.group(1).lower(), val))
    if out:
        return out

    for m in KEY_PAIR_RE.finditer(stripped):
        val = m.group(2).strip()
        if val:
            out.append((m.group(1).lower(), val))
    if out:
        return out

    ws = _TABULAR_WHITESPACE_PAIR_RE.match(stripped)
    if ws:
        return [(ws.group(1).lower(), ws.group(2).strip())]
    return []


def parse_unified_answer_key(data: bytes, filename: str = "") -> dict[str, Any]:
    """Parse separate answer-key files (.txt, .pdf, .docx, .csv, .tsv, .xlsx, .json).

    Never guesses missing entries and never silently overwrites conflicting
    values for the same question label.
    """
    if not data:
        raise ImportError_("empty_answer_key")
    if len(data) > MAX_KEY_BYTES:
        raise ImportError_("file_too_large", limit_mb=MAX_KEY_BYTES // (1024 * 1024))

    ext = Path(filename).suffix.lower() if filename else ".txt"
    if ext and ext not in KEY_FILE_EXTENSIONS:
        raise ImportError_("unsupported_key_format")

    raw_pairs: list[tuple[str, str]] = []
    if ext == ".json" or (ext == "" and data.lstrip().startswith(b"{")):
        try:
            parsed = json.loads(decode_text(data))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ImportError_("invalid_key_json") from exc
        if not isinstance(parsed, dict):
            raise ImportError_("invalid_key_json")
        src = parsed.get("answers") if isinstance(parsed.get("answers"), dict) else parsed
        for k, v in src.items():
            label = str(k).strip().lower()
            if not re.fullmatch(r"\d{1,3}[ab]?", label):
                continue
            if isinstance(v, list):
                joined = "|".join(str(x).strip() for x in v if str(x).strip())
            elif v is not None:
                joined = str(v).strip()
            else:
                joined = ""
            if joined:
                raw_pairs.append((label, joined))
    else:
        if ext in {".csv", ".tsv"}:
            sniff(data, filename, max_bytes=MAX_KEY_BYTES)
            for row in _csv_rows(decode_text(data)):
                if len(row) < 2:
                    continue
                label = row[0].strip().lower()
                val = row[1].strip()
                if re.fullmatch(r"\d{1,3}[ab]?", label) and val:
                    raw_pairs.append((label, val))
        if not raw_pairs:
            source = extract(data, filename or "key.txt", max_bytes=MAX_KEY_BYTES)
            if any(w.get("code") == "xlsx_first_sheet_only" for w in source.warnings):
                raise ImportError_("key_multiple_sheets")
            if source.rows is not None:
                for row in source.rows:
                    if len(row) < 2:
                        continue
                    label = row[0].strip().lower()
                    val = row[1].strip()
                    if re.fullmatch(r"\d{1,3}[ab]?", label) and val:
                        raw_pairs.append((label, val))
            else:
                lines = source.text.splitlines()
                skip: set[int] = set()
                for idx, raw_line in enumerate(lines):
                    if idx in skip:
                        continue
                    line = raw_line.strip()
                    if not line:
                        continue
                    if KEY_NUMBERS_RE.match(line) and idx + 1 < len(lines):
                        nums = line.split()
                        ans_tokens = lines[idx + 1].split()
                        if len(nums) == len(ans_tokens):
                            for num, ans in zip(nums, ans_tokens, strict=True):
                                raw_pairs.append((num.lower(), ans.strip()))
                            skip.add(idx + 1)
                            continue
                    raw_pairs.extend(_extract_pairs_from_key_line(line))

    if not raw_pairs:
        raise ImportError_("empty_answer_key")

    russian_order = _detect_russian_order([val for _lbl, val in raw_pairs])
    answers: dict[str, str] = {}
    multi_answers: dict[str, list[str]] = {}
    conflicts: set[str] = set()
    duplicates: set[str] = set()

    for label, raw_val in raw_pairs:
        vals = [_norm_key_value(p, russian_order) for p in raw_val.split("|") if p.strip()]
        vals = [v for v in vals if v]
        if not vals:
            continue
        joined = "|".join(vals)
        if label in answers:
            duplicates.add(label)
            if answers[label].casefold() != joined.casefold():
                conflicts.add(label)
        else:
            answers[label] = joined
            multi_answers[label] = vals

    int_answers: dict[int, str] = {}
    int_conflicts: set[int] = set()
    int_duplicates: set[int] = set()
    multipart_answers: dict[int, tuple[str, str]] = {}
    multipart_conflicts: set[int] = set()
    for label, val in answers.items():
        if label.isdigit():
            num = int(label)
            int_answers[num] = val
            if label in conflicts:
                int_conflicts.add(num)
            if label in duplicates:
                int_duplicates.add(num)
        else:
            m_sub = re.fullmatch(r"(\d{1,3})([ab])", label)
            if m_sub:
                num = int(m_sub.group(1))
                part = m_sub.group(2)
                cur_a, cur_b = multipart_answers.get(num, ("", ""))
                multipart_answers[num] = (val, cur_b) if part == "a" else (cur_a, val)
                if label in conflicts:
                    multipart_conflicts.add(num)

    return {
        "answers": answers,
        "multi_answers": multi_answers,
        "int_answers": int_answers,
        "multipart_answers": multipart_answers,
        "russian_order": russian_order,
        "conflicts": conflicts,
        "duplicates": duplicates,
        "int_conflicts": int_conflicts | multipart_conflicts,
        "int_duplicates": int_duplicates,
    }


def reconcile_source_blocks(
    blocks: list[dict[str, Any]],
    *,
    key_info: dict[str, Any] | None = None,
    warnings: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Apply cross-source duplicate detection & separate answer-key reconciliation."""
    out_warnings = list(warnings or [])
    questions = [q for block in blocks for q in block.get("questions", [])]
    numbers = Counter(q.get("number") for q in questions if q.get("number") is not None)
    seen_dup_nums = {w.get("number") for w in out_warnings if w.get("code") == "duplicate_number"}
    for number, count in sorted(numbers.items()):
        if count > 1 and number not in seen_dup_nums:
            out_warnings.append({"code": "duplicate_number", "number": number})

    seen_texts: set[str] = set()
    seen_dup_text_nums = {w.get("number") for w in out_warnings if w.get("code") == "duplicate_question_text"}
    for q in questions:
        norm_text = " ".join(str(q.get("text") or "").casefold().split())
        if norm_text:
            if norm_text in seen_texts and q.get("number") not in seen_dup_text_nums:
                out_warnings.append({"code": "duplicate_question_text", "number": q.get("number")})
                seen_dup_text_nums.add(q.get("number"))
            seen_texts.add(norm_text)

    if key_info is not None:
        answers: dict[int, str] = dict(key_info.get("int_answers") or {})
        mp_answers: dict[int, tuple[str, str]] = dict(key_info.get("multipart_answers") or {})
        if not mp_answers and isinstance(key_info.get("answers"), dict):
            for lbl, val in key_info["answers"].items():
                m_sub = re.fullmatch(r"(\d{1,3})([ab])", str(lbl).strip().lower())
                if m_sub:
                    num = int(m_sub.group(1))
                    cur_a, cur_b = mp_answers.get(num, ("", ""))
                    mp_answers[num] = (str(val), cur_b) if m_sub.group(2) == "a" else (cur_a, str(val))
        conflicts: set[int] = set(key_info.get("int_conflicts") or set())
        duplicates: set[int] = set(key_info.get("int_duplicates") or set())
        russian_order = bool(key_info.get("russian_order", False))
        ambiguous = {num for num in (set(answers) | set(mp_answers)) if numbers[num] > 1}
        out_warnings.extend({"code": "duplicate_key", "number": n} for n in sorted(duplicates))
        out_warnings.extend({"code": "ambiguous_key", "number": n} for n in sorted(ambiguous))
        safe = {num: val for num, val in answers.items() if num not in (conflicts | ambiguous)}
        safe_mp = {num: pair for num, pair in mp_answers.items() if num not in (conflicts | ambiguous)}
        for q in questions:
            if q.get("number") in conflicts:
                q["answer"] = ""
                if "answers" in q:
                    q["answers"] = ["", ""]
                q["conflicting_answer"] = True
        unmatched = apply_answer_key(blocks, safe, russian_order=russian_order, multipart_keys=safe_mp)
        out_warnings.extend({"code": "key_unmatched", "number": n} for n in unmatched)
        for q in questions:
            if q.pop("conflicting_answer", False):
                out_warnings.append({"code": "conflicting_answer", "number": q.get("number")})

    return out_warnings


def build_page_metadata_entry(
    page: int,
    *,
    ocr_used: bool,
    status: str,
    mode: str,
    provider: str = "",
    chars: int = 0,
    elapsed_ms: int = 0,
    error_code: str = "",
    retries: int = 0,
) -> dict[str, Any]:
    return {
        "page": int(page),
        "ocr": bool(ocr_used),
        "status": status,
        "mode": mode,
        "provider": provider,
        "chars": int(chars),
        "elapsed_ms": int(elapsed_ms),
        "error_code": error_code,
        "retries": int(retries),
    }


def job_requires_ocr_review(job: ConversionJob) -> bool:
    if job.mode in ("ocr", "vision"):
        return True
    output = job.output if isinstance(job.output, dict) else {}
    if output.get("ocr_used") or output.get("ai_used") or output.get("review_required"):
        return True
    for w in output.get("warnings") or []:
        if isinstance(w, dict) and w.get("code") in ("ocr_review", "scanned_pages_skipped", "conflicting_answer"):
            return True
    return False


@transaction.atomic
def handoff_conversion_job_to_studio(
    teacher,
    job: ConversionJob,
    *,
    title: str = "",
    subject: str = "",
    time_limit_minutes: int = 60,
    assessment_category: str | None = None,
    review_confirmed: bool = False,
    create_new: bool = False,
) -> dict[str, Any]:
    """Promote a reviewed ConversionJob draft into a Teacher Studio DRAFT Test (never auto-published)."""
    from apps.tests import studio_service as svc

    locked = ConversionJob.objects.select_for_update().get(pk=job.pk)
    if locked.owner_id != teacher.pk:
        raise svc.StudioError("not_found")
    if locked.status != ConversionJob.Status.COMPLETE:
        raise svc.StudioConflict("conversion_not_complete")

    draft = dict(locked.review_draft or {})
    output = dict(locked.output or {})
    blocks = draft.get("blocks") or output.get("blocks")
    if not isinstance(blocks, list) or not blocks:
        raise svc.StudioError("no_questions_found")

    is_confirmed = bool(review_confirmed or draft.get("review_confirmed"))
    if job_requires_ocr_review(locked) and not is_confirmed:
        raise svc.StudioError("review_confirmation_required")

    existing_test_id = draft.get("studio_test_id")
    if existing_test_id and not create_new:
        existing_test = Test.objects.filter(
            pk=existing_test_id,
            created_by=teacher,
            status=Test.Status.DRAFT,
        ).first()
        if existing_test is not None:
            return {
                "created": False,
                "reused": True,
                "test_id": existing_test.pk,
                "status": existing_test.status,
                "conversion_job_id": locked.pk,
                "review_confirmed": is_confirmed,
            }

    resolved_subject = (subject or locked.subject or output.get("subject") or "uzbek").strip().lower()
    if resolved_subject not in svc.STUDIO_SUBJECTS:
        resolved_subject = "uzbek"
    resolved_title = (title or output.get("test_title") or output.get("title") or "Konvertatsiya testi").strip()[:255]

    test = svc.save_test(
        teacher,
        {
            "title": resolved_title,
            "subject": resolved_subject,
            "time_limit_minutes": time_limit_minutes,
            "assessment_category": assessment_category or Test.AssessmentCategory.CLASSROOM_QUIZ,
            "blocks": blocks,
        },
    )

    if is_confirmed:
        draft["review_confirmed"] = True
        draft["reviewed_at"] = draft.get("reviewed_at") or timezone.now().isoformat()
    draft["studio_test_id"] = test.pk
    locked.review_draft = draft
    locked.save(update_fields=["review_draft"])

    return {
        "created": True,
        "reused": False,
        "test_id": test.pk,
        "status": test.status,
        "conversion_job_id": locked.pk,
        "review_confirmed": is_confirmed,
    }


__all__ = [
    "DOCUMENT_EXTENSIONS",
    "IMAGE_EXTENSIONS",
    "KEY_FILE_EXTENSIONS",
    "MAX_CONVERTER_UPLOAD_BYTES",
    "MAX_KEY_BYTES",
    "MAX_PDF_PAGES",
    "MAX_RASH_UPLOAD_BYTES",
    "MAX_REVIEW_BYTES",
    "MAX_SCANNED_PAGES",
    "MAX_SOURCES",
    "PROCESSING_MODES",
    "STUDIO_MAX_UPLOAD_BYTES",
    "build_page_metadata_entry",
    "handoff_conversion_job_to_studio",
    "job_requires_ocr_review",
    "ocr_languages_for_subject",
    "parse_unified_answer_key",
    "reconcile_source_blocks",
    "validate_mode_for_sources",
]
