"""Persist one authoritative, revisioned RASH assessment beside the raw result."""

from collections import Counter
import hashlib
import json
import logging
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from apps.accounts.models import AdministrativeAuditEvent
from apps.essays.models import EssayReviewerAssessment, EssaySubmission
from apps.results.models import Certificate, RashCertificateHistory, Result
from apps.tests.models import ExamWrittenBridge, RashCalibration, RashExamPackage, RashExternalEssayScore, RashResultRevision, StudentAnswer, TestAttempt
from apps.tests.rash_architecture import is_english_assessment
from apps.tests.rash_calibration import objective_questions, question_rash_label
from apps.tests.rasch_core import (
    MODEL_RASCH_1PL,
    MODEL_RASCH_PCM_1PL,
    SCORING_TIER_CALIBRATED_MOCK,
    SCORING_TIER_CALIBRATED_PCM,
    SCORING_TIER_RAW,
    SCORING_TIER_UNCALIBRATED_RASCH,
    estimate_pcm_ability,
    pcm_person_fit_and_se,
    person_fit_and_se,
    resolve_scoring_state,
    transform_ability_to_scale,
)
from apps.tests.rash_policy import (
    POLICY_VERSION,
    RUBRIC_VERSION,
    essay_score,
    estimate_ability,
    package_for,
    resolve_scoring_policy,
    standardized_essay_score,
)
from apps.tests.rash_subjects import requires_written_essay

logger = logging.getLogger(__name__)
State = RashResultRevision.State
ROUNDING = Decimal("0.01")


def scale_mock_result(
    responses,
    calibration,
    essay_assessments,
    *,
    policy=None,
    requires_essay=True,
    include_psychometrics=False,
):
    """Evaluate a fixed-item response vector and optional essay grades."""
    from apps.tests.rash_policy import ALLOWED_ROUNDING_MODES

    resolved = policy if isinstance(policy, dict) and "levels" in policy else resolve_scoring_policy(None)
    model = getattr(calibration, "model_type", MODEL_RASCH_1PL)
    if model != resolved.get("model_type", MODEL_RASCH_1PL) or set(responses) != set(calibration.difficulties) or None in responses.values():
        raise ValueError("The approved calibration does not match this response vector.")
    pcm = model == MODEL_RASCH_PCM_1PL
    theta = estimate_pcm_ability(responses, calibration.difficulties) if pcm else estimate_ability(responses, calibration.difficulties)
    if theta is None:
        raise ValueError("The approved calibration does not match this response vector.")
    objective = transform_ability_to_scale(
        theta,
        calibration.mean,
        calibration.standard_deviation,
        scale_mean=resolved.get("scale_mean", Decimal("50")),
        scale_sd=resolved.get("scale_sd", Decimal("10")),
        scale_min=resolved.get("scale_min", Decimal("0")),
        scale_max=resolved.get("scale_max", Decimal("100")),
    )
    quant = Decimal("1").scaleb(-resolved["decimal_places"])
    rounding_mode = resolved.get("rounding_mode") or ALLOWED_ROUNDING_MODES.get(resolved.get("rounding", "ROUND_HALF_UP"), ROUND_HALF_UP)

    if requires_essay:
        if not essay_assessments:
            raise ValueError("A verified essay score is required.")
        essay = sum(standardized_essay_score(score) for score in essay_assessments) / len(essay_assessments)
        final = (objective + essay) / 2
        essay_std = essay.quantize(quant, rounding=rounding_mode)
    else:
        essay_std = None
        final = objective

    level = next((level for minimum, level in resolved["levels"] if final >= minimum), "")
    payload = {
        "objective_standardized": objective.quantize(quant, rounding=rounding_mode),
        "essay_standardized": essay_std,
        "score": final.quantize(quant, rounding=rounding_mode),
        "level": level,
    }
    if include_psychometrics:
        se_val = (
            pcm_person_fit_and_se(theta, responses, calibration.difficulties)["se"]
            if pcm
            else person_fit_and_se(theta, responses, calibration.difficulties)["se"]
        )
        payload["theta"] = Decimal(f"{theta:.4f}")
        payload["person_se"] = Decimal(f"{se_val:.4f}")
    return payload


def _verified_essay(attempt):
    """Return (state, display_essay_raw, essay_revision, reviewer_scores_list)."""
    bridge = ExamWrittenBridge.objects.filter(attempt=attempt, essay_submission__isnull=False).select_related(
        "essay_submission", "essay_submission__teacher_review",
    ).first()
    if bridge:
        submission = bridge.essay_submission
        review = getattr(submission, "teacher_review", None)
        if submission.status == EssaySubmission.Status.TEACHER_REVIEWED and review and bridge.rubric_version == RUBRIC_VERSION:
            multi = list(
                EssayReviewerAssessment.objects.filter(
                    submission=submission, rubric_version=RUBRIC_VERSION,
                ).values_list("final_score", flat=True)
            )
            scores = [essay_score(s) for s in multi] if multi else [essay_score(review.final_score)]
            avg_raw = (sum(scores) / len(scores)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            return State.PENDING_CALIBRATION, avg_raw, submission.raw_result.get("rash_review_revision"), scores
        return State.PENDING_ESSAY, None, None, []
    external = RashExternalEssayScore.objects.filter(attempt=attempt).first()
    if external and external.status == RashExternalEssayScore.Status.APPROVED:
        verified = essay_score(external.verified_score)
        return State.PENDING_CALIBRATION, verified, external.revision, [verified]
    if external and external.status == RashExternalEssayScore.Status.REJECTED:
        return State.REJECTED_ESSAY, None, external.revision, []
    return State.PENDING_ESSAY, None, external.revision if external else None, []


@transaction.atomic
def update_rash_result(attempt_id, *, calibration_override=None):
    attempt = TestAttempt.objects.select_for_update(of=("self",)).select_related("test", "test__rash_package").get(pk=attempt_id)
    if is_english_assessment(attempt.test):
        return None
    package = package_for(attempt.test)
    if not package or not package.is_released or attempt.is_preview or attempt.voided_at:
        return None
    # A study-mode run shows every explanation up front, so it can never produce
    # an official calibrated score or a certificate.
    if attempt.mode == TestAttempt.Mode.PRACTICE:
        return None
    result = Result.objects.filter(attempt=attempt).first()
    if result is None:
        return None
    policy = resolve_scoring_policy(package, snapshot=attempt.media_state.get("rash_scoring_policy"))
    pcm = policy["model_type"] == MODEL_RASCH_PCM_1PL
    categories = attempt.rash_objective_categories if pcm else {}
    previous = result.rash_revisions.first()
    requires_essay = requires_written_essay(attempt.test.subject, package.mode)
    values = {
        "policy_version": policy["policy_version"],
        "state": State.PRACTICE,
        "objective_raw": result.correct_answers,
        "objective_steps": [sum(x[0] for x in categories.values()), sum(x[1] for x in categories.values())] if categories else [],
        "calibration_id": None,
        "essay_raw": None,
        "essay_revision": None,
        "score": None,
        "level": "",
        "objective_standardized": None,
        "essay_standardized": None,
        "scoring_tier": SCORING_TIER_UNCALIBRATED_RASCH if (pcm or package.mode == package.Mode.FULL) else SCORING_TIER_RAW,
        "theta": None,
        "person_se": None,
        "official_national_equivalence": False,
    }
    if package.mode == package.Mode.FULL:
        if requires_essay:
            state, essay_raw, essay_rev, reviewer_scores = _verified_essay(attempt)
            values["state"], values["essay_raw"], values["essay_revision"] = state, essay_raw, essay_rev
        else:
            reviewer_scores = []
            values["state"] = State.PENDING_CALIBRATION
        if calibration_override is not None:
            calibration = calibration_override
        else:
            pinned = result.rash_revisions.filter(calibration__isnull=False).select_related("calibration").first()
            # A replacement approved during an attempt applies only to later starts.
            calibration = pinned.calibration if pinned else RashCalibration.objects.filter(
                Q(status=RashCalibration.Status.APPROVED)
                | Q(status=RashCalibration.Status.SUPERSEDED, superseded_at__gt=attempt.started_at),
                package=package,
                model_type=policy["model_type"],
                approved_at__lte=attempt.started_at,
                synthetic=False,
            ).order_by("-approved_at", "-pk").first()
        if calibration and (not requires_essay or reviewer_scores):
            values["calibration_id"] = calibration.pk
            if pcm:
                responses = categories
            else:
                answers = dict(StudentAnswer.objects.filter(attempt=attempt).values_list("question_id", "is_correct"))
                responses = {question_rash_label(q): answers.get(q.pk) is True for q in objective_questions(package)}
            try:
                values.update(
                    scale_mock_result(
                        responses,
                        calibration,
                        reviewer_scores,
                        policy=policy,
                        requires_essay=requires_essay,
                        include_psychometrics=True,
                    )
                )
                values["state"] = State.FINAL
                values["scoring_tier"] = SCORING_TIER_CALIBRATED_PCM if pcm else SCORING_TIER_CALIBRATED_MOCK
            except ValueError:
                logger.warning("RASH scale needs review for attempt %s with calibration %s.", attempt.pk, calibration.pk)
                values["state"] = State.INVALID_SCALE
    if package.mode == package.Mode.FULL and values["state"] in (
        State.FINAL,
        State.PENDING_CALIBRATION,
        State.INVALID_SCALE,
    ):
        if attempt.status == TestAttempt.Status.PENDING_GRADING:
            attempt.status = TestAttempt.Status.COMPLETED
            attempt.save(update_fields=["status"])
        if result.grading_status == "pending_grading":
            result.grading_status = "graded"
            result.save(update_fields=["grading_status"])
    if previous and all(getattr(previous, key) == value for key, value in values.items()):
        return previous
    revision = RashResultRevision.objects.create(result=result, number=previous.number + 1 if previous else 1, **values)
    from apps.notifications.rash_cards import enqueue_rash_result

    enqueue_rash_result(attempt, revision)
    if revision.state == State.FINAL and revision.level and settings.RASH_MOCK_CERTIFICATES_ENABLED:
        from apps.results.tasks import generate_certificate_task

        transaction.on_commit(lambda: generate_certificate_task.delay(result.pk), robust=True)
    return revision


def preview_calibration_impact(calibration_id: int) -> dict:
    """Simulate score and band changes on completed attempts without mutating any data (batched, no N+1)."""
    calibration = RashCalibration.objects.select_related("package", "package__test").get(pk=calibration_id)
    package = calibration.package
    if is_english_assessment(package.test):
        raise ValueError("English assessments are excluded from Rasch calibration impact.")
    policy = resolve_scoring_policy(package)
    requires_essay = requires_written_essay(package.test.subject, package.mode)
    obj_qs = list(objective_questions(package))
    results = list(
        Result.objects.filter(
            test_id=package.test_id,
            attempt__is_preview=False,
            attempt__voided_at__isnull=True,
            attempt__trial_part_id__isnull=True,
        )
        .exclude(attempt__access_source="revision")
        .exclude(attempt__mode=TestAttempt.Mode.PRACTICE)
        .select_related("attempt")
        .prefetch_related("rash_revisions")
        .order_by("pk")
    )
    attempt_ids = [r.attempt_id for r in results if r.attempt_id]

    answers_by_attempt: dict[int, dict[int, bool | None]] = {}
    if attempt_ids:
        for aid, qid, ok in StudentAnswer.objects.filter(attempt_id__in=attempt_ids).values_list(
            "attempt_id", "question_id", "is_correct",
        ):
            answers_by_attempt.setdefault(aid, {})[qid] = ok

    bridges_by_attempt = {}
    multi_by_sub: dict[int, list[Decimal]] = {}
    ext_by_attempt = {}
    if requires_essay and attempt_ids:
        bridges_by_attempt = {
            b.attempt_id: b
            for b in ExamWrittenBridge.objects.filter(
                attempt_id__in=attempt_ids, essay_submission__isnull=False,
            ).select_related("essay_submission", "essay_submission__teacher_review")
        }
        sub_ids = [b.essay_submission_id for b in bridges_by_attempt.values() if b.essay_submission_id]
        if sub_ids:
            for sid, score in EssayReviewerAssessment.objects.filter(
                submission_id__in=sub_ids, rubric_version=RUBRIC_VERSION,
            ).values_list("submission_id", "final_score"):
                multi_by_sub.setdefault(sid, []).append(essay_score(score))
        ext_by_attempt = {
            ext.attempt_id: ext
            for ext in RashExternalEssayScore.objects.filter(attempt_id__in=attempt_ids)
        }

    before_bands: Counter[str] = Counter()
    after_bands: Counter[str] = Counter()
    changed_count = 0
    invalid_scale_count = 0
    pending_essay_count = 0
    samples = []
    digest_rows: list[tuple[int, str | None, str | None, str, str]] = []

    for res in results:
        revs = list(res.rash_revisions.all())
        prev = revs[0] if revs else None
        before_level = prev.level if prev else ""
        before_score = str(prev.score) if prev and prev.score is not None else None
        before_bands[before_level or "none"] += 1

        reviewer_scores: list[Decimal] = []
        if requires_essay:
            bridge = bridges_by_attempt.get(res.attempt_id)
            if bridge:
                sub = bridge.essay_submission
                rev = getattr(sub, "teacher_review", None)
                if sub.status == EssaySubmission.Status.TEACHER_REVIEWED and rev and bridge.rubric_version == RUBRIC_VERSION:
                    reviewer_scores = multi_by_sub.get(sub.pk) or [essay_score(rev.final_score)]
            else:
                ext = ext_by_attempt.get(res.attempt_id)
                if ext and ext.status == RashExternalEssayScore.Status.APPROVED:
                    reviewer_scores = [essay_score(ext.verified_score)]

            if not reviewer_scores:
                pending_essay_count += 1
                after_bands["pending_essay"] += 1
                digest_rows.append((res.pk, before_score, "pending_essay", before_level, ""))
                continue
        answers = answers_by_attempt.get(res.attempt_id, {})
        responses = {question_rash_label(q): answers.get(q.pk) is True for q in obj_qs}
        try:
            snapshot = res.attempt.media_state.get("rash_scoring_policy") if res.attempt_id else None
            attempt_policy = resolve_scoring_policy(package, snapshot=snapshot) if snapshot else policy
            if attempt_policy["model_type"] == MODEL_RASCH_PCM_1PL:
                responses = res.attempt.rash_objective_categories if res.attempt_id else {}
            outcome = scale_mock_result(
                responses,
                calibration,
                reviewer_scores,
                policy=attempt_policy,
                requires_essay=requires_essay,
            )
            after_level = outcome["level"]
            after_score = str(outcome["score"])
            after_bands[after_level or "none"] += 1
            if after_level != before_level or after_score != before_score:
                changed_count += 1
            digest_rows.append((res.pk, before_score, after_score, before_level, after_level))
            if len(samples) < 25:
                samples.append({
                    "result_id": res.pk,
                    "attempt_id": res.attempt_id,
                    "before_score": before_score,
                    "after_score": after_score,
                    "before_level": before_level,
                    "after_level": after_level,
                })
        except ValueError:
            invalid_scale_count += 1
            after_bands["invalid_scale"] += 1
            digest_rows.append((res.pk, before_score, "invalid_scale", before_level, ""))

    impact_digest = hashlib.sha256(
        json.dumps(
            {
                "calibration_id": calibration.pk,
                "dataset_digest": calibration.dataset_digest,
                "rows": digest_rows,
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    return {
        "calibration_id": calibration.pk,
        "version": calibration.version,
        "synthetic": calibration.synthetic,
        "requires_essay": requires_essay,
        "eligible_results": len(results),
        "changed_count": changed_count,
        "pending_essay_count": pending_essay_count,
        "invalid_scale_count": invalid_scale_count,
        "before_band_distribution": dict(before_bands),
        "after_band_distribution": dict(after_bands),
        "impact_digest": impact_digest,
        "samples": samples,
    }


@transaction.atomic
def recalculate_package_results(
    package_id: int,
    actor,
    reason: str,
    *,
    calibration_id: int | None = None,
    dry_run: bool = True,
    precomputed_impact: dict | None = None,
) -> dict:
    """Authorized recalculation of completed RASH attempts with explicit review & audit."""
    if not (actor.is_active and actor.is_superuser and 10 <= len(reason.strip()) <= 500):
        raise ValueError("Active superuser and an audit reason (10–500 chars) are required.")
    package = RashExamPackage.objects.select_for_update().select_related("test").get(pk=package_id)
    if is_english_assessment(package.test):
        raise ValueError("English assessments cannot be recalculated via Rasch.")
    if calibration_id is not None:
        calibration = (
            RashCalibration.objects.filter(
                pk=calibration_id,
                package=package,
                approved_at__isnull=False,
                synthetic=False,
            )
            .exclude(status__in=(RashCalibration.Status.REJECTED, RashCalibration.Status.SUPERSEDED))
            .first()
        )
    else:
        calibration = (
            RashCalibration.objects.filter(
                package=package,
                approved_at__isnull=False,
                synthetic=False,
            )
            .exclude(status__in=(RashCalibration.Status.REJECTED, RashCalibration.Status.SUPERSEDED))
            .order_by("-approved_at", "-pk")
            .first()
        )
    if calibration is None:
        raise ValueError("An approved non-synthetic calibration is required before recalculation.")
    if calibration.model_type != resolve_scoring_policy(package)["model_type"]:
        raise ValueError("Calibration model must match the assessment scoring policy.")

    impact = precomputed_impact if precomputed_impact is not None else preview_calibration_impact(calibration.pk)
    if dry_run:
        return {"dry_run": True, "recalculated": 0, **impact}

    results = list(
        Result.objects.filter(
            test_id=package.test_id,
            attempt__is_preview=False,
            attempt__voided_at__isnull=True,
            attempt__trial_part_id__isnull=True,
        )
        .exclude(attempt__access_source="revision")
        .exclude(attempt__mode=TestAttempt.Mode.PRACTICE)
        .order_by("pk")
    )
    certs_by_result = {
        c.result_id: c
        for c in Certificate.objects.filter(
            result_id__in=[r.pk for r in results],
            rash_revision__isnull=False,
        )
    }
    recalculated = 0
    notifications_enqueued = 0
    certificates_superseded = 0
    changed_results: list[dict] = []
    recalc_attempt_ids: list[int] = []
    recalc_student_ids: set[int] = set()
    for res in results:
        prev = res.rash_revisions.first()
        updated = update_rash_result(res.attempt_id, calibration_override=calibration)
        if res.attempt_id:
            recalc_attempt_ids.append(res.attempt_id)
        recalc_student_ids.add(res.student_id)
        if updated and (prev is None or updated.pk != prev.pk):
            recalculated += 1
            notifications_enqueued += 1
            changed_results.append({
                "result_id": res.pk,
                "attempt_id": res.attempt_id,
                "student_id": res.student_id,
                "previous_revision": prev.number if prev else None,
                "new_revision": updated.number,
                "previous_calibration_id": prev.calibration_id if prev else None,
                "new_calibration_id": updated.calibration_id,
                "before_score": str(prev.score) if prev and prev.score is not None else None,
                "after_score": str(updated.score) if updated.score is not None else None,
                "before_level": prev.level if prev else "",
                "after_level": updated.level,
            })
            cert = certs_by_result.get(res.pk)
            if cert and cert.rash_revision_id != updated.pk:
                _, hist_created = RashCertificateHistory.objects.get_or_create(
                    certificate_number=cert.certificate_number,
                    defaults={"revision_id": cert.rash_revision_id},
                )
                if hist_created:
                    certificates_superseded += 1

    from apps.tests.reconciliation import reconcile_academic_change

    reconcile = reconcile_academic_change(
        attempt_ids=recalc_attempt_ids,
        test_ids=[package.test_id],
        student_ids=recalc_student_ids,
        actor=actor,
        reason=reason,
    )

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=package.pk,
        action="rash.results_recalculated",
        reason=reason.strip(),
        details={
            "calibration_id": calibration.pk,
            "calibration_version": calibration.version,
            "impact_digest": impact.get("impact_digest"),
            "recalculated": recalculated,
            "changed_results_count": len(changed_results),
            "changed_results": changed_results[:100],
            "certificates_superseded": certificates_superseded,
            "notifications_enqueued": notifications_enqueued,
            "reconcile": reconcile,
        },
    )
    return {
        "dry_run": False,
        "recalculated": recalculated,
        "changed_results_count": len(changed_results),
        "changed_results": changed_results,
        "certificates_superseded": certificates_superseded,
        "notifications_enqueued": notifications_enqueued,
        "reconcile": reconcile,
        **impact,
    }


def assessment_payload(revision):
    if revision is None:
        return None
    return {
        "state": revision.state,
        "revision": revision.number,
        "policy_version": revision.policy_version,
        "scoring_tier": revision.scoring_tier,
        "scoring_state": resolve_scoring_state(
            scoring_tier=revision.scoring_tier,
            official_national_equivalence=bool(revision.official_national_equivalence),
        ),
        "official_national_equivalence": bool(revision.official_national_equivalence),
        "objective_raw": revision.objective_raw,
        "objective_steps": revision.objective_steps,
        "model_type": revision.calibration.model_type if revision.calibration_id else (
            MODEL_RASCH_PCM_1PL if revision.objective_steps else MODEL_RASCH_1PL
        ),
        "essay_raw": str(revision.essay_raw) if revision.essay_raw is not None else None,
        "objective_standardized": str(revision.objective_standardized) if revision.objective_standardized is not None else None,
        "essay_standardized": str(revision.essay_standardized) if revision.essay_standardized is not None else None,
        "score": str(revision.score) if revision.score is not None else None,
        "level": revision.level,
        "theta": str(revision.theta) if revision.theta is not None else None,
        "person_se": str(revision.person_se) if revision.person_se is not None else None,
        "calibration_version": revision.calibration.version if revision.calibration_id else None,
        "created_at": revision.created_at.isoformat() if revision.created_at else None,
    }
