"""Scoring primitives for the proposed RASH scale and entry gates for managed packages."""

from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, ROUND_HALF_UP
import math
import unicodedata

from django.db.models import F, Q

from apps.tests.rasch_core import MODEL_RASCH_1PL, MODEL_RASCH_PCM_1PL


APOSTROPHES = str.maketrans(dict.fromkeys("ʻʼ‘’`´′ʹ", "'"))
LEVELS = ((70, "A+"), (65, "A"), (60, "B+"), (55, "B"), (50, "C+"), (46, "C"))
RUBRIC_VERSION = "grandec-rash-24-v1"
POLICY_VERSION = "grandec-rash-t-mock-v1"
ALLOWED_ROUNDING_MODES = {
    "ROUND_HALF_UP": ROUND_HALF_UP,
    "ROUND_HALF_EVEN": ROUND_HALF_EVEN,
}
DEFAULT_SCORING_POLICY = {
    "policy_version": POLICY_VERSION,
    "rubric_version": RUBRIC_VERSION,
    "rounding": "ROUND_HALF_UP",
    "decimal_places": 2,
    "scale_mean": "50",
    "scale_sd": "10",
    "scale_min": "0",
    "scale_max": "100",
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
    "admin_override",
)


def _parse_scale_decimal(raw: object, default: str, name: str) -> Decimal:
    value = default if raw is None else raw
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number.")
    try:
        parsed = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"Invalid {name}: {raw!r}") from None
    if not parsed.is_finite():
        raise ValueError(f"{name} must be a finite number.")
    return parsed


def resolve_scoring_policy(package=None, *, snapshot=None) -> dict:
    """Return validated, versioned scoring policy (scale, thresholds + rounding) for a package."""
    custom = snapshot if snapshot is not None else (getattr(package, "scoring_policy", None) or {})
    scale_mean = _parse_scale_decimal(custom.get("scale_mean"), DEFAULT_SCORING_POLICY["scale_mean"], "scale_mean")
    scale_sd = _parse_scale_decimal(custom.get("scale_sd"), DEFAULT_SCORING_POLICY["scale_sd"], "scale_sd")
    scale_min = _parse_scale_decimal(custom.get("scale_min"), DEFAULT_SCORING_POLICY["scale_min"], "scale_min")
    scale_max = _parse_scale_decimal(custom.get("scale_max"), DEFAULT_SCORING_POLICY["scale_max"], "scale_max")
    if scale_sd <= 0:
        raise ValueError("scale_sd must be strictly positive.")
    if scale_min >= scale_max:
        raise ValueError("scale_min must be strictly less than scale_max.")
    if not scale_min <= scale_mean <= scale_max:
        raise ValueError(f"scale_mean ({scale_mean}) must lie within [{scale_min}, {scale_max}].")

    raw_levels = custom.get("levels") or DEFAULT_SCORING_POLICY["levels"]
    levels: list[tuple[Decimal, str]] = []
    for entry in raw_levels:
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            try:
                threshold = Decimal(str(entry[0]))
            except InvalidOperation:
                raise ValueError(f"Invalid scoring threshold: {entry[0]!r}") from None
            if not threshold.is_finite() or not scale_min <= threshold <= scale_max:
                raise ValueError(f"Scoring threshold out of range [{scale_min}, {scale_max}]: {threshold}")
            levels.append((threshold, str(entry[1]).strip()[:12]))
    if not levels:
        levels = [(Decimal(str(m)), name) for m, name in LEVELS]
        if any(not scale_min <= threshold <= scale_max for threshold, _ in levels):
            raise ValueError(f"Scoring thresholds must lie within [{scale_min}, {scale_max}].")
    levels.sort(key=lambda pair: pair[0], reverse=True)
    try:
        decimal_places = int(custom.get("decimal_places", 2))
    except (TypeError, ValueError) as exc:
        raise ValueError("decimal_places must be an integer between 0 and 4.") from exc
    if not 0 <= decimal_places <= 4:
        raise ValueError("decimal_places must be between 0 and 4.")
    rounding_name = str(custom.get("rounding") or "ROUND_HALF_UP").strip().upper()
    if rounding_name not in ALLOWED_ROUNDING_MODES:
        raise ValueError(f"Unsupported rounding mode '{rounding_name}'. Allowed: {sorted(ALLOWED_ROUNDING_MODES)}")
    model_type = custom.get("model_type", MODEL_RASCH_1PL)
    if model_type not in (MODEL_RASCH_1PL, MODEL_RASCH_PCM_1PL):
        raise ValueError("Unsupported Rasch scoring model.")
    return {
        "model_type": model_type,
        "policy_version": str(custom.get("policy_version") or POLICY_VERSION)[:45],
        "rubric_version": str(custom.get("rubric_version") or RUBRIC_VERSION)[:45],
        "rounding": rounding_name,
        "rounding_mode": ALLOWED_ROUNDING_MODES[rounding_name],
        "decimal_places": decimal_places,
        "scale_mean": scale_mean,
        "scale_sd": scale_sd,
        "scale_min": scale_min,
        "scale_max": scale_max,
        "levels": levels,
    }


def scoring_policy_snapshot(package) -> dict:
    policy = resolve_scoring_policy(package)
    policy.pop("rounding_mode")
    for key in ("scale_mean", "scale_sd", "scale_min", "scale_max"):
        policy[key] = str(policy[key])
    policy["levels"] = [[str(threshold), level] for threshold, level in policy["levels"]]
    return policy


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
    rounding_mode = resolved.get("rounding_mode") or ALLOWED_ROUNDING_MODES.get(resolved.get("rounding", "ROUND_HALF_UP"), ROUND_HALF_UP)
    score = exact.quantize(quant, rounding=rounding_mode)
    level = next((name for minimum, name in resolved["levels"] if exact >= minimum), "")
    return score, level


def estimate_ability(responses, difficulties):
    """Bounded 1PL estimate on approved logits. Missing inputs yield no estimate.

    Delegates to :func:`apps.tests.rasch_core.estimate_1pl_ability` so all
    subjects and calibration workflows share one verified 1PL mathematical core.
    """
    from apps.tests.rasch_core import estimate_1pl_ability

    return estimate_1pl_ability(responses, difficulties)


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
