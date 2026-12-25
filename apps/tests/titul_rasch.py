"""Titul Varaq 1PL Rasch JMLE + DTM grading core (apps/tests/titul_rasch.py).

Supports:
  - 45-question Milliy Sertifikat (55 scorable items: ``1..35`` + ``36a..45b``)
    across all 4 RASH subjects (``uzbek``, ``chemistry``, ``biology``, ``law``)
    with Variant 1 / Variant 2 support and cross-variant consistency validation.
  - 30-question / custom-length 100% DTM grading mode.
  - 1PL Rasch JMLE with ``N < 20`` small-group Empirical-Bayes stabilizer,
    ``T = 50 + 10 * Z`` transformation, and official cutoffs:
    ``A+ >= 70``, ``A >= 65``, ``B+ >= 60``, ``B >= 55``, ``C+ >= 50``,
    ``C >= 46``, ``NC < 46`` + ``"Nima uchun [Daraja]?"`` Uzbek explanation.
  - Guard against ``score == 0`` incomplete wrong-list bugs (always evaluates
    the full ordered item vector) and non-finite floats (``_safe_finite_float``).
  - Open-answer equivalence checker with ``@lru_cache(maxsize=4096)``, fast
    numeric/fraction short-circuit, and mathematical interval parser
    (``[1; 3)``, ``(0; 5]``, unions).
"""

from __future__ import annotations

import math
import re
from fractions import Fraction
from functools import lru_cache
from typing import Any, Mapping, Sequence

from apps.tests.rasch_core import estimate_1pl_ability, estimate_1pl_jmle

MODE_MILLIY_45 = "milliy_45"
MODE_DTM_100 = "dtm_100"

RASH_SUBJECTS = frozenset({"uzbek", "chemistry", "biology", "law"})

# Canonical 55 scorable items for 45-question Milliy Sertifikat:
# 1..35 (single-choice / matching) + 36a..45b (10 two-part open questions = 20 sub-items).
MILLIY_45_ITEM_KEYS: tuple[str, ...] = tuple(str(i) for i in range(1, 36)) + tuple(
    f"{q}{part}" for q in range(36, 46) for part in ("a", "b")
)

RASCH_GRADE_CUTOFFS: tuple[tuple[str, float], ...] = (
    ("A+", 70.0),
    ("A", 65.0),
    ("B+", 60.0),
    ("B", 55.0),
    ("C+", 50.0),
    ("C", 46.0),
)

# Small-group Empirical-Bayes shrinkage threshold (N < 20).
SMALL_COHORT_THRESHOLD = 20
SMALL_COHORT_PRIOR_STRENGTH = 6.0


def _safe_finite_float(value: Any, default: float = 0.0) -> float:
    """Coerce *value* to a finite float, returning *default* on NaN/Inf/invalid."""
    if value is None or isinstance(value, bool):
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def rasch_grade_for_tscore(t_score: float) -> str:
    """Map calibrated T-score onto A+..C / NC (<46) cutoffs."""
    val = _safe_finite_float(t_score, 0.0)
    for grade, cutoff in RASCH_GRADE_CUTOFFS:
        if val >= cutoff:
            return grade
    return "NC"


def build_why_grade_explanation(
    *,
    grade: str,
    t_score: float,
    theta: float | None,
    raw_correct: int,
    total_items: int,
    cohort_size: int,
    small_group_stabilized: bool = False,
    lang: str = "uz",
) -> dict[str, str]:
    """Generate the localized ``"Why [Grade]?"`` explanation payload (``uz``/``ru``/``en``)."""
    active_lang = lang if lang in ("uz", "ru", "en") else "uz"
    t_val = _safe_finite_float(t_score, 0.0)
    th_str = (
        f"{_safe_finite_float(theta):+.2f}" if theta is not None and math.isfinite(theta) else "0.00"
    )
    next_tier: tuple[str, float] | None = None
    for g, cutoff in reversed(RASCH_GRADE_CUTOFFS):
        if cutoff > t_val:
            next_tier = (g, cutoff)
            break

    if active_lang == "ru":
        if grade == "NC":
            reason = (
                f"По шкале 1PL Rasch (T = 50 + 10·Z) вы набрали {t_val:.1f} балла (< 46) "
                f"({raw_correct}/{total_items} верно, θ = {th_str}). "
                f"Для сертификата требуется минимум 46.0 балла (C)."
            )
        else:
            reason = (
                f"Модель 1PL Rasch (T = 50 + 10·Z) с учётом сложности вопросов перевела "
                f"{raw_correct}/{total_items} в {t_val:.1f} балла (θ = {th_str}) — это уровень {grade}."
            )
        if small_group_stabilized:
            reason += f" (Для малой группы N={cohort_size} < 20 применён стабилизатор.)"
        next_hint = (
            f"До следующего уровня {next_tier[0]} ({next_tier[1]:.0f}+ баллов) осталось {max(0.1, round(next_tier[1] - t_val, 1)):.1f} балла."
            if next_tier
            else "Достигнут высший уровень A+ (70+ баллов)!"
        )
        title = f"Почему {grade}?"
    elif active_lang == "en":
        if grade == "NC":
            reason = (
                f"On the 1PL Rasch scale (T = 50 + 10·Z) you scored {t_val:.1f} (< 46) "
                f"({raw_correct}/{total_items} correct, θ = {th_str}). "
                f"At least 46.0 (C) is required for a certificate grade."
            )
        else:
            reason = (
                f"The 1PL Rasch model (T = 50 + 10·Z) adjusted for item difficulty and mapped "
                f"{raw_correct}/{total_items} to {t_val:.1f} (θ = {th_str}) — matching grade {grade}."
            )
        if small_group_stabilized:
            reason += f" (Empirical-Bayes stabilizer applied for small cohort N={cohort_size} < 20.)"
        next_hint = (
            f"{max(0.1, round(next_tier[1] - t_val, 1)):.1f} points remaining to reach {next_tier[0]} ({next_tier[1]:.0f}+)."
            if next_tier
            else "Top grade A+ (70+) achieved!"
        )
        title = f"Why {grade}?"
    else:
        if grade == "NC":
            reason = (
                f"1PL Rasch (T = 50 + 10·Z) shkalasi bo'yicha {t_val:.1f} ball (< 46 ball) "
                f"to'plandingiz ({raw_correct}/{total_items} to'g'ri, θ = {th_str}). "
                f"Sertifikat darajasi uchun kamida 46.0 ball (C) talab etiladi."
            )
        else:
            reason = (
                f"1PL Rasch (T = 50 + 10·Z) modeli savollar qiyinligini inobatga olib "
                f"{raw_correct}/{total_items} natijangizni {t_val:.1f} ballga (θ = {th_str}) "
                f"tenglashtirdi — bu {grade} darajasiga mos keladi."
            )
        if small_group_stabilized:
            reason += f" (Kichik guruh N={cohort_size} < 20 uchun stabilizator qo'llandi.)"
        next_hint = (
            f"Keyingi {next_tier[0]} ({next_tier[1]:.0f}+ ball) darajasigacha {max(0.1, round(next_tier[1] - t_val, 1)):.1f} ball qoldi."
            if next_tier
            else "Eng yuqori A+ (70+ ball) darajasiga erishildi!"
        )
        title = f"Nima uchun {grade}?"

    return {
        "title": title,
        "summary": reason,
        "next_grade_hint": next_hint,
        "formula": "T = 50 + 10 · Z",
        "thresholds": "A+ ≥ 70 | A ≥ 65 | B+ ≥ 60 | B ≥ 55 | C+ ≥ 50 | C ≥ 46 | NC < 46",
    }


# ---------------------------------------------------------------------------
# Open-answer equivalence checker (@lru_cache(maxsize=4096))
# ---------------------------------------------------------------------------

_WHITESPACE_RE = re.compile(r"\s+")
_UNICODE_MINUS_RE = re.compile(r"[\u2212\u2013\u2014]")
_MIXED_FRACTION_RE = re.compile(r"^([+-]?\d+)\s+(\d+)\s*/\s*(\d+)$")
_FRACTION_RE = re.compile(r"^([+-]?\d+)\s*/\s*([+-]?\d+)$")
_INTERVAL_RE = re.compile(r"^([\[\(\]\}])\s*([^;]+?)\s*;\s*([^;]+?)\s*([\]\)\[\{])$")
_INTERVAL_COMMA_RE = re.compile(r"^([\[\(])\s*([^,]+?)\s*,\s*([^,]+?)\s*([\]\)])$")
_UNION_SPLIT_RE = re.compile(r"\s*(?:∪|\bU\b|\bu\b|\byoki\b|\bor\b)\s*")


def _canonical_token(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    s = _UNICODE_MINUS_RE.sub("-", s)
    s = s.replace("∞", "inf").replace("−", "-").replace("×", "*").replace("·", "*")
    s = _WHITESPACE_RE.sub(" ", s).strip()
    return s


def _parse_numeric_value(token: str) -> tuple[bool, float]:
    """Fast numeric / fraction / infinity parser returning (ok, float_value)."""
    if not token:
        return False, 0.0
    low = token.lower().strip()
    if low in ("inf", "+inf", "+infinity", "infinity"):
        return True, math.inf
    if low in ("-inf", "-infinity"):
        return True, -math.inf

    # Mixed fraction: e.g. "1 1/2" or "-2 3/4"
    m_mix = _MIXED_FRACTION_RE.match(low)
    if m_mix:
        whole = int(m_mix.group(1))
        num = int(m_mix.group(2))
        den = int(m_mix.group(3))
        if den == 0:
            return False, 0.0
        sign = -1 if whole < 0 or low.startswith("-") else 1
        frac = sign * (abs(whole) + Fraction(num, den))
        return True, float(frac)

    # Simple fraction: e.g. "3/4", "-5/2"
    m_frac = _FRACTION_RE.match(low)
    if m_frac:
        num = int(m_frac.group(1))
        den = int(m_frac.group(2))
        if den == 0:
            return False, 0.0
        return True, float(Fraction(num, den))

    # Plain int / float / scientific notation (supports Uzbek decimal comma "2,5")
    num_str = low.replace(" ", "")
    if "," in num_str and "." not in num_str and num_str.count(",") == 1:
        num_str = num_str.replace(",", ".")
    if num_str.endswith("%"):
        try:
            v = float(num_str[:-1])
            return (True, v) if math.isfinite(v) else (False, 0.0)
        except ValueError:
            return False, 0.0
    try:
        v = float(num_str)
        return (True, v) if math.isfinite(v) else (False, 0.0)
    except ValueError:
        return False, 0.0


def _parse_single_interval(token: str) -> tuple[str, float, float, str] | None:
    """Parse ``[1; 3)``, ``(0; 5]``, ``(-inf; 2]``, or ``[1, 3)`` into canonical tuple."""
    t = token.strip()
    if len(t) < 5:
        return None
    m = _INTERVAL_RE.match(t) or _INTERVAL_COMMA_RE.match(t)
    if not m:
        return None
    left_br, raw_lo, raw_hi, right_br = m.groups()
    # Normalize reversed-bracket open notation ]a; b[ -> (a; b)
    if left_br == "]":
        left_br = "("
    if right_br == "[":
        right_br = ")"
    if left_br not in ("[", "(") or right_br not in ("]", ")"):
        return None
    ok_lo, lo = _parse_numeric_value(raw_lo.strip())
    ok_hi, hi = _parse_numeric_value(raw_hi.strip())
    if not (ok_lo and ok_hi):
        return None
    if lo > hi:
        return None
    # Infinity endpoints are always open
    if math.isinf(lo):
        left_br = "("
    if math.isinf(hi):
        right_br = ")"
    return (left_br, lo, hi, right_br)


def _parse_interval_union(token: str) -> list[tuple[str, float, float, str]] | None:
    parts = [p.strip() for p in _UNION_SPLIT_RE.split(token) if p.strip()]
    if not parts:
        return None
    intervals: list[tuple[str, float, float, str]] = []
    for p in parts:
        parsed = _parse_single_interval(p)
        if parsed is None:
            return None
        intervals.append(parsed)
    intervals.sort(key=lambda iv: (iv[1], iv[2], iv[0], iv[3]))
    return intervals


def _intervals_equal(
    a: list[tuple[str, float, float, str]],
    b: list[tuple[str, float, float, str]],
) -> bool:
    if len(a) != len(b):
        return False
    for (la, lo_a, hi_a, ra), (lb, lo_b, hi_b, rb) in zip(a, b):
        if la != lb or ra != rb:
            return False
        lo_ok = (lo_a == lo_b) if (math.isinf(lo_a) or math.isinf(lo_b)) else math.isclose(lo_a, lo_b, rel_tol=1e-6, abs_tol=1e-6)
        hi_ok = (hi_a == hi_b) if (math.isinf(hi_a) or math.isinf(hi_b)) else math.isclose(hi_a, hi_b, rel_tol=1e-6, abs_tol=1e-6)
        if not (lo_ok and hi_ok):
            return False
    return True


@lru_cache(maxsize=4096)
def _cached_open_answer_match(student_norm: str, key_norm: str) -> bool:
    if not student_norm or not key_norm:
        return False
    if student_norm.casefold() == key_norm.casefold():
        return True

    # Multiple accepted alternatives in key separated by "|" or "||"
    if "|" in key_norm:
        for alt in (part.strip() for part in key_norm.split("|") if part.strip()):
            if _cached_open_answer_match(student_norm, alt):
                return True
        return False

    # 1. Fast numeric / fraction short-circuit (e.g. "0.5" == "1/2" == "0,50")
    ok_s, val_s = _parse_numeric_value(student_norm)
    ok_k, val_k = _parse_numeric_value(key_norm)
    if ok_s and ok_k:
        if math.isinf(val_s) or math.isinf(val_k):
            return val_s == val_k
        return math.isclose(val_s, val_k, rel_tol=1e-6, abs_tol=1e-6)

    # 2. Interval / union parser: e.g. "[1; 3)" == "[1, 3.0)", "(-inf; 0) U [2; 5]"
    iv_s = _parse_interval_union(student_norm)
    iv_k = _parse_interval_union(key_norm)
    if iv_s is not None and iv_k is not None:
        return _intervals_equal(iv_s, iv_k)

    # 3. Normalized Uzbek/Latin alphanumeric fallback (ignore apostrophe variants & spacing)
    def _clean_text(s: str) -> str:
        s = s.casefold()
        s = s.replace("ʻ", "'").replace("ʼ", "'").replace("`", "'").replace("’", "'")
        s = re.sub(r"[\s.,;:]+", "", s)
        return s

    return _clean_text(student_norm) == _clean_text(key_norm)


def are_open_answers_equivalent(student_answer: Any, key_answer: Any) -> bool:
    """Check whether a student's open/short answer matches the teacher key.

    Uses ``@lru_cache(maxsize=4096)`` on canonicalized inputs, numeric/fraction
    short-circuiting, and interval parsing (``[1; 3)``, ``(0; 5]``).
    """
    s_norm = _canonical_token(student_answer)
    k_norm = _canonical_token(key_answer)
    if not s_norm or not k_norm:
        return False
    return _cached_open_answer_match(s_norm, k_norm)


# ---------------------------------------------------------------------------
# Teacher Key Parsing + Cross-Variant Validation
# ---------------------------------------------------------------------------


def validate_cross_variant_keys(
    variant_1: Mapping[str, str],
    variant_2: Mapping[str, str],
) -> dict[str, Any]:
    """Validate Variant 1 & Variant 2 answer keys against structural/copy mistakes."""
    keys_1 = list(variant_1.keys())
    keys_2 = list(variant_2.keys())
    warnings: list[str] = []
    errors: list[str] = []

    if set(keys_1) != set(keys_2):
        missing_in_2 = sorted(set(keys_1) - set(keys_2))
        missing_in_1 = sorted(set(keys_2) - set(keys_1))
        errors.append(
            f"Variant 1 va Variant 2 savol raqamlari mos emas "
            f"(V2 da yo'q: {missing_in_2[:5]}, V1 da yo'q: {missing_in_1[:5]})."
        )

    common = [k for k in keys_1 if k in variant_2]
    if common:
        identical = sum(
            1
            for k in common
            if _canonical_token(variant_1[k]).casefold() == _canonical_token(variant_2[k]).casefold()
        )
        overlap_ratio = identical / len(common)
        if len(common) >= 10 and overlap_ratio >= 0.85:
            warnings.append(
                f"Variant 1 va Variant 2 kalitlari {overlap_ratio * 100:.0f}% bir xil — "
                "nusxa olish xatosini tekshiring."
            )
    else:
        overlap_ratio = 0.0

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "common_items": len(common),
        "overlap_ratio": round(_safe_finite_float(overlap_ratio), 4),
    }


def _ordered_item_keys(answer_key: Mapping[str, str], mode: str) -> list[str]:
    """Return canonical item order (55 items for milliy_45 when matching, else natural sort)."""
    if mode == MODE_MILLIY_45 and set(answer_key.keys()) == set(MILLIY_45_ITEM_KEYS):
        return list(MILLIY_45_ITEM_KEYS)

    def _sort_key(k: str) -> tuple[int, str]:
        m = re.match(r"^(\d+)(.*)$", str(k).strip())
        if m:
            return (int(m.group(1)), m.group(2).lower())
        return (10**9, str(k))

    return sorted((str(k) for k in answer_key.keys()), key=_sort_key)


def grade_single_submission(
    student_answers: Mapping[str, Any],
    answer_key: Mapping[str, str],
    ordered_keys: Sequence[str],
) -> dict[str, Any]:
    """Evaluate every single item in ``ordered_keys`` against ``answer_key``.

    Critically guards against the ``score == 0`` incomplete wrong-list bug:
    every key in ``ordered_keys`` is explicitly marked True/False and every
    missed/blank item is placed in ``wrong_items`` so ``len(wrong_items) == total``
    when ``raw_correct == 0``.
    """
    item_bools: dict[str, bool] = {}
    wrong_items: list[str] = []
    correct_items: list[str] = []
    blank_items: list[str] = []

    for key in ordered_keys:
        expected = str(answer_key.get(key, "") or "").strip()
        raw_ans = student_answers.get(key)
        ans_str = str(raw_ans or "").strip()
        if not ans_str:
            item_bools[key] = False
            wrong_items.append(key)
            blank_items.append(key)
            continue

        # Choice-letter fast path (single A..H letter) else open-answer equivalence
        if len(expected) == 1 and expected.isalpha() and len(ans_str) == 1 and ans_str.isalpha():
            ok = ans_str.upper() == expected.upper()
        else:
            ok = are_open_answers_equivalent(ans_str, expected)

        item_bools[key] = ok
        if ok:
            correct_items.append(key)
        else:
            wrong_items.append(key)

    return {
        "items": item_bools,
        "raw_correct": len(correct_items),
        "raw_wrong": len(wrong_items),
        "blank_count": len(blank_items),
        "total_items": len(ordered_keys),
        "correct_items": correct_items,
        "wrong_items": wrong_items,
        "blank_items": blank_items,
    }


# ---------------------------------------------------------------------------
# Cohort Scorer: 1PL Rasch JMLE (with N<20 stabilizer) & 100% DTM Mode
# ---------------------------------------------------------------------------


def score_titul_cohort(
    submissions: Sequence[Mapping[str, Any]],
    answer_key: Mapping[str, str],
    *,
    mode: str = MODE_MILLIY_45,
    subject: str = "uzbek",
    variant_keys: Mapping[str, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Score a batch/group of Titul submissions with 1PL Rasch JMLE or 100% DTM.

    Each entry in ``submissions`` may have:
      - ``student_id`` (optional)
      - ``student_name`` (raw unsanitized name)
      - ``variant`` (optional: ``"1"`` or ``"2"``)
      - ``answers`` (dict mapping item key -> marked letter/text)
      - ``telegram_file_id`` (optional, for Zero-Disk reference)

    Returns a dictionary containing:
      - ``mode``, ``subject``, ``cohort_size``, ``small_group_stabilized``
      - ``results``: ranked list of student records with finite scores, grades,
        ``wrong_items`` (guaranteed complete even when ``score == 0``), and
        ``why_grade`` breakdown
      - ``item_stats``: per-question accuracy stats sorted by question order
      - ``summary``: ``total_students``, ``average``, ``highest``, ``median``,
        ``grade_distribution``
      - ``difficulties``: calibrated item logits (empty in DTM mode)
    """
    ordered_keys = _ordered_item_keys(answer_key, mode)
    total_items = len(ordered_keys)
    if total_items == 0:
        raise ValueError("Javoblar kaliti bo'sh bo'lishi mumkin emas.")

    evaluated: list[dict[str, Any]] = []
    for idx, sub in enumerate(submissions):
        variant = str(sub.get("variant") or "1").strip()
        active_key = (
            variant_keys.get(variant, answer_key)
            if variant_keys and variant in variant_keys
            else answer_key
        )
        active_order = _ordered_item_keys(active_key, mode)
        grade_info = grade_single_submission(
            sub.get("answers") or {},
            active_key,
            active_order,
        )
        evaluated.append(
            {
                "index": idx,
                "student_id": sub.get("student_id"),
                "student_name": str(sub.get("student_name") or "Noma'lum"),
                "variant": variant,
                "telegram_file_id": sub.get("telegram_file_id") or "",
                "answers": dict(sub.get("answers") or {}),
                **grade_info,
            }
        )

    n_cohort = len(evaluated)
    use_rasch = mode == MODE_MILLIY_45 and subject in RASH_SUBJECTS and total_items >= 2
    small_group_stabilized = use_rasch and n_cohort < SMALL_COHORT_THRESHOLD

    difficulties: dict[str, float] = {k: 0.0 for k in ordered_keys}
    ref_mean = 0.0
    ref_sd = 1.0

    if use_rasch and n_cohort >= 2:
        # Run 1PL Rasch JMLE over full boolean response matrix (no missing-wrong-list bias)
        obs_rows = [ev["items"] for ev in evaluated]
        # Align labels to common ordered_keys
        common_labels = [k for k in ordered_keys if all(k in r for r in obs_rows)]
        if len(common_labels) >= 2:
            jmle = estimate_1pl_jmle(obs_rows, common_labels, subject=subject)
            raw_diffs = {k: _safe_finite_float(v, 0.0) for k, v in jmle["difficulties"].items()}

            # N < 20 small-group Empirical-Bayes stabilizer: shrink extreme logits toward 0
            # and blend reference SD toward anchor 1.0 so T = 50 + 10*Z stays realistic.
            if small_group_stabilized:
                shrink = n_cohort / (n_cohort + SMALL_COHORT_PRIOR_STRENGTH)
                difficulties = {
                    k: round(_safe_finite_float(raw_diffs.get(k, 0.0)) * shrink, 4)
                    for k in ordered_keys
                }
            else:
                difficulties = {
                    k: round(_safe_finite_float(raw_diffs.get(k, 0.0)), 4)
                    for k in ordered_keys
                }

            thetas: list[float] = []
            for ev in evaluated:
                th = estimate_1pl_ability(ev["items"], difficulties)
                th_safe = _safe_finite_float(th, 0.0)
                ev["_theta"] = th_safe
                thetas.append(th_safe)

            ref_mean = _safe_finite_float(sum(thetas) / max(len(thetas), 1), 0.0)
            raw_var = sum((t - ref_mean) ** 2 for t in thetas) / max(len(thetas), 1)
            if small_group_stabilized:
                # Blend observed variance with prior variance=1.0
                blended_var = (n_cohort * raw_var + SMALL_COHORT_PRIOR_STRENGTH * 1.0) / (
                    n_cohort + SMALL_COHORT_PRIOR_STRENGTH
                )
                ref_sd = math.sqrt(max(blended_var, 0.25))
            else:
                ref_sd = math.sqrt(raw_var) if raw_var > 1e-6 else 1.0
    elif use_rasch and n_cohort == 1:
        # Single-student 1PL fallback against zero-centered prior difficulties
        ev = evaluated[0]
        th = estimate_1pl_ability(ev["items"], difficulties)
        ev["_theta"] = _safe_finite_float(th, 0.0)
        ref_mean = 0.0
        ref_sd = 1.5

    results: list[dict[str, Any]] = []
    grade_dist: dict[str, int] = {g: 0 for g, _ in RASCH_GRADE_CUTOFFS}
    grade_dist["NC"] = 0

    for ev in evaluated:
        raw_correct = ev["raw_correct"]
        tot = max(ev["total_items"], 1)
        pct = round(_safe_finite_float((raw_correct / tot) * 100.0), 2)

        if use_rasch:
            theta = _safe_finite_float(ev.get("_theta", 0.0), 0.0)
            # Zero-score explicit floor safeguard: score == 0 can never beat a positive score
            if raw_correct == 0:
                t_score = 0.0
                z_score = -5.0
            elif raw_correct == tot and n_cohort < 2:
                t_score = 75.0
                z_score = 2.5
            else:
                z_score = _safe_finite_float((theta - ref_mean) / max(ref_sd, 1e-6), 0.0)
                t_score = round(max(0.0, min(100.0, 50.0 + 10.0 * z_score)), 2)
            grade = rasch_grade_for_tscore(t_score)
            grade_dist[grade] = grade_dist.get(grade, 0) + 1
            why_grade = build_why_grade_explanation(
                grade=grade,
                t_score=t_score,
                theta=theta,
                raw_correct=raw_correct,
                total_items=tot,
                cohort_size=n_cohort,
                small_group_stabilized=small_group_stabilized,
            )
            primary_score = t_score
        else:
            # 100% DTM / Custom linear mode
            theta = None
            t_score = pct
            grade = rasch_grade_for_tscore(pct)
            grade_dist[grade] = grade_dist.get(grade, 0) + 1
            why_grade = {
                "title": f"DTM natija: {pct:.1f}%",
                "summary": f"{raw_correct}/{tot} savol to'g'ri ({pct:.1f}%). 100% DTM chiziqli baholash rejimi.",
                "next_grade_hint": "",
                "formula": "Ball = (To'g'ri / Jami) × 100%",
                "thresholds": "100% DTM rejimi",
            }
            primary_score = pct

        results.append(
            {
                "index": ev["index"],
                "student_id": ev["student_id"],
                "student_name": ev["student_name"],
                "variant": ev["variant"],
                "telegram_file_id": ev["telegram_file_id"],
                "raw_correct": raw_correct,
                "raw_wrong": ev["raw_wrong"],
                "blank_count": ev["blank_count"],
                "total_items": tot,
                "percentage": pct,
                "rasch_score": _safe_finite_float(t_score, 0.0),
                "theta": round(_safe_finite_float(theta), 4) if theta is not None else None,
                "grade": grade,
                "why_grade": why_grade,
                "wrong_items": ev["wrong_items"],
                "blank_items": ev["blank_items"],
                "answers": ev["answers"],
                "_primary_score": _safe_finite_float(primary_score, 0.0),
            }
        )

    # Rank descending by primary score, then raw_correct, then name
    results.sort(key=lambda r: (-r["_primary_score"], -r["raw_correct"], r["student_name"].casefold()))
    for rank, r in enumerate(results, start=1):
        r["rank"] = rank
        r.pop("_primary_score", None)

    # Per-question accuracy analysis across cohort
    item_stats: list[dict[str, Any]] = []
    for key in ordered_keys:
        correct_cnt = sum(1 for ev in evaluated if ev["items"].get(key) is True)
        wrong_cnt = n_cohort - correct_cnt
        acc = round(_safe_finite_float((correct_cnt / n_cohort) * 100.0), 1) if n_cohort else 0.0
        if acc < 15.0:
            band = "critical"
        elif acc < 40.0:
            band = "hard"
        elif acc < 70.0:
            band = "medium"
        else:
            band = "easy"
        item_stats.append(
            {
                "key": key,
                "correct": correct_cnt,
                "wrong": wrong_cnt,
                "total": n_cohort,
                "accuracy_pct": acc,
                "difficulty_logit": _safe_finite_float(difficulties.get(key, 0.0), 0.0),
                "band": band,
            }
        )

    scores_for_kpi = [r["rasch_score"] if use_rasch else r["percentage"] for r in results]
    if scores_for_kpi:
        avg_val = round(_safe_finite_float(sum(scores_for_kpi) / len(scores_for_kpi)), 2)
        max_val = round(_safe_finite_float(max(scores_for_kpi)), 2)
        sorted_s = sorted(scores_for_kpi)
        mid = len(sorted_s) // 2
        if len(sorted_s) % 2 == 1:
            med_val = round(_safe_finite_float(sorted_s[mid]), 2)
        else:
            med_val = round(_safe_finite_float((sorted_s[mid - 1] + sorted_s[mid]) / 2.0), 2)
    else:
        avg_val = max_val = med_val = 0.0

    return {
        "mode": mode,
        "subject": subject,
        "cohort_size": n_cohort,
        "total_items": total_items,
        "small_group_stabilized": small_group_stabilized,
        "ref_mean": round(_safe_finite_float(ref_mean), 4),
        "ref_sd": round(_safe_finite_float(ref_sd, 1.0), 4),
        "difficulties": difficulties if use_rasch else {},
        "results": results,
        "item_stats": item_stats,
        "summary": {
            "total_students": n_cohort,
            "average": avg_val,
            "highest": max_val,
            "median": med_val,
            "grade_distribution": grade_dist,
        },
    }
