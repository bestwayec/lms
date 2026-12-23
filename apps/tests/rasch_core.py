"""Universal mathematical core for 1PL Rasch ability estimation, JMLE calibration, and PCM partial credit.

Single source of truth for Rasch mathematics across Uzbek Language & Literature,
Chemistry, Biology, Law, and eligible Rasch practice/mock assessments.
English (IELTS Academic, IELTS General, CEFR Multilevel, English Practice) is
explicitly excluded from Rasch estimation elsewhere in the pipeline.
"""

from __future__ import annotations

import math
from collections import Counter
from decimal import Decimal
from typing import Any, Mapping, Sequence

MODEL_RASCH_1PL = "rasch_1pl"
MODEL_RASCH_PCM_1PL = "rasch_pcm_1pl"

# Five-tier scoring taxonomy — never conflate dynamic weighted practice with calibrated Rasch
# or GRANDEC internal mocks with official government certificates.
SCORING_TIER_RAW = "raw_score"
SCORING_TIER_DYNAMIC_PRACTICE = "experimental_dynamic_weighted_practice"
SCORING_TIER_UNCALIBRATED_RASCH = "uncalibrated_rasch"
SCORING_TIER_CALIBRATED_MOCK = "calibrated_grandec_mock"
SCORING_TIER_CALIBRATED_PCM = "calibrated_grandec_pcm_mock"
SCORING_TIER_OFFICIAL_EQUIVALENT = "official_equivalent"

SCORING_TIERS = (
    SCORING_TIER_RAW,
    SCORING_TIER_DYNAMIC_PRACTICE,
    SCORING_TIER_UNCALIBRATED_RASCH,
    SCORING_TIER_CALIBRATED_MOCK,
    SCORING_TIER_CALIBRATED_PCM,
    SCORING_TIER_OFFICIAL_EQUIVALENT,
)

# Canonical 5-state scoring classification required across Rasch 2.0 surfaces.
SCORING_STATE_RAW = "RAW"
SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED = "EXPERIMENTAL_DYNAMIC_WEIGHTED"
SCORING_STATE_UNCALIBRATED_RASCH = "UNCALIBRATED_RASCH"
SCORING_STATE_CALIBRATED_GRANDEC_MOCK = "CALIBRATED_GRANDEC_MOCK"
SCORING_STATE_OFFICIAL_EQUIVALENT = "OFFICIAL_EQUIVALENT"

SCORING_STATES = (
    SCORING_STATE_RAW,
    SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED,
    SCORING_STATE_UNCALIBRATED_RASCH,
    SCORING_STATE_CALIBRATED_GRANDEC_MOCK,
    SCORING_STATE_OFFICIAL_EQUIVALENT,
)


def resolve_scoring_state(
    *,
    scoring_tier: str = "",
    rasch_mode: str = "",
    official_national_equivalence: bool = False,
    has_rasch_score: bool = False,
) -> str:
    """Resolve the canonical 5-state scoring state from persisted scoring metadata."""
    tier = (scoring_tier or "").strip()
    mode = (rasch_mode or "").strip().lower()
    if official_national_equivalence and tier == SCORING_TIER_OFFICIAL_EQUIVALENT:
        return SCORING_STATE_OFFICIAL_EQUIVALENT
    if tier in (SCORING_TIER_CALIBRATED_MOCK, SCORING_TIER_CALIBRATED_PCM):
        return SCORING_STATE_CALIBRATED_GRANDEC_MOCK
    if tier == SCORING_TIER_UNCALIBRATED_RASCH or mode == "uncalibrated":
        return SCORING_STATE_UNCALIBRATED_RASCH
    if tier == SCORING_TIER_RAW:
        return SCORING_STATE_RAW
    if tier == SCORING_TIER_DYNAMIC_PRACTICE or mode == "practice" or (not tier and not mode and has_rasch_score):
        return SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED
    return SCORING_STATE_RAW


def transform_ability_to_scale(
    theta: float | Decimal,
    ref_mean: Decimal | float | str,
    ref_sd: Decimal | float | str,
    *,
    scale_mean: Decimal | float | str = Decimal("50"),
    scale_sd: Decimal | float | str = Decimal("10"),
    scale_min: Decimal | float | str = Decimal("0"),
    scale_max: Decimal | float | str = Decimal("100"),
) -> Decimal:
    """Linearly transform person ability theta onto a configured reporting scale.

    T = scale_mean + scale_sd * (theta - ref_mean) / ref_sd
    """
    theta_f = float(theta)
    if not math.isfinite(theta_f):
        raise ValueError("Person ability theta must be finite.")
    mu = Decimal(str(ref_mean))
    sigma = Decimal(str(ref_sd))
    s_mean = Decimal(str(scale_mean))
    s_sd = Decimal(str(scale_sd))
    s_min = Decimal(str(scale_min))
    s_max = Decimal(str(scale_max))
    if not (mu.is_finite() and sigma.is_finite() and sigma > 0):
        raise ValueError("Reference mean and positive standard deviation are required.")
    if not (s_mean.is_finite() and s_sd.is_finite() and s_sd > 0):
        raise ValueError("Scale mean and positive scale standard deviation are required.")
    if not (s_min.is_finite() and s_max.is_finite() and s_min < s_max):
        raise ValueError("Scale bounds must satisfy scale_min < scale_max.")
    scaled = s_mean + s_sd * (Decimal(str(theta_f)) - mu) / sigma
    if not s_min <= scaled <= s_max:
        raise ValueError("The standardized objective result is outside the current reporting range.")
    return scaled


def _safe_finite_float(value: Any, default: float = 0.0) -> float:
    """Coerce *value* to a finite float, returning *default* on NaN/Inf/invalid."""
    if value is None or isinstance(value, bool):
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def logistic(x: float) -> float:
    """Numerically stable sigmoid 1 / (1 + exp(-x)) for any finite float."""
    val = _safe_finite_float(x, 0.0)
    if val >= 0:
        z = math.exp(-min(val, 500.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(val, -500.0))
    return z / (1.0 + z)


def rasch_1pl_prob(theta: float, difficulty: float) -> float:
    """1PL Rasch item characteristic probability: P(X=1 | theta, b) = 1 / (1 + exp(b - theta))."""
    return logistic(_safe_finite_float(theta, 0.0) - _safe_finite_float(difficulty, 0.0))


def estimate_1pl_ability(
    responses: Mapping[str, bool | None],
    difficulties: Mapping[str, float | Decimal | str],
    *,
    max_iter: int = 64,
) -> float | None:
    """Bounded dichotomous 1PL MLE ability estimate with continuity adjustment.

    Solves sum_i P(X_i=1 | theta, b_i) = N * (r + 0.5) / (N + 1) via bisection on [-40, 40].
    Guarantees strict monotonicity over raw scores 0..N and finite bounded outputs without overflow.
    Returns None when fewer than 2 valid boolean responses or invalid/infinite logits exist.
    """
    pairs = [(answer, difficulties.get(key)) for key, answer in responses.items() if answer is not None]
    if len(pairs) < 2 or any(type(answer) is not bool or difficulty is None for answer, difficulty in pairs):
        return None
    logits: list[float] = []
    for _, diff in pairs:
        try:
            val = float(diff)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(val) or abs(val) > 20.0:
            return None
        logits.append(val)

    n_items = len(pairs)
    raw = sum(1 for answer, _ in pairs if answer)
    target = n_items * (raw + 0.5) / (n_items + 1.0)
    low, high = -40.0, 40.0
    for _ in range(max_iter):
        center = (low + high) / 2.0
        expected = sum(rasch_1pl_prob(center, logit) for logit in logits)
        if expected < target:
            low = center
        else:
            high = center
    return (low + high) / 2.0


def person_fit_and_se(
    theta: float,
    responses: Mapping[str, bool | None],
    difficulties: Mapping[str, float | Decimal | str],
) -> dict[str, float]:
    """Compute conditional Standard Error SE(theta), person Infit, and person Outfit."""
    variance_sum = 0.0
    residual_sum = 0.0
    outfit_sum = 0.0
    n_items = 0
    for key, answer in responses.items():
        if answer is None or key not in difficulties:
            continue
        b = float(difficulties[key])
        p = rasch_1pl_prob(theta, b)
        info = max(p * (1.0 - p), 1e-12)
        outcome = 1.0 if answer else 0.0
        err2 = (outcome - p) ** 2
        variance_sum += info
        residual_sum += err2
        outfit_sum += err2 / info
        n_items += 1
    if n_items == 0:
        return {"se": 0.0, "infit": 1.0, "outfit": 1.0}
    var_safe = max(variance_sum, 1e-12)
    return {
        "se": round(1.0 / math.sqrt(var_safe), 4),
        "infit": round(residual_sum / var_safe, 4),
        "outfit": round(outfit_sum / n_items, 4),
    }


def _pcm_category_probs(theta: float, step_diffs: Sequence[float]) -> list[float]:
    """Masters (1982) Partial Credit Model category probabilities P(X=k | theta) for k=0..M."""
    log_num = [0.0]
    acc = 0.0
    for delta_k in step_diffs:
        acc += float(theta) - float(delta_k)
        log_num.append(acc)
    max_log = max(log_num)
    # Shifting by the maximum keeps exponents nonpositive without flattening high categories.
    weights = [math.exp(val - max_log) for val in log_num]
    total = sum(weights)
    return [w / total for w in weights]


def estimate_pcm_ability(
    step_responses: Mapping[str, tuple[int, int]],
    step_difficulties: Mapping[str, Sequence[float]],
    *,
    max_iter: int = 64,
) -> float | None:
    """Partial Credit Model (PCM) ability estimator for polytomous / multipart items.

    Kept explicitly distinct (``rasch_pcm_1pl``) from dichotomous 1PL (``rasch_1pl``):
    - ``step_responses`` maps item label -> ``(earned_steps, max_steps)``, e.g., ``(1, 2)`` for 1/2 partial credit.
    - ``step_difficulties`` maps item label -> sequence of ``max_steps`` ordered Rasch-Andrich thresholds ``delta_{i,k}``.
    Applies bounded continuity adjustment across total score 0..sum(M_i) and solves via monotone bisection.
    """
    items: list[tuple[int, int, Sequence[float]]] = []
    for key, (earned, max_steps) in step_responses.items():
        if key not in step_difficulties:
            return None
        diffs = step_difficulties[key]
        if type(earned) is not int or type(max_steps) is not int or max_steps < 1 or len(diffs) != max_steps or not 0 <= earned <= max_steps:
            return None
        if any(not math.isfinite(float(d)) or abs(float(d)) > 20.0 for d in diffs):
            return None
        items.append((int(earned), int(max_steps), diffs))

    if not items:
        return None
    total_max = sum(m for _, m, _ in items)
    total_earned = sum(e for e, _, _ in items)
    if total_max < 2:
        return None

    target = total_max * (total_earned + 0.5) / (total_max + 1.0)
    low, high = -40.0, 40.0
    for _ in range(max_iter):
        center = (low + high) / 2.0
        expected = 0.0
        for _, _, diffs in items:
            probs = _pcm_category_probs(center, diffs)
            expected += sum(k * pk for k, pk in enumerate(probs))
        if expected < target:
            low = center
        else:
            high = center
    return (low + high) / 2.0


def pcm_person_se(theta: float, step_difficulties: Mapping[str, Sequence[float]]) -> float:
    """Conditional SE from the sum of category-score variances."""
    information = 0.0
    for thresholds in step_difficulties.values():
        probabilities = _pcm_category_probs(theta, thresholds)
        mean = sum(k * probability for k, probability in enumerate(probabilities))
        information += sum((k - mean) ** 2 * probability for k, probability in enumerate(probabilities))
    return 1 / math.sqrt(max(information, 1e-12))


def pcm_person_fit_and_se(
    theta: float,
    step_responses: Mapping[str, tuple[int, int]],
    step_difficulties: Mapping[str, Sequence[float]],
) -> dict[str, float]:
    """Compute conditional SE, person Infit, and person Outfit under Masters' PCM."""
    variance_sum = 0.0
    residual_sum = 0.0
    outfit_sum = 0.0
    n_items = 0
    for key, (earned, _max_steps) in step_responses.items():
        if key not in step_difficulties:
            continue
        probs = _pcm_category_probs(theta, step_difficulties[key])
        expected = sum(k * pk for k, pk in enumerate(probs))
        var_i = max(sum((k - expected) ** 2 * pk for k, pk in enumerate(probs)), 1e-12)
        err2 = (float(earned) - expected) ** 2
        variance_sum += var_i
        residual_sum += err2
        outfit_sum += err2 / var_i
        n_items += 1
    if n_items == 0:
        return {"se": 0.0, "infit": 1.0, "outfit": 1.0}
    var_safe = max(variance_sum, 1e-12)
    return {
        "se": round(1.0 / math.sqrt(var_safe), 4),
        "infit": round(residual_sum / var_safe, 4),
        "outfit": round(outfit_sum / n_items, 4),
    }


def is_connected_bipartite(rows: Sequence[Mapping[str, bool | None]], labels: Sequence[str]) -> bool:
    """Check whether non-extreme persons and non-extreme items form a single connected bipartite component."""
    if not rows or not labels:
        return False
    active_persons = [
        i for i, r in enumerate(rows)
        if 0 < sum(1 for lb in labels if r.get(lb) is True) < sum(1 for lb in labels if r.get(lb) is not None)
    ]
    active_items = [
        j for j, lb in enumerate(labels)
        if 0 < sum(1 for r in rows if r.get(lb) is True) < sum(1 for r in rows if r.get(lb) is not None)
    ]
    if not active_persons or not active_items:
        return False

    active_item_set = set(active_items)
    adj_p: dict[int, list[int]] = {p: [] for p in active_persons}
    adj_i: dict[int, list[int]] = {j: [] for j in active_items}
    for p in active_persons:
        row = rows[p]
        for j in active_items:
            if row.get(labels[j]) is not None:
                adj_p[p].append(j)
                adj_i[j].append(p)

    visited_p: set[int] = set()
    visited_i: set[int] = set()
    stack: list[tuple[str, int]] = [("p", active_persons[0])]
    while stack:
        kind, node = stack.pop()
        if kind == "p":
            if node in visited_p:
                continue
            visited_p.add(node)
            for nb in adj_p[node]:
                if nb not in visited_i:
                    stack.append(("i", nb))
        else:
            if node in visited_i:
                continue
            visited_i.add(node)
            for nb in adj_i[node]:
                if nb not in visited_p:
                    stack.append(("p", nb))
    return visited_i == active_item_set and len(visited_p) == len(active_persons)


def compute_item_diagnostics(
    rows: Sequence[Mapping[str, bool | None]],
    difficulties: Mapping[str, float | Decimal | str],
    *,
    subject: str = "uzbek",
) -> dict[str, Any]:
    """Compute per-item SE, infit, outfit, raw-score distribution, and bipartite connectivity diagnostics."""
    labels = sorted(difficulties)
    score_abilities: dict[tuple[int, tuple[str, ...]], float | None] = {}
    count = len(rows)
    observed, correct, variance, residual, outfit, totals = (Counter() for _ in range(6))
    for row in rows:
        answered_labels = tuple(lb for lb in labels if row.get(lb) is not None)
        raw = sum(1 for lb in answered_labels if row.get(lb) is True)
        totals[raw] += 1
        cache_key = (raw, answered_labels)
        if cache_key not in score_abilities:
            score_abilities[cache_key] = estimate_1pl_ability(row, difficulties)
        theta = score_abilities[cache_key]
        if theta is None:
            continue
        for label in answered_labels:
            logit = float(difficulties[label])
            p = rasch_1pl_prob(theta, logit)
            information = max(p * (1.0 - p), 1e-12)
            outcome = 1.0 if row.get(label) else 0.0
            error = (outcome - p) ** 2
            observed[label] += 1
            correct[label] += int(outcome)
            variance[label] += information
            residual[label] += error
            outfit[label] += error / information

    warnings: list[str] = []
    advisory_warnings: list[str] = []
    connected = is_connected_bipartite(rows, labels)
    if not connected:
        advisory_warnings.append("Response matrix is disconnected (no connected non-extreme person-item graph).")
    if count < 30:
        advisory_warnings.append(f"Small calibration sample size (n={count}; recommended n>=100 for stable Rasch logits).")
    elif count < 100:
        advisory_warnings.append(f"Moderate calibration sample size (n={count}; n>=100 recommended for production stability).")
    advisory_warnings.append("Internal GRANDEC mock scale is not linked to official national UZBMB item parameters.")

    items = {}
    extreme_items = 0
    misfit_items = 0
    high_se_items = 0
    for label in labels:
        obs_i = observed[label]
        prop = correct[label] / obs_i if obs_i else 0.0
        var_i = max(variance[label], 1e-12)
        infit = round(residual[label] / var_i, 4)
        outfit_val = round(outfit[label] / max(obs_i, 1), 4)
        se = round(1.0 / math.sqrt(var_i), 4)
        if obs_i == 0 or correct[label] in (0, obs_i):
            warnings.append(f"Item {label} has no observed response variation.")
        elif prop < 0.05 or prop > 0.95:
            extreme_items += 1
        if infit < 0.5 or infit > 1.5 or outfit_val < 0.5 or outfit_val > 1.5:
            misfit_items += 1
        if se > 0.5:
            high_se_items += 1
        items[label] = {
            "observed": obs_i,
            "correct": correct[label],
            "incorrect": obs_i - correct[label],
            "observed_accuracy": round(prop, 4),
            "infit": infit,
            "outfit": outfit_val,
            "conditional_standard_error": se,
        }
    if extreme_items:
        advisory_warnings.append(f"{extreme_items} item(s) have extreme observed accuracy (<5% or >95%).")
    if misfit_items:
        advisory_warnings.append(f"{misfit_items} item(s) show infit/outfit outside [0.5, 1.5].")
    if high_se_items:
        advisory_warnings.append(f"{high_se_items} item(s) have high conditional standard error (SE > 0.50).")

    return {
        "items": items,
        "raw_score_distribution": {str(k): v for k, v in sorted(totals.items())},
        "connected": connected,
        "sample_size": count,
        "subject": subject,
        "model_type": MODEL_RASCH_1PL,
        "warnings": warnings,
        "advisory_warnings": advisory_warnings,
        "official_national_equivalence": False,
        "estimation": "fixed-item-1pl-with-extreme-score-correction",
    }


def estimate_1pl_jmle(
    observations: Sequence[Mapping[str, Any]],
    labels: Sequence[str],
    *,
    subject: str = "uzbek",
    max_iter: int = 80,
    tol: float = 1e-5,
) -> dict[str, Any]:
    """PROX-initialized 1PL Rasch Joint Maximum Likelihood Estimator (JMLE).

    Estimates mean-centered item difficulties b_j with (L-1)/L JMLE bias correction,
    reference ability mean/SD, and item/graph diagnostics. Supports missing (``None``) cells.
    """
    sorted_labels = sorted(labels)
    if len(sorted_labels) < 2:
        raise ValueError("At least 2 objective fields are required for Rasch estimation.")
    if not observations or len(observations) < 2:
        raise ValueError("At least 2 deduplicated cohort observations are required for Rasch estimation.")

    rows = [
        rec["items"] if isinstance(rec, Mapping) and isinstance(rec.get("items"), Mapping) else rec
        for rec in observations
    ]
    n_persons = len(rows)
    n_items = len(sorted_labels)
    obs = [[row.get(lb) is not None for lb in sorted_labels] for row in rows]
    matrix = [[1 if row.get(lb) is True else 0 for lb in sorted_labels] for row in rows]

    item_counts = [sum(1 for p in range(n_persons) if obs[p][j]) for j in range(n_items)]
    item_totals = [sum(matrix[p][j] for p in range(n_persons) if obs[p][j]) for j in range(n_items)]

    b = [
        max(-6.0, min(6.0, math.log((max(n_j, 1) - t + 0.5) / (t + 0.5))))
        for n_j, t in zip(item_counts, item_totals)
    ]

    # Iteratively trim extreme persons and extreme items so the core submatrix
    # satisfies exact marginal balance (sum_p r_p == sum_j t_j) without limit cycles.
    active_p = set(range(n_persons))
    active_j = set(range(n_items))
    changed = True
    while changed and active_p and active_j:
        changed = False
        drop_p = {
            p for p in active_p
            if not (
                0
                < sum(matrix[p][j] for j in active_j if obs[p][j])
                < sum(1 for j in active_j if obs[p][j])
            )
        }
        if drop_p:
            active_p -= drop_p
            changed = True
        drop_j = {
            j for j in active_j
            if not (
                0
                < sum(matrix[p][j] for p in active_p if obs[p][j])
                < sum(1 for p in active_p if obs[p][j])
            )
        }
        if drop_j:
            active_j -= drop_j
            changed = True

    converged = False
    iterations = 0
    last_max_delta = 0.0

    if len(active_p) >= 1 and len(active_j) >= 2:
        p_cnt = {p: sum(1 for j in active_j if obs[p][j]) for p in active_p}
        p_tot = {p: float(sum(matrix[p][j] for j in active_j if obs[p][j])) for p in active_p}
        j_cnt = {j: sum(1 for p in active_p if obs[p][j]) for j in active_j}
        j_tot = {j: float(sum(matrix[p][j] for p in active_p if obs[p][j])) for j in active_j}

        for j in active_j:
            b[j] = max(-6.0, min(6.0, math.log((j_cnt[j] - j_tot[j]) / j_tot[j])))
        mean_core_b = sum(b[j] for j in active_j) / len(active_j)
        for j in active_j:
            b[j] -= mean_core_b

        theta = {
            p: max(-6.0, min(6.0, math.log(p_tot[p] / (p_cnt[p] - p_tot[p]))))
            for p in active_p
        }

        for it in range(1, max_iter + 1):
            iterations = it
            prev_b = {j: b[j] for j in active_j}
            prev_t = {p: theta[p] for p in active_p}

            for p in active_p:
                tp = theta[p]
                exp_sum = 0.0
                info_sum = 0.0
                for j in active_j:
                    if not obs[p][j]:
                        continue
                    pr = rasch_1pl_prob(tp, b[j])
                    exp_sum += pr
                    info_sum += pr * (1.0 - pr)
                step = max(-1.0, min(1.0, (p_tot[p] - exp_sum) / max(info_sum, 1e-6)))
                theta[p] = max(-8.0, min(8.0, tp + step))

            for j in active_j:
                bj = b[j]
                exp_sum = 0.0
                info_sum = 0.0
                for p in active_p:
                    if not obs[p][j]:
                        continue
                    pr = rasch_1pl_prob(theta[p], bj)
                    exp_sum += pr
                    info_sum += pr * (1.0 - pr)
                step = max(-1.0, min(1.0, (exp_sum - j_tot[j]) / max(info_sum, 1e-6)))
                b[j] = max(-8.0, min(8.0, bj + step))

            mean_core_b = sum(b[j] for j in active_j) / len(active_j)
            for j in active_j:
                b[j] -= mean_core_b
            for p in active_p:
                theta[p] -= mean_core_b

            max_delta = max(
                *(abs(b[j] - prev_b[j]) for j in active_j),
                *(abs(theta[p] - prev_t[p]) for p in active_p),
            )
            last_max_delta = max_delta
            if max_delta < tol:
                converged = True
                break

    mean_b = sum(b) / n_items
    b = [val - mean_b for val in b]

    bias_factor = (n_items - 1.0) / n_items
    b_corrected = [round(val * bias_factor, 4) for val in b]
    difficulties = {lb: f"{val:.4f}" for lb, val in zip(sorted_labels, b_corrected)}

    abilities = [a for a in (estimate_1pl_ability(r, difficulties) for r in rows) if a is not None]
    ref_mean = sum(abilities) / len(abilities) if abilities else 0.0
    variance_pop = sum((a - ref_mean) ** 2 for a in abilities) / max(len(abilities), 1)
    ref_sd = math.sqrt(variance_pop) if variance_pop > 1e-8 else 1.0

    diag = compute_item_diagnostics(rows, difficulties, subject=subject)
    diag["estimation"] = "jmle-1pl-bias-corrected"
    diag["converged"] = converged
    diag["iterations"] = iterations
    diag["max_delta"] = round(last_max_delta, 8)
    diag["active_persons"] = len(active_p)
    diag["active_items"] = len(active_j)
    if not converged:
        diag["advisory_warnings"].append(f"JMLE did not fully converge within {max_iter} iterations; review item stability.")
    if variance_pop <= 1e-8:
        diag["warnings"].append("Zero variance in estimated learner abilities; reference standard deviation could not be estimated.")

    return {
        "difficulties": difficulties,
        "mean": Decimal(f"{ref_mean:.4f}"),
        "standard_deviation": Decimal(f"{ref_sd:.4f}"),
        "eligible_count": n_persons,
        "diagnostics": diag,
    }
