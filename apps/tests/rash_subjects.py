"""Subject-specific Rasch profiles, structural assumptions, and domain answer normalizers.

Keeps Uzbek, Chemistry, Biology, Law, and Attestation cleanly isolated:
- Uzbek Language & Literature: optional 24-pt essay in ``full`` mode (44Q / 49 objective fields + Q45).
- Chemistry: 1PL Rasch objective/short/multipart scoring with formula & numeric tolerance (NO Uzbek essay).
- Biology: 1PL Rasch objective/short/multipart scoring with genetics/ratio normalization (NO Uzbek essay).
- Law: 1PL Rasch objective/situational/short scoring (NO Uzbek essay).
- English (IELTS / CEFR Multilevel / English Practice): EXCLUDED from automatic Rasch conversion.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Sequence

from apps.tests.rash_policy import APOSTROPHES, normalize_short_answer

_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_ARROWS = ("<=>", "<->", "⇌", "⇄", "→", "->", "=>", "⟹", "⟶")


@dataclass(frozen=True)
class SubjectRaschSpec:
    subject: str
    profile_key: str
    title_uz: str
    title_en: str
    requires_essay: bool
    supports_partial_credit: bool
    default_time_minutes: int
    expected_objective_fields: int | None  # None = variable practice/mock count (>=2)
    scale_type: str = "rasch_t50_10"
    official_certificate_claimed: bool = False
    official_note: str = (
        "GRANDEC Rasch amaliy/mock baholash konfiguratsiyasi. "
        "Davlat (UZBMB) rasmiy ekvivalenti alohida ruxsatisiz berilmaydi."
    )


SUBJECT_RASCH_SPECS: dict[str, SubjectRaschSpec] = {
    "uzbek": SubjectRaschSpec(
        subject="uzbek",
        profile_key="ms_uzbek",
        title_uz="Ona tili va adabiyot (Milliy sertifikat · RASH)",
        title_en="Uzbek Language & Literature (National Certificate · RASH)",
        requires_essay=False,  # True only when package.mode == "full"
        supports_partial_credit=True,
        default_time_minutes=180,
        expected_objective_fields=49,
        official_certificate_claimed=False,
    ),
    "chemistry": SubjectRaschSpec(
        subject="chemistry",
        profile_key="ms_chemistry",
        title_uz="Kimyo (Milliy sertifikat · RASH)",
        title_en="Chemistry (National Certificate · RASH)",
        requires_essay=False,
        supports_partial_credit=True,
        default_time_minutes=180,
        expected_objective_fields=None,
        official_certificate_claimed=False,
    ),
    "biology": SubjectRaschSpec(
        subject="biology",
        profile_key="ms_biology",
        title_uz="Biologiya (Milliy sertifikat · RASH)",
        title_en="Biology (National Certificate · RASH)",
        requires_essay=False,
        supports_partial_credit=True,
        default_time_minutes=180,
        expected_objective_fields=None,
        official_certificate_claimed=False,
    ),
    "law": SubjectRaschSpec(
        subject="law",
        profile_key="ms_law",
        title_uz="Huquqshunoslik (Amaliyot va sinov · RASH)",
        title_en="Law (Practice & Mock · RASH)",
        requires_essay=False,
        supports_partial_credit=True,
        default_time_minutes=90,
        expected_objective_fields=None,
        official_certificate_claimed=False,
    ),
}


_CERTIFICATE_SUBTITLES = {
    "uzbek": "O‘ZBEK TILI VA ADABIYOTI · ICHKI SINOV BAHOLASH",
    "chemistry": "KIMYO · ICHKI SINOV BAHOLASH",
    "biology": "BIOLOGIYA · ICHKI SINOV BAHOLASH",
    "law": "HUQUQSHUNOSLIK · ICHKI AMALIY BAHOLASH",
}

_TELEGRAM_HEADERS = {
    "uzbek": "🎓 *Ona Tili & Adabiyot*",
    "chemistry": "🧪 *Kimyo*",
    "biology": "🧬 *Biologiya*",
    "law": "⚖️ *Huquqshunoslik*",
    "english": "🇬🇧 *Ingliz tili*",
}


def subject_certificate_subtitle(subject: str | None) -> str:
    return _CERTIFICATE_SUBTITLES.get((subject or "").strip().lower(), "GRANDEC · ICHKI SINOV BAHOLASH")


def subject_telegram_header(subject: str | None) -> str:
    return _TELEGRAM_HEADERS.get((subject or "").strip().lower(), "📘 *GRANDEC Imtihon*")


def spec_for_subject(subject: str | None) -> SubjectRaschSpec | None:
    return SUBJECT_RASCH_SPECS.get((subject or "").strip().lower())


def requires_written_essay(subject: str | None, mode: str | None) -> bool:
    """Only Uzbek Language & Literature Full RASH Mock mandates the 24-pt written essay."""
    return (subject or "").strip().lower() == "uzbek" and (mode or "").strip().lower() == "full"


def normalize_uzbek_answer(text: Any) -> str:
    return normalize_short_answer(str(text or ""))


def normalize_chemistry_answer(text: Any, *, case_sensitive: bool = False) -> str:
    """Normalize chemical formulas, reaction equations, ionic charges, apostrophes, and numeric values."""
    s = unicodedata.normalize("NFC", str(text or "")).strip()
    if not s:
        return ""
    s = s.translate(_SUBSCRIPTS).translate(_SUPERSCRIPTS).translate(APOSTROPHES)
    # Collapse LaTeX braces/commands commonly seen in chemical formulas: H_{2}O -> H2O, ^{3+} -> 3+
    s = re.sub(r"\\rightarrow|\\longrightarrow|\\to", "->", s)
    s = re.sub(r"\\rightleftharpoons|\\leftrightharpoons", "<->", s)
    s = re.sub(r"\^\{([^}]*)\}", r"\1", s)
    s = re.sub(r"_\{([^}]*)\}", r"\1", s)
    s = s.replace("^", "").replace("_", "")
    # Collapse spaces before ionic charge tokens such as 'Fe 3+' -> 'Fe3+', 'SO4 2-' -> 'SO42-'
    s = re.sub(r"([A-Za-z0-9\)])\s+(\d*[+-])(?=$|[\s,+=>-])", r"\1\2", s)
    # Reaction arrows -> canonical '->' (keep reversible '<->' distinct)
    s = s.replace("⇌", "<->").replace("⇄", "<->").replace("<=>", "<->")
    for arrow in ("⟹", "⟶", "→", "=>"):
        s = s.replace(arrow, "->")
    # Compact spacing around reaction operators '+' '=' '->' '<->'
    s = re.sub(r"\s*<->\s*", "<->", s)
    s = re.sub(r"\s*->\s*", "->", s)
    s = re.sub(r"\s*=\s*", "=", s)
    s = re.sub(r"\s*\+\s*", "+", s)
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    s = " ".join(s.split())
    return s if case_sensitive else s.casefold()


def normalize_biology_answer(text: Any, *, case_sensitive: bool = False) -> str:
    """Normalize biological ratios (3:1), genetics crosses, decimals, and list formatting."""
    s = unicodedata.normalize("NFC", str(text or "")).strip()
    if not s:
        return ""
    s = s.translate(_SUBSCRIPTS).translate(_SUPERSCRIPTS)
    # Normalize decimal commas (e.g. '2,5' -> '2.5') BEFORE splitting list commas!
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    s = re.sub(r"\s*[×✕]\s*", " x ", s)
    s = re.sub(r"\s*:\s*", ":", s)
    s = re.sub(r"\s*[;,]\s*", ", ", s)
    s = normalize_short_answer(s) if not case_sensitive else " ".join(s.split())
    return s


def normalize_law_answer(text: Any) -> str:
    """Normalize legal article citations ('15-modda' / '15 modda') and Uzbek/Russian/Latin legal terms."""
    s = normalize_short_answer(str(text or ""))
    if not s:
        return ""
    s = re.sub(r"\b(\d+)\s*[-–—]\s*(modda|band|qism|statya|article)\b", r"\1-\2", s)
    s = re.sub(r"\b(\d+)\s+(modda|band|qism|statya|article)\b", r"\1-\2", s)
    return " ".join(s.split())


def _try_float(text: str) -> float | None:
    s = str(text or "").strip().replace(",", ".").rstrip("%")
    try:
        val = float(s)
        return val if math.isfinite(val) else None
    except (TypeError, ValueError):
        return None


def check_subject_short_answer(
    given_text: Any,
    accepted_keys: Sequence[str],
    *,
    subject: str = "uzbek",
    case_sensitive: bool = False,
    numeric_tolerance: float | None = None,
) -> bool:
    """Deterministic short-answer evaluation tailored to the test's subject domain."""
    subj = (subject or "uzbek").strip().lower()
    raw_given = str(given_text or "").strip()
    if not raw_given or not accepted_keys:
        return False

    def _norm_chem(v: Any) -> str:
        return normalize_chemistry_answer(v, case_sensitive=case_sensitive)

    def _norm_bio(v: Any) -> str:
        return normalize_biology_answer(v, case_sensitive=case_sensitive)

    if subj == "chemistry":
        norm_fn = _norm_chem
        tol = 1e-3 if numeric_tolerance is None else numeric_tolerance
    elif subj == "biology":
        norm_fn = _norm_bio
        tol = 1e-3 if numeric_tolerance is None else numeric_tolerance
    elif subj == "law":
        norm_fn = normalize_law_answer
        tol = numeric_tolerance or 0.0
    else:
        norm_fn = normalize_uzbek_answer
        tol = numeric_tolerance or 0.0

    norm_given = norm_fn(raw_given)
    if not norm_given:
        return False

    norm_keys = [norm_fn(k) for k in accepted_keys if str(k).strip()]
    if norm_given in norm_keys:
        return True

    if tol > 0:
        g_num = _try_float(raw_given)
        if g_num is not None:
            for k in accepted_keys:
                k_num = _try_float(str(k))
                if k_num is not None and abs(g_num - k_num) <= tol + 1e-12:
                    return True
    return False
