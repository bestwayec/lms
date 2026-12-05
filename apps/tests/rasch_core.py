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


def logistic(x: float) -> float:
    """Numerically stable sigmoid 1 / (1 + exp(-x)) for any finite float."""
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def rasch_1pl_prob(theta: float, difficulty: float) -> float:
    """1PL Rasch item characteristic probability: P(X=1 | theta, b) = 1 / (1 + exp(b - theta))."""
    return logistic(float(theta) - float(difficulty))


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


def is_connected_bipartite(rows: Sequence[Mapping[str, bool | None]], labels: Sequence[str]) -> bool:
    """Check whether non-extreme persons and non-extreme items form a single connected bipartite component."""
    if not rows or not labels:
        return False
    n_persons = len(rows)
    n_items = len(labels)
    active_persons = [
        i for i, r in enumerate(rows)
        if 0 < sum(1 for lb in labels if r.get(lb) is True) < n_items
    ]
    active_items = [
        j for j, lb in enumerate(labels)
        if 0 < sum(1 for r in rows if r.get(lb) is True) < n_persons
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
    score_abilities: dict[int, float | None] = {}
    count = len(rows)
    correct, variance, residual, outfit, totals = (Counter() for _ in range(5))
    for row in rows:
        raw = sum(1 for lb in labels if row.get(lb) is True)
        totals[raw] += 1
        if raw not in score_abilities:
            score_abilities[raw] = estimate_1pl_ability(row, difficulties)
        theta = score_abilities[raw]
        if theta is None:
            continue
        for label in labels:
            logit = float(difficulties[label])
            p = rasch_1pl_prob(theta, logit)
            information = max(p * (1.0 - p), 1e-12)
            outcome = 1.0 if row.get(label) else 0.0
            error = (outcome - p) ** 2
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
        prop = correct[label] / count if count else 0.0
        var_i = max(variance[label], 1e-12)
        infit = round(residual[label] / var_i, 4)
        outfit_val = round(outfit[label] / max(count, 1), 4)
        se = round(1.0 / math.sqrt(var_i), 4)
        if correct[label] in (0, count):
            warnings.append(f"Item {label} has no observed response variation.")
        elif prop < 0.05 or prop > 0.95:
            extreme_items += 1
        if infit < 0.5 or infit > 1.5 or outfit_val < 0.5 or outfit_val > 1.5:
            misfit_items += 1
        if se > 0.5:
            high_se_items += 1
        items[label] = {
            "correct": correct[label],
            "incorrect": count - correct[label],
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
    max_iter: int = 40,
    tol: float = 1e-5,
) -> dict[str, Any]:
    """PROX-initialized 1PL Rasch Joint Maximum Likelihood Estimator (JMLE).

    Estimates mean-centered item difficulties b_j with (L-1)/L JMLE bias correction,
    reference ability mean/SD, and item/graph diagnostics.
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
    matrix = [[1 if row.get(lb) is True else 0 for lb in sorted_labels] for row in rows]

    item_totals = [sum(matrix[p][j] for p in range(n_persons)) for j in range(n_items)]
    person_totals = [sum(matrix[p]) for p in range(n_persons)]

    b = [
        max(-6.0, min(6.0, math.log((n_persons - t + 0.5) / (t + 0.5))))
        for t in item_totals
    ]
    mean_b = sum(b) / n_items
    b = [val - mean_b for val in b]

    theta = [
        max(-6.0, min(6.0, math.log((r + 0.5) / (n_items - r + 0.5))))
        for r in person_totals
    ]

    converged = False
    iterations = 0
    for it in range(1, max_iter + 1):
        iterations = it
        max_delta = 0.0
        for p in range(n_persons):
            target = n_items * (person_totals[p] + 0.5) / (n_items + 1.0)
            exp_sum = 0.0
            info_sum = 0.0
            tp = theta[p]
            for j in range(n_items):
                pr = rasch_1pl_prob(tp, b[j])
                exp_sum += pr
                info_sum += pr * (1.0 - pr)
            step = max(-1.0, min(1.0, (target - exp_sum) / max(info_sum, 1e-6)))
            new_t = max(-8.0, min(8.0, tp + step))
            max_delta = max(max_delta, abs(new_t - tp))
            theta[p] = new_t

        for j in range(n_items):
            target = n_persons * (item_totals[j] + 0.5) / (n_persons + 1.0)
            exp_sum = 0.0
            info_sum = 0.0
            bj = b[j]
            for p in range(n_persons):
                pr = rasch_1pl_prob(theta[p], bj)
                exp_sum += pr
                info_sum += pr * (1.0 - pr)
            step = max(-1.0, min(1.0, (exp_sum - target) / max(info_sum, 1e-6)))
            new_b = max(-8.0, min(8.0, bj + step))
            max_delta = max(max_delta, abs(new_b - bj))
            b[j] = new_b

        mean_b = sum(b) / n_items
        b = [val - mean_b for val in b]
        if max_delta < tol:
            converged = True
            break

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
