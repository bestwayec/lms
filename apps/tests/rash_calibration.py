"""Validate fixed-item Rasch calibrations and retain aggregate fit diagnostics."""

import hashlib
import hmac
import json
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.tests.models import Question, RashCalibration, RashExamPackage, StudentAnswer, TestAttempt
from apps.tests.rasch_core import (
    MODEL_RASCH_1PL,
    compute_item_diagnostics,
    estimate_1pl_ability as estimate_ability,  # noqa: F401
    estimate_1pl_jmle,
    is_connected_bipartite as _is_connected_bipartite,  # noqa: F401
    logistic as _logistic,  # noqa: F401
)
from apps.tests.rash_architecture import is_english_assessment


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
    return package.test.questions.exclude(
        question_type__in=(Question.QuestionType.WRITTEN, Question.QuestionType.SPEAKING_PROMPT)
    )


def question_rash_label(question) -> str:
    cfg = question.config or {}
    if cfg.get("rash_label"):
        return str(cfg["rash_label"])
    return f"Q{question.position or question.pk}"


def item_diagnostics(rows, difficulties, *, subject: str = "uzbek"):
    return compute_item_diagnostics(rows, difficulties, subject=subject)


def estimate_rasch_calibration(
    observations: list[dict],
    labels: list[str],
    *,
    subject: str = "uzbek",
    max_iter: int = 40,
    tol: float = 1e-5,
) -> dict:
    """Statistically estimate 1PL Rasch item difficulties (JMLE, mean-centered) from real cohort responses."""
    return estimate_1pl_jmle(
        observations,
        labels,
        subject=subject,
        max_iter=max_iter,
        tol=tol,
    )


def build_eligible_cohort(
    package_id: int,
    *,
    hmac_secret: bytes | None = None,
    limit: int = 10000,
) -> tuple[list[dict], dict[str, int]]:
    """Build pseudonymized first-attempt cohort rows and explicit exclusion statistics.

    Excludes previews, voided attempts/results, revision practice runs, incomplete attempts,
    and duplicate learner retakes (keeping only each learner's earliest completed valid attempt).
    """
    package = RashExamPackage.objects.select_related("test").get(pk=package_id)
    if is_english_assessment(package.test):
        raise ValueError("English assessments are excluded from Rasch cohort estimation.")

    q_list = list(objective_questions(package).order_by("position", "pk"))
    labels_by_qid = {q.pk: question_rash_label(q) for q in q_list}
    ordered_labels = [labels_by_qid[q.pk] for q in q_list]

    exclusion_stats = {
        "preview": 0,
        "voided": 0,
        "revision_practice": 0,
        "voided_result": 0,
        "incomplete": 0,
        "duplicate_retake": 0,
        "eligible": 0,
    }
    first_attempts: dict[int, int] = {}
    attempts = (
        TestAttempt.objects.filter(test_id=package.test_id)
        .select_related("result")
        .order_by("student_id", "completed_at", "pk")
    )
    for att in attempts.iterator(chunk_size=1000):
        if att.is_preview:
            exclusion_stats["preview"] += 1
            continue
        if att.voided_at is not None:
            exclusion_stats["voided"] += 1
            continue
        if (att.access_source or "") == "revision":
            exclusion_stats["revision_practice"] += 1
            continue
        res = getattr(att, "result", None)
        if att.status not in (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT) or res is None:
            exclusion_stats["incomplete"] += 1
            continue
        if getattr(res, "voided_at", None) is not None:
            exclusion_stats["voided_result"] += 1
            continue
        if att.student_id in first_attempts:
            exclusion_stats["duplicate_retake"] += 1
            continue
        if len(first_attempts) >= limit:
            continue
        first_attempts[att.student_id] = att.pk

    outcomes: dict[int, dict[str, bool]] = {}
    if first_attempts and labels_by_qid:
        for aid, qid, ok in StudentAnswer.objects.filter(
            attempt_id__in=first_attempts.values(),
            question_id__in=labels_by_qid,
        ).values_list("attempt_id", "question_id", "is_correct").iterator(chunk_size=1000):
            outcomes.setdefault(aid, {})[labels_by_qid[qid]] = ok is True

    rows: list[dict] = []
    for student_id, attempt_id in first_attempts.items():
        msg = f"{package.manifest_digest}:{student_id}".encode()
        if hmac_secret is not None:
            alias = hmac.new(hmac_secret, msg, hashlib.sha256).hexdigest()
        else:
            alias = hashlib.sha256(msg).hexdigest()
        rows.append(
            {
                "alias": alias,
                "items": {lb: outcomes.get(attempt_id, {}).get(lb, False) for lb in ordered_labels},
            }
        )
    rows.sort(key=lambda r: r["alias"])
    exclusion_stats["eligible"] = len(rows)
    return rows, exclusion_stats


def read_calibration(path, package):
    path = Path(path)
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("The calibration dataset exceeds 8 MB.")
    raw = path.read_bytes()
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("manifest_sha256") != package.manifest_digest:
        raise ValueError("Calibration must match the exact assessment manifest.")
    if is_english_assessment(package.test):
        raise ValueError("English assessments are excluded from Rasch calibration.")
    version, reference, synthetic = data.get("version"), data.get("reference"), data.get("synthetic")
    if (not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,45}", version)
            or not isinstance(reference, str) or not 12 <= len(reference.strip()) <= 500
            or type(synthetic) is not bool):
        raise ValueError("Version, reference details, and explicit synthetic flag are required.")
    mean = calibration_number(data.get("mean"), minimum=-40, maximum=40)
    sd = calibration_number(data.get("standard_deviation"), minimum=Decimal("0.0000000001"), maximum=80)
    pkg_subject = (package.subject or package.test.subject or "uzbek").strip().lower()
    labels = {question_rash_label(question) for question in objective_questions(package)}
    difficulty = data.get("difficulties")
    strict_49 = (package.profile_key or "") == "ms_uzbek" or (
        pkg_subject == "uzbek" and package.source_origin == RashExamPackage.SourceOrigin.MANIFEST
    )
    if strict_49 and (len(labels) != 49 or not isinstance(difficulty, dict) or set(difficulty) != labels):
        raise ValueError("Provide one item logit for each of the 49 objective fields.")
    if len(labels) < 2:
        raise ValueError("At least 2 objective fields are required for Rasch calibration.")
    if not isinstance(difficulty, dict) or set(difficulty) != labels:
        raise ValueError("Provide one item logit for every objective field in this package.")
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

    return {
        "version": version,
        "subject": pkg_subject,
        "model_type": MODEL_RASCH_1PL,
        "status": RashCalibration.Status.DRAFT,
        "dataset_digest": hashlib.sha256(raw).hexdigest(),
        "reference": reference.strip(),
        "mean": mean,
        "standard_deviation": sd,
        "difficulties": difficulty,
        "eligible_count": len(rows),
        "synthetic": synthetic,
        "diagnostics": item_diagnostics(rows, difficulty, subject=pkg_subject),
    }


@transaction.atomic
def store_calibration(package_id, payload):
    package = RashExamPackage.objects.select_for_update().select_related("test").get(pk=package_id)
    if is_english_assessment(package.test):
        raise ValueError("English assessments cannot store Rasch calibrations.")
    pkg_subject = (package.subject or package.test.subject or "uzbek").strip().lower()
    test_subject = (package.test.subject or "uzbek").strip().lower()
    if pkg_subject != test_subject:
        raise ValueError("Package subject does not match the linked test subject.")
    defaults = {
        "subject": pkg_subject,
        "model_type": MODEL_RASCH_1PL,
        "status": RashCalibration.Status.DRAFT,
        **payload,
    }
    calibration, created = RashCalibration.objects.get_or_create(
        package=package, version=payload["version"], defaults=defaults,
    )
    if not created and calibration.dataset_digest != payload["dataset_digest"]:
        raise ValueError("Use a new version for different calibration data.")
    return calibration


@transaction.atomic
def approve_calibration(calibration_id, actor, reason):
    if not (actor.is_active and actor.is_superuser and 12 <= len(reason.strip()) <= 500):
        raise ValueError("An active superuser and an approval evidence reference are required.")
    calibration = (
        RashCalibration.objects.select_for_update(of=("self",))
        .select_related("package", "package__test")
        .get(pk=calibration_id)
    )
    if is_english_assessment(calibration.package.test):
        raise ValueError("English assessments cannot have approved Rasch calibrations.")
    if calibration.synthetic or not calibration.package.is_ready:
        raise ValueError("Approval requires an editorially verified package and real calibration data.")
    if calibration.status == RashCalibration.Status.REJECTED:
        raise ValueError("Rejected calibrations cannot be approved; estimate or import a new version.")
    if calibration.diagnostics.get("warnings"):
        raise ValueError("Resolve response-variation warnings before approving this calibration.")
    if not calibration.approved_at or calibration.status != RashCalibration.Status.APPROVED:
        now = timezone.now()
        # Supersede any prior active approved calibrations for this package without mutating historical results
        superseded_ids = list(
            RashCalibration.objects.filter(
                package=calibration.package,
                status=RashCalibration.Status.APPROVED,
            )
            .exclude(pk=calibration.pk)
            .values_list("pk", flat=True)
        )
        if superseded_ids:
            RashCalibration.objects.filter(pk__in=superseded_ids).update(
                status=RashCalibration.Status.SUPERSEDED,
                superseded_at=now,
                superseded_by=actor,
            )
        calibration.approved_at = now
        calibration.approved_by = actor
        calibration.status = RashCalibration.Status.APPROVED
        calibration.save(update_fields=["approved_at", "approved_by", "status"])
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=calibration.pk,
            action="rash.calibration_approved",
            reason=reason.strip(),
            details={
                "version": calibration.version,
                "subject": calibration.subject,
                "dataset_sha256": calibration.dataset_digest,
                "superseded_calibration_ids": superseded_ids,
            },
        )
    return calibration


@transaction.atomic
def reject_calibration(calibration_id, actor, reason):
    if not (actor.is_active and actor.is_superuser and 12 <= len(reason.strip()) <= 500):
        raise ValueError("An active superuser and a rejection reason (12–500 chars) are required.")
    calibration = RashCalibration.objects.select_for_update(of=("self",)).get(pk=calibration_id)
    if calibration.status == RashCalibration.Status.APPROVED or calibration.approved_at is not None:
        raise ValueError("Approved calibrations must be superseded rather than rejected.")
    if calibration.status != RashCalibration.Status.REJECTED:
        now = timezone.now()
        calibration.status = RashCalibration.Status.REJECTED
        calibration.rejected_at = now
        calibration.rejected_by = actor
        calibration.rejection_reason = reason.strip()
        calibration.save(update_fields=["status", "rejected_at", "rejected_by", "rejection_reason"])
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=calibration.pk,
            action="rash.calibration_rejected",
            reason=reason.strip(),
            details={"version": calibration.version, "subject": calibration.subject},
        )
    return calibration


@transaction.atomic
def supersede_calibration(calibration_id, actor, reason):
    if not (actor.is_active and actor.is_superuser and 12 <= len(reason.strip()) <= 500):
        raise ValueError("An active superuser and a supersede reason (12–500 chars) are required.")
    calibration = RashCalibration.objects.select_for_update(of=("self",)).get(pk=calibration_id)
    if calibration.status != RashCalibration.Status.SUPERSEDED:
        now = timezone.now()
        calibration.status = RashCalibration.Status.SUPERSEDED
        calibration.superseded_at = now
        calibration.superseded_by = actor
        calibration.rejection_reason = reason.strip()
        calibration.save(update_fields=["status", "superseded_at", "superseded_by", "rejection_reason"])
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=calibration.pk,
            action="rash.calibration_superseded",
            reason=reason.strip(),
            details={"version": calibration.version, "subject": calibration.subject},
        )
    return calibration
