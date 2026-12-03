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
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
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


def item_diagnostics(rows, difficulties):
    labels = sorted(difficulties)
    score_abilities = {}
    count = len(rows)
    correct, variance, residual, outfit, totals = (Counter() for _ in range(5))
    for row in rows:
        raw = sum(row.values())
        totals[raw] += 1
        if raw not in score_abilities:
            score_abilities[raw] = estimate_ability(row, difficulties)
        theta = score_abilities[raw]
        for label in labels:
            p = 1 / (1 + math.exp(float(difficulties[label]) - theta))
            tail = math.exp(-abs(float(difficulties[label]) - theta))
            information = tail / (1 + tail) ** 2
            error = (row[label] - p) ** 2
            correct[label] += int(row[label])
            variance[label] += information
            residual[label] += error
            outfit[label] += error / information

    warnings = []
    items = {}
    for label in labels:
        if correct[label] in (0, count):
            warnings.append(f"Item {label} has no observed response variation.")
        items[label] = {
            "correct": correct[label], "incorrect": count - correct[label],
            "infit": round(residual[label] / variance[label], 4),
            "outfit": round(outfit[label] / count, 4),
            "conditional_standard_error": round(1 / math.sqrt(variance[label]), 4),
        }
    return {
        "items": items, "raw_score_distribution": {str(k): v for k, v in sorted(totals.items())},
        "warnings": warnings, "estimation": "fixed-item-1pl-with-extreme-score-correction",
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
