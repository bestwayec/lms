"""Owner and assignment-scoped endpoints for externally graded RASH essays."""

import os
import uuid

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.text import get_valid_filename
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent
from apps.core.private_files import private_file_response
from apps.tests.models import ExamWrittenBridge, RashExternalEssayScore, TestAttempt
from apps.tests.rash_policy import (
    EXCEPTIONAL_ESSAY_DECISIONS,
    assigned_essay_reviewer,
    essay_score,
    package_for,
)
from apps.tests.rash_results import update_rash_result

Status = RashExternalEssayScore.Status
ALLOWED_EVIDENCE_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
MAX_EVIDENCE_BYTES = 8 * 1024 * 1024


def _external_history(attempt_id: int) -> list[dict]:
    return [
        {
            "id": ev.pk,
            "actor_id": ev.actor_id,
            "action": ev.action,
            "reason": ev.reason,
            "details": ev.details,
            "created_at": ev.created_at.isoformat(),
        }
        for ev in AdministrativeAuditEvent.objects.filter(
            subject_id=attempt_id,
            action__in=("rash.essay_claim", "rash.essay_approve", "rash.essay_reject", "rash.essay_evidence"),
        ).order_by("-created_at", "-pk")[:25]
    ]


def _public_state(record, *, attempt_id=None, can_review, has_online, grading_state=None, include_history=False):
    has_evidence = bool(record and record.evidence_file and getattr(record.evidence_file, "name", ""))
    payload = {
        "status": record.status if record else "missing",
        "claim": format(record.claim, ".1f") if record and record.claim is not None else None,
        "verified_score": format(record.verified_score, ".1f") if record and record.verified_score is not None else None,
        "comment": record.comment if record else "",
        "exceptional_decision": record.exceptional_decision if record else "",
        "has_evidence": has_evidence,
        "evidence_url": f"/api/tests/attempts/{attempt_id}/rash-external-essay/evidence/" if (has_evidence and attempt_id) else None,
        "revision": record.revision if record else 0,
        "can_review": can_review,
        "has_online": has_online,
        "grading_state": grading_state or "calibration_pending",
    }
    if include_history and attempt_id is not None:
        payload["history"] = _external_history(attempt_id)
    return payload


def _resolve_external_attempt(request, attempt_id, *, lock=False):
    attempts = TestAttempt.objects.filter(
        is_preview=False, voided_at__isnull=True, test__rash_package__mode="full",
        status__in=(TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT, TestAttempt.Status.PENDING_GRADING),
    ).select_related("test", "test__rash_package")
    if lock:
        attempts = attempts.select_for_update(of=("self",))
    attempt = get_object_or_404(attempts, pk=attempt_id)
    package = package_for(attempt.test)
    if not package or not package.is_released or not request.user.is_active:
        return None, False, False
    assigned = assigned_essay_reviewer(attempt)
    is_student = attempt.student_id == request.user.pk
    can_review = not is_student and (is_platform_admin(request.user) or bool(assigned and assigned.pk == request.user.pk))
    if not is_student and not can_review:
        return None, False, False
    return attempt, is_student, can_review


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def external_essay_view(request, attempt_id):
    attempt, is_student, can_review = _resolve_external_attempt(request, attempt_id, lock=request.method == "POST")
    if attempt is None:
        return Response(status=404)

    record = RashExternalEssayScore.objects.filter(attempt=attempt).first()
    has_online = ExamWrittenBridge.objects.filter(attempt=attempt, essay_submission__isnull=False).exists()
    if request.method == "GET":
        result = getattr(attempt, "result", None)
        latest = result.rash_revisions.first() if result else None
        return Response(_public_state(
            record, attempt_id=attempt.pk, can_review=can_review, has_online=has_online,
            grading_state=latest.state if latest else None, include_history=True,
        ))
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

    exceptional = str(request.data.get("exceptional_decision") or "").strip().lower()
    if exceptional not in EXCEPTIONAL_ESSAY_DECISIONS:
        return Response({"code": "rash_invalid_exceptional_decision"}, status=400)

    try:
        score = essay_score(request.data.get("score")) if action in ("claim", "approve") else None
    except ValueError:
        return Response({"code": "rash_invalid_essay_score"}, status=400)
    if action == "claim" and is_student and (not record or record.status != Status.APPROVED):
        values = {
            "claim": score, "status": Status.PENDING, "verified_score": None,
            "reviewer": None, "comment": "", "exceptional_decision": "",
        }
    elif action in ("approve", "reject") and can_review and len(reason) >= 10:
        if action == "reject" and not record:
            return Response({"code": "rash_missing_claim"}, status=409)
        values = {
            "verified_score": score, "status": Status.APPROVED if action == "approve" else Status.REJECTED,
            "reviewer": request.user, "comment": reason, "exceptional_decision": exceptional,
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
                 "exceptional_decision": record.exceptional_decision, "revision": record.revision},
    )
    latest = update_rash_result(attempt.pk)
    return Response(_public_state(
        record, attempt_id=attempt.pk, can_review=can_review, has_online=False,
        grading_state=latest.state if latest else None, include_history=True,
    ))


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser, JSONParser])
@transaction.atomic
def external_essay_evidence_view(request, attempt_id):
    """Upload or privately download supporting evidence for an externally assessed RASH essay."""
    attempt, is_student, can_review = _resolve_external_attempt(request, attempt_id, lock=request.method == "POST")
    if attempt is None:
        return Response(status=404)
    record = RashExternalEssayScore.objects.filter(attempt=attempt).first()
    if request.method == "GET":
        if record is None or not record.evidence_file:
            return Response(status=404)
        return private_file_response(record.evidence_file, download_name=f"rash-evidence-{attempt.pk}{os.path.splitext(record.evidence_file.name)[1]}", request=request)

    if ExamWrittenBridge.objects.filter(attempt=attempt, essay_submission__isnull=False).exists():
        return Response({"code": "rash_online_essay_exists"}, status=409)
    if not is_student and not can_review:
        return Response(status=403)
    if is_student and record and record.status == Status.APPROVED:
        return Response({"code": "rash_already_approved"}, status=409)

    upload = request.FILES.get("file")
    if upload is None:
        return Response({"code": "file_required"}, status=400)
    if upload.size and upload.size > MAX_EVIDENCE_BYTES:
        return Response({"code": "file_too_large"}, status=400)
    raw_name = os.path.basename(str(upload.name or "evidence.pdf"))
    _, ext = os.path.splitext(raw_name.lower())
    if ext not in ALLOWED_EVIDENCE_EXTS:
        return Response({"code": "unsupported_format"}, status=400)
    upload.name = f"{uuid.uuid4().hex[:16]}_{get_valid_filename(raw_name)}"

    if record is None:
        record = RashExternalEssayScore.objects.create(
            attempt=attempt, status=Status.PENDING, evidence_file=upload, revision=1,
        )
    else:
        record.evidence_file = upload
        record.save(update_fields=["evidence_file", "updated_at"])

    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk,
        subject_id=attempt.pk,
        action="rash.essay_evidence",
        reason="Uploaded private supporting evidence",
        details={"filename": raw_name, "size": upload.size},
    )
    return Response(_public_state(record, attempt_id=attempt.pk, can_review=can_review, has_online=False, include_history=True), status=201)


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
        queued = enqueue_group_summary(
            assignment_id,
            request.user,
            include_topics=bool(request.data.get("include_topics", True)),
            include_pending=bool(request.data.get("include_pending", True)),
            share_mode=str(request.data.get("share_mode") or "aggregate").strip().lower(),
            include_individual_grades=bool(request.data.get("include_individual_grades", False)),
            include_mistakes=bool(request.data.get("include_mistakes", False)),
            language=request.data.get("language"),
            allow_all_subjects=bool(request.data.get("allow_all_subjects", False)),
        )
    except PermissionError as exc:
        return Response({"code": "group_privacy_blocked", "detail": str(exc)}, status=403)
    except ValueError:
        return Response({"code": "rash_group_summary_unavailable"}, status=409)
    return Response({"queued": queued is not None}, status=202)
