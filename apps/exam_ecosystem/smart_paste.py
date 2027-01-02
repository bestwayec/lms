"""GRANDEC Smart Paste 2.0 — Tolerant Zero-Eval JSON Parser, Pre-Flight Validator,
Idempotent Atomic Publisher, Round-Trip Exporter & Subject Templates.

Strictly uses ``json.loads`` and AST-whitelisted ``grading_ast.safe_eval_math``.
NEVER invokes ``eval``, ``exec``, ``compile``, or SymPy parsers.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent
from apps.courses.models import Course, StudentGroup
from apps.tests.group_rasch_service import can_manage_group
from apps.tests.models import (
    Choice,
    ExamSection,
    MatchingOption,
    MatchingPair,
    MatchingPrompt,
    Question,
    ReadingPassage,
    Test,
)
from apps.tests.scoring import parse_matching_matrix
from apps.tests.studio_service import owns_test

from .grading_ast import (
    canonicalize_chemistry_text,
    canonicalize_uzbek_text,
    safe_eval_math,
)
from .i18n import eco_msg, resolve_lang
from .live_pin import create_live_session
from .mastery import CURRICULUM_TOPICS, get_subject_topic_catalog, normalize_topic_slug
from .profiles import (
    DEFAULTS_BY_CODE,
    get_subject_profile_dict,
    legacy_subject_for,
    normalize_subject_code,
)
from .time_control import DEFAULT_RASCH_DURATION, validate_duration_minutes

SCHEMA_VERSION = "grandec.exam.v2"
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_QUESTIONS = 200
IDEMPOTENCY_CACHE_TTL = 60 * 60 * 24  # 24 hours
OPTION_KEYS = ("A", "B", "C", "D", "E", "F", "G", "H")

# Strict dangerous HTML / JS injection sanitizer (preserves <, >, <=, >=, H₂SO₄, LaTeX $...$)
_DANGEROUS_TAG_BLOCK_RE = re.compile(
    r"<\s*(script|style|iframe|object|embed|svg|form)\b[^>]*>.*?<\s*/\s*\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_DANGEROUS_SINGLE_TAG_RE = re.compile(
    r"<\s*/?\s*(script|style|iframe|object|embed|svg|form|input|link|meta|base)\b[^>]*>",
    re.IGNORECASE,
)
_EVENT_HANDLER_RE = re.compile(
    r"""\bon[a-z]{2,20}\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""",
    re.IGNORECASE,
)
_JS_PROTOCOL_RE = re.compile(r"javascript\s*:", re.IGNORECASE)

# Explicit code-injection detector for answer keys (defense-in-depth before AST check)
_UNSAFE_KEY_RE = re.compile(
    r"(?:__import__|__class__|__subclasses__|__builtins__|__globals__|__dict__"
    r"|\beval\s*\(|\bexec\s*\(|\bcompile\s*\(|\bopen\s*\(|\bgetattr\s*\("
    r"|\bsetattr\s*\(|\bdelattr\s*\(|\bglobals\s*\(|\blocals\s*\("
    r"|\bsubprocess\b|\bos\s*\.\s*system|\blambda\b|;)",
    re.IGNORECASE,
)

# Numeric / mathematical expression detector
_MATH_EXPR_SIGNAL_RE = re.compile(r"[\d]|sqrt|\bpi\b", re.IGNORECASE)
_MATH_OPERATOR_RE = re.compile(r"(?:\*\*|[+\-*/÷×^()]|\bsqrt\b)")
_NON_MATH_ALPHA_RE = re.compile(r"[a-zA-Z\u0400-\u04FF]+")

_FENCE_RE = re.compile(r"```(?:json|jsonc|javascript|js)?\s*\n?(.*?)```", re.IGNORECASE | re.DOTALL)
_OPTION_PREFIX_RE = re.compile(r"^\s*([A-Ha-h])\s*[)\].:\-]\s*(.+)$", re.DOTALL)

_TYPE_ALIASES: dict[str, str] = {
    "single_choice": "single_choice",
    "single": "single_choice",
    "mcq": "single_choice",
    "multiple_choice": "single_choice",
    "y1": "single_choice",
    "y-1": "single_choice",
    "closed": "single_choice",
    "test": "single_choice",
    "true_false_not_given": "single_choice",
    "matching": "matching",
    "matching_matrix": "matching",
    "y2": "matching",
    "y-2": "matching",
    "matrix": "matching",
    "moslashtirish": "matching",
    "heading_matching": "matching",
    "open_dual": "open_dual",
    "o1_dual": "open_dual",
    "dual_open": "open_dual",
    "dual_open_calc": "open_dual",
    "ab": "open_dual",
    "dual": "open_dual",
    "multipart": "open_dual",
    "open_ab": "open_dual",
    "open_short": "open_short",
    "o1": "open_short",
    "o-1": "open_short",
    "short_answer": "open_short",
    "short": "open_short",
    "open": "open_short",
    "text": "open_short",
    "text_match": "open_short",
    "gap_fill": "open_short",
    "inline_gap_fill": "open_short",
    "open_multistep": "open_multistep",
    "o2": "open_multistep",
    "o-2": "open_multistep",
    "multistep": "open_multistep",
    "calculation": "open_multistep",
    "essay": "essay",
    "written": "essay",
    "esse": "essay",
    "writing": "essay",
}

_EXAM_TYPE_TO_MODEL: dict[str, str] = {
    "milliy_sertifikat": Test.ExamType.NATIONAL_CERT,
    "national_cert": Test.ExamType.NATIONAL_CERT,
    "bmb": Test.ExamType.NATIONAL_CERT,
    "dtm": Test.ExamType.GENERAL,
    "attestatsiya": Test.ExamType.GENERAL,
    "general": Test.ExamType.GENERAL,
    "topic_practice": Test.ExamType.TOPIC_PRACTICE,
    "topic_test": Test.ExamType.TOPIC_PRACTICE,
    "mavzuli": Test.ExamType.TOPIC_PRACTICE,
    "ielts": Test.ExamType.IELTS_ACADEMIC,
    "ielts_academic": Test.ExamType.IELTS_ACADEMIC,
    "ielts_general": Test.ExamType.IELTS_GENERAL,
    "multilevel": Test.ExamType.CEFR_MULTILEVEL,
    "cefr_multilevel": Test.ExamType.CEFR_MULTILEVEL,
}

_MODEL_TO_EXAM_TYPE: dict[str, str] = {
    Test.ExamType.NATIONAL_CERT: "milliy_sertifikat",
    Test.ExamType.GENERAL: "dtm",
    Test.ExamType.TOPIC_PRACTICE: "topic_practice",
    Test.ExamType.IELTS_ACADEMIC: "ielts",
    Test.ExamType.IELTS_GENERAL: "ielts",
    Test.ExamType.CEFR_MULTILEVEL: "multilevel",
}


class SmartPasteError(Exception):
    """Structured error raised by Smart Paste parser / validator / publisher."""

    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        http_status: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message or code)
        self.code = code
        self.message = message or code
        self.http_status = http_status
        self.details = details or {}


def can_use_smart_paste(user: Any) -> bool:
    """Teachers and Platform Admins / Superadmins only (Students -> 403)."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False) or is_platform_admin(user):
        return True
    return getattr(user, "role", "") in ("teacher", "admin", "center_admin")


def sanitize_safe_text(value: Any, *, max_len: int = 8000) -> str:
    """Strip dangerous HTML/script tags & event handlers while preserving math/chem symbols."""
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    text = _DANGEROUS_TAG_BLOCK_RE.sub("", text)
    text = _DANGEROUS_SINGLE_TAG_RE.sub("", text)
    text = _EVENT_HANDLER_RE.sub("", text)
    text = _JS_PROTOCOL_RE.sub("", text)
    return text.strip()[:max_len]


def _extract_balanced_json_block(text: str) -> str | None:
    """Find the first balanced top-level `{...}` or `[...]` JSON block respecting strings."""
    start = -1
    open_ch = ""
    close_ch = ""
    for i, ch in enumerate(text):
        if ch == "{":
            start, open_ch, close_ch = i, "{", "}"
            break
        if ch == "[":
            start, open_ch, close_ch = i, "[", "]"
            break
    if start < 0:
        return None

    depth = 0
    in_str = False
    escaped = False
    for j in range(start, len(text)):
        ch = text[j]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start : j + 1]
    return text[start:]


def _remove_trailing_commas(text: str) -> tuple[str, bool]:
    """String-aware removal of trailing commas before `}` or `]`."""
    out: list[str] = []
    in_str = False
    escaped = False
    changed = False
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if in_str:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == ",":
            k = i + 1
            while k < n and text[k] in " \t\r\n":
                k += 1
            if k < n and text[k] in "}]":
                changed = True
                i += 1
                continue
        out.append(ch)
        i += 1
    return "".join(out), changed


def _syntax_error_message(exc: json.JSONDecodeError, lang: str) -> str:
    return eco_msg(
        "SP_JSON_SYNTAX_ERROR",
        lang,
        line=exc.lineno,
        col=exc.colno,
        msg=exc.msg,
    )


def parse_smart_paste_payload(
    raw_input: str | bytes | dict[str, Any] | list[Any],
    *,
    lang: str = "uz",
) -> tuple[Any, list[str]]:
    """Safe, tolerant, zero-eval JSON parser with BOM, fence, commentary & comma repair.

    Returns ``(parsed_python_obj, repairs_applied)``.
    """
    safe_lang = resolve_lang(explicit=lang)
    repairs: list[str] = []

    if isinstance(raw_input, (dict, list)):
        encoded = json.dumps(raw_input, ensure_ascii=False).encode("utf-8")
        if len(encoded) > MAX_PAYLOAD_BYTES:
            raise SmartPasteError(
                "PAYLOAD_TOO_LARGE",
                eco_msg("SP_PAYLOAD_TOO_LARGE", safe_lang),
                http_status=400,
            )
        return raw_input, repairs

    if isinstance(raw_input, bytes):
        if len(raw_input) > MAX_PAYLOAD_BYTES:
            raise SmartPasteError(
                "PAYLOAD_TOO_LARGE",
                eco_msg("SP_PAYLOAD_TOO_LARGE", safe_lang),
                http_status=400,
            )
        text = raw_input.decode("utf-8", errors="replace")
    else:
        text = str(raw_input or "")
        if len(text.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise SmartPasteError(
                "PAYLOAD_TOO_LARGE",
                eco_msg("SP_PAYLOAD_TOO_LARGE", safe_lang),
                http_status=400,
            )

    if not text.strip():
        raise SmartPasteError(
            "EMPTY_PAYLOAD",
            eco_msg("SP_EMPTY_PAYLOAD", safe_lang),
            http_status=400,
        )

    # 1. Strip UTF-8 BOM & zero-width marks
    if text.startswith("\ufeff") or "\u200b" in text:
        text = text.lstrip("\ufeff").replace("\u200b", "")
        repairs.append("stripped_bom")

    text = text.strip()

    # 2. Extract JSON inside ```json ... ``` markdown fences
    fence_match = _FENCE_RE.search(text)
    if fence_match:
        text = fence_match.group(1).strip()
        repairs.append("extracted_markdown_fence")

    # 3. Strip surrounding LLM commentary outside outermost {...} or [...]
    if text and text[0] not in "{[":
        extracted = _extract_balanced_json_block(text)
        if extracted:
            text = extracted.strip()
            repairs.append("stripped_commentary")
    elif text and text[0] in "{[":
        extracted = _extract_balanced_json_block(text)
        if extracted and len(extracted) < len(text):
            text = extracted.strip()
            repairs.append("stripped_commentary")

    # 4. Remove safe trailing commas before } or ]
    cleaned, removed_commas = _remove_trailing_commas(text)
    if removed_commas:
        text = cleaned
        repairs.append("removed_trailing_commas")

    # 5. Strict json.loads (NEVER eval)
    try:
        return json.loads(text), repairs
    except json.JSONDecodeError as first_exc:
        # 6. Retry once after normalizing typographic/smart double quotes if present
        if any(q in text for q in ("\u201c", "\u201d", "\u201e")):
            smart_fixed = text.replace("\u201c", '"').replace("\u201d", '"').replace("\u201e", '"')
            smart_fixed, more_commas = _remove_trailing_commas(smart_fixed)
            if more_commas and "removed_trailing_commas" not in repairs:
                repairs.append("removed_trailing_commas")
            try:
                parsed = json.loads(smart_fixed)
                repairs.append("normalized_smart_quotes")
                return parsed, repairs
            except json.JSONDecodeError:
                pass
        raise SmartPasteError(
            "JSON_SYNTAX_ERROR",
            _syntax_error_message(first_exc, safe_lang),
            http_status=400,
            details={"line": first_exc.lineno, "column": first_exc.colno},
        ) from first_exc


def _normalize_options(raw_options: Any) -> tuple[list[dict[str, str]], str]:
    """Normalize options/choices from dict, list of strings, or list of objects.

    Returns ``([{"key": "A", "text": "..."}, ...], inferred_correct_key)``.
    """
    normalized: list[dict[str, str]] = []
    inferred_correct = ""

    if isinstance(raw_options, dict):
        for idx, (k, v) in enumerate(raw_options.items()):
            key = str(k or "").strip().upper()
            if not key or len(key) > 3:
                key = OPTION_KEYS[idx] if idx < len(OPTION_KEYS) else str(idx + 1)
            if isinstance(v, dict):
                txt = sanitize_safe_text(v.get("text") or v.get("value") or v.get("label") or "", max_len=500)
                if v.get("is_correct") or v.get("correct"):
                    inferred_correct = key
            else:
                txt = sanitize_safe_text(v, max_len=500)
            normalized.append({"key": key, "text": txt})
        return normalized, inferred_correct

    if isinstance(raw_options, list):
        for idx, entry in enumerate(raw_options):
            fallback_key = OPTION_KEYS[idx] if idx < len(OPTION_KEYS) else str(idx + 1)
            if isinstance(entry, dict):
                raw_k = str(entry.get("key") or entry.get("label") or entry.get("letter") or "").strip().upper()
                key = raw_k[:3] if raw_k else fallback_key
                txt = sanitize_safe_text(
                    entry.get("text") if entry.get("text") is not None else entry.get("value", ""),
                    max_len=500,
                )
                if entry.get("is_correct") or entry.get("correct"):
                    inferred_correct = key
                normalized.append({"key": key, "text": txt})
            else:
                raw_s = sanitize_safe_text(entry, max_len=500)
                m = _OPTION_PREFIX_RE.match(raw_s)
                if m:
                    key = m.group(1).upper()
                    txt = m.group(2).strip()
                else:
                    key = fallback_key
                    txt = raw_s
                normalized.append({"key": key, "text": txt})
        return normalized, inferred_correct

    return normalized, inferred_correct


def _normalize_accepted_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [sanitize_safe_text(x, max_len=240) for x in raw if sanitize_safe_text(x, max_len=240)]
    s = sanitize_safe_text(raw, max_len=400)
    if not s:
        return []
    if ";" in s and not _UNSAFE_KEY_RE.search(s):
        return [p.strip() for p in s.split(";") if p.strip()]
    return [s]


def _normalize_topic_slug(raw_topic: Any, subject_code: str) -> str:
    raw = sanitize_safe_text(raw_topic, max_len=120)
    if not raw:
        return ""
    canonical = normalize_topic_slug(raw, subject_code)
    if canonical:
        # Check catalog titles (both default and admin-created CurriculumTopic rows)
        for item in get_subject_topic_catalog(subject_code):
            if canonical == item["slug"] or raw.casefold() in (
                str(item.get("title_uz") or "").casefold(),
                str(item.get("title_ru") or "").casefold(),
                str(item.get("title_en") or "").casefold(),
            ):
                return item["slug"]
        return canonical
    return ""


def _normalize_difficulty(raw: Any, *, default: str = "") -> str:
    val = str(raw or "").strip().lower()
    if val in ("easy", "medium", "hard"):
        return val
    if val in ("oson", "легкий", "лёгкий"):
        return "easy"
    if val in ("orta", "o'rta", "o‘rta", "средний"):
        return "medium"
    if val in ("qiyin", "сложный"):
        return "hard"
    return default


def _normalize_question(
    raw_q: dict[str, Any],
    idx: int,
    *,
    passages_by_ref: dict[str, dict[str, Any]],
    subject_code: str,
    default_topic_slug: str = "",
) -> dict[str, Any]:
    q_num = idx + 1
    raw_num = raw_q.get("number") or raw_q.get("position") or raw_q.get("num")
    if isinstance(raw_num, int) and raw_num > 0:
        q_num = raw_num

    stem = sanitize_safe_text(
        raw_q.get("text")
        or raw_q.get("stem")
        or raw_q.get("question")
        or raw_q.get("prompt")
        or raw_q.get("savol")
        or "",
        max_len=4000,
    )

    # Resolve passage_ref or inline passage
    passage_ref = sanitize_safe_text(raw_q.get("passage_ref") or raw_q.get("passage_id") or "", max_len=80)
    inline_passage = sanitize_safe_text(raw_q.get("passage") or "", max_len=8000)
    if passage_ref and passage_ref in passages_by_ref and not inline_passage:
        inline_passage = passages_by_ref[passage_ref]["content"]

    raw_options = (
        raw_q.get("options")
        if raw_q.get("options") is not None
        else raw_q.get("choices")
        if raw_q.get("choices") is not None
        else raw_q.get("variants")
    )
    options, inferred_key = _normalize_options(raw_options)

    # Determine canonical question type
    raw_type_str = str(raw_q.get("type") or raw_q.get("question_type") or "").strip().lower()
    if raw_type_str in _TYPE_ALIASES:
        q_type = _TYPE_ALIASES[raw_type_str]
    elif raw_q.get("pairs") or raw_q.get("correct_pairs") or raw_q.get("matching_prompts"):
        q_type = "matching"
    elif (
        raw_q.get("parts")
        or raw_q.get("answer_a") is not None
        or raw_q.get("answer_b") is not None
        or (isinstance(raw_q.get("correct_answer"), dict) and ("a" in raw_q["correct_answer"] or "b" in raw_q["correct_answer"]))
    ):
        q_type = "open_dual"
    elif options:
        q_type = "single_choice"
    else:
        q_type = "open_short"

    # Topic & section (inherit test-level topic_slug if omitted, normalize via alias map)
    raw_topic = raw_q.get("topic_slug") or raw_q.get("topic")
    if not raw_topic and isinstance(raw_q.get("skill_tags"), list) and raw_q["skill_tags"]:
        raw_topic = raw_q["skill_tags"][0]
    topic_slug = _normalize_topic_slug(raw_topic, subject_code) or default_topic_slug
    section = sanitize_safe_text(raw_q.get("section") or raw_q.get("section_code") or "", max_len=80)
    explanation = sanitize_safe_text(raw_q.get("explanation") or raw_q.get("solution") or "", max_len=2000)
    answer_format = str(raw_q.get("answer_format") or "").strip().lower()
    q_difficulty = _normalize_difficulty(raw_q.get("difficulty"))

    # Extract type-specific fields
    correct_answer: Any = raw_q.get("correct_answer")
    if correct_answer is None:
        for alt in ("answer", "correct", "key", "correct_option"):
            if raw_q.get(alt) is not None:
                correct_answer = raw_q.get(alt)
                break

    if q_type == "single_choice":
        # Support integer correct_index (0-based)
        if correct_answer is None and raw_q.get("correct_index") is not None:
            try:
                ci = int(raw_q["correct_index"])
                if 0 <= ci < len(options):
                    correct_answer = options[ci]["key"]
            except (TypeError, ValueError):
                pass
        if (correct_answer is None or str(correct_answer).strip() == "") and inferred_key:
            correct_answer = inferred_key

        ca_str = sanitize_safe_text(correct_answer, max_len=200).strip()
        if ca_str.upper() in {o["key"] for o in options}:
            ca_key = ca_str.upper()
        else:
            # Allow matching by full option text (e.g., BestWay-style string answer)
            matched_opt = next((o["key"] for o in options if o["text"].casefold() == ca_str.casefold()), None)
            ca_key = matched_opt if matched_opt else ca_str.upper()

        default_pts = 1
        pts = _safe_positive_int(raw_q.get("points"), default=default_pts, cap=10)
        return {
            "number": q_num,
            "type": "single_choice",
            "text": stem,
            "options": options,
            "correct_answer": ca_key,
            "points": pts,
            "topic_slug": topic_slug,
            "section": section,
            "passage_ref": passage_ref,
            "passage": inline_passage,
            "explanation": explanation,
            "answer_format": answer_format,
            **({"difficulty": q_difficulty} if q_difficulty else {}),
        }

    if q_type == "matching":
        raw_prompts = raw_q.get("prompts") or raw_q.get("matching_prompts") or raw_q.get("left") or []
        prompts: list[dict[str, str]] = []
        if isinstance(raw_prompts, dict):
            for k, v in raw_prompts.items():
                prompts.append({"key": str(k).strip(), "text": sanitize_safe_text(v, max_len=400)})
        elif isinstance(raw_prompts, list):
            for p_idx, p_item in enumerate(raw_prompts, start=1):
                if isinstance(p_item, dict):
                    pk = str(p_item.get("key") or p_item.get("id") or p_idx).strip()
                    pt = sanitize_safe_text(p_item.get("text") or p_item.get("prompt") or "", max_len=400)
                    prompts.append({"key": pk, "text": pt})
                else:
                    prompts.append({"key": str(p_idx), "text": sanitize_safe_text(p_item, max_len=400)})

        raw_m_opts = raw_q.get("matching_options") or raw_q.get("right") or raw_options or []
        m_options, _ = _normalize_options(raw_m_opts)

        raw_pairs = raw_q.get("correct_pairs") or raw_q.get("pairs") or correct_answer
        pairs: dict[str, str] = {}
        if isinstance(raw_pairs, dict):
            for k, v in raw_pairs.items():
                kk = str(k).strip()
                vv = str(v or "").strip().upper()
                if kk:
                    pairs[kk] = vv
        elif isinstance(raw_pairs, str) and raw_pairs.strip():
            pairs = parse_matching_matrix(raw_pairs)

        # Backfill prompts from pair keys if omitted
        if not prompts and pairs:
            prompts = [{"key": str(k), "text": f"{k}-band"} for k in pairs]

        default_pts = max(3, len(pairs)) if pairs else 3
        pts = _safe_positive_int(raw_q.get("points"), default=default_pts, cap=10)
        return {
            "number": q_num,
            "type": "matching",
            "text": stem,
            "prompts": prompts,
            "matching_options": m_options,
            "correct_pairs": pairs,
            "points": pts,
            "topic_slug": topic_slug,
            "section": section,
            "passage_ref": passage_ref,
            "passage": inline_passage,
            "explanation": explanation,
            "answer_format": answer_format,
        }

    if q_type == "open_dual":
        raw_parts = raw_q.get("parts") if isinstance(raw_q.get("parts"), dict) else {}
        part_a_prompt = ""
        part_b_prompt = ""
        part_a_accepted: list[str] = []
        part_b_accepted: list[str] = []

        if "a" in raw_parts:
            pa = raw_parts["a"]
            if isinstance(pa, dict):
                part_a_prompt = sanitize_safe_text(pa.get("prompt") or pa.get("text") or "a)", max_len=500)
                part_a_accepted = _normalize_accepted_list(
                    pa.get("accepted") if pa.get("accepted") is not None else pa.get("correct_answer") or pa.get("answer")
                )
            else:
                part_a_accepted = _normalize_accepted_list(pa)
        if "b" in raw_parts:
            pb = raw_parts["b"]
            if isinstance(pb, dict):
                part_b_prompt = sanitize_safe_text(pb.get("prompt") or pb.get("text") or "b)", max_len=500)
                part_b_accepted = _normalize_accepted_list(
                    pb.get("accepted") if pb.get("accepted") is not None else pb.get("correct_answer") or pb.get("answer")
                )
            else:
                part_b_accepted = _normalize_accepted_list(pb)

        if not part_a_accepted and raw_q.get("answer_a") is not None:
            part_a_accepted = _normalize_accepted_list(raw_q.get("answer_a"))
        if not part_b_accepted and raw_q.get("answer_b") is not None:
            part_b_accepted = _normalize_accepted_list(raw_q.get("answer_b"))

        if isinstance(correct_answer, dict):
            if not part_a_accepted and correct_answer.get("a") is not None:
                part_a_accepted = _normalize_accepted_list(correct_answer.get("a"))
            if not part_b_accepted and correct_answer.get("b") is not None:
                part_b_accepted = _normalize_accepted_list(correct_answer.get("b"))
        elif isinstance(correct_answer, str) and "|" in correct_answer:
            ca_a, ca_b = correct_answer.split("|", 1)
            if not part_a_accepted:
                part_a_accepted = _normalize_accepted_list(ca_a)
            if not part_b_accepted:
                part_b_accepted = _normalize_accepted_list(ca_b)

        subparts = raw_q.get("subparts")
        if isinstance(subparts, list):
            if not part_a_prompt and len(subparts) >= 1:
                part_a_prompt = sanitize_safe_text(subparts[0], max_len=500)
            if not part_b_prompt and len(subparts) >= 2:
                part_b_prompt = sanitize_safe_text(subparts[1], max_len=500)

        pts = _safe_positive_int(raw_q.get("points"), default=2, cap=10)
        return {
            "number": q_num,
            "type": "open_dual",
            "text": stem,
            "parts": {
                "a": {"prompt": part_a_prompt or "a)", "accepted": part_a_accepted},
                "b": {"prompt": part_b_prompt or "b)", "accepted": part_b_accepted},
            },
            "points": pts,
            "topic_slug": topic_slug,
            "section": section,
            "passage_ref": passage_ref,
            "passage": inline_passage,
            "explanation": explanation,
            "answer_format": answer_format,
        }

    if q_type in ("open_short", "open_multistep"):
        accepted = _normalize_accepted_list(
            raw_q.get("accepted_answers")
            if raw_q.get("accepted_answers") is not None
            else raw_q.get("accepted")
            if raw_q.get("accepted") is not None
            else correct_answer
        )
        default_pts = 2 if q_type == "open_multistep" else 1
        pts = _safe_positive_int(raw_q.get("points"), default=default_pts, cap=10)
        return {
            "number": q_num,
            "type": q_type,
            "text": stem,
            "accepted_answers": accepted,
            "points": pts,
            "topic_slug": topic_slug,
            "section": section,
            "passage_ref": passage_ref,
            "passage": inline_passage,
            "explanation": explanation,
            "answer_format": answer_format,
        }

    # essay
    min_words = _safe_positive_int(raw_q.get("min_words"), default=150, cap=5000)
    max_words = _safe_positive_int(raw_q.get("max_words"), default=600, cap=10000)
    pts = _safe_positive_int(raw_q.get("points"), default=24, cap=100)
    return {
        "number": q_num,
        "type": "essay",
        "text": stem,
        "min_words": min_words,
        "max_words": max(min_words, max_words),
        "points": pts,
        "topic_slug": topic_slug,
        "section": section,
        "passage_ref": passage_ref,
        "passage": inline_passage,
        "explanation": explanation,
        "answer_format": "essay",
    }


def _safe_positive_int(value: Any, *, default: int = 1, cap: int = 100) -> int:
    try:
        iv = int(round(float(value)))
        if iv < 1:
            return default
        return min(cap, iv)
    except (TypeError, ValueError):
        return default


def normalize_smart_paste_exam(
    parsed: Any,
    *,
    overrides: dict[str, Any] | None = None,
    lang: str = "uz",
) -> dict[str, Any]:
    """Normalize either canonical ``grandec.exam.v2`` or legacy/BestWay flat JSON."""
    safe_lang = resolve_lang(explicit=lang)
    ov = overrides or {}

    if isinstance(parsed, list):
        raw_root: dict[str, Any] = {"questions": parsed}
    elif isinstance(parsed, dict):
        raw_root = parsed
    else:
        raise SmartPasteError(
            "INVALID_ROOT_TYPE",
            eco_msg("SP_INVALID_ROOT", safe_lang),
            http_status=400,
        )

    raw_questions = (
        raw_root.get("questions")
        if isinstance(raw_root.get("questions"), list)
        else raw_root.get("items")
        if isinstance(raw_root.get("items"), list)
        else raw_root.get("tasks")
        if isinstance(raw_root.get("tasks"), list)
        else raw_root.get("savollar")
        if isinstance(raw_root.get("savollar"), list)
        else None
    )

    if raw_questions is None:
        raise SmartPasteError(
            "MISSING_QUESTIONS",
            eco_msg("SP_MISSING_QUESTIONS", safe_lang),
            http_status=400,
        )

    if len(raw_questions) > MAX_QUESTIONS:
        raise SmartPasteError(
            "PAYLOAD_TOO_LARGE",
            eco_msg("SP_TOO_MANY_QUESTIONS", safe_lang, max_q=MAX_QUESTIONS),
            http_status=400,
        )

    raw_subj = ov.get("subject") or raw_root.get("subject") or raw_root.get("subject_code") or "ona_tili"
    subject_code = normalize_subject_code(str(raw_subj)) or str(raw_subj).strip().lower()

    title = sanitize_safe_text(
        ov.get("title") or raw_root.get("title") or raw_root.get("name") or raw_root.get("exam_title") or "",
        max_len=255,
    )
    description = sanitize_safe_text(
        ov.get("description") if ov.get("description") is not None else raw_root.get("description") or "",
        max_len=2000,
    )

    exam_type_raw = str(
        ov.get("exam_type") or raw_root.get("exam_type") or "milliy_sertifikat"
    ).strip().lower()
    if exam_type_raw in ("topic_practice", "topic_test", "mavzuli"):
        exam_type = "topic_practice"
    else:
        exam_type = exam_type_raw

    is_topic_practice = exam_type == "topic_practice"

    raw_exam_topic = (
        ov.get("topic_slug")
        if ov.get("topic_slug") is not None
        else raw_root.get("topic_slug") or raw_root.get("topic")
    )
    exam_topic_slug = _normalize_topic_slug(raw_exam_topic, subject_code)

    raw_is_free = ov.get("is_free") if "is_free" in ov and ov.get("is_free") is not None else raw_root.get("is_free")
    is_free_flag: bool | None = bool(raw_is_free) if raw_is_free is not None else None

    exam_difficulty = _normalize_difficulty(
        ov.get("difficulty") if ov.get("difficulty") is not None else raw_root.get("difficulty"),
        default="medium",
    )

    enable_rasch_raw = ov.get("enable_rasch")
    if enable_rasch_raw is None:
        enable_rasch_raw = raw_root.get("enable_rasch")
    if enable_rasch_raw is None:
        enable_rasch_raw = raw_root.get("enable_rash")
    if enable_rasch_raw is None:
        enable_rasch = not is_topic_practice
    else:
        enable_rasch = bool(enable_rasch_raw)

    is_untimed_raw = ov.get("is_untimed")
    if is_untimed_raw is None:
        is_untimed_raw = raw_root.get("is_untimed")

    duration_raw = (
        ov.get("duration_minutes")
        if "duration_minutes" in ov and ov.get("duration_minutes") is not None
        else raw_root.get("duration_minutes")
        if raw_root.get("duration_minutes") is not None
        else raw_root.get("time_limit_minutes")
        if raw_root.get("time_limit_minutes") is not None
        else raw_root.get("duration")
    )
    if is_untimed_raw is None and is_topic_practice and not duration_raw:
        is_untimed = True
    else:
        is_untimed = bool(is_untimed_raw)

    if duration_raw == 0:
        is_untimed = True
        duration_raw = None
    elif duration_raw is None and not is_untimed:
        duration_raw = DEFAULT_RASCH_DURATION if enable_rasch else 60

    # Normalize passages[]
    raw_passages = raw_root.get("passages") if isinstance(raw_root.get("passages"), list) else []
    passages: list[dict[str, Any]] = []
    passages_by_ref: dict[str, dict[str, Any]] = {}
    for p_idx, rp in enumerate(raw_passages, start=1):
        if not isinstance(rp, dict):
            continue
        ref = sanitize_safe_text(rp.get("id") or rp.get("ref") or f"P{p_idx}", max_len=80) or f"P{p_idx}"
        p_entry = {
            "id": ref,
            "title": sanitize_safe_text(rp.get("title") or f"Matn {p_idx}", max_len=255),
            "content": sanitize_safe_text(rp.get("content") or rp.get("text") or "", max_len=12000),
            "source": sanitize_safe_text(rp.get("source") or "", max_len=255),
            "audio_url": sanitize_safe_text(rp.get("audio_url") or "", max_len=500),
        }
        passages.append(p_entry)
        passages_by_ref[ref] = p_entry

    # Normalize questions[]
    questions: list[dict[str, Any]] = []
    for idx, rq in enumerate(raw_questions):
        if not isinstance(rq, dict):
            questions.append(
                {
                    "number": idx + 1,
                    "type": "single_choice",
                    "text": "",
                    "options": [],
                    "correct_answer": "",
                    "points": 1,
                    "topic_slug": exam_topic_slug,
                    "section": "",
                    "passage_ref": "",
                    "passage": "",
                    "explanation": "",
                    "answer_format": "",
                }
            )
            continue
        q_norm = _normalize_question(
            rq,
            idx,
            passages_by_ref=passages_by_ref,
            subject_code=subject_code,
            default_topic_slug=exam_topic_slug,
        )
        if not q_norm.get("difficulty"):
            qd = _normalize_difficulty(rq.get("difficulty"))
            if qd:
                q_norm["difficulty"] = qd
        questions.append(q_norm)

    # Infer exam-level topic_slug if topic_practice omitted it at root but questions have one
    if is_topic_practice and not exam_topic_slug:
        first_q_topic = next((q.get("topic_slug") for q in questions if q.get("topic_slug")), "")
        if first_q_topic:
            exam_topic_slug = first_q_topic

    result_exam: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "title": title or "Smart Paste Exam",
        "description": description,
        "subject": subject_code,
        "exam_type": exam_type,
        "topic_slug": exam_topic_slug,
        "difficulty": exam_difficulty,
        "enable_rasch": enable_rasch,
        "duration_minutes": None if is_untimed else duration_raw,
        "is_untimed": is_untimed,
        "passages": passages,
        "questions": questions,
    }
    if is_free_flag is not None:
        result_exam["is_free"] = is_free_flag
    return result_exam


def _looks_like_math_expression(key: str, *, subject: str, answer_format: str) -> bool:
    if answer_format in ("numeric", "math", "number", "formula"):
        return True
    s = key.strip()
    if not s:
        return False
    # Only treat as math expression if it contains numeric/math signals and NO ordinary prose words
    # (except 'sqrt', 'pi', or trailing units like g, mol, kg, sm, m/s)
    if subject in ("matematika", "fizika"):
        # Pure words like "Gipotenuzа" are text; expressions with digits or math operators are math
        stripped_units = re.sub(
            r"\s*(?:g/mol|mol/l|mol|gr|kg|mg|sm|mm|km|m/s\^?2|m/s|ml|l|g|%)\s*$",
            "",
            s,
            flags=re.IGNORECASE,
        )
        words = [w.lower() for w in _NON_MATH_ALPHA_RE.findall(stripped_units)]
        if _MATH_EXPR_SIGNAL_RE.search(stripped_units) and all(w in ("sqrt", "pi") for w in words):
            return True
    if _MATH_OPERATOR_RE.search(s):
        words = [w.lower() for w in _NON_MATH_ALPHA_RE.findall(s)]
        if words and all(w in ("sqrt", "pi") for w in words):
            return True
        if not words and _MATH_EXPR_SIGNAL_RE.search(s):
            return True
    return False


def _validate_open_key(
    key: str,
    *,
    subject: str,
    answer_format: str,
    q_num: int,
    field: str,
    errors: list[dict[str, Any]],
    lang: str,
) -> None:
    if not key or not key.strip():
        errors.append(
            {
                "question_number": q_num,
                "field": field,
                "code": "MISSING_ANSWER_KEY",
                "message": eco_msg("SP_MISSING_ANSWER_KEY", lang, q=q_num),
            }
        )
        return

    # 1. Explicit code-injection / unsafe syntax guard
    if _UNSAFE_KEY_RE.search(key):
        errors.append(
            {
                "question_number": q_num,
                "field": field,
                "code": "UNSAFE_ANSWER_EXPRESSION",
                "message": eco_msg("SP_UNSAFE_EXPRESSION", lang, q=q_num),
            }
        )
        return

    # 2. Zero-Eval AST math check for numeric/math expressions
    if _looks_like_math_expression(key, subject=subject, answer_format=answer_format):
        if safe_eval_math(key) is None:
            errors.append(
                {
                    "question_number": q_num,
                    "field": field,
                    "code": "UNPARSEABLE_MATH_KEY",
                    "message": eco_msg("SP_UNPARSEABLE_MATH", lang, q=q_num, expr=key[:40]),
                }
            )
            return

    # 3. Chemistry / Uzbek canonicalizer non-empty check
    if subject == "kimyo":
        if not canonicalize_chemistry_text(key):
            errors.append(
                {
                    "question_number": q_num,
                    "field": field,
                    "code": "EMPTY_CANONICAL_KEY",
                    "message": eco_msg("SP_MISSING_ANSWER_KEY", lang, q=q_num),
                }
            )
    else:
        if not canonicalize_uzbek_text(key):
            errors.append(
                {
                    "question_number": q_num,
                    "field": field,
                    "code": "EMPTY_CANONICAL_KEY",
                    "message": eco_msg("SP_MISSING_ANSWER_KEY", lang, q=q_num),
                }
            )


def validate_smart_paste_exam(
    raw_or_normalized: str | bytes | dict[str, Any] | list[Any],
    *,
    overrides: dict[str, Any] | None = None,
    lang: str = "uz",
) -> dict[str, Any]:
    """Full Dry-Run Pre-Flight Validator checking structure, AST keys, Essay Guard & Rasch readiness."""
    safe_lang = resolve_lang(explicit=lang)
    parsed, repairs = parse_smart_paste_payload(raw_or_normalized, lang=safe_lang)
    exam = normalize_smart_paste_exam(parsed, overrides=overrides, lang=safe_lang)

    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    # 1. Subject validity
    subject_code = exam["subject"]
    profile = get_subject_profile_dict(subject_code, lang=safe_lang)
    if profile is None:
        errors.append(
            {
                "question_number": None,
                "field": "subject",
                "code": "SUBJECT_NOT_FOUND",
                "message": eco_msg("SUBJECT_NOT_FOUND", safe_lang),
            }
        )
        has_essay_module = False
    else:
        has_essay_module = bool(profile["has_essay_module"])

    # 2. Flexible duration validation
    est_duration: int | None = None
    is_untimed = bool(exam["is_untimed"])
    try:
        est_duration, is_untimed = validate_duration_minutes(
            exam["duration_minutes"],
            is_untimed=is_untimed,
        )
        exam["duration_minutes"] = est_duration
        exam["is_untimed"] = is_untimed
    except ValueError:
        errors.append(
            {
                "question_number": None,
                "field": "duration_minutes",
                "code": "INVALID_DURATION",
                "message": eco_msg("INVALID_DURATION", safe_lang),
            }
        )

    questions = exam["questions"]
    if not questions:
        errors.append(
            {
                "question_number": None,
                "field": "questions",
                "code": "EMPTY_QUESTIONS",
                "message": eco_msg("SP_MISSING_QUESTIONS", safe_lang),
            }
        )

    valid_topic_slugs = {item["slug"] for item in get_subject_topic_catalog(subject_code, lang=safe_lang)}
    passage_ids = {p["id"] for p in exam["passages"]}

    binary_count = 0
    polytomous_count = 0
    essay_count = 0
    total_raw_points = 0
    tagged_count = 0

    for idx, q in enumerate(questions):
        q_num = int(q.get("number") or (idx + 1))
        q_type = q["type"]
        stem = (q.get("text") or "").strip()
        pts = int(q.get("points") or 1)

        if not stem:
            errors.append(
                {
                    "question_number": q_num,
                    "field": "text",
                    "code": "EMPTY_QUESTION_TEXT",
                    "message": eco_msg("SP_EMPTY_STEM", safe_lang, q=q_num),
                }
            )

        p_ref = q.get("passage_ref") or ""
        if p_ref and p_ref not in passage_ids:
            warnings.append(
                {
                    "question_number": q_num,
                    "field": "passage_ref",
                    "code": "UNKNOWN_PASSAGE_REF",
                    "message": eco_msg("SP_UNKNOWN_PASSAGE_REF", safe_lang, q=q_num, ref=p_ref),
                }
            )

        topic_slug = q.get("topic_slug") or ""
        if topic_slug:
            tagged_count += 1
            if valid_topic_slugs and topic_slug not in valid_topic_slugs:
                warnings.append(
                    {
                        "question_number": q_num,
                        "field": "topic_slug",
                        "code": "CUSTOM_TOPIC_TAG",
                        "message": eco_msg("SP_CUSTOM_TOPIC_TAG", safe_lang, q=q_num, topic=topic_slug),
                    }
                )
        else:
            warnings.append(
                {
                    "question_number": q_num,
                    "field": "topic_slug",
                    "code": "MISSING_TOPIC_TAG",
                    "message": eco_msg("SP_MISSING_TOPIC_TAG", safe_lang, q=q_num),
                }
            )

        if q_type == "essay":
            essay_count += 1
            total_raw_points += pts
            if not has_essay_module:
                errors.append(
                    {
                        "question_number": q_num,
                        "field": "type",
                        "code": "ESSAY_NOT_SUPPORTED_FOR_SUBJECT",
                        "message": eco_msg("ESSAY_NOT_SUPPORTED_FOR_SUBJECT", safe_lang),
                    }
                )
            continue

        if q_type == "single_choice":
            binary_count += 1
            total_raw_points += pts
            opts = q.get("options") or []
            if len(opts) < 2:
                errors.append(
                    {
                        "question_number": q_num,
                        "field": "options",
                        "code": "INSUFFICIENT_OPTIONS",
                        "message": eco_msg("SP_INSUFFICIENT_OPTIONS", safe_lang, q=q_num),
                    }
                )
            seen_texts: set[str] = set()
            valid_keys: set[str] = set()
            for opt in opts:
                ok_key = str(opt.get("key") or "").strip().upper()
                ok_txt = str(opt.get("text") or "").strip()
                valid_keys.add(ok_key)
                if not ok_txt:
                    errors.append(
                        {
                            "question_number": q_num,
                            "field": f"options.{ok_key}",
                            "code": "EMPTY_OPTION_TEXT",
                            "message": eco_msg("SP_EMPTY_OPTION", safe_lang, q=q_num, key=ok_key),
                        }
                    )
                else:
                    folded = ok_txt.casefold()
                    if folded in seen_texts:
                        errors.append(
                            {
                                "question_number": q_num,
                                "field": f"options.{ok_key}",
                                "code": "DUPLICATE_OPTION_TEXT",
                                "message": eco_msg("SP_DUPLICATE_OPTION", safe_lang, q=q_num, key=ok_key),
                            }
                        )
                    seen_texts.add(folded)
            ca = str(q.get("correct_answer") or "").strip().upper()
            if not ca or ca not in valid_keys:
                errors.append(
                    {
                        "question_number": q_num,
                        "field": "correct_answer",
                        "code": "INVALID_CORRECT_OPTION",
                        "message": eco_msg("SP_INVALID_CORRECT_OPTION", safe_lang, q=q_num, key=ca or "—"),
                    }
                )
            continue

        if q_type == "matching":
            polytomous_count += 1
            total_raw_points += pts
            pairs = q.get("correct_pairs") or {}
            m_opts = q.get("matching_options") or []
            if not isinstance(pairs, dict) or len(pairs) < 2:
                errors.append(
                    {
                        "question_number": q_num,
                        "field": "correct_pairs",
                        "code": "INVALID_MATCHING_PAIRS",
                        "message": eco_msg("SP_INVALID_MATCHING", safe_lang, q=q_num),
                    }
                )
            else:
                allowed_targets = (
                    {str(o.get("key") or "").strip().upper() for o in m_opts}
                    if m_opts
                    else {"A", "B", "C", "D", "E", "F"}
                )
                for pk, pv in pairs.items():
                    if not pv or pv not in allowed_targets:
                        errors.append(
                            {
                                "question_number": q_num,
                                "field": f"correct_pairs.{pk}",
                                "code": "INVALID_MATCHING_TARGET",
                                "message": eco_msg("SP_INVALID_MATCHING_TARGET", safe_lang, q=q_num, key=pk),
                            }
                        )
            continue

        if q_type == "open_dual":
            polytomous_count += 1
            total_raw_points += pts
            parts = q.get("parts") or {}
            a_acc = (parts.get("a") or {}).get("accepted") or []
            b_acc = (parts.get("b") or {}).get("accepted") or []
            if not a_acc:
                errors.append(
                    {
                        "question_number": q_num,
                        "field": "parts.a",
                        "code": "MISSING_DUAL_PART_A",
                        "message": eco_msg("SP_MISSING_DUAL_PART", safe_lang, q=q_num, part="a"),
                    }
                )
            else:
                for key in a_acc:
                    _validate_open_key(
                        key,
                        subject=subject_code,
                        answer_format=q.get("answer_format") or "",
                        q_num=q_num,
                        field="parts.a",
                        errors=errors,
                        lang=safe_lang,
                    )
            if not b_acc:
                errors.append(
                    {
                        "question_number": q_num,
                        "field": "parts.b",
                        "code": "MISSING_DUAL_PART_B",
                        "message": eco_msg("SP_MISSING_DUAL_PART", safe_lang, q=q_num, part="b"),
                    }
                )
            else:
                for key in b_acc:
                    _validate_open_key(
                        key,
                        subject=subject_code,
                        answer_format=q.get("answer_format") or "",
                        q_num=q_num,
                        field="parts.b",
                        errors=errors,
                        lang=safe_lang,
                    )
            continue

        # open_short | open_multistep
        if q_type == "open_multistep" or pts > 1:
            polytomous_count += 1
        else:
            binary_count += 1
        total_raw_points += pts
        accepted = q.get("accepted_answers") or []
        if not accepted:
            errors.append(
                {
                    "question_number": q_num,
                    "field": "accepted_answers",
                    "code": "MISSING_ANSWER_KEY",
                    "message": eco_msg("SP_MISSING_ANSWER_KEY", safe_lang, q=q_num),
                }
            )
        else:
            for key in accepted:
                _validate_open_key(
                    key,
                    subject=subject_code,
                    answer_format=q.get("answer_format") or "",
                    q_num=q_num,
                    field="accepted_answers",
                    errors=errors,
                    lang=safe_lang,
                )

    total_q = len(questions)
    topic_cov = round((tagged_count / total_q) * 100.0, 1) if total_q > 0 else 0.0
    objective_count = binary_count + polytomous_count
    pcm_ready = bool(exam["enable_rasch"] and objective_count >= 1 and len(errors) == 0)

    return {
        "valid": len(errors) == 0,
        "repairs_applied": repairs,
        "normalized_exam": exam,
        "errors": errors,
        "warnings": warnings,
        "rasch_summary": {
            "enable_rasch": bool(exam["enable_rasch"]),
            "total_questions": total_q,
            "binary_count": binary_count,
            "polytomous_count": polytomous_count,
            "essay_count": essay_count,
            "total_raw_points": total_raw_points,
            "pcm_ready": pcm_ready,
            "estimated_duration_minutes": est_duration,
            "is_untimed": is_untimed,
            "passage_count": len(exam["passages"]),
            "topic_coverage_pct": topic_cov,
        },
    }


def _resolve_or_create_course(actor: Any, legacy_subject: str) -> Course:
    course = Course.objects.filter(teacher=actor, subject=legacy_subject).order_by("id").first()
    if course is not None:
        return course
    course = Course.objects.filter(teacher=actor).order_by("id").first()
    if course is not None:
        return course
    base_slug = f"smart-paste-{legacy_subject}-{actor.pk}"
    slug = base_slug
    idx = 1
    while Course.objects.filter(slug=slug).exists():
        slug = f"{base_slug}-{idx}"
        idx += 1
    return Course.objects.create(
        teacher=actor,
        subject=legacy_subject,
        title=f"Smart Paste — {legacy_subject.title()}",
        slug=slug,
        description="GRANDEC Smart Paste 2.0",
        status=Course.Status.PUBLISHED,
    )


def _idempotency_cache_key(actor_id: int, raw_key: str) -> str:
    digest = hashlib.sha256(f"{actor_id}:{raw_key}".encode("utf-8")).hexdigest()[:40]
    return f"grandec:smart_paste_idem:v1:{digest}"


def _lookup_idempotent_publish(actor_id: int, raw_key: str) -> dict[str, Any] | None:
    if not raw_key:
        return None
    ckey = _idempotency_cache_key(actor_id, raw_key)
    cached = cache.get(ckey)
    if isinstance(cached, dict) and cached.get("test_id"):
        if Test.objects.filter(pk=cached["test_id"]).exists():
            return {**cached, "idempotent_replay": True}

    # DB-backed fallback via append-only AdministrativeAuditEvent
    ev = (
        AdministrativeAuditEvent.objects.filter(
            actor_id=actor_id,
            action="smart_paste_publish",
            details__idempotency_key=raw_key,
        )
        .order_by("-id")
        .first()
    )
    if ev is not None and isinstance(ev.details, dict):
        tid = ev.details.get("test_id")
        if tid and Test.objects.filter(pk=tid).exists():
            replay = {
                "test_id": int(tid),
                "title": str(ev.details.get("title") or ""),
                "subject": str(ev.details.get("subject") or "ona_tili"),
                "status": str(ev.details.get("status") or "published"),
                "enable_rasch": bool(ev.details.get("enable_rasch", True)),
                "duration_minutes": ev.details.get("duration_minutes"),
                "is_untimed": bool(ev.details.get("is_untimed", False)),
                "question_count": int(ev.details.get("question_count") or 0),
                "group_id": ev.details.get("group_id"),
                "live_session": ev.details.get("live_session"),
                "rasch_summary": ev.details.get("rasch_summary") or {},
                "idempotent_replay": True,
            }
            cache.set(ckey, replay, timeout=IDEMPOTENCY_CACHE_TTL)
            return replay
    return None


def publish_smart_paste_exam(
    raw_or_normalized: str | bytes | dict[str, Any] | list[Any],
    *,
    actor: Any,
    publish_status: str = "published",
    enable_rasch: bool | None = None,
    duration_minutes: Any = None,
    is_untimed: bool | None = None,
    group_id: int | None = None,
    launch_pin_live: bool = False,
    exam_id: int | None = None,
    idempotency_key: str = "",
    subject_override: str | None = None,
    title_override: str | None = None,
    exam_type_override: str | None = None,
    topic_slug_override: str | None = None,
    is_free_override: bool | None = None,
    difficulty_override: str | None = None,
    lang: str = "uz",
) -> dict[str, Any]:
    """Idempotent atomic publisher creating/updating Test + Sections + Passages + Questions + Choices.

    Never mutates ``frozen_snapshot_json`` of any existing ``LivePinSession``.
    """
    safe_lang = resolve_lang(explicit=lang)
    if not can_use_smart_paste(actor):
        raise SmartPasteError("FORBIDDEN", eco_msg("ADMIN_ONLY", safe_lang), http_status=403)

    idem = str(idempotency_key or "").strip()[:120]
    if idem and exam_id is None:
        replay = _lookup_idempotent_publish(actor.pk, idem)
        if replay is not None:
            return replay

    # Validate update RBAC up front
    existing_test: Test | None = None
    if exam_id is not None:
        existing_test = Test.objects.select_related("course").filter(pk=int(exam_id)).first()
        if existing_test is None:
            raise SmartPasteError("TEST_NOT_FOUND", eco_msg("SP_TEST_NOT_FOUND", safe_lang), http_status=404)
        if not owns_test(actor, existing_test):
            raise SmartPasteError("FORBIDDEN", eco_msg("SP_EDIT_DENIED", safe_lang), http_status=403)

    # Validate group RBAC up front
    group: StudentGroup | None = None
    if group_id is not None:
        group = StudentGroup.objects.filter(pk=int(group_id)).first()
        if group is None:
            raise SmartPasteError("GROUP_NOT_FOUND", eco_msg("SP_GROUP_NOT_FOUND", safe_lang), http_status=404)
        if not can_manage_group(actor, group):
            raise SmartPasteError("FORBIDDEN", eco_msg("SP_GROUP_DENIED", safe_lang), http_status=403)

    overrides: dict[str, Any] = {}
    if enable_rasch is not None:
        overrides["enable_rasch"] = bool(enable_rasch)
    if is_untimed is not None:
        overrides["is_untimed"] = bool(is_untimed)
    if duration_minutes is not None:
        overrides["duration_minutes"] = duration_minutes
    if subject_override:
        overrides["subject"] = subject_override
    if title_override:
        overrides["title"] = title_override
    if exam_type_override:
        overrides["exam_type"] = exam_type_override
    if topic_slug_override:
        overrides["topic_slug"] = topic_slug_override
    if is_free_override is not None:
        overrides["is_free"] = bool(is_free_override)
    if difficulty_override:
        overrides["difficulty"] = difficulty_override

    validation = validate_smart_paste_exam(raw_or_normalized, overrides=overrides, lang=safe_lang)
    if not validation["valid"]:
        raise SmartPasteError(
            "VALIDATION_FAILED",
            eco_msg("SP_VALIDATION_FAILED", safe_lang),
            http_status=400,
            details=validation,
        )

    exam = validation["normalized_exam"]
    rasch_summary = validation["rasch_summary"]
    subject_code = exam["subject"]
    legacy_subject = legacy_subject_for(subject_code)
    model_exam_type = _EXAM_TYPE_TO_MODEL.get(exam["exam_type"], Test.ExamType.GENERAL)
    is_topic_practice = model_exam_type == Test.ExamType.TOPIC_PRACTICE
    final_topic_slug = str(exam.get("topic_slug") or "")[:100]
    final_difficulty = exam.get("difficulty") or Test.Difficulty.MEDIUM
    final_status = (
        Test.Status.PUBLISHED
        if str(publish_status or "published").strip().lower() == "published"
        else Test.Status.DRAFT
    )
    final_rasch = bool(exam["enable_rasch"])
    final_untimed = bool(exam["is_untimed"])
    final_duration = 0 if final_untimed else int(exam["duration_minutes"] or DEFAULT_RASCH_DURATION)
    spec_tag = f"sp2:{subject_code}"[:32]
    actor_is_admin = bool(getattr(actor, "is_superuser", False) or is_platform_admin(actor))
    explicit_free = bool(exam.get("is_free") is True and actor_is_admin)

    with transaction.atomic():
        # Re-check DB idempotency inside transaction to neutralize concurrent double-clicks
        if idem and exam_id is None:
            replay = _lookup_idempotent_publish(actor.pk, idem)
            if replay is not None:
                return replay

        if existing_test is not None:
            test = existing_test
            test.title = exam["title"][:255]
            test.description = exam["description"]
            test.subject = legacy_subject
            test.exam_type = model_exam_type
            test.topic_slug = final_topic_slug
            test.difficulty = final_difficulty
            if is_topic_practice:
                test.assessment_category = Test.AssessmentCategory.TOPIC_TEST
            test.enable_rash = final_rasch
            test.scoring_type = (
                Test.ScoringType.RASCH_DYNAMIC if final_rasch else Test.ScoringType.STANDARD
            )
            test.time_limit_minutes = final_duration
            test.status = final_status
            test.spec_version = spec_tag
            test.content_version = int(test.content_version or 1) + 1
            if actor_is_admin and "is_free" in exam:
                test.is_free = explicit_free
                test.access_type = Test.AccessType.PUBLIC if explicit_free else Test.AccessType.PRO_ONLY
                test.audience_mode = (
                    Test.AudienceMode.PUBLIC_FREE
                    if explicit_free
                    else (
                        Test.AudienceMode.GROUP_AND_SUBSCRIBERS
                        if (group is not None or test.assigned_group_id is not None)
                        else Test.AudienceMode.SUBSCRIBERS_ONLY
                    )
                )
            if group is not None:
                test.assigned_group = group
            test.save()

            # Rebuild Test structure cleanly; LivePinSession.frozen_snapshot_json is untouched!
            test.questions.all().delete()
            test.passages.all().delete()
            test.sections.all().delete()
            mode = "update"
        else:
            course = _resolve_or_create_course(actor, legacy_subject)
            default_audience = (
                Test.AudienceMode.PUBLIC_FREE
                if explicit_free
                else (
                    Test.AudienceMode.GROUP_AND_SUBSCRIBERS
                    if group is not None
                    else Test.AudienceMode.SUBSCRIBERS_ONLY
                )
            )
            assessment_category = (
                Test.AssessmentCategory.TOPIC_TEST
                if is_topic_practice
                else (
                    Test.AssessmentCategory.NATIONAL_CERT
                    if final_rasch
                    else Test.AssessmentCategory.CLASSROOM_QUIZ
                )
            )
            test = Test.objects.create(
                title=exam["title"][:255],
                description=exam["description"],
                course=course,
                subject=legacy_subject,
                exam_type=model_exam_type,
                topic_slug=final_topic_slug,
                difficulty=final_difficulty,
                assessment_category=assessment_category,
                enable_rash=final_rasch,
                scoring_type=(
                    Test.ScoringType.RASCH_DYNAMIC if final_rasch else Test.ScoringType.STANDARD
                ),
                time_limit_minutes=final_duration,
                status=final_status,
                is_free=explicit_free,
                access_type=(
                    Test.AccessType.PUBLIC if explicit_free else Test.AccessType.PRO_ONLY
                ),
                audience_mode=default_audience,
                assigned_group=group,
                created_by=actor,
                spec_version=spec_tag,
                shuffle_questions=False,
                shuffle_choices=False,
            )
            mode = "create"

        # 1. Bulk-create ExamSections for any named sections in questions
        seen_sec_names: list[str] = []
        for q in exam["questions"]:
            sec_name = (q.get("section") or "").strip()
            if sec_name and sec_name not in seen_sec_names:
                seen_sec_names.append(sec_name)
        section_objs = [
            ExamSection(
                test=test,
                name=sec_name[:120],
                code=slugify(sec_name).upper().replace("-", "_")[:20] or f"SEC_{sec_order}",
                order=sec_order,
            )
            for sec_order, sec_name in enumerate(seen_sec_names, start=1)
        ]
        if section_objs:
            section_objs = ExamSection.objects.bulk_create(section_objs)
        sections_by_name: dict[str, ExamSection] = dict(zip(seen_sec_names, section_objs, strict=False))

        # 2. Bulk-create ReadingPassages
        passage_specs = list(exam["passages"])
        passage_objs = [
            ReadingPassage(
                test=test,
                title=p["title"][:255],
                content=p["content"],
                source=p.get("source", "")[:255],
                audio_url=p.get("audio_url", "")[:500],
                order=p_idx,
                stimulus_ref=p["id"][:80],
            )
            for p_idx, p in enumerate(passage_specs, start=1)
        ]
        if passage_objs:
            passage_objs = ReadingPassage.objects.bulk_create(passage_objs)
        passages_by_ref: dict[str, ReadingPassage] = {
            p["id"]: rp for p, rp in zip(passage_specs, passage_objs, strict=False)
        }

        # 3. Bulk-create Questions + Choices / Matching Prompts & Options & Pairs (zero N+1)
        question_objs: list[Question] = []
        question_meta: list[tuple[str, dict[str, Any]]] = []
        for idx, q in enumerate(exam["questions"], start=1):
            q_type = q["type"]
            sec_obj = sections_by_name.get((q.get("section") or "").strip())
            rp_obj = passages_by_ref.get(q.get("passage_ref") or "")
            topic_slug = q.get("topic_slug") or final_topic_slug
            skill_tags = [topic_slug] if topic_slug else []
            pts = int(q.get("points") or 1)
            base_cfg: dict[str, Any] = {
                "smart_paste_schema": SCHEMA_VERSION,
                "smart_paste_type": q_type,
                "smart_paste_subject_code": subject_code,
            }
            if q.get("difficulty"):
                base_cfg["difficulty"] = q["difficulty"]
            if q.get("answer_format"):
                base_cfg["answer_format"] = q["answer_format"]

            correct_text = ""
            if q_type == "single_choice":
                model_qtype = Question.QuestionType.SINGLE_CHOICE
            elif q_type == "matching":
                pairs: dict[str, str] = q.get("correct_pairs") or {}
                correct_text = ", ".join(f"{k}-{v}" for k, v in pairs.items())[:500]
                base_cfg["partial_credit"] = True
                base_cfg["matching_pairs"] = pairs
                model_qtype = Question.QuestionType.MATCHING_MATRIX
            elif q_type == "open_dual":
                parts = q.get("parts") or {}
                pa = parts.get("a") or {}
                pb = parts.get("b") or {}
                a_acc = pa.get("accepted") or []
                b_acc = pb.get("accepted") or []
                correct_text = f"{'; '.join(a_acc)}| {'; '.join(b_acc)}".replace("| ", "|")[:500]
                base_cfg["partial_credit"] = True
                base_cfg["subparts"] = [pa.get("prompt") or "a)", pb.get("prompt") or "b)"]
                base_cfg["dual_parts"] = {
                    "a": {"prompt": pa.get("prompt") or "a)", "accepted": a_acc},
                    "b": {"prompt": pb.get("prompt") or "b)", "accepted": b_acc},
                }
                model_qtype = Question.QuestionType.DUAL_OPEN_CALC
            elif q_type in ("open_short", "open_multistep"):
                accepted = q.get("accepted_answers") or []
                base_cfg["accepted_answers"] = accepted
                if q_type == "open_multistep":
                    base_cfg["partial_credit"] = True
                correct_text = "; ".join(accepted)[:500]
                model_qtype = Question.QuestionType.SHORT_ANSWER
            else:
                base_cfg["min_words"] = int(q.get("min_words") or 150)
                base_cfg["max_words"] = int(q.get("max_words") or 600)
                model_qtype = Question.QuestionType.WRITTEN

            question_objs.append(
                Question(
                    test=test,
                    section=sec_obj,
                    reading_passage=rp_obj,
                    passage="" if rp_obj else (q.get("passage") or ""),
                    text=q["text"],
                    question_type=model_qtype,
                    correct_text=correct_text,
                    points=pts,
                    max_score=pts,
                    position=int(q.get("number") or idx),
                    explanation=q.get("explanation") or "",
                    skill_tags=skill_tags,
                    config=base_cfg,
                )
            )
            question_meta.append((q_type, q))

        created_questions = Question.objects.bulk_create(question_objs) if question_objs else []

        choices_to_create: list[Choice] = []
        prompts_to_create: list[MatchingPrompt] = []
        prompt_keys_meta: list[tuple[int, str]] = []
        options_to_create: list[MatchingOption] = []
        option_keys_meta: list[tuple[int, str]] = []
        matching_pairs_spec: list[tuple[int, dict[str, str]]] = []

        for q_idx, (q_obj, (q_type, q)) in enumerate(zip(created_questions, question_meta, strict=False)):
            if q_type == "single_choice":
                correct_key = str(q.get("correct_answer") or "").upper()
                for c_idx, opt in enumerate(q.get("options") or []):
                    choices_to_create.append(
                        Choice(
                            question=q_obj,
                            text=opt["text"][:500],
                            is_correct=(opt["key"].upper() == correct_key),
                            position=c_idx,
                        )
                    )
            elif q_type == "matching":
                for p_i, pr in enumerate(q.get("prompts") or [], start=1):
                    prompts_to_create.append(
                        MatchingPrompt(question=q_obj, text=pr["text"][:500], position=p_i)
                    )
                    prompt_keys_meta.append((q_idx, str(pr["key"])))
                for o_i, mo in enumerate(q.get("matching_options") or [], start=1):
                    options_to_create.append(
                        MatchingOption(question=q_obj, text=mo["text"][:500], position=o_i)
                    )
                    option_keys_meta.append((q_idx, str(mo["key"]).upper()))
                matching_pairs_spec.append((q_idx, q.get("correct_pairs") or {}))

        if choices_to_create:
            Choice.objects.bulk_create(choices_to_create)
        if prompts_to_create or options_to_create:
            created_prompts = MatchingPrompt.objects.bulk_create(prompts_to_create) if prompts_to_create else []
            created_options = MatchingOption.objects.bulk_create(options_to_create) if options_to_create else []
            prompt_map: dict[tuple[int, str], MatchingPrompt] = dict(
                zip(prompt_keys_meta, created_prompts, strict=False)
            )
            option_map: dict[tuple[int, str], MatchingOption] = dict(
                zip(option_keys_meta, created_options, strict=False)
            )
            pairs_to_create: list[MatchingPair] = []
            for q_idx, pairs in matching_pairs_spec:
                for pk_key, pv_key in pairs.items():
                    mp = prompt_map.get((q_idx, str(pk_key)))
                    mopt = option_map.get((q_idx, str(pv_key).upper()))
                    if mp is not None and mopt is not None:
                        pairs_to_create.append(MatchingPair(prompt=mp, correct_option=mopt))
            if pairs_to_create:
                MatchingPair.objects.bulk_create(pairs_to_create)

        # 4. Optional 1-click Launch PIN Live
        live_session_payload: dict[str, Any] | None = None
        if launch_pin_live:
            session = create_live_session(
                host_teacher=actor,
                test=test,
                title=test.title,
                group=group,
                duration_minutes=None if final_untimed else final_duration,
                is_untimed=final_untimed,
            )
            live_session_payload = {
                "session_id": session.pk,
                "pin_code": session.pin_code,
                "status": session.status,
                "title": session.title,
            }

        response_payload: dict[str, Any] = {
            "test_id": test.pk,
            "title": test.title,
            "subject": subject_code,
            "exam_type": exam["exam_type"],
            "topic_slug": final_topic_slug,
            "is_free": bool(test.is_free),
            "difficulty": test.difficulty,
            "status": test.status,
            "enable_rasch": bool(test.enable_rash),
            "duration_minutes": None if final_untimed else final_duration,
            "is_untimed": final_untimed,
            "question_count": len(exam["questions"]),
            "group_id": group.pk if group else None,
            "live_session": live_session_payload,
            "rasch_summary": rasch_summary,
            "idempotent_replay": False,
        }

        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=test.pk,
            action="smart_paste_publish",
            reason=f"Smart Paste {mode} ({len(exam['questions'])} questions, rasch={final_rasch})",
            details={
                **response_payload,
                "mode": mode,
                "idempotency_key": idem,
                "published_at": timezone.now().isoformat(),
            },
        )

    if idem and exam_id is None:
        cache.set(_idempotency_cache_key(actor.pk, idem), response_payload, timeout=IDEMPOTENCY_CACHE_TTL)

    return response_payload


def export_test_to_smart_paste_json(test: Test, *, actor: Any, lang: str = "uz") -> dict[str, Any]:
    """Round-trip exporter converting any existing DB Test back to ``grandec.exam.v2`` JSON."""
    safe_lang = resolve_lang(explicit=lang)
    if not owns_test(actor, test):
        raise SmartPasteError("FORBIDDEN", eco_msg("SP_EDIT_DENIED", safe_lang), http_status=403)

    # Recover canonical subject_code from spec_version ("sp2:<code") or fallback to legacy mapping
    spec = str(getattr(test, "spec_version", "") or "")
    subject_code = ""
    if spec.startswith("sp2:"):
        cand = spec.split(":", 1)[1].strip().lower()
        if cand in DEFAULTS_BY_CODE:
            subject_code = cand
    if not subject_code:
        subject_code = normalize_subject_code(getattr(test, "subject", None)) or "ona_tili"

    passages_qs = list(test.passages.order_by("order", "id"))
    passages_out: list[dict[str, Any]] = []
    passage_ref_by_id: dict[int, str] = {}
    for idx, rp in enumerate(passages_qs, start=1):
        ref = (rp.stimulus_ref or "").strip() or f"P{idx}"
        passage_ref_by_id[rp.pk] = ref
        passages_out.append(
            {
                "id": ref,
                "title": rp.title or f"Matn {idx}",
                "content": rp.content,
                **({"source": rp.source} if rp.source else {}),
                **({"audio_url": rp.audio_url} if rp.audio_url else {}),
            }
        )

    questions_qs = list(
        test.questions.select_related("section", "reading_passage")
        .prefetch_related("choices", "matching_prompts__correct_pair__correct_option", "matching_options")
        .order_by("position", "id")
    )

    questions_out: list[dict[str, Any]] = []
    for idx, q in enumerate(questions_qs, start=1):
        cfg = q.config if isinstance(q.config, dict) else {}
        q_num = q.position if q.position and q.position > 0 else idx
        sec_name = q.section.name if q.section_id and q.section else ""
        p_ref = passage_ref_by_id.get(q.reading_passage_id, "") if q.reading_passage_id else ""
        topic_slug = str(q.skill_tags[0]) if isinstance(q.skill_tags, list) and q.skill_tags else ""
        qtype_db = (q.question_type or "").lower()

        base: dict[str, Any] = {
            "number": q_num,
            "text": q.text,
            "points": int(q.points or 1),
        }
        if topic_slug:
            base["topic_slug"] = topic_slug
        if sec_name:
            base["section"] = sec_name
        if p_ref:
            base["passage_ref"] = p_ref
        elif q.passage:
            base["passage"] = q.passage
        if q.explanation:
            base["explanation"] = q.explanation
        if cfg.get("answer_format"):
            base["answer_format"] = cfg["answer_format"]

        if qtype_db == "written":
            questions_out.append(
                {
                    **base,
                    "type": "essay",
                    "min_words": int(cfg.get("min_words") or 150),
                    "max_words": int(cfg.get("max_words") or 600),
                }
            )
        elif qtype_db in ("matching_matrix", "matching"):
            prompts_list = list(q.matching_prompts.order_by("position", "id"))
            m_opts_list = list(q.matching_options.order_by("position", "id"))
            opt_letter_by_id: dict[int, str] = {}
            m_opts_out: list[dict[str, str]] = []
            for o_idx, mo in enumerate(m_opts_list):
                letter = OPTION_KEYS[o_idx] if o_idx < len(OPTION_KEYS) else str(o_idx + 1)
                opt_letter_by_id[mo.pk] = letter
                m_opts_out.append({"key": letter, "text": mo.text})

            prompts_out: list[dict[str, str]] = []
            pairs_out: dict[str, str] = {}
            for p_idx, mp in enumerate(prompts_list, start=1):
                pk = str(p_idx)
                prompts_out.append({"key": pk, "text": mp.text})
                pair = getattr(mp, "correct_pair", None)
                if pair is not None and pair.correct_option_id in opt_letter_by_id:
                    pairs_out[pk] = opt_letter_by_id[pair.correct_option_id]
            if not pairs_out and q.correct_text:
                pairs_out = parse_matching_matrix(q.correct_text)
            questions_out.append(
                {
                    **base,
                    "type": "matching",
                    "prompts": prompts_out,
                    "matching_options": m_opts_out,
                    "correct_pairs": pairs_out,
                }
            )
        elif qtype_db == "dual_open_calc":
            dual_cfg = cfg.get("dual_parts") if isinstance(cfg.get("dual_parts"), dict) else {}
            if dual_cfg.get("a") and dual_cfg.get("b"):
                parts_out = {
                    "a": {
                        "prompt": str(dual_cfg["a"].get("prompt") or "a)"),
                        "accepted": list(dual_cfg["a"].get("accepted") or []),
                    },
                    "b": {
                        "prompt": str(dual_cfg["b"].get("prompt") or "b)"),
                        "accepted": list(dual_cfg["b"].get("accepted") or []),
                    },
                }
            else:
                raw_ct = (q.correct_text or "").split("|", 1)
                a_acc = [x.strip() for x in (raw_ct[0] if raw_ct else "").split(";") if x.strip()]
                b_acc = [x.strip() for x in (raw_ct[1] if len(raw_ct) > 1 else "").split(";") if x.strip()]
                subp = cfg.get("subparts") if isinstance(cfg.get("subparts"), list) else ["a)", "b)"]
                parts_out = {
                    "a": {"prompt": str(subp[0]) if len(subp) > 0 else "a)", "accepted": a_acc},
                    "b": {"prompt": str(subp[1]) if len(subp) > 1 else "b)", "accepted": b_acc},
                }
            questions_out.append({**base, "type": "open_dual", "parts": parts_out})
        elif qtype_db in ("short_answer", "text", "gap_fill", "inline_gap_fill"):
            acc = cfg.get("accepted_answers")
            if not isinstance(acc, list) or not acc:
                acc = [x.strip() for x in (q.correct_text or "").split(";") if x.strip()]
            sp_type = "open_multistep" if cfg.get("smart_paste_type") == "open_multistep" else "open_short"
            questions_out.append({**base, "type": sp_type, "accepted_answers": acc})
        else:
            choices_list = list(q.choices.order_by("position", "id"))
            opts_out: list[dict[str, str]] = []
            correct_key = ""
            for c_idx, ch in enumerate(choices_list):
                letter = OPTION_KEYS[c_idx] if c_idx < len(OPTION_KEYS) else str(c_idx + 1)
                opts_out.append({"key": letter, "text": ch.text})
                if ch.is_correct and not correct_key:
                    correct_key = letter
            questions_out.append(
                {
                    **base,
                    "type": "single_choice",
                    "options": opts_out,
                    "correct_answer": correct_key,
                }
            )

    is_untimed = not bool(test.time_limit_minutes and test.time_limit_minutes > 0)
    return {
        "schema": SCHEMA_VERSION,
        "exam_id": test.pk,
        "title": test.title,
        "description": test.description or "",
        "subject": subject_code,
        "exam_type": _MODEL_TO_EXAM_TYPE.get(test.exam_type, "milliy_sertifikat"),
        "topic_slug": getattr(test, "topic_slug", "") or "",
        "is_free": bool(getattr(test, "is_free", False)),
        "difficulty": getattr(test, "difficulty", "medium") or "medium",
        "enable_rasch": bool(test.enable_rash),
        "duration_minutes": None if is_untimed else int(test.time_limit_minutes),
        "is_untimed": is_untimed,
        "status": test.status,
        "group_id": test.assigned_group_id,
        "passages": passages_out,
        "questions": questions_out,
    }


def _build_ai_prompts(subject_code: str, title_uz: str, title_ru: str, title_en: str, has_essay: bool, topics: list[str]) -> dict[str, str]:
    topic_str = ", ".join(topics[:6])
    essay_rule_uz = (
        "Oxirida 1 ta `essay` savoli qo'shishingiz mumkin."
        if has_essay
        else "MUHIM: Bu fanda `essay` turi TAQIQLANGAN — faqat `single_choice`, `matching`, `open_dual`, `open_short` turlaridan foydalaning."
    )
    essay_rule_ru = (
        "В конце можно добавить 1 задание типа `essay`."
        if has_essay
        else "ВАЖНО: Для этого предмета тип `essay` ЗАПРЕЩЁН — используйте только `single_choice`, `matching`, `open_dual`, `open_short`."
    )
    essay_rule_en = (
        "You may include 1 `essay` task at the end."
        if has_essay
        else "IMPORTANT: `essay` type is FORBIDDEN for this subject — use only `single_choice`, `matching`, `open_dual`, `open_short`."
    )
    return {
        "uz": (
            f"GRANDEC Smart Paste 2.0 (`{SCHEMA_VERSION}`) formatida «{title_uz}» fanidan "
            f"1PL+PCM Rasch imtihoni tuzib ber. Faqat sof JSON qaytar.\n"
            f"Majburiy maydonlar: schema='{SCHEMA_VERSION}', title, subject='{subject_code}', "
            f"exam_type='milliy_sertifikat', enable_rasch=true, duration_minutes=120, passages=[], questions=[].\n"
            f"Savol turlari: `single_choice` (options: A..D, correct_answer, points:1), "
            f"`matching` (prompts 1..3, matching_options A..F, correct_pairs, points:3), "
            f"`open_dual` (parts.a.accepted[], parts.b.accepted[], points:2), "
            f"`open_short` (accepted_answers[], points:1).\n"
            f"Mavzu teglari (`topic_slug`): {topic_str}.\n"
            f"{essay_rule_uz}"
        ),
        "ru": (
            f"Составь экзамен 1PL+PCM Rasch по предмету «{title_ru}» в формате GRANDEC Smart Paste 2.0 "
            f"(`{SCHEMA_VERSION}`). Верни строго валидный JSON.\n"
            f"Поля: schema='{SCHEMA_VERSION}', title, subject='{subject_code}', "
            f"exam_type='milliy_sertifikat', enable_rasch=true, duration_minutes=120, passages=[], questions=[].\n"
            f"Типы заданий: `single_choice` (A..D, points:1), `matching` (1..3 -> A..F, points:3), "
            f"`open_dual` (parts.a/b accepted[], points:2), `open_short` (accepted_answers[], points:1).\n"
            f"Теги тем (`topic_slug`): {topic_str}.\n"
            f"{essay_rule_ru}"
        ),
        "en": (
            f"Generate a 1PL+PCM Rasch exam for «{title_en}» in GRANDEC Smart Paste 2.0 (`{SCHEMA_VERSION}`) format. "
            f"Return strictly valid JSON.\n"
            f"Fields: schema='{SCHEMA_VERSION}', title, subject='{subject_code}', "
            f"exam_type='milliy_sertifikat', enable_rasch=true, duration_minutes=120, passages=[], questions=[].\n"
            f"Question types: `single_choice` (A..D, points:1), `matching` (1..3 -> A..F, points:3), "
            f"`open_dual` (parts.a/b accepted[], points:2), `open_short` (accepted_answers[], points:1).\n"
            f"Topic slugs (`topic_slug`): {topic_str}.\n"
            f"{essay_rule_en}"
        ),
    }


def _subject_starter_template(subject_code: str) -> dict[str, Any]:
    prof = DEFAULTS_BY_CODE[subject_code]
    topics = [t[0] for t in CURRICULUM_TOPICS.get(subject_code, [("umumiy", "Umumiy", "Umumiy")])]
    t0 = topics[0]
    t1 = topics[1] if len(topics) > 1 else t0
    t2 = topics[2] if len(topics) > 2 else t0

    if subject_code == "ona_tili":
        return {
            "schema": SCHEMA_VERSION,
            "title": "Ona tili va adabiyot — Milliy Sertifikat (Smart Paste)",
            "description": "1PL+PCM Rasch + Split-Screen matn + Esse namunasi",
            "subject": "ona_tili",
            "exam_type": "milliy_sertifikat",
            "enable_rasch": True,
            "duration_minutes": 120,
            "is_untimed": False,
            "passages": [
                {
                    "id": "P1",
                    "title": "Ilm va ma'rifat haqida matn",
                    "content": "O'zbek adabiy tili boy tarixiy merosga ega bo'lib, Alisher Navoiy asarlarida yuksak badiiy cho'qqiga ko'tarilgan.",
                }
            ],
            "questions": [
                {
                    "number": 1,
                    "type": "single_choice",
                    "text": "Qaysi qatorda imlo qoidasiga to'g'ri yozilgan so'z berilgan?",
                    "options": {"A": "ma'naviyat", "B": "manaviyat", "C": "ma'noviyat", "D": "manaviyot"},
                    "correct_answer": "A",
                    "points": 1,
                    "topic_slug": t0,
                    "section": "Tilshunoslik",
                },
                {
                    "number": 2,
                    "type": "single_choice",
                    "passage_ref": "P1",
                    "text": "Matnga ko'ra, o'zbek adabiy tili kimning asarlarida yuksak cho'qqiga ko'tarilgan?",
                    "options": {"A": "Alisher Navoiy", "B": "Bobur", "C": "Lutfiy", "D": "Mashrab"},
                    "correct_answer": "A",
                    "points": 1,
                    "topic_slug": "matn-tahlili",
                    "section": "O'qib tushunish",
                },
                {
                    "number": 33,
                    "type": "matching",
                    "text": "Gap bo'laklarini ularning so'roqlari bilan moslashtiring (33–35):",
                    "prompts": [
                        {"key": "1", "text": "Ega"},
                        {"key": "2", "text": "To'ldiruvchi"},
                        {"key": "3", "text": "Aniqlovchi"},
                    ],
                    "matching_options": {
                        "A": "Kim? Nima?",
                        "B": "Qanday? Qaysi?",
                        "C": "Kimni? Nimaga?",
                        "D": "Qayerda? Qachon?",
                    },
                    "correct_pairs": {"1": "A", "2": "C", "3": "B"},
                    "points": 3,
                    "topic_slug": "sintaksis",
                    "section": "Grammatika",
                },
                {
                    "number": 36,
                    "type": "open_dual",
                    "text": "«O'zbekiston» so'zida: a) unli tovushlar soni; b) nechta bo'g'in bor?",
                    "parts": {
                        "a": {"prompt": "a) Unli tovushlar soni", "accepted": ["4", "to'rt"]},
                        "b": {"prompt": "b) Bo'g'inlar soni", "accepted": ["4", "to'rt"]},
                    },
                    "points": 2,
                    "topic_slug": t0,
                    "section": "Tilshunoslik",
                },
                {
                    "number": 45,
                    "type": "essay",
                    "text": "«Kitobxonlik madaniyati — jamiyat taraqqiyotining asosi» mavzusida esse yozing.",
                    "min_words": 200,
                    "max_words": 500,
                    "points": 24,
                    "topic_slug": "adabiyot",
                    "section": "Yozma ish",
                },
            ],
        }

    if subject_code == "ingliz_tili":
        return {
            "schema": SCHEMA_VERSION,
            "title": "English Multi-level — Reading & Writing (Smart Paste)",
            "description": "CEFR Multi-level CBT template with passage and essay",
            "subject": "ingliz_tili",
            "exam_type": "multilevel",
            "enable_rasch": True,
            "duration_minutes": 120,
            "is_untimed": False,
            "passages": [
                {
                    "id": "P1",
                    "title": "Renewable Energy Transition",
                    "content": "Solar and wind power have become the cheapest sources of new electricity in many regions over the past decade.",
                }
            ],
            "questions": [
                {
                    "number": 1,
                    "type": "single_choice",
                    "passage_ref": "P1",
                    "text": "According to the passage, what has become the cheapest source of new electricity?",
                    "options": {
                        "A": "Solar and wind power",
                        "B": "Coal stations",
                        "C": "Diesel generators",
                        "D": "Tidal turbines only",
                    },
                    "correct_answer": "A",
                    "points": 1,
                    "topic_slug": "reading",
                    "section": "Reading",
                },
                {
                    "number": 2,
                    "type": "open_short",
                    "text": "Complete with ONE word: She has been studying English ___ three years.",
                    "accepted_answers": ["for"],
                    "points": 1,
                    "topic_slug": "grammar",
                    "section": "Grammar",
                },
                {
                    "number": 3,
                    "type": "essay",
                    "text": "Some people think remote education will replace traditional classrooms. Discuss both views.",
                    "min_words": 250,
                    "max_words": 450,
                    "points": 24,
                    "topic_slug": "vocabulary",
                    "section": "Writing",
                },
            ],
        }

    if subject_code == "kimyo":
        return {
            "schema": SCHEMA_VERSION,
            "title": "Kimyo — Milliy Sertifikat Rasch Mock (Smart Paste)",
            "description": "1PL+PCM Kimyo namunasi (Y-1 + 33-35 + 36a-45b)",
            "subject": "kimyo",
            "exam_type": "milliy_sertifikat",
            "enable_rasch": True,
            "duration_minutes": 120,
            "is_untimed": False,
            "passages": [],
            "questions": [
                {
                    "number": 1,
                    "type": "single_choice",
                    "text": "Sulfat kislotaning ($H_2SO_4$) molyar massasi nechaga teng (g/mol)?",
                    "options": {"A": "98", "B": "80", "C": "64", "D": "100"},
                    "correct_answer": "A",
                    "points": 1,
                    "topic_slug": t0,
                    "section": "Umumiy kimyo",
                },
                {
                    "number": 33,
                    "type": "matching",
                    "text": "Moddalarni ularning sinflari bilan moslashtiring:",
                    "prompts": [
                        {"key": "1", "text": "H₂SO₄"},
                        {"key": "2", "text": "NaOH"},
                        {"key": "3", "text": "NaCl"},
                    ],
                    "matching_options": {"A": "Kislota", "B": "Asos", "C": "Tuz", "D": "Oksid"},
                    "correct_pairs": {"1": "A", "2": "B", "3": "C"},
                    "points": 3,
                    "topic_slug": t1,
                    "section": "Anorganik kimyo",
                },
                {
                    "number": 36,
                    "type": "open_dual",
                    "text": "19.6 g H₂SO₄ eritmada bor: a) mol miqdorini toping; b) kislota formulasini yozing.",
                    "parts": {
                        "a": {"prompt": "a) n (mol)", "accepted": ["0.2", "1/5"]},
                        "b": {"prompt": "b) Formula", "accepted": ["H2SO4", "H₂SO₄"]},
                    },
                    "points": 2,
                    "topic_slug": "masalalar",
                    "section": "Masalalar",
                },
            ],
        }

    if subject_code == "matematika":
        return {
            "schema": SCHEMA_VERSION,
            "title": "Matematika — 1PL+PCM Rasch Mock (Smart Paste)",
            "description": "Y-1 + Y-2 moslashtirish + O-1 36a-45b namunasi",
            "subject": "matematika",
            "exam_type": "milliy_sertifikat",
            "enable_rasch": True,
            "duration_minutes": 120,
            "is_untimed": False,
            "passages": [],
            "questions": [
                {
                    "number": 1,
                    "type": "single_choice",
                    "text": "$2x + 6 = 14$ tenglamaning ildizini toping.",
                    "options": {"A": "4", "B": "5", "C": "3", "D": "6"},
                    "correct_answer": "A",
                    "points": 1,
                    "topic_slug": t1,
                    "section": "Algebra",
                },
                {
                    "number": 33,
                    "type": "matching",
                    "text": "Ifodalarni qiymatlari bilan moslashtiring:",
                    "prompts": [
                        {"key": "1", "text": "$\\sqrt{16}$"},
                        {"key": "2", "text": "$3^2$"},
                        {"key": "3", "text": "$2^3$"},
                    ],
                    "matching_options": {"A": "4", "B": "8", "C": "9", "D": "12"},
                    "correct_pairs": {"1": "A", "2": "C", "3": "B"},
                    "points": 3,
                    "topic_slug": t0,
                    "section": "Algebra",
                },
                {
                    "number": 36,
                    "type": "open_dual",
                    "text": "To'g'ri to'rtburchak tomonlari 6 sm va 4 sm: a) yuzi; b) perimetri.",
                    "parts": {
                        "a": {"prompt": "a) S (sm²)", "accepted": ["24"]},
                        "b": {"prompt": "b) P (sm)", "accepted": ["20"]},
                    },
                    "points": 2,
                    "topic_slug": "geometriya",
                    "section": "Geometriya",
                    "answer_format": "numeric",
                },
            ],
        }

    # Generic STEM / Humanities template (biologiya, huquq, fizika, tarix, geografiya)
    return {
        "schema": SCHEMA_VERSION,
        "title": f"{prof['title_uz']} — 1PL+PCM Rasch Mock (Smart Paste)",
        "description": f"{prof['title_uz']} fanidan Y-1, Y-2 va O-1 (a/b) namunaviy imtihoni",
        "subject": subject_code,
        "exam_type": "milliy_sertifikat",
        "enable_rasch": True,
        "duration_minutes": 120,
        "is_untimed": False,
        "passages": [],
        "questions": [
            {
                "number": 1,
                "type": "single_choice",
                "text": f"{prof['title_uz']} bo'yicha 1-savol matnini shu yerga yozing.",
                "options": {"A": "To'g'ri variant", "B": "Chalg'ituvchi 1", "C": "Chalg'ituvchi 2", "D": "Chalg'ituvchi 3"},
                "correct_answer": "A",
                "points": 1,
                "topic_slug": t0,
                "section": prof["title_uz"],
            },
            {
                "number": 33,
                "type": "matching",
                "text": "Tushunchalarni ta'riflari bilan moslashtiring (33–35):",
                "prompts": [
                    {"key": "1", "text": "1-tushuncha"},
                    {"key": "2", "text": "2-tushuncha"},
                    {"key": "3", "text": "3-tushuncha"},
                ],
                "matching_options": {"A": "A ta'rif", "B": "B ta'rif", "C": "C ta'rif", "D": "D ta'rif"},
                "correct_pairs": {"1": "A", "2": "B", "3": "C"},
                "points": 3,
                "topic_slug": t1,
                "section": prof["title_uz"],
            },
            {
                "number": 36,
                "type": "open_dual",
                "text": "Ikki qismli ochiq topshiriq (36a–b):",
                "parts": {
                    "a": {"prompt": "a) Birinchi qism", "accepted": ["10"]},
                    "b": {"prompt": "b) Ikkinchi qism", "accepted": ["25"]},
                },
                "points": 2,
                "topic_slug": t2,
                "section": prof["title_uz"],
            },
        ],
    }


def _topic_practice_starter_template(subject_code: str, topic_slug: str, topic_title: str) -> dict[str, Any]:
    prof = DEFAULTS_BY_CODE.get(subject_code, DEFAULTS_BY_CODE["ona_tili"])
    if subject_code == "ona_tili":
        return {
            "schema": SCHEMA_VERSION,
            "title": f"{topic_title} — Mavzuli mashq #1",
            "description": f"{topic_title} mavzusi bo'yicha darhol tekshirish va tushuntirishli mashq to'plami.",
            "subject": subject_code,
            "exam_type": "topic_practice",
            "topic_slug": topic_slug,
            "is_free": True,
            "difficulty": "medium",
            "enable_rasch": False,
            "is_untimed": True,
            "passages": [],
            "questions": [
                {
                    "number": 1,
                    "type": "single_choice",
                    "difficulty": "easy",
                    "text": "Qaysi qatordagi barcha so'zlar imlo qoidalariga muvofiq to'g'ri yozilgan?",
                    "options": {
                        "A": "muvaffaqiyat, taassurot, mas'uliyat",
                        "B": "muvofaqiyat, taasurot, masuliyat",
                        "C": "muvaffaqiyat, taassurot, masuliyat",
                        "D": "muvaffaqiat, taassurot, mas'uliyat",
                    },
                    "correct_answer": "A",
                    "points": 1,
                    "explanation": "Qo'sh undoshli 'muvaffaqiyat', 'taassurot' va tutuq belgili 'mas'uliyat' so'zlari aynan A variantda to'g'ri yozilgan.",
                },
                {
                    "number": 2,
                    "type": "single_choice",
                    "difficulty": "medium",
                    "text": "Qaysi so'zda tovush tushishi hodisasi yuz bergan?",
                    "options": {
                        "A": "shahrimiz",
                        "B": "kitobimiz",
                        "C": "maktablar",
                        "D": "daftarim",
                    },
                    "correct_answer": "A",
                    "points": 1,
                    "explanation": "'Shahar' + '-imiz' qo'shilganda ikkinchi bo'g'indagi 'a' unlisi tushib qoladi: shahrimiz.",
                },
            ],
        }
    return {
        "schema": SCHEMA_VERSION,
        "title": f"{prof['title_uz']} · {topic_title} — Mavzuli mashq #1",
        "description": f"{topic_title} mavzusi bo'yicha tezkor tushuntirishli mashq to'plami.",
        "subject": subject_code,
        "exam_type": "topic_practice",
        "topic_slug": topic_slug,
        "is_free": True,
        "difficulty": "medium",
        "enable_rasch": False,
        "is_untimed": True,
        "passages": [],
        "questions": [
            {
                "number": 1,
                "type": "single_choice",
                "difficulty": "easy",
                "text": f"{topic_title} bo'yicha 1-savol matnini shu yerga yozing.",
                "options": {
                    "A": "To'g'ri variant",
                    "B": "Chalg'ituvchi 1",
                    "C": "Chalg'ituvchi 2",
                    "D": "Chalg'ituvchi 3",
                },
                "correct_answer": "A",
                "points": 1,
                "explanation": "Nima uchun A variant to'g'ri ekanligi haqida qisqa tushuntirish.",
            },
            {
                "number": 2,
                "type": "single_choice",
                "difficulty": "medium",
                "text": f"{topic_title} bo'yicha 2-savol matnini shu yerga yozing.",
                "options": {
                    "A": "Chalg'ituvchi 1",
                    "B": "To'g'ri variant",
                    "C": "Chalg'ituvchi 2",
                    "D": "Chalg'ituvchi 3",
                },
                "correct_answer": "B",
                "points": 1,
                "explanation": "B variant to'g'ri javob bo'lishining qisqa izohi.",
            },
        ],
    }


def get_smart_paste_templates(*, subject_code: str | None = None, lang: str = "uz") -> dict[str, Any]:
    """Return starter JSON templates + 3-language AI generation prompts + subject topics."""
    safe_lang = resolve_lang(explicit=lang)
    codes = list(DEFAULTS_BY_CODE.keys())
    if subject_code:
        norm = normalize_subject_code(subject_code)
        if not norm:
            raise SmartPasteError("SUBJECT_NOT_FOUND", eco_msg("SUBJECT_NOT_FOUND", safe_lang), http_status=404)
        codes = [norm]

    items: list[dict[str, Any]] = []
    for code in codes:
        prof = get_subject_profile_dict(code, lang=safe_lang) or DEFAULTS_BY_CODE[code]
        catalog = get_subject_topic_catalog(code, lang=safe_lang)
        topics = [
            {"slug": item["slug"], "title": item["title"], "section": item["section_title"]}
            for item in catalog
        ]
        first_slug = topics[0]["slug"] if topics else "umumiy"
        first_title = topics[0]["title"] if topics else prof["title_uz"]
        items.append(
            {
                "subject_code": code,
                "title": prof.get("title") or prof["title_uz"],
                "title_uz": prof["title_uz"],
                "title_ru": prof["title_ru"],
                "title_en": prof["title_en"],
                "has_essay_module": bool(prof["has_essay_module"]),
                "default_duration_minutes": int(prof.get("default_rasch_duration_minutes") or DEFAULT_RASCH_DURATION),
                "topics": topics,
                "template": _subject_starter_template(code),
                "topic_practice_template": _topic_practice_starter_template(code, first_slug, first_title),
                "ai_prompts": _build_ai_prompts(
                    code,
                    prof["title_uz"],
                    prof["title_ru"],
                    prof["title_en"],
                    bool(prof["has_essay_module"]),
                    [t["slug"] for t in topics],
                ),
            }
        )

    return {
        "schema": SCHEMA_VERSION,
        "count": len(items),
        "templates": items,
    }
