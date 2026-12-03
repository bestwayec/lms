"""Owner and assignment-scoped endpoints for externally graded RASH essays."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent
from apps.tests.models import ExamWrittenBridge, RashExternalEssayScore, TestAttempt
from apps.tests.rash_policy import assigned_essay_reviewer, essay_score, package_for
from apps.tests.rash_results import update_rash_result

Status = RashExternalEssayScore.Status


def _public_state(record, *, can_review, has_online, grading_state=None):
    return {
        "status": record.status if record else "missing",
        "claim": format(record.claim, ".1f") if record and record.claim is not None else None,
        "verified_score": format(record.verified_score, ".1f") if record and record.verified_score is not None else None,
        "comment": record.comment if record else "",
        "revision": record.revision if record else 0,
        "can_review": can_review,
        "has_online": has_online,
        "grading_state": grading_state or "calibration_pending",
    }


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def external_essay_view(request, attempt_id):
    attempts = TestAttempt.objects.filter(
        is_preview=False, voided_at__isnull=True, test__rash_package__mode="full",
        status__in=(TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT, TestAttempt.Status.PENDING_GRADING),
    )
    if request.method == "POST":
        attempts = attempts.select_for_update(of=("self",))
    attempt = get_object_or_404(attempts, pk=attempt_id)
    package = package_for(attempt.test)
    if not package.is_released or not request.user.is_active:
        return Response(status=404)

    assigned = assigned_essay_reviewer(attempt)
    is_student = attempt.student_id == request.user.pk
    can_review = not is_student and (is_platform_admin(request.user) or bool(assigned and assigned.pk == request.user.pk))
    if not is_student and not can_review:
        return Response(status=404)

    record = RashExternalEssayScore.objects.filter(attempt=attempt).first()
    has_online = ExamWrittenBridge.objects.filter(attempt=attempt, essay_submission__isnull=False).exists()
    if request.method == "GET":
        result = getattr(attempt, "result", None)
        latest = result.rash_revisions.first() if result else None
        return Response(_public_state(record, can_review=can_review, has_online=has_online,
                                      grading_state=latest.state if latest else None))
    if has_online:
        return Response({"code": "rash_online_essay_exists"}, status=409)

    action = request.data.get("action")
    revision = request.data.get("revision")
    expected = record.revision if record else 0
    if type(revision) is not int or revision != expected:
        return Response({"code": "rash_stale_review"}, status=409)
    reason = request.data.get("reason", "")
    if not isinstance(reason, str) or len(reason.strip()) > 500:
        return Response({"code": "rash_invalid_reason"}, status=400)
    reason = reason.strip()

    try:
        score = essay_score(request.data.get("score")) if action in ("claim", "approve") else None
    except ValueError:
        return Response({"code": "rash_invalid_essay_score"}, status=400)
    if action == "claim" and is_student and (not record or record.status != Status.APPROVED):
        values = {"claim": score, "status": Status.PENDING, "verified_score": None, "reviewer": None, "comment": ""}
    elif action in ("approve", "reject") and can_review and len(reason) >= 10:
        if action == "reject" and not record:
            return Response({"code": "rash_missing_claim"}, status=409)
        values = {
            "verified_score": score, "status": Status.APPROVED if action == "approve" else Status.REJECTED,
            "reviewer": request.user, "comment": reason,
        }
    else:
        return Response(status=403)

    before = _public_state(record, can_review=False, has_online=False)
    record, _ = RashExternalEssayScore.objects.update_or_create(
        attempt=attempt, defaults={**values, "revision": expected + 1},
    )
    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk, subject_id=attempt.pk, action=f"rash.essay_{action}", reason=reason,
        details={"old_status": before["status"], "old_score": before["verified_score"],
                 "new_status": record.status, "new_score": str(record.verified_score) if record.verified_score is not None else None,
                 "revision": record.revision},
    )
    latest = update_rash_result(attempt.pk)
    return Response(_public_state(record, can_review=can_review, has_online=False,
                                  grading_state=latest.state if latest else None))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def group_summary_view(request, assignment_id):
    from apps.courses.models import Homework
    from apps.notifications.rash_cards import enqueue_group_summary

    if request.user.role != "teacher" or not Homework.objects.filter(
        pk=assignment_id, group__teacher=request.user,
    ).exists():
        return Response(status=404)
    try:
        queued = enqueue_group_summary(assignment_id, request.user)
    except ValueError:
        return Response({"code": "rash_group_summary_unavailable"}, status=409)
    return Response({"queued": queued is not None}, status=202)
