"""Scoring primitives for the proposed RASH scale and entry gates for managed packages."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import math
import unicodedata

from django.db.models import F, Q


APOSTROPHES = str.maketrans(dict.fromkeys("ʻʼ‘’`´", "'"))
LEVELS = ((70, "A+"), (65, "A"), (60, "B+"), (55, "B"), (50, "C+"), (46, "C"))
RUBRIC_VERSION = "grandec-rash-24-v1"
POLICY_VERSION = "grandec-rash-t-mock-v1"
DEFAULT_SCORING_POLICY = {
    "policy_version": POLICY_VERSION,
    "rubric_version": RUBRIC_VERSION,
    "rounding": "ROUND_HALF_UP",
    "decimal_places": 2,
    "levels": [[minimum, name] for minimum, name in LEVELS],
}
EXCEPTIONAL_ESSAY_DECISIONS = (
    "",
    "off_topic",
    "blank",
    "illegible",
    "word_limit",
    "plagiarism",
    "manual_exception",
)


def resolve_scoring_policy(package=None) -> dict:
    """Return validated, versioned scoring policy (thresholds + rounding) for a package."""
    custom = (getattr(package, "scoring_policy", None) or {}) if package is not None else {}
    raw_levels = custom.get("levels") or DEFAULT_SCORING_POLICY["levels"]
    levels: list[tuple[Decimal, str]] = []
    for entry in raw_levels:
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            levels.append((Decimal(str(entry[0])), str(entry[1])))
    if not levels:
        levels = [(Decimal(str(m)), name) for m, name in LEVELS]
    levels.sort(key=lambda pair: pair[0], reverse=True)
    decimal_places = int(custom.get("decimal_places", 2))
    if not 0 <= decimal_places <= 4:
        decimal_places = 2
    return {
        "policy_version": str(custom.get("policy_version") or POLICY_VERSION)[:45],
        "rubric_version": str(custom.get("rubric_version") or RUBRIC_VERSION)[:45],
        "rounding": str(custom.get("rounding") or "ROUND_HALF_UP"),
        "decimal_places": decimal_places,
        "levels": levels,
    }


def normalize_short_answer(text):
    """Preserve literal punctuation and affixes while normalizing apostrophes."""
    return " ".join(unicodedata.normalize("NFC", text).translate(APOSTROPHES).casefold().split())


def essay_score(value):
    """Validate claimed or reviewed input before applying the proposed conversion table."""
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError("Enter an essay score on the half-point scale.")
    try:
        raw = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation:
        raise ValueError("Enter an essay score on the half-point scale.") from None
    if not raw.is_finite() or not 0 <= raw <= 24 or raw * 2 != (raw * 2).to_integral_value():
        raise ValueError("Enter an essay score from 0 to 24 in half-point steps.")
    return raw


def standardized_essay_score(value):
    raw = essay_score(value)
    return Decimal(27) + 2 * raw if raw else Decimal(0)


def combine_reviewed_scores(standardized_test, verified_essay, *, policy=None):
    """Combine verified scale inputs. Callers must resolve calibration before invoking."""
    if standardized_test is None or verified_essay is None:
        return None
    resolved = policy if isinstance(policy, dict) and "levels" in policy else resolve_scoring_policy(None)
    test_score = Decimal(str(standardized_test))
    if not test_score.is_finite() or not 0 <= test_score <= 100:
        raise ValueError("Invalid standardized test score.")
    exact = (test_score + standardized_essay_score(verified_essay)) / 2
    quant = Decimal("1").scaleb(-resolved["decimal_places"])
    score = exact.quantize(quant, rounding=ROUND_HALF_UP)
    level = next((name for minimum, name in resolved["levels"] if exact >= minimum), "")
    return score, level


def estimate_ability(responses, difficulties):
    """Bounded 1PL estimate on approved logits. Missing inputs yield no estimate.

    The continuity adjustment gives finite values at both extreme scores. This
    estimate is independent of any approved conversion to the reporting scale.
    """
    pairs = [(answer, difficulties.get(key)) for key, answer in responses.items() if answer is not None]
    if len(pairs) < 2 or any(type(answer) is not bool or difficulty is None for answer, difficulty in pairs):
        return None
    logits = [float(difficulty) for _, difficulty in pairs]
    if any(not math.isfinite(logit) or abs(logit) > 20 for logit in logits):
        return None
    target = len(pairs) * (sum(answer for answer, _ in pairs) + 0.5) / (len(pairs) + 1)
    low, high = -40.0, 40.0
    for _ in range(64):
        center = (low + high) / 2
        expected = sum(1 / (1 + math.exp(logit - center)) for logit in logits)
        if expected < target:
            low = center
        else:
            high = center
    return (low + high) / 2


def package_for(test):
    if test is None:
        return None
    cache = test._state.fields_cache
    if "rash_package" in cache:
        return cache["rash_package"]
    pkg = getattr(test, "rash_package", None)
    cache["rash_package"] = pkg
    return pkg


def assigned_essay_reviewer(attempt):
    assignment = attempt.classroom_assignment
    if not assignment or assignment.test_id != attempt.test_id:
        return None
    reviewer = assignment.group.teacher if assignment.group_id else assignment.created_by
    return reviewer if reviewer and reviewer.is_active and reviewer.role == "teacher" else None


def assigned_teacher_q(user, prefix=""):
    """Match the actual assignment used for an attempt, never arbitrary membership."""
    return Q(**{prefix + "classroom_assignment__test_id": F(prefix + "test_id")}) & (
        Q(**{prefix + "classroom_assignment__group__teacher": user}) | Q(**{
            prefix + "classroom_assignment__group__isnull": True,
            prefix + "classroom_assignment__created_by": user,
        })
    )
