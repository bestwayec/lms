"""Validate fixed-item Rasch calibrations and retain aggregate fit diagnostics."""

import hashlib
import json
import math
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.tests.models import Question, RashCalibration, RashExamPackage
from apps.tests.rash_policy import estimate_ability


def calibration_number(value, *, minimum, maximum):
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError("A finite calibration number is required.")
    try:
        parsed = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("A finite calibration number is required.") from None
    if not parsed.is_finite() or not minimum <= parsed <= maximum:
        raise ValueError("Calibration number is outside the supported range.")
    return parsed


def objective_questions(package):
    return package.test.questions.exclude(question_type=Question.QuestionType.WRITTEN)


def _logistic(x: float) -> float:
    """Numerically stable 1 / (1 + exp(-x)) for any finite float."""
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _is_connected_bipartite(rows: list[dict[str, bool]], labels: list[str]) -> bool:
    """Check whether non-extreme persons and non-extreme items form a single connected component."""
    if not rows or not labels:
        return False
    n_persons = len(rows)
    n_items = len(labels)
    active_persons = [i for i, r in enumerate(rows) if 0 < sum(1 for lb in labels if r.get(lb)) < n_items]
    active_items = [
        j for j, lb in enumerate(labels)
        if 0 < sum(1 for r in rows if r.get(lb)) < n_persons
    ]
    if not active_persons or not active_items:
        return False
    # In a complete (no-missing) response matrix of active persons x active items,
    # bipartite connectivity holds iff both sets are non-empty and at least one
    # shared correct and incorrect edge links items through persons.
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


def item_diagnostics(rows, difficulties):
    labels = sorted(difficulties)
    score_abilities = {}
    count = len(rows)
    correct, variance, residual, outfit, totals = (Counter() for _ in range(5))
    for row in rows:
        raw = sum(1 for lb in labels if row.get(lb) is True)
        totals[raw] += 1
        if raw not in score_abilities:
            score_abilities[raw] = estimate_ability(row, difficulties)
        theta = score_abilities[raw]
        if theta is None:
            continue
        for label in labels:
            logit = float(difficulties[label])
            p = _logistic(theta - logit)
            information = max(p * (1.0 - p), 1e-12)
            outcome = 1.0 if row.get(label) else 0.0
            error = (outcome - p) ** 2
            correct[label] += int(outcome)
            variance[label] += information
            residual[label] += error
            outfit[label] += error / information

    warnings: list[str] = []
    advisory_warnings: list[str] = []
    connected = _is_connected_bipartite(rows, labels)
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
        "warnings": warnings,
        "advisory_warnings": advisory_warnings,
        "official_national_equivalence": False,
        "estimation": "fixed-item-1pl-with-extreme-score-correction",
    }


def estimate_rasch_calibration(
    observations: list[dict],
    labels: list[str],
    *,
    max_iter: int = 40,
    tol: float = 1e-5,
) -> dict:
    """Statistically estimate 1PL Rasch item difficulties (JMLE, mean-centered) from real cohort responses.

    Produces a draft calibration payload (never auto-approved) with full psychometric diagnostics.
    """
    sorted_labels = sorted(labels)
    if len(sorted_labels) < 2:
        raise ValueError("At least 2 objective fields are required for Rasch estimation.")
    if not isinstance(observations, list) or len(observations) < 2:
        raise ValueError("At least 2 deduplicated cohort observations are required for Rasch estimation.")

    rows = [
        rec["items"] if isinstance(rec, dict) and isinstance(rec.get("items"), dict) else rec
        for rec in observations
    ]
    n_persons = len(rows)
    n_items = len(sorted_labels)
    matrix = [[1 if row.get(lb) is True else 0 for lb in sorted_labels] for row in rows]

    # PROX initialization with continuity correction for extreme scores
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
        # Update person abilities (Newton-Raphson with continuity-adjusted target)
        for p in range(n_persons):
            target = n_items * (person_totals[p] + 0.5) / (n_items + 1.0)
            exp_sum = 0.0
            info_sum = 0.0
            tp = theta[p]
            for j in range(n_items):
                pr = _logistic(tp - b[j])
                exp_sum += pr
                info_sum += pr * (1.0 - pr)
            step = (target - exp_sum) / max(info_sum, 1e-6)
            step = max(-1.0, min(1.0, step))
            new_t = max(-8.0, min(8.0, tp + step))
            max_delta = max(max_delta, abs(new_t - tp))
            theta[p] = new_t

        # Update item difficulties (Newton-Raphson with continuity-adjusted target)
        for j in range(n_items):
            target = n_persons * (item_totals[j] + 0.5) / (n_persons + 1.0)
            exp_sum = 0.0
            info_sum = 0.0
            bj = b[j]
            for p in range(n_persons):
                pr = _logistic(theta[p] - bj)
                exp_sum += pr
                info_sum += pr * (1.0 - pr)
            # d(sum p)/db_j = -sum p(1-p), so delta_b = -(target - exp_sum)/info = (exp_sum - target)/info
            step = (exp_sum - target) / max(info_sum, 1e-6)
            step = max(-1.0, min(1.0, step))
            new_b = max(-8.0, min(8.0, bj + step))
            max_delta = max(max_delta, abs(new_b - bj))
            b[j] = new_b

        # Re-center item difficulties to anchor scale origin at 0
        mean_b = sum(b) / n_items
        b = [val - mean_b for val in b]
        if max_delta < tol:
            converged = True
            break

    # Apply standard (L-1)/L JMLE bias correction factor
    bias_factor = (n_items - 1.0) / n_items
    b_corrected = [round(val * bias_factor, 4) for val in b]
    difficulties = {lb: f"{val:.4f}" for lb, val in zip(sorted_labels, b_corrected)}

    # Empirical reference ability distribution on finalized item difficulties
    abilities = [a for a in (estimate_ability(r, difficulties) for r in rows) if a is not None]
    ref_mean = sum(abilities) / len(abilities) if abilities else 0.0
    variance_pop = sum((a - ref_mean) ** 2 for a in abilities) / max(len(abilities), 1)
    ref_sd = math.sqrt(variance_pop) if variance_pop > 1e-8 else 1.0

    diag = item_diagnostics(rows, difficulties)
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


def read_calibration(path, package):
    path = Path(path)
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("The calibration dataset exceeds 8 MB.")
    raw = path.read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("manifest_sha256") != package.manifest_digest:
        raise ValueError("Calibration must match the exact assessment manifest.")
    version, reference, synthetic = data.get("version"), data.get("reference"), data.get("synthetic")
    if (not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,45}", version)
            or not isinstance(reference, str) or not 12 <= len(reference.strip()) <= 500
            or type(synthetic) is not bool):
        raise ValueError("Version, reference details, and explicit synthetic flag are required.")
    mean = calibration_number(data.get("mean"), minimum=-40, maximum=40)
    sd = calibration_number(data.get("standard_deviation"), minimum=Decimal("0.0000000001"), maximum=80)
    labels = {question.config["rash_label"] for question in objective_questions(package)}
    difficulty = data.get("difficulties")
    if len(labels) != 49 or not isinstance(difficulty, dict) or set(difficulty) != labels:
        raise ValueError("Provide one item logit for each of the 49 objective fields.")
    difficulty = {label: str(calibration_number(value, minimum=-20, maximum=20)) for label, value in difficulty.items()}
    records = data.get("observations")
    if not isinstance(records, list) or not 2 <= len(records) <= 10000:
        raise ValueError("Provide 2–10,000 pseudonymized observations.")
    rows, aliases = [], set()
    for record in records:
        if not isinstance(record, dict) or set(record) != {"alias", "items"}:
            raise ValueError("Each observation requires an opaque alias and item outcomes.")
        alias, items = record["alias"], record["items"]
        if not isinstance(alias, str) or not re.fullmatch(r"[a-f0-9]{64}", alias) or alias in aliases:
            raise ValueError("Each learner must have one unique opaque 64-character alias.")
        if not isinstance(items, dict) or set(items) != labels or any(type(v) is not bool for v in items.values()):
            raise ValueError("Each observation must include a boolean outcome for every field.")
        aliases.add(alias)
        rows.append(items)

    return {"version": version, "dataset_digest": hashlib.sha256(raw).hexdigest(), "reference": reference.strip(),
            "mean": mean, "standard_deviation": sd, "difficulties": difficulty,
            "eligible_count": len(rows), "synthetic": synthetic, "diagnostics": item_diagnostics(rows, difficulty)}


@transaction.atomic
def store_calibration(package_id, payload):
    package = RashExamPackage.objects.select_for_update().get(pk=package_id)
    calibration, created = RashCalibration.objects.get_or_create(
        package=package, version=payload["version"], defaults=payload,
    )
    if not created and calibration.dataset_digest != payload["dataset_digest"]:
        raise ValueError("Use a new version for different calibration data.")
    return calibration


@transaction.atomic
def approve_calibration(calibration_id, actor, reason):
    if not (actor.is_active and actor.is_superuser and 12 <= len(reason.strip()) <= 500):
        raise ValueError("An active superuser and an approval evidence reference are required.")
    calibration = RashCalibration.objects.select_for_update(of=("self",)).select_related("package").get(pk=calibration_id)
    if calibration.synthetic or not calibration.package.is_ready:
        raise ValueError("Approval requires an editorially verified package and real calibration data.")
    if calibration.diagnostics.get("warnings"):
        raise ValueError("Resolve response-variation warnings before approving this calibration.")
    if not calibration.approved_at:
        calibration.approved_at = timezone.now()
        calibration.approved_by = actor
        calibration.save(update_fields=["approved_at", "approved_by"])
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk, subject_id=calibration.pk, action="rash.calibration_approved", reason=reason.strip(),
            details={"version": calibration.version, "dataset_sha256": calibration.dataset_digest},
        )
    return calibration
