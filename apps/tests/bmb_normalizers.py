"""
apps/tests/bmb_normalizers.py

Subject-specific BMB answer normalizers, editable subject exam profile presets,
matching grid scoring (e.g. Q33-Q35 A-F), and multipart open-item partial
credit (e.g. Q36a-Q45b).

Single source of truth used by CBT scoring, Titul/OMR grading, and Practice mode.
"""

from __future__ import annotations

import re
import unicodedata
from fractions import Fraction
from typing import Any, Mapping

# Editable preset definitions (Admin/Teacher may override per Test)
BMB_SUBJECT_PROFILES: dict[str, dict[str, Any]] = {
    "ona_tili": {
        "label_uz": "Ona tili va adabiyot",
        "mcq_range": [1, 35],
        "matching_range": None,
        "open_multipart_range": [36, 44],
        "has_essay": True,
        "essay_question_number": 45,
        "tools": [],
        "normalizer": "uzbek_text",
        "scale": "milliy_45_a_plus_c",
    },
    "matematika": {
        "label_uz": "Matematika",
        "mcq_range": [1, 32],
        "matching_range": [33, 35],
        "open_multipart_range": [36, 45],
        "has_essay": False,
        "tools": ["latex"],
        "normalizer": "numeric",
        "scale": "milliy_45_a_plus_c",
    },
    "fizika": {
        "label_uz": "Fizika",
        "mcq_range": [1, 32],
        "matching_range": [33, 35],
        "open_multipart_range": [36, 45],
        "has_essay": False,
        "tools": ["latex", "calculator"],
        "normalizer": "numeric_unit",
        "scale": "milliy_45_a_plus_c",
    },
    "kimyo": {
        "label_uz": "Kimyo",
        "mcq_range": [1, 32],
        "matching_range": [33, 35],
        "open_multipart_range": [36, 45],
        "has_essay": False,
        "tools": ["periodic_table", "solubility_table", "calculator", "latex"],
        "normalizer": "chemistry",
        "scale": "milliy_45_a_plus_c",
    },
    "biologiya": {
        "label_uz": "Biologiya",
        "mcq_range": [1, 32],
        "matching_range": [33, 35],
        "open_multipart_range": [36, 45],
        "has_essay": False,
        "tools": ["image_zoom"],
        "normalizer": "biology_text",
        "scale": "milliy_45_a_plus_c",
    },
    "huquq": {
        "label_uz": "Huquq",
        "mcq_range": [1, 32],
        "matching_range": [33, 35],
        "open_multipart_range": [36, 45],
        "has_essay": False,
        "tools": ["split_document", "highlighter"],
        "normalizer": "uzbek_text",
        "scale": "milliy_45_a_plus_c",
    },
    "tarix": {
        "label_uz": "Tarix",
        "mcq_range": [1, 32],
        "matching_range": [33, 35],
        "open_multipart_range": [36, 45],
        "has_essay": False,
        "tools": ["split_document", "highlighter"],
        "normalizer": "uzbek_text",
        "scale": "milliy_45_a_plus_c",
    },
    "ingliz_tili": {
        "label_uz": "Ingliz tili",
        "sections": ["listening", "reading", "grammar", "writing"],
        "has_essay": True,
        "tools": ["audio_player", "highlighter", "split_document"],
        "normalizer": "english_text",
        "scale": "cefr_multilevel",
    },
}

_SUBJECT_ALIASES = {
    "uzbek": "ona_tili",
    "ona_tili": "ona_tili",
    "english": "ingliz_tili",
    "ingliz_tili": "ingliz_tili",
    "chemistry": "kimyo",
    "kimyo": "kimyo",
    "biology": "biologiya",
    "biologiya": "biologiya",
    "law": "huquq",
    "huquq": "huquq",
    "math": "matematika",
    "matematika": "matematika",
    "physics": "fizika",
    "fizika": "fizika",
    "history": "tarix",
    "tarix": "tarix",
}

_SUBSCRIPT_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉⁺⁻", "0123456789+-")
_APOSTROPHE_RE = re.compile(r"[`´’‘ʼʻʹˈ']")
_UNIT_RE = re.compile(r"\s*(?:g/mol|mol/l|mol|gr|kg|mg|sm|mm|km|m/s\^?2|m/s|j|kj|pa|kpa|v|a|w|s|m|l|%)\s*$", re.I)


def get_subject_profile(subject: str) -> dict[str, Any]:
    key = _SUBJECT_ALIASES.get(str(subject or "").strip().lower(), "ona_tili")
    return {"key": key, **BMB_SUBJECT_PROFILES[key]}


def normalize_uzbek_text(raw: str | None) -> str:
    """Normalize Uzbek apostrophes (all 7 variants), casing, and punctuation via grading_ast."""
    from apps.exam_ecosystem.grading_ast import canonicalize_uzbek_text

    return canonicalize_uzbek_text(raw)


def normalize_english_text(raw: str | None) -> str:
    s = unicodedata.normalize("NFKC", str(raw or ""))
    s = _APOSTROPHE_RE.sub("'", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def normalize_chemistry_text(raw: str | None) -> str:
    """Convert Unicode subscripts/superscripts (H₂SO₄ -> h2so4) and normalize spacing via grading_ast."""
    from apps.exam_ecosystem.grading_ast import canonicalize_chemistry_text

    return canonicalize_chemistry_text(raw)


def parse_numeric_value(raw: str | None) -> float | None:
    """Parse decimals (0.5 / 0,5), fractions (1/2), and safe math via Zero-Eval AST evaluator."""
    from apps.exam_ecosystem.grading_ast import safe_eval_math

    val = safe_eval_math(raw)
    if val is not None:
        return val
    s = unicodedata.normalize("NFKC", str(raw or "")).strip()
    if not s:
        return None
    s = s.replace("\u2212", "-").replace(" ", "")
    s = _UNIT_RE.sub("", s)
    s = s.replace(",", ".")
    if "/" in s and s.count("/") == 1:
        try:
            frac = Fraction(s)
            return float(frac)
        except (ValueError, ZeroDivisionError):
            return None
    try:
        return float(s)
    except ValueError:
        return None


def answers_match(
    submitted: str | None,
    accepted: str | list[str] | tuple[str, ...],
    *,
    subject: str = "ona_tili",
    numeric_tolerance: float = 1e-4,
) -> bool:
    """Compare a student answer against accepted key(s) using the subject normalizer."""
    candidates = [accepted] if isinstance(accepted, str) else list(accepted or [])
    if not candidates or submitted is None:
        return False
    profile = get_subject_profile(subject)
    mode = profile.get("normalizer", "uzbek_text")

    if mode in ("numeric", "numeric_unit", "chemistry"):
        sub_num = parse_numeric_value(submitted)
        if sub_num is not None:
            for cand in candidates:
                c_num = parse_numeric_value(cand)
                if c_num is not None and abs(sub_num - c_num) <= numeric_tolerance:
                    return True

    if mode == "chemistry":
        sub_chem = normalize_chemistry_text(submitted)
        return any(sub_chem and sub_chem == normalize_chemistry_text(c) for c in candidates)

    if mode == "english_text":
        sub_en = normalize_english_text(submitted)
        return any(sub_en and sub_en == normalize_english_text(c) for c in candidates)

    sub_uz = normalize_uzbek_text(submitted)
    return any(sub_uz and sub_uz == normalize_uzbek_text(c) for c in candidates)


def score_matching_item(
    submitted: Mapping[str, str],
    answer_key: Mapping[str, str],
    *,
    max_points: float = 1.0,
) -> dict[str, Any]:
    """Score a matching grid (e.g. 33->A, 34->C, 35->F) with exact partial credit."""
    keys = list(answer_key.keys())
    if not keys:
        return {"score": 0.0, "max_score": max_points, "correct": 0, "total": 0}
    correct = 0
    for k in keys:
        sub_val = str(submitted.get(k, "") or "").strip().upper()
        key_val = str(answer_key.get(k, "") or "").strip().upper()
        if sub_val and sub_val == key_val:
            correct += 1
    fraction = correct / len(keys)
    return {
        "score": round(max_points * fraction, 2),
        "max_score": float(max_points),
        "correct": correct,
        "total": len(keys),
        "is_full": correct == len(keys),
        "is_partial": 0 < correct < len(keys),
    }


def score_multipart_open_item(
    submitted_parts: Mapping[str, str],
    key_parts: Mapping[str, str | list[str]],
    *,
    subject: str = "ona_tili",
    part_points: float = 1.0,
) -> dict[str, Any]:
    """Score multi-part open question (e.g. {'a': '...', 'b': '...'}) with per-part credit."""
    parts_result: dict[str, bool] = {}
    earned = 0.0
    for part_key, accepted in key_parts.items():
        ok = answers_match(
            submitted_parts.get(part_key),
            accepted,
            subject=subject,
        )
        parts_result[part_key] = ok
        if ok:
            earned += part_points
    total = float(part_points) * len(key_parts)
    return {
        "score": round(earned, 2),
        "max_score": round(total, 2),
        "parts": parts_result,
        "is_full": len(key_parts) > 0 and all(parts_result.values()),
        "is_partial": 0 < earned < total,
    }


def parse_bulk_answer_keys(raw_text: str) -> dict[str, str]:
    """Parse teacher quick-paste keys like ``1a 2b 35d 36a: javob1, 36b: javob2``."""
    out: dict[str, str] = {}
    text = str(raw_text or "").strip()
    if not text:
        return out
    # Multipart explicit lines: 36a: value
    for m in re.finditer(r"\b(\d{1,3}[a-zA-Z])\s*[:=]\s*([^\n,;]+)", text):
        out[m.group(1).lower()] = m.group(2).strip()
    # MCQ compact pairs: 1a, 2 B, 35-d
    for m in re.finditer(r"\b(\d{1,3})\s*[\-\.\)]?\s*([A-Ea-e])\b", text):
        qnum = m.group(1)
        if not any(k.startswith(qnum) and len(k) > len(qnum) for k in out):
            out[qnum] = m.group(2).upper()
    return out
