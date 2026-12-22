"""Validate fixed-item Rasch calibrations and retain aggregate fit diagnostics."""

import hashlib
import hmac
import json
import math
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.results.models import Result
from apps.tests.models import (
    GapBlank,
    MatchingPrompt,
    Question,
    RashCalibration,
    RashExamPackage,
    StudentAnswer,
    TestAttempt,
)
from apps.tests.rasch_core import (
    MODEL_RASCH_1PL,
    MODEL_RASCH_PCM_1PL,
    compute_item_diagnostics,
    estimate_1pl_ability as estimate_ability,  # noqa: F401
    estimate_1pl_jmle,
    is_connected_bipartite as _is_connected_bipartite,  # noqa: F401
    logistic as _logistic,  # noqa: F401
)
from apps.tests.rash_architecture import is_english_assessment
from apps.tests.rash_policy import resolve_scoring_policy
from apps.tests.scoring import parse_matching_matrix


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


def detect_partial_credit_items(package, *, questions=None) -> list[str]:
    """Return labels of objective items with multi-step or explicit partial-credit semantics."""
    q_list = list(questions) if questions is not None else list(objective_questions(package).order_by("position", "pk"))
    pc_labels: list[str] = []
    gap_qids: list[int] = []
    match_qids: list[int] = []
    for q in q_list:
        cfg = q.config or {}
        if q.question_type in (Question.QuestionType.DUAL_OPEN_CALC, Question.QuestionType.MATCHING_MATRIX) or bool(cfg.get("partial_credit")):
            pc_labels.append(question_rash_label(q))
        elif q.question_type in (Question.QuestionType.GAP_FILL, Question.QuestionType.INLINE_GAP_FILL):
            gap_qids.append(q.pk)
        elif q.question_type in (Question.QuestionType.MATCHING, Question.QuestionType.LEGACY_MATCHING):
            match_qids.append(q.pk)
    if gap_qids:
        gap_positions: dict[int, set[int]] = {}
        for qid, pos in GapBlank.objects.filter(question_id__in=gap_qids).values_list("question_id", "position"):
            gap_positions.setdefault(qid, set()).add(pos)
        for q in q_list:
            if q.pk in gap_positions and len(gap_positions[q.pk]) > 1:
                pc_labels.append(question_rash_label(q))
    if match_qids:
        pair_counts: dict[int, int] = {}
        for qid in MatchingPrompt.objects.filter(
            question_id__in=match_qids, correct_pair__isnull=False,
        ).values_list("question_id", flat=True):
            pair_counts[qid] = pair_counts.get(qid, 0) + 1
        for q in q_list:
            if pair_counts.get(q.pk, 0) > 1:
                pc_labels.append(question_rash_label(q))
    return list(dict.fromkeys(pc_labels))


def pcm_item_steps(question, *, gap_count=0, pair_count=0):
    if question.question_type == Question.QuestionType.MATCHING_MATRIX:
        return max(1, len(parse_matching_matrix(question.correct_text or "")))
    if question.question_type == Question.QuestionType.DUAL_OPEN_CALC:
        return 2
    if question.question_type in (Question.QuestionType.GAP_FILL, Question.QuestionType.INLINE_GAP_FILL):
        return max(1, gap_count)
    if question.question_type in (Question.QuestionType.MATCHING, Question.QuestionType.LEGACY_MATCHING):
        return max(1, pair_count)
    return 1


def pcm_package_steps(package):
    questions = list(objective_questions(package).prefetch_related("gap_blanks", "matching_prompts__correct_pair"))
    steps = {}
    for question in questions:
        label = question_rash_label(question)
        if label in steps:
            raise ValueError("Each PCM item needs a unique assessment label.")
        steps[label] = pcm_item_steps(
            question,
            gap_count=len({blank.position for blank in question.gap_blanks.all()}),
            pair_count=sum(hasattr(prompt, "correct_pair") for prompt in question.matching_prompts.all()),
        )
    return steps


def parse_calibration_parameters(data, package):
    """Validate the document and bind its item parameters to the package's selected model."""
    from collections import Counter

    model_type = data.get("model_type", MODEL_RASCH_1PL)
    if model_type != resolve_scoring_policy(package)["model_type"]:
        raise ValueError("Calibration model must match the assessment scoring policy.")
    subject = (package.subject or package.test.subject or "uzbek").strip().lower()
    supplied_subject = data.get("subject")
    if supplied_subject is not None and str(supplied_subject).strip().lower() != subject:
        raise ValueError("Calibration subject must match the package subject; never pool unrelated subjects.")
    raw = data.get("difficulties")
    pcm = model_type == MODEL_RASCH_PCM_1PL
    q_list = list(objective_questions(package).order_by("position", "pk"))
    if not pcm:
        pc_items = detect_partial_credit_items(package, questions=q_list)
        if pc_items:
            raise ValueError(
                f"Partial-credit/multipart items ({', '.join(pc_items[:5])}) require explicit '{MODEL_RASCH_PCM_1PL}' calibration."
            )
    steps = pcm_package_steps(package) if pcm else {}
    labels = set(steps) if pcm else {question_rash_label(question) for question in q_list}
    strict_49 = (package.profile_key or "") == "ms_uzbek" or (
        subject == "uzbek" and package.source_origin == RashExamPackage.SourceOrigin.MANIFEST
    )
    if strict_49 and (len(labels) != 49 or not isinstance(raw, dict) or set(raw) != labels):
        raise ValueError("Provide parameters for each of the 49 objective fields.")
    if len(labels) < 2 or not isinstance(raw, dict) or set(raw) != labels:
        raise ValueError("Provide item parameters for every objective field in this package (at least two).")
    if pcm and max(steps.values()) < 2:
        raise ValueError("A PCM assessment requires at least one item with partial-credit categories.")
    difficulties = {}
    for label, value in raw.items():
        if pcm:
            if not isinstance(value, list) or len(value) != steps[label] or len(value) > 20:
                raise ValueError("PCM requires the exact step thresholds for the administered item categories.")
            difficulties[label] = [str(calibration_number(step, minimum=-20, maximum=20)) for step in value]
        else:
            difficulties[label] = str(calibration_number(value, minimum=-20, maximum=20))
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
        if not isinstance(items, dict) or set(items) != labels:
            raise ValueError("Each observation must cover all administered items.")
        if pcm:
            if any(type(value) is not int or not 0 <= value <= steps[label] for label, value in items.items()):
                raise ValueError("Each PCM outcome must be an integer within its item category range.")
        elif any(type(value) is not bool for value in items.values()):
            raise ValueError("Each 1PL observation requires boolean outcomes.")
        aliases.add(alias)
        rows.append(items)
    if pcm:
        category_counts = {label: dict(Counter(str(row[label]) for row in rows)) for label in steps}
        warnings = [f"Item {label} has unobserved categories." for label, counts in category_counts.items()
                    if len(counts) != steps[label] + 1]
        diagnostics = {"category_counts": category_counts, "warnings": warnings}
    else:
        diagnostics = item_diagnostics(rows, difficulties, subject=subject)
    return {
        "subject": subject, "model_type": model_type, "difficulties": difficulties,
        "eligible_count": len(rows), "diagnostics": diagnostics,
    }


def estimate_rasch_calibration(
    observations: list[dict],
    labels: list[str],
    *,
    subject: str = "uzbek",
    max_iter: int = 80,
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


def validate_cross_form_equating(
    target_package,
    source_calibration,
    target_difficulties: dict[str, Decimal | float | str],
    anchor_map: dict[str, str],
    *,
    evidence: str,
    min_anchors: int = 3,
    max_anchor_drift: Decimal = Decimal("0.75"),
) -> dict:
    """Validate same-subject anchor-item equating across examination forms (mean-mean linking)."""
    if is_english_assessment(target_package.test):
        raise ValueError("English assessments are excluded from Rasch equating.")
    target_subj = (target_package.subject or target_package.test.subject or "uzbek").strip().lower()
    src_subj = (source_calibration.subject or source_calibration.package.subject or "").strip().lower()
    if target_subj != src_subj:
        raise ValueError(f"Cannot equate across unrelated subjects ('{target_subj}' vs '{src_subj}').")
    if (
        source_calibration.approved_at is None
        or source_calibration.synthetic
        or source_calibration.status != RashCalibration.Status.APPROVED
    ):
        raise ValueError("Equating requires an active approved non-synthetic source calibration.")
    target_model = resolve_scoring_policy(target_package)["model_type"]
    if target_model != source_calibration.model_type:
        raise ValueError("Equating requires identical Rasch model families on both forms.")
    if target_model != MODEL_RASCH_1PL:
        raise ValueError("Anchor mean-mean equating currently supports dichotomous 1PL models only.")
    if not isinstance(evidence, str) or len(evidence.strip()) < 12:
        raise ValueError("Equating requires documented linking evidence (at least 12 characters).")
    if not isinstance(anchor_map, dict) or len(anchor_map) < min_anchors:
        raise ValueError(f"Cross-form equating requires at least {min_anchors} anchor items.")

    src_diffs = source_calibration.difficulties or {}
    pairs: list[tuple[str, str, Decimal, Decimal]] = []
    for target_lb, src_lb in anchor_map.items():
        if target_lb not in target_difficulties or src_lb not in src_diffs:
            raise ValueError(f"Anchor mapping ({target_lb} -> {src_lb}) missing from calibration parameters.")
        b_tgt = calibration_number(target_difficulties[target_lb], minimum=-20, maximum=20)
        b_src = calibration_number(src_diffs[src_lb], minimum=-20, maximum=20)
        pairs.append((target_lb, src_lb, b_tgt, b_src))

    shift = sum((b_tgt - b_src for _, _, b_tgt, b_src in pairs), Decimal("0")) / Decimal(len(pairs))
    anchor_drift: dict[str, dict[str, str]] = {}
    drifts_sq = 0.0
    max_observed = Decimal("0")
    for target_lb, src_lb, b_tgt, b_src in pairs:
        drift = (b_tgt - shift) - b_src
        abs_drift = abs(drift)
        if abs_drift > max_observed:
            max_observed = abs_drift
        drifts_sq += float(drift) ** 2
        anchor_drift[target_lb] = {
            "source_label": src_lb,
            "source_difficulty": str(b_src),
            "target_equated": str((b_tgt - shift).quantize(Decimal("0.0001"))),
            "drift": str(drift.quantize(Decimal("0.0001"))),
        }

    if max_observed > max_anchor_drift:
        raise ValueError(
            f"Anchor item drift {max_observed:.4f} exceeds maximum linking tolerance {max_anchor_drift}."
        )

    equated = {
        lb: str((calibration_number(val, minimum=-20, maximum=20) - shift).quantize(Decimal("0.0001")))
        for lb, val in target_difficulties.items()
    }
    return {
        "subject": target_subj,
        "source_calibration_id": source_calibration.pk,
        "source_version": source_calibration.version,
        "anchor_count": len(pairs),
        "linking_constant": str(shift.quantize(Decimal("0.0001"))),
        "max_drift": str(max_observed.quantize(Decimal("0.0001"))),
        "rmse": round(math.sqrt(drifts_sq / len(pairs)), 4),
        "anchor_drift": anchor_drift,
        "equated_difficulties": equated,
        "evidence": evidence.strip(),
    }


def build_eligible_cohort(
    package_id: int,
    *,
    hmac_secret: bytes | None = None,
    limit: int = 10000,
) -> tuple[list[dict], dict[str, int]]:
    """Build pseudonymized first-attempt cohort rows and explicit exclusion statistics.

    Excludes previews, voided attempts, voided/soft-deleted results, revision practice runs,
    trial-part attempts, incomplete/pending-grading attempts, ungraded items, flagged unreleased items,
    incompatible partial-credit rows under dichotomous 1PL, and duplicate learner retakes.
    """
    package = RashExamPackage.objects.select_related("test").get(pk=package_id)
    if is_english_assessment(package.test):
        raise ValueError("English assessments are excluded from Rasch cohort estimation.")

    pcm = resolve_scoring_policy(package)["model_type"] == MODEL_RASCH_PCM_1PL
    all_obj = list(objective_questions(package).order_by("position", "pk"))
    q_list = [q for q in all_obj if not q.needs_review]
    unreleased_count = len(all_obj) - len(q_list)
    pc_items = set(detect_partial_credit_items(package, questions=q_list)) if (not pcm and q_list) else set()
    labels_by_qid = {q.pk: question_rash_label(q) for q in q_list}
    ordered_labels = [labels_by_qid[q.pk] for q in q_list]

    exclusion_stats = {
        "preview": 0,
        "voided": 0,
        "practice_mode": 0,
        "revision_practice": 0,
        "trial_part": 0,
        "voided_result": 0,
        "pending_grading": 0,
        "incomplete": 0,
        "ungraded_item": 0,
        "incompatible_partial_credit": 0,
        "duplicate_retake": 0,
        "unreleased_items": unreleased_count,
        "eligible": 0,
    }
    results_by_attempt = dict(
        Result.all_objects.filter(test_id=package.test_id, attempt_id__isnull=False).values_list(
            "attempt_id", "grading_status"
        )
    )

    candidate_attempts: list[TestAttempt] = []
    attempts = TestAttempt.objects.filter(test_id=package.test_id).order_by(
        "student_id", "started_at", "completed_at", "pk"
    )
    for att in attempts.iterator(chunk_size=1000):
        if att.is_preview:
            exclusion_stats["preview"] += 1
            continue
        if att.voided_at is not None:
            exclusion_stats["voided"] += 1
            continue
        if att.mode == TestAttempt.Mode.PRACTICE:
            exclusion_stats["practice_mode"] += 1
            continue
        if (att.access_source or "") == "revision":
            exclusion_stats["revision_practice"] += 1
            continue
        if att.trial_part_id is not None:
            exclusion_stats["trial_part"] += 1
            continue
        res_status = results_by_attempt.get(att.pk)
        if res_status == "voided":
            exclusion_stats["voided_result"] += 1
            continue
        if att.status == TestAttempt.Status.PENDING_GRADING or res_status == "pending_grading":
            exclusion_stats["pending_grading"] += 1
            continue
        if att.status not in (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT) or res_status is None:
            exclusion_stats["incomplete"] += 1
            continue
        if pcm and set(att.rash_objective_categories) != set(ordered_labels):
            exclusion_stats["incomplete"] += 1
            continue
        if not pcm and pc_items:
            exclusion_stats["incompatible_partial_credit"] += 1
            continue
        candidate_attempts.append(att)

    outcomes: dict[int, dict[str, bool]] = {}
    ungraded_aids: set[int] = set()
    if candidate_attempts and labels_by_qid and not pcm:
        for aid, qid, ok in StudentAnswer.objects.filter(
            attempt_id__in=[a.pk for a in candidate_attempts],
            question_id__in=labels_by_qid,
        ).values_list("attempt_id", "question_id", "is_correct").iterator(chunk_size=1000):
            if ok is None:
                ungraded_aids.add(aid)
            else:
                outcomes.setdefault(aid, {})[labels_by_qid[qid]] = ok is True

    first_attempts: dict[int, int] = {}
    pcm_rows = {}
    for att in candidate_attempts:
        if att.pk in ungraded_aids:
            exclusion_stats["ungraded_item"] += 1
            continue
        if att.student_id in first_attempts:
            exclusion_stats["duplicate_retake"] += 1
            continue
        if len(first_attempts) >= limit:
            continue
        first_attempts[att.student_id] = att.pk
        if pcm:
            pcm_rows[att.pk] = {label: item[0] for label, item in att.rash_objective_categories.items()}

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
                "items": pcm_rows[attempt_id] if pcm else {lb: outcomes.get(attempt_id, {}).get(lb, False) for lb in ordered_labels},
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
    return {
        **parse_calibration_parameters(data, package),
        "version": version,
        "status": RashCalibration.Status.DRAFT,
        "dataset_digest": hashlib.sha256(raw).hexdigest(),
        "reference": reference.strip(),
        "mean": mean,
        "standard_deviation": sd,
        "synthetic": synthetic,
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
    if payload.get("model_type", MODEL_RASCH_1PL) != resolve_scoring_policy(package)["model_type"]:
        raise ValueError("Calibration model must match the assessment scoring policy.")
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
    if calibration.model_type != resolve_scoring_policy(calibration.package)["model_type"]:
        raise ValueError("Calibration model must match the assessment scoring policy.")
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
            for superseded_id in superseded_ids:
                AdministrativeAuditEvent.objects.create(
                    actor_id=actor.pk,
                    subject_id=superseded_id,
                    action="rash.calibration_superseded",
                    reason=reason.strip(),
                    details={
                        "superseded_by_calibration_id": calibration.pk,
                        "superseded_by_version": calibration.version,
                        "package_id": calibration.package_id,
                    },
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
