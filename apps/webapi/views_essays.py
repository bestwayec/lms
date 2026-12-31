"""Essays teacher-review JSON API — queue, detail and submit.
Mirrors apps/essays/views.py teacher_*_view queries (same authorization).
"""

from __future__ import annotations

import logging

from django.core.exceptions import ImproperlyConfigured, ObjectDoesNotExist, PermissionDenied
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.accounts.access import is_platform_admin
from apps.essays.models import EssayCriterionScore, EssaySubmission
from apps.essays.services import (
    TeacherReviewService,
    WordCounter,
    can_review_submission,
    detect_submission_rubric,
)

logger = logging.getLogger(__name__)


class _IeltsGradeThrottle(UserRateThrottle):
    scope = "essay-submit"


def _require_teacher(user) -> None:
    """Same rule as apps/essays/views.py teacher_required."""
    if not (
        user.is_authenticated
        and user.is_active
        and (getattr(user, "role", None) == "teacher" or is_platform_admin(user))
    ):
        raise PermissionDenied("Faqat o'qituvchi va adminlar uchun.")


def _pending_for(user):
    from apps.courses.models import StudentGroup

    base = (
        EssaySubmission.objects.filter(
            status=EssaySubmission.Status.PENDING_TEACHER,
        )
        .select_related("student", "topic", "assigned_reviewer", "exam_bridge__attempt__test")
        .annotate(has_ai_criteria=Exists(EssayCriterionScore.objects.filter(submission_id=OuterRef("pk"))))
    )
    if not is_platform_admin(user):
        # Mirror can_review_submission exactly. A queue card that the detail view
        # would reject wastes the teacher's click and looks like a broken app, so
        # the unassigned branch also honours assignment ownership, ACTIVE group
        # membership and the student's PRIVATE visibility choice.
        unassigned = Q(assigned_reviewer__isnull=True)
        base = base.filter(
            Q(assigned_reviewer=user)
            | (unassigned & Q(assignment__group__teacher=user))
            | (unassigned & Q(assignment__group__isnull=True, assignment__assigned_by=user))
            | (
                unassigned
                & Q(
                    assignment__isnull=True,
                    student__student_groups__teacher=user,
                    student__student_groups__status=StudentGroup.Status.ACTIVE,
                )
                & ~Q(group_visibility=EssaySubmission.GroupVisibility.PRIVATE)
            )
        ).distinct()
    return base


def _essay_display_topic(s: EssaySubmission) -> tuple[str | None, str | None]:
    test_title: str | None = None
    try:
        bridge = s.exam_bridge
        if bridge and bridge.attempt_id and bridge.attempt.test_id:
            test_title = bridge.attempt.test.title
    except ObjectDoesNotExist:
        test_title = None
    topic_title = s.topic.title.strip() if s.topic and s.topic.title else None
    custom_title = s.custom_title.strip() if getattr(s, "custom_title", "") else None
    return (topic_title or custom_title or test_title or None), test_title


def _submission_card(s: EssaySubmission) -> dict:
    student = s.student
    display_topic, test_title = _essay_display_topic(s)
    raw_res = s.raw_result if isinstance(getattr(s, "raw_result", None), dict) else {}
    has_ai_criteria = getattr(s, "has_ai_criteria", None)
    if has_ai_criteria is None:
        has_ai_criteria = s.criteria.exists()
    has_ai_grade = bool(
        s.graded_at is not None
        or has_ai_criteria
        or "criteria" in raw_res
        or "overall_band" in raw_res
        or (
            s.status
            in (
                EssaySubmission.Status.GRADED,
                EssaySubmission.Status.AI_EVALUATED,
                EssaySubmission.Status.TEACHER_REVIEWED,
            )
            and (s.total_score or 0) > 0
        )
    )
    return {
        "id": s.id,
        "student": student.get_full_name() or student.email,
        "student_email": student.email,
        "topic": display_topic,
        "test_title": test_title,
        "topic_id": s.topic_id,
        "total_score": float(s.total_score) if has_ai_grade else None,
        "ai_graded": has_ai_grade,
        "ai_status": "graded" if has_ai_grade else "not_graded",
        "max_score": s.max_score,
        "word_count": s.word_count,
        "status": s.status,
        "teacher_review_requested": s.teacher_review_requested,
        "teacher_review_reason": s.teacher_review_reason,
        "submitted_at": s.submitted_at.isoformat()
        if getattr(s, "submitted_at", None)
        else None,
    }


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def teacher_queue_view(request):
    _require_teacher(request.user)
    base = _pending_for(request.user)
    student_requested = base.filter(teacher_review_requested=True).order_by(
        "-teacher_review_requested_at"
    )
    pending = base.filter(teacher_review_requested=False).order_by("-submitted_at")
    reviewed = request.user.essay_reviews.select_related(
        "submission",
        "submission__student",
        "submission__topic",
        "submission__exam_bridge__attempt__test",
    ).order_by("-reviewed_at")[:20]
    return Response(
        {
            "student_requested": [_submission_card(s) for s in student_requested],
            "pending": [_submission_card(s) for s in pending],
            "reviewed": [
                {
                    "submission_id": r.submission_id,
                    "student": r.submission.student.get_full_name()
                    or r.submission.student.email,
                    "topic": _essay_display_topic(r.submission)[0],
                    "final_score": float(r.final_score),
                    # BMB /20, IELTS /9, multilevel /16 and RASH /24 all share this
                    # list, so the scale must travel with the score.
                    "display_max": detect_submission_rubric(r.submission)[1],
                    "reviewed_at": r.reviewed_at.isoformat(),
                }
                for r in reviewed
            ],
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def teacher_submission_view(request, submission_id: int):
    _require_teacher(request.user)
    submission = get_object_or_404(
        EssaySubmission.objects.select_related(
            "student",
            "topic",
            "assigned_reviewer",
        ),
        id=submission_id,
    )
    if not can_review_submission(request.user, submission):
        raise PermissionDenied("Bu esseni tekshirishga ruxsatingiz yo'q.")
    ai_criteria = list(submission.criteria.all().order_by("criterion_id"))
    existing_review = getattr(submission, "teacher_review", None)
    rubric_scale, display_max = detect_submission_rubric(submission)
    raw_res = submission.raw_result if isinstance(submission.raw_result, dict) else {}
    rubric_type = getattr(getattr(submission, "topic", None), "rubric_type", "") or raw_res.get("rubric_type", "")
    subject = getattr(getattr(submission, "topic", None), "subject", "") or ("english" if rubric_scale in ("ielts", "multilevel") else "uzbek")

    if rubric_scale == "ielts":
        criterion_names = {str(cid): name for cid, name in EssayCriterionScore.IELTS_CRITERION_NAMES.items()}
        criterion_max = {str(cid): 9.0 for cid in range(1, 5)}
    elif rubric_scale == "multilevel":
        criterion_names = {"1": "Task 1.1 (Email)", "2": "Task 1.2 (Formal Response)", "3": "Task 2 (Essay/Blog)"}
        criterion_max = {"1": 5.0, "2": 5.0, "3": 6.0}
    elif rubric_scale == "rash":
        criterion_names = {str(k): v for k, v in EssayCriterionScore.CRITERION_NAMES.items()}
        criterion_max = {str(cid): 2 for cid in range(1, 13)}
    else:
        criterion_names = {str(k): v for k, v in EssayCriterionScore.CRITERION_NAMES.items()}
        criterion_max = {str(cid): float(mx) for cid, mx in EssayCriterionScore.CRITERION_MAX_SCORES.items()}

    return Response(
        {
            "submission": {
                **_submission_card(submission),
                "essay_text": submission.essay_text,
                "summary": submission.summary,
                "subject": subject,
                "rubric_type": rubric_type,
            },
            "rubric_scale": rubric_scale,
            "display_max": display_max,
            "review_revision": raw_res.get("rash_review_revision", 0) if rubric_scale == "rash" else 0,
            "ai_criteria": [
                {
                    "criterion_id": c.criterion_id,
                    "name": c.name,
                    "score": float(c.score),
                    "reason": c.reason,
                }
                for c in ai_criteria
            ],
            "criterion_names": criterion_names,
            "criterion_max": criterion_max,
            "existing_review": (
                {
                    "criteria_scores": existing_review.criteria_scores,
                    "criterion_feedback": existing_review.criterion_feedback or {},
                    "annotations": existing_review.annotations or [],
                    "exceptional_decision": existing_review.exceptional_decision or "",
                    "exceptional_reason": existing_review.exceptional_reason or "",
                    "final_score": float(existing_review.final_score),
                    "teacher_comments": existing_review.teacher_comments,
                    "reviewed_at": existing_review.reviewed_at.isoformat(),
                }
                if existing_review
                else None
            ),
            "reviewer_assessments": [
                {
                    "id": ra.pk,
                    "reviewer_id": ra.reviewer_id,
                    "reviewer_name": (ra.reviewer.get_full_name() or ra.reviewer.email) if ra.reviewer_id else "—",
                    "rubric_version": ra.rubric_version,
                    "criteria_scores": ra.criteria_scores,
                    "criterion_feedback": ra.criterion_feedback or {},
                    "annotations": ra.annotations or [],
                    "final_score": float(ra.final_score),
                    "teacher_comments": ra.teacher_comments,
                    "exceptional_decision": ra.exceptional_decision,
                    "exceptional_reason": ra.exceptional_reason,
                    "revision": ra.revision,
                    "updated_at": ra.updated_at.isoformat(),
                }
                for ra in submission.reviewer_assessments.select_related("reviewer").all()
            ],
            "grade_history": [
                {
                    "id": ev.pk,
                    "actor_id": ev.actor_id,
                    "action": ev.action,
                    "reason": ev.reason,
                    "details": ev.details,
                    "created_at": ev.created_at.isoformat(),
                }
                for ev in _essay_grade_history(submission.pk)
            ],
            "rubric_policy_status": "awaiting_official_verification" if rubric_scale == "rash" else "active",
        }
    )


def _essay_grade_history(submission_id: int):
    from apps.accounts.models import AdministrativeAuditEvent

    return AdministrativeAuditEvent.objects.filter(
        action="rash.online_review", subject_id=submission_id,
    ).order_by("-created_at", "-pk")[:25]


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def teacher_submit_review_view(request, submission_id: int):
    _require_teacher(request.user)
    submission = get_object_or_404(EssaySubmission, id=submission_id)
    if not can_review_submission(request.user, submission):
        raise PermissionDenied("Bu esseni tekshirishga ruxsatingiz yo'q.")

    raw_scores = request.data.get("criteria_scores", {})
    if not isinstance(raw_scores, dict):
        return Response(
            {"detail": "criteria_scores must be an object {criterion_id: score}."},
            status=400,
        )
    criteria_scores: dict[int, float] = {}
    rubric_scale, _ = detect_submission_rubric(submission)
    is_english_review = rubric_scale in ("ielts", "multilevel")

    if is_english_review:
        for raw_cid, raw in raw_scores.items():
            try:
                cid = int(raw_cid)
            except (TypeError, ValueError):
                return Response({"detail": f"Noto'g'ri mezon ID: {raw_cid}"}, status=400)
            if raw is None or isinstance(raw, bool):
                return Response({"detail": f"Mezon #{cid}: ball noto'g'ri."}, status=400)
            try:
                criteria_scores[cid] = float(str(raw).strip() if isinstance(raw, str) else raw)
            except (ValueError, TypeError):
                return Response({"detail": f"Mezon #{cid}: noto'g'ri format."}, status=400)
    else:
        allowed_scores = {0.0, 0.5, 1.0, 1.5, 2.0}
        import math as _math

        for cid in range(1, 13):
            raw = raw_scores.get(cid, raw_scores.get(str(cid), None))
            if raw is None or (isinstance(raw, str) and raw.strip() == ""):
                return Response({"detail": f"Mezon #{cid}: ball kiritilmadi."}, status=400)
            if isinstance(raw, bool):
                return Response({"detail": f"Mezon #{cid}: ball noto'g'ri."}, status=400)
            try:
                val = float(str(raw).strip() if isinstance(raw, str) else raw)
            except (ValueError, TypeError):
                return Response(
                    {"detail": f"Mezon #{cid}: ball noto'g'ri format '{raw}'."}, status=400
                )
            max_s = 2.0 if rubric_scale == "rash" else float(EssayCriterionScore.CRITERION_MAX_SCORES.get(cid, 2.0))
            if not _math.isfinite(val) or val not in allowed_scores or val > max_s:
                return Response(
                    {
                        "detail": f"Mezon #{cid}: ball {raw} yaroqsiz (maksimal: {max_s}). Ruxsat: {sorted(allowed_scores)}"
                    },
                    status=400,
                )
            criteria_scores[cid] = val

    from apps.core.validators import sanitize_text_xss

    raw_expected = request.data.get("expected_revision", 0)
    expected_rev = 0 if raw_expected is None else raw_expected
    try:
        review = TeacherReviewService.submit_review(
            submission=submission,
            teacher=request.user,
            criteria_scores=criteria_scores,
            teacher_comments=sanitize_text_xss(
                str(request.data.get("teacher_comments", ""))
            ),
            expected_revision=expected_rev,
            criterion_feedback=request.data.get("criterion_feedback"),
            annotations=request.data.get("annotations"),
            exceptional_decision=str(request.data.get("exceptional_decision") or ""),
            exceptional_reason=str(request.data.get("exceptional_reason") or ""),
        )
    except PermissionDenied as e:
        return Response({"detail": str(e)}, status=403)
    except ValueError as e:
        msg = str(e)
        if "Essay review changed" in msg:
            return Response({"code": "essay_stale_review", "detail": msg}, status=400)
        return Response({"detail": msg}, status=400)

    submission.refresh_from_db(fields=["raw_result"])
    persisted_rev = (submission.raw_result or {}).get("rash_review_revision", 0) if rubric_scale == "rash" else 0
    return Response(
        {
            "ok": True,
            "final_score": float(review.final_score),
            "review_revision": persisted_rev,
            "reviewed_at": review.reviewed_at.isoformat(),
            "criterion_feedback": review.criterion_feedback or {},
            "annotations": review.annotations or [],
            "exceptional_decision": review.exceptional_decision or "",
            "reviewer_count": submission.reviewer_assessments.count(),
        }
    )


@api_view(["PATCH"])
@permission_classes([IsAuthenticated])
def teacher_edit_submission_view(request, submission_id: int):
    """Platform-admin-only: edit a student's whole essay text.

    Recomputes word_count. Scores are left untouched on purpose — submit a
    review afterwards if the new text needs re-grading.
    """
    from apps.core.validators import sanitize_text_xss

    if not is_platform_admin(request.user):
        raise PermissionDenied("Faqat platforma adminlari uchun.")
    submission = get_object_or_404(EssaySubmission, id=submission_id)
    essay_text = request.data.get("essay_text", None)
    if not isinstance(essay_text, str) or not essay_text.strip():
        return Response(
            {"detail": "essay_text must be a non-empty string."}, status=400
        )
    essay_text = sanitize_text_xss(essay_text)
    from apps.essays.views import MAX_ESSAY_LENGTH as _MAXLEN2

    if len(essay_text) > _MAXLEN2:
        return Response(
            {"detail": f"esse juda uzun ({len(essay_text)}). Maksimal {_MAXLEN2}."},
            status=400,
        )
    submission.essay_text = essay_text
    submission.word_count = WordCounter.count(essay_text)
    submission.save(update_fields=["essay_text", "word_count", "updated_at"])
    return Response(
        {
            **_submission_card(submission),
            "essay_text": submission.essay_text,
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def student_improve_view(request, submission_id: int):
    """AI yaxshilangan esse versiyasini qaytarish (yoki yaratish)."""
    submission = get_object_or_404(
        EssaySubmission.objects.select_related("student", "topic"),
        id=submission_id,
        student=request.user,
    )
    if submission.status not in (
        EssaySubmission.Status.GRADED,
        EssaySubmission.Status.AI_EVALUATED,
        EssaySubmission.Status.TEACHER_REVIEWED,
    ):
        return Response(
            {"ok": False, "error": "Esse hali baholanmagan — yaxshilash mumkin emas."},
            status=400,
        )

    # Same gate as the session twin in apps/essays/views.py: a cached rewrite is
    # free, a fresh AI generation costs one unit of the daily quota.
    if not getattr(submission, "improved_content", None):
        from apps.payments.ai_quota import check_and_consume_ai_quota

        allowed, err_msg = check_and_consume_ai_quota(request.user)
        if not allowed:
            return Response(
                {
                    "ok": False,
                    "error": err_msg,
                    "code": "quota_exceeded",
                    "redirect_url": "/pricing/",
                },
                status=429,
            )

    from apps.essays.services import generate_improved_essay

    try:
        content = generate_improved_essay(submission)
    except ImproperlyConfigured as e:
        return Response({"ok": False, "error": str(e)}, status=503)
    except ValueError as e:
        return Response({"ok": False, "error": str(e)}, status=502)
    except Exception:
        logger.exception("Unexpected improve error: submission=%s", submission_id)
        return Response(
            {"ok": False, "error": "Kutilmagan xatolik. Qayta urinib ko'ring."},
            status=500,
        )

    return Response(
        {
            "ok": True,
            "improved": bool(getattr(submission, "_improved_fresh", False)),
            "content": content,
            "word_count": WordCounter.count(content),
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def student_request_review_view(request, submission_id: int):
    """Ustoz tekshiruvini so'rash."""
    submission = get_object_or_404(
        EssaySubmission,
        id=submission_id,
        student=request.user,
    )
    reason = str(
        request.data.get("reason", "") if hasattr(request, "data") else ""
    ).strip()
    try:
        TeacherReviewService.request_teacher_review(
            submission,
            request.user,
            reason,
        )
    except ValueError as e:
        return Response({"ok": False, "error": str(e)}, status=400)

    submission.refresh_from_db()
    logger.info(
        "Teacher review requested: submission=%d, reason=%s",
        submission.id,
        submission.teacher_review_reason[:100]
        if submission.teacher_review_reason
        else "",
    )
    return Response(
        {
            "ok": True,
            "submission_id": submission.id,
            "status": submission.status,
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([_IeltsGradeThrottle])
def ielts_grade_view(request):
    """POST /api/v1/essays/ielts/grade/
    Payload: {
      "essay_text": "...",
      "topic_id": optional int,
      "topic_title": optional str,
      "task_type": "ielts_task1" | "ielts_task2"
    }
    Evaluates English Writing via the 4 official IELTS criteria (Band 1.0–9.0) and persists an EssaySubmission.
    """
    from django.utils import timezone
    from apps.essays.models import EssayTopic
    from apps.essays.pre_validation import PreValidationError
    from apps.essays.services import apply_ai_result, grade_ielts_essay
    from apps.exam_ecosystem.permissions import essay_subject_guard_response

    guard = essay_subject_guard_response(request, drf=True)
    if guard is not None:
        return guard

    data = request.data or {}
    essay_text = str(data.get("essay_text") or "").strip()
    if not essay_text:
        return Response({"error": "Please enter your essay text."}, status=400)

    try:
        topic_id = int(data["topic_id"]) if data.get("topic_id") not in (None, "") else None
    except (TypeError, ValueError):
        return Response({"error": "topic_id must be an integer."}, status=400)
    topic = EssayTopic.objects.filter(id=topic_id).first() if topic_id else None
    task_type = (
        str(data.get("task_type") or (topic.rubric_type if topic else "ielts_task2"))
        .strip()
        .lower()
    )
    valid_task_types = {
        "ielts_task1": 150,
        "ielts_ac_task1": 150,
        "ielts_gt_letter": 150,
        "ielts_task2": 250,
        "ielts_ac_task2": 250,
        "ielts_gt_task2": 250,
        "multilevel_1_1": 50,
        "multilevel_1_2": 120,
        "multilevel_2": 180,
        "multilevel_v2": 150,
    }
    if task_type not in valid_task_types:
        task_type = "ielts_task2"

    min_words = topic.word_limit_min if topic else valid_task_types[task_type]
    submission_max_score = 16 if task_type.startswith("multilevel") else 9
    topic_title = str(
        data.get("topic_title") or (topic.title if topic else "IELTS Writing Task")
    ).strip()

    from django.db import transaction

    from apps.core.ai_health import AIUnavailable, record_ai_failure, record_ai_success
    from apps.essays.views import MAX_ESSAY_LENGTH
    from apps.payments.entitlements import QuotaDenied, commit_usage, enforce_essay_quota, release_usage
    from apps.payments.models import SubscriptionUsage

    if len(essay_text) > MAX_ESSAY_LENGTH:
        return Response({"error": "too_long", "max": MAX_ESSAY_LENGTH}, status=400)

    # Same allowance as every other grading channel: this endpoint used to
    # grade for any signed-in account, FREE included, without limit.
    with transaction.atomic():
        submission = EssaySubmission.objects.create(
            student=request.user,
            topic=topic,
            essay_text=essay_text,
            word_count=WordCounter.count(essay_text),
            max_score=submission_max_score,
            status=EssaySubmission.Status.PENDING,
            password_verified_at=timezone.now(),
            submitted_at=timezone.now(),
            grading_started_at=timezone.now(),
            source=EssaySubmission.Source.WEB,
        )
        try:
            reservation = enforce_essay_quota(
                request.user,
                SubscriptionUsage.Kind.TEXT_ESSAY,
                idempotency_key=f"essay:{submission.pk}",
                source="web-ielts",
            )
        except QuotaDenied as exc:
            transaction.set_rollback(True)
            text_bucket = (exc.remaining or {}).get("text_essay") or {}
            return Response(
                {
                    "detail": "LIMIT_EXCEEDED",
                    "error": exc.message,
                    "code": exc.code,
                    "limit": text_bucket.get("limit"),
                    "used": text_bucket.get("used"),
                    "remaining_essays": text_bucket.get("remaining"),
                    "remaining": exc.remaining,
                    "upgrade_url": "/subscribe",
                },
                status=403,
            )

    try:
        result = grade_ielts_essay(
            essay_text=essay_text,
            topic_title=topic_title,
            task_type=task_type,
            min_words=min_words,
        )
        apply_ai_result(submission, result)
    except PreValidationError as exc:
        # Rejected before any AI call (too short, gibberish, wrong language…):
        # a client error, not a 500. Previously this escaped the view, left
        # the submission PENDING forever and never returned the allowance.
        release_usage(reservation)
        submission.status = EssaySubmission.Status.ERROR
        submission.error_message = str(exc)[:500]
        submission.save(update_fields=["status", "error_message", "updated_at"])
        return Response(
            {"ok": False, "code": "rejected", "error": str(exc), "submission_id": submission.id},
            status=400,
        )
    except Exception as exc:
        # AIUnavailable, or anything unexpected while persisting: never leave a
        # PENDING row or a held reservation behind.
        if isinstance(exc, AIUnavailable):
            record_ai_failure("essay_ielts", exc)
        else:
            logger.exception("IELTS grading failed: submission=%s", submission.id)
        release_usage(reservation)
        EssaySubmission.objects.filter(
            pk=submission.pk, status=EssaySubmission.Status.PENDING
        ).update(status=EssaySubmission.Status.ERROR, error_message="AI baholash ishlamadi")
        return Response(
            {"ok": False, "code": "not_graded", "error": AIUnavailable.user_message, "submission_id": submission.id},
            status=503,
        )
    commit_usage(reservation)
    record_ai_success("essay_ielts")
    submission.refresh_from_db()

    return Response(
        {
            "ok": True,
            "submission_id": submission.id,
            "task_type": task_type,
            "rubric_version": result.get("rubric_version"),
            "evaluation_version": result.get("evaluation_version"),
            "is_estimate": True,
            "overall_band": result["overall_band"],
            "cefr_level": result["cefr_level"],
            "word_count": result["word_count"],
            "min_words": result["min_words"],
            "criteria": result["criteria"],
            "summary": result["summary"],
            "strengths": result["strengths"],
            "weaknesses": result["weaknesses"],
            "spelling_errors": result.get("spelling_errors", []),
            "corrections": result.get("corrections", []),
            "vocabulary_upgrades": result.get("vocabulary_upgrades", []),
            "next_level_example": result.get("next_level_example", ""),
            "teacher_recommendation": result["teacher_recommendation"],
            "improved_text": result["improved_text"],
            "essay_text": essay_text,
        }
    )


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def ielts_draft_view(request):
    """GET/POST /api/v1/essays/ielts/draft/ — Save and restore Writing Studio drafts."""
    from django.utils import timezone
    from apps.essays.models import EssayTopic

    if request.method == "GET":
        task_type = str(request.query_params.get("task_type") or "").strip().lower()
        topic_id_raw = request.query_params.get("topic_id")
        qs = EssaySubmission.objects.filter(
            student=request.user,
            status=EssaySubmission.Status.DRAFT,
        )
        if topic_id_raw and str(topic_id_raw).isdigit():
            qs = qs.filter(topic_id=int(topic_id_raw))
        elif task_type:
            qs = qs.filter(raw_result__task_type=task_type)
        draft = qs.order_by("-updated_at").first()
        if not draft:
            return Response({"draft": None})
        raw = draft.raw_result if isinstance(draft.raw_result, dict) else {}
        return Response(
            {
                "draft": {
                    "id": draft.id,
                    "task_type": raw.get("task_type") or "ielts_ac_task2",
                    "topic_id": draft.topic_id,
                    "topic_title": raw.get("topic_title") or (draft.topic.title if draft.topic else ""),
                    "essay_text": draft.essay_text,
                    "word_count": draft.word_count,
                    "updated_at": draft.updated_at.isoformat(),
                }
            }
        )

    data = request.data or {}
    from apps.exam_ecosystem.permissions import essay_subject_guard_response

    guard = essay_subject_guard_response(request, drf=True)
    if guard is not None:
        return guard
    essay_text = str(data.get("essay_text") or "")
    task_type = str(data.get("task_type") or "ielts_ac_task2").strip().lower()
    topic_title = str(data.get("topic_title") or "").strip()[:300]
    topic_id_raw = data.get("topic_id")
    topic = (
        EssayTopic.objects.filter(id=int(topic_id_raw)).first()
        if topic_id_raw is not None and str(topic_id_raw).isdigit()
        else None
    )

    qs = EssaySubmission.objects.filter(
        student=request.user,
        status=EssaySubmission.Status.DRAFT,
    )
    if topic:
        qs = qs.filter(topic=topic)
    else:
        qs = qs.filter(raw_result__task_type=task_type)
    draft = qs.order_by("-updated_at").first()
    wc = WordCounter.count(essay_text)
    max_sc = 16 if task_type.startswith("multilevel") else 9
    meta = {"subject": "english", "task_type": task_type, "topic_title": topic_title}

    if draft:
        draft.essay_text = essay_text
        draft.word_count = wc
        draft.max_score = max_sc
        draft.raw_result = meta
        draft.updated_at = timezone.now()
        draft.save(update_fields=["essay_text", "word_count", "max_score", "raw_result", "updated_at"])
    else:
        draft = EssaySubmission.objects.create(
            student=request.user,
            topic=topic,
            essay_text=essay_text,
            word_count=wc,
            max_score=max_sc,
            raw_result=meta,
            status=EssaySubmission.Status.DRAFT,
            source=EssaySubmission.Source.WEB,
        )

    return Response(
        {
            "ok": True,
            "draft": {
                "id": draft.id,
                "task_type": task_type,
                "topic_id": draft.topic_id,
                "topic_title": topic_title,
                "essay_text": draft.essay_text,
                "word_count": draft.word_count,
                "updated_at": draft.updated_at.isoformat(),
            },
        }
    )
