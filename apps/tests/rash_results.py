"""Persist one authoritative, revisioned RASH assessment beside the raw result."""

import logging
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction

from apps.essays.models import EssaySubmission
from apps.results.models import Result
from apps.tests.models import ExamWrittenBridge, RashCalibration, RashExternalEssayScore, RashResultRevision, StudentAnswer, TestAttempt
from apps.tests.rash_calibration import objective_questions
from apps.tests.rash_policy import LEVELS, RUBRIC_VERSION, essay_score, estimate_ability, package_for, standardized_essay_score

logger = logging.getLogger(__name__)
POLICY_VERSION = "grandec-rash-t-mock-v1"
State = RashResultRevision.State
ROUNDING = Decimal("0.01")


def scale_mock_result(responses, calibration, essay_assessments):
    """Evaluate a fixed-item response vector and independently converted essay grades."""
    theta = estimate_ability(responses, calibration.difficulties)
    if theta is None or set(responses) != set(calibration.difficulties) or None in responses.values():
        raise ValueError("The approved calibration does not match this response vector.")
    objective = Decimal("50") + Decimal("10") * (Decimal(str(theta)) - calibration.mean) / calibration.standard_deviation
    if not 0 <= objective <= 100:
        raise ValueError("The standardized objective result is outside the current reporting range.")
    if not essay_assessments:
        raise ValueError("A verified essay score is required.")
    essay = sum(standardized_essay_score(score) for score in essay_assessments) / len(essay_assessments)
    final = (objective + essay) / 2
    level = next((level for minimum, level in LEVELS if final >= minimum), "")
    return {
        "objective_standardized": objective.quantize(ROUNDING, rounding=ROUND_HALF_UP),
        "essay_standardized": essay.quantize(ROUNDING, rounding=ROUND_HALF_UP),
        "score": final.quantize(ROUNDING, rounding=ROUND_HALF_UP), "level": level,
    }


def _verified_essay(attempt):
    bridge = ExamWrittenBridge.objects.filter(attempt=attempt, essay_submission__isnull=False).select_related(
        "essay_submission", "essay_submission__teacher_review",
    ).first()
    if bridge:
        submission = bridge.essay_submission
        review = getattr(submission, "teacher_review", None)
        if submission.status == EssaySubmission.Status.TEACHER_REVIEWED and review and bridge.rubric_version == RUBRIC_VERSION:
            return State.PENDING_CALIBRATION, essay_score(review.final_score), submission.raw_result.get("rash_review_revision")
        return State.PENDING_ESSAY, None, None
    external = RashExternalEssayScore.objects.filter(attempt=attempt).first()
    if external and external.status == RashExternalEssayScore.Status.APPROVED:
        return State.PENDING_CALIBRATION, essay_score(external.verified_score), external.revision
    if external and external.status == RashExternalEssayScore.Status.REJECTED:
        return State.REJECTED_ESSAY, None, external.revision
    return State.PENDING_ESSAY, None, external.revision if external else None


@transaction.atomic
def update_rash_result(attempt_id):
    attempt = TestAttempt.objects.select_for_update(of=("self",)).select_related("test").get(pk=attempt_id)
    package = package_for(attempt.test)
    if not package or not package.is_released or attempt.is_preview or attempt.voided_at:
        return None
    result = Result.objects.filter(attempt=attempt).first()
    if result is None:
        return None
    previous = result.rash_revisions.first()
    values = {
        "policy_version": POLICY_VERSION, "state": State.PRACTICE, "objective_raw": result.correct_answers,
        "calibration_id": None, "essay_raw": None, "essay_revision": None, "score": None, "level": "",
        "objective_standardized": None, "essay_standardized": None,
    }
    if package.mode == package.Mode.FULL:
        values["state"], values["essay_raw"], values["essay_revision"] = _verified_essay(attempt)
        pinned = result.rash_revisions.filter(calibration__isnull=False).select_related("calibration").first()
        calibration = pinned.calibration if pinned else RashCalibration.objects.filter(
            package=package, approved_at__isnull=False, synthetic=False,
        ).order_by("-approved_at", "-pk").first()
        if calibration and values["essay_raw"] is not None:
            values["calibration_id"] = calibration.pk
            answers = dict(StudentAnswer.objects.filter(attempt=attempt).values_list("question_id", "is_correct"))
            responses = {q.config["rash_label"]: answers.get(q.pk) is True for q in objective_questions(package)}
            try:
                values.update(scale_mock_result(responses, calibration, [values["essay_raw"]]))
                values["state"] = State.FINAL
            except ValueError:
                logger.warning("RASH scale needs review for attempt %s with calibration %s.", attempt.pk, calibration.pk)
                values["state"] = State.INVALID_SCALE
    if previous and all(getattr(previous, key) == value for key, value in values.items()):
        return previous
    revision = RashResultRevision.objects.create(result=result, number=previous.number + 1 if previous else 1, **values)
    from apps.notifications.rash_cards import enqueue_rash_result

    enqueue_rash_result(attempt, revision)
    if revision.state == State.FINAL and revision.level and settings.RASH_MOCK_CERTIFICATES_ENABLED:
        from apps.results.tasks import generate_certificate_task

        transaction.on_commit(lambda: generate_certificate_task.delay(result.pk), robust=True)
    return revision


def assessment_payload(revision):
    if revision is None:
        return None
    return {
        "state": revision.state, "revision": revision.number, "policy_version": revision.policy_version,
        "objective_raw": revision.objective_raw,
        "essay_raw": str(revision.essay_raw) if revision.essay_raw is not None else None,
        "objective_standardized": str(revision.objective_standardized) if revision.objective_standardized is not None else None,
        "essay_standardized": str(revision.essay_standardized) if revision.essay_standardized is not None else None,
        "score": str(revision.score) if revision.score is not None else None, "level": revision.level,
    }
