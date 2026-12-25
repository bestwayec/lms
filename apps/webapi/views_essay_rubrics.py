"""Dynamic Essay Rubric Admin & Grading JSON API.

RBAC boundaries:
  - /api/v1/panel/essay-rubrics/* : Platform Admin only (403 for Student/Teacher).
  - /api/v1/essays/rubrics/       : Teacher & Platform Admin read-only list.
  - /api/v1/essays/rubrics/<id>/grade/ : Authenticated users (tier-gated corrected_essay).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.accounts.access import is_platform_admin
from apps.essays.models import (
    EssayRubric,
    EssayRubricCriterion,
    EssayRubricSample,
    default_rubric_scale_descriptors,
)
from apps.essays.rubric_grader import (
    build_rubric_system_prompt,
    compute_rubric_version_hash,
    get_dynamic_ai_model,
    grade_essay_with_rubric_safe,
    should_include_corrected_essay,
)


class _RubricGradeThrottle(UserRateThrottle):
    scope = "essay-submit"


def _require_admin(user) -> Response | None:
    if not is_platform_admin(user):
        return Response(
            {"detail": "Faqat platforma adminlari rubrikalarni boshqarishi mumkin."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


def _require_teacher_or_admin(user) -> Response | None:
    if not (
        user
        and user.is_authenticated
        and user.is_active
        and (getattr(user, "role", None) == "teacher" or is_platform_admin(user))
    ):
        return Response(
            {"detail": "Faqat o'qituvchi va adminlar uchun."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


def _serialize_criterion(c: EssayRubricCriterion) -> dict[str, Any]:
    return {
        "id": c.pk,
        "code": c.code,
        "name": c.name,
        "description": c.description,
        "max_score": float(c.max_score),
        "scale_descriptors": c.scale_descriptors or [],
        "order": c.order,
        "is_active": c.is_active,
    }


def _serialize_sample(s: EssayRubricSample) -> dict[str, Any]:
    return {
        "id": s.pk,
        "title": s.title,
        "score_level": s.score_level,
        "essay_text": s.essay_text,
        "expected_scores": s.expected_scores or {},
        "expected_feedback": s.expected_feedback,
        "order": s.order,
        "is_active": s.is_active,
    }


def _record_rubric_audit(actor, subject_id: int, action: str, details: dict[str, Any], reason: str = "") -> None:
    from apps.accounts.models import AdministrativeAuditEvent

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=subject_id,
        action=action[:40],
        reason=(reason or "")[:500],
        details=details,
    )


def _serialize_rubric(r: EssayRubric, *, include_details: bool = True) -> dict[str, Any]:
    prefetched_criteria = sorted(r.criteria.all(), key=lambda c: (c.order, c.pk))
    active_criteria = [c for c in prefetched_criteria if c.is_active]
    all_criteria = prefetched_criteria if include_details else active_criteria
    all_samples = sorted(r.samples.all(), key=lambda s: (s.order, s.pk)) if include_details else []
    max_total = sum((c.max_score for c in active_criteria), Decimal("0"))

    data: dict[str, Any] = {
        "id": r.pk,
        "name": r.name,
        "slug": r.slug,
        "subject": r.subject,
        "description": r.description,
        "language": r.language,
        "version": r.version,
        "is_active": r.is_active,
        "is_default": r.is_default,
        "include_corrected_essay_default": r.include_corrected_essay_default,
        "criteria_count": len(active_criteria),
        "max_total_score": float(max_total),
        "updated_at": r.updated_at.isoformat(),
    }
    if include_details:
        data.update(
            {
                "system_instructions": r.system_instructions,
                "rubric_hash": compute_rubric_version_hash(r, criteria=active_criteria),
                "criteria": [_serialize_criterion(c) for c in all_criteria],
                "samples": [_serialize_sample(s) for s in all_samples],
                "created_at": r.created_at.isoformat(),
            }
        )
    else:
        data["criteria"] = [
            {"code": c.code, "name": c.name, "max_score": float(c.max_score)}
            for c in active_criteria
        ]
    return data


def _save_criteria_and_samples(
    rubric: EssayRubric,
    criteria_data: Any,
    samples_data: Any,
) -> None:
    if criteria_data is not None:
        if not isinstance(criteria_data, list):
            raise DjangoValidationError({"criteria": "Mezonlar ro'yxat (list) bo'lishi kerak."})
        rubric.criteria.all().delete()
        for idx, item in enumerate(criteria_data, start=1):
            if not isinstance(item, dict):
                raise DjangoValidationError({"criteria": f"{idx}-mezon obyekt bo'lishi kerak."})
            code = str(item.get("code") or "").strip()
            name = str(item.get("name") or "").strip()
            if not code or not name:
                raise DjangoValidationError(
                    {"criteria": f"{idx}-mezonda 'code' va 'name' majburiy."}
                )
            try:
                max_score = Decimal(str(item.get("max_score", 10)))
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise DjangoValidationError(
                    {"criteria": f"{idx}-mezonda 'max_score' noto'g'ri son."}
                ) from exc
            descriptors = item.get("scale_descriptors")
            if descriptors is None:
                descriptors = default_rubric_scale_descriptors()
            crit = EssayRubricCriterion(
                rubric=rubric,
                code=code,
                name=name,
                description=str(item.get("description") or "").strip(),
                max_score=max_score,
                scale_descriptors=descriptors,
                order=int(item.get("order", idx)),
                is_active=bool(item.get("is_active", True)),
            )
            crit.full_clean()
            crit.save()

    if samples_data is not None:
        if not isinstance(samples_data, list):
            raise DjangoValidationError({"samples": "Namunalar ro'yxat (list) bo'lishi kerak."})
        if len(samples_data) > 5:
            raise DjangoValidationError(
                {"samples": "Bitta rubrikaga ko'pi bilan 5 ta namuna esse qo'shish mumkin."}
            )
        rubric.samples.all().delete()
        for idx, item in enumerate(samples_data, start=1):
            if not isinstance(item, dict):
                raise DjangoValidationError({"samples": f"{idx}-namuna obyekt bo'lishi kerak."})
            title = str(item.get("title") or "").strip()
            essay_text = str(item.get("essay_text") or "").strip()
            if not title or not essay_text:
                raise DjangoValidationError(
                    {"samples": f"{idx}-namunada 'title' va 'essay_text' majburiy."}
                )
            sample = EssayRubricSample(
                rubric=rubric,
                title=title,
                score_level=str(item.get("score_level") or EssayRubricSample.ScoreLevel.HIGH),
                essay_text=essay_text,
                expected_scores=item.get("expected_scores") or {},
                expected_feedback=str(item.get("expected_feedback") or "").strip(),
                order=int(item.get("order", idx)),
                is_active=bool(item.get("is_active", True)),
            )
            sample.full_clean()
            sample.save()


# ---------------------------------------------------------------------------
# Admin Panel endpoints
# ---------------------------------------------------------------------------


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def panel_essay_rubrics_view(request):
    denied = _require_admin(request.user)
    if denied:
        return denied

    if request.method == "GET":
        qs = EssayRubric.objects.prefetch_related("criteria", "samples").all()
        subject = (request.GET.get("subject") or "").strip()
        if subject:
            qs = qs.filter(subject=subject)
        return Response(
            {
                "model": get_dynamic_ai_model(),
                "results": [_serialize_rubric(r, include_details=True) for r in qs],
            }
        )

    payload = request.data if isinstance(request.data, dict) else {}
    name = str(payload.get("name") or "").strip()
    slug = str(payload.get("slug") or "").strip()
    if not name or not slug:
        return Response(
            {"detail": "'name' va 'slug' maydonlari majburiy."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        with transaction.atomic():
            rubric = EssayRubric(
                name=name,
                slug=slug,
                subject=str(payload.get("subject") or EssayRubric.Subject.UZBEK),
                description=str(payload.get("description") or "").strip(),
                system_instructions=str(payload.get("system_instructions") or "").strip(),
                language=str(payload.get("language") or EssayRubric.Language.UZ),
                include_corrected_essay_default=bool(
                    payload.get("include_corrected_essay_default", False)
                ),
                is_active=bool(payload.get("is_active", True)),
                is_default=bool(payload.get("is_default", False)),
                created_by=request.user,
            )
            rubric.full_clean()
            rubric.save()
            _save_criteria_and_samples(
                rubric,
                payload.get("criteria"),
                payload.get("samples"),
            )
    except DjangoValidationError as exc:
        return Response(
            {"detail": "Validatsiya xatosi.", "errors": exc.message_dict if hasattr(exc, "message_dict") else exc.messages},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except IntegrityError as exc:
        return Response(
            {"detail": f"Bu slug yoki mezon kodi allaqachon mavjud: {exc}"},
            status=status.HTTP_409_CONFLICT,
        )

    _record_rubric_audit(
        request.user,
        rubric.pk,
        "essay_rubric_create",
        {"slug": rubric.slug, "subject": rubric.subject, "name": rubric.name},
        reason=f"Created rubric {rubric.slug}",
    )
    return Response(_serialize_rubric(rubric, include_details=True), status=status.HTTP_201_CREATED)


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsAuthenticated])
def panel_essay_rubric_detail_view(request, rubric_id: int):
    denied = _require_admin(request.user)
    if denied:
        return denied

    rubric = get_object_or_404(
        EssayRubric.objects.prefetch_related("criteria", "samples"),
        pk=rubric_id,
    )

    if request.method == "GET":
        return Response(_serialize_rubric(rubric, include_details=True))

    if request.method == "DELETE":
        rid = rubric.pk
        rslug = rubric.slug
        rname = rubric.name
        rubric.delete()
        _record_rubric_audit(
            request.user,
            rid,
            "essay_rubric_delete",
            {"slug": rslug, "name": rname},
            reason=f"Deleted rubric {rslug}",
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    payload = request.data if isinstance(request.data, dict) else {}
    editable_fields = (
        "name",
        "slug",
        "subject",
        "description",
        "system_instructions",
        "language",
        "include_corrected_essay_default",
        "is_active",
        "is_default",
    )
    try:
        with transaction.atomic():
            for field in editable_fields:
                if field in payload:
                    setattr(rubric, field, payload[field])
            rubric.version = (rubric.version or 1) + 1
            rubric.full_clean()
            rubric.save()
            if "criteria" in payload or "samples" in payload:
                _save_criteria_and_samples(
                    rubric,
                    payload.get("criteria"),
                    payload.get("samples"),
                )
    except DjangoValidationError as exc:
        return Response(
            {"detail": "Validatsiya xatosi.", "errors": exc.message_dict if hasattr(exc, "message_dict") else exc.messages},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except IntegrityError as exc:
        return Response(
            {"detail": f"Saqlashda ziddiyat: {exc}"},
            status=status.HTTP_409_CONFLICT,
        )

    rubric.refresh_from_db()
    _record_rubric_audit(
        request.user,
        rubric.pk,
        "essay_rubric_update",
        {"slug": rubric.slug, "version": rubric.version, "is_active": rubric.is_active},
        reason=f"Updated rubric {rubric.slug} v{rubric.version}",
    )
    return Response(_serialize_rubric(rubric, include_details=True))


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def panel_essay_rubric_preview_prompt_view(request, rubric_id: int):
    denied = _require_admin(request.user)
    if denied:
        return denied

    rubric = get_object_or_404(
        EssayRubric.objects.prefetch_related("criteria", "samples"),
        pk=rubric_id,
    )
    prompt = build_rubric_system_prompt(rubric)
    return Response(
        {
            "rubric_id": rubric.pk,
            "rubric_slug": rubric.slug,
            "rubric_version": rubric.version,
            "rubric_hash": compute_rubric_version_hash(rubric),
            "model": get_dynamic_ai_model(),
            "estimated_tokens": max(1, len(prompt) // 4),
            "system_prompt": prompt,
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_essay_rubric_test_grade_view(request, rubric_id: int):
    denied = _require_admin(request.user)
    if denied:
        return denied

    rubric = get_object_or_404(
        EssayRubric.objects.prefetch_related("criteria", "samples"),
        pk=rubric_id,
    )
    payload = request.data if isinstance(request.data, dict) else {}
    essay_text = str(payload.get("essay_text") or "").strip()
    topic_title = str(payload.get("topic_title") or "").strip()
    include_corrected = bool(payload.get("include_corrected_essay", False))

    result = grade_essay_with_rubric_safe(
        essay_text,
        rubric,
        topic_title=topic_title,
        include_corrected_essay=include_corrected,
        user=request.user,
    )
    http_status = status.HTTP_200_OK if result.get("ok") else status.HTTP_503_SERVICE_UNAVAILABLE
    if result.get("error_code") == "validation_error":
        http_status = status.HTTP_400_BAD_REQUEST
    return Response(result, status=http_status)


# ---------------------------------------------------------------------------
# Teacher read-only list & authenticated grading endpoint
# ---------------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def essay_rubrics_list_view(request):
    denied = _require_teacher_or_admin(request.user)
    if denied:
        return denied

    qs = EssayRubric.objects.filter(is_active=True).prefetch_related("criteria")
    subject = (request.GET.get("subject") or "").strip()
    if subject:
        qs = qs.filter(subject=subject)
    return Response(
        {"results": [_serialize_rubric(r, include_details=False) for r in qs]}
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@throttle_classes([_RubricGradeThrottle])
def essay_rubric_grade_view(request, rubric_id: int):
    rubric = get_object_or_404(
        EssayRubric.objects.prefetch_related("criteria", "samples"),
        pk=rubric_id,
        is_active=True,
    )
    payload = request.data if isinstance(request.data, dict) else {}
    essay_text = str(payload.get("essay_text") or "").strip()
    topic_title = str(payload.get("topic_title") or "").strip()

    # Never trust client-supplied tier flag; enforce server-side.
    allow_corrected = should_include_corrected_essay(request.user, rubric)

    result = grade_essay_with_rubric_safe(
        essay_text,
        rubric,
        topic_title=topic_title,
        include_corrected_essay=allow_corrected,
        user=request.user,
    )
    # Strip internal operational metadata before returning to non-admin clients
    if not is_platform_admin(request.user):
        result.pop("_meta", None)
        result.pop("detail", None)

    http_status = status.HTTP_200_OK if result.get("ok") else status.HTTP_503_SERVICE_UNAVAILABLE
    if result.get("error_code") == "validation_error":
        http_status = status.HTTP_400_BAD_REQUEST
    return Response(result, status=http_status)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def panel_essay_failed_submissions_view(request):
    """Superadmin-only list of retryable failed essay AI grading submissions (zero N+1)."""
    denied = _require_admin(request.user)
    if denied:
        return denied

    from apps.essays.models import EssaySubmission

    qs = (
        EssaySubmission.objects.filter(status=EssaySubmission.Status.ERROR)
        .select_related("student", "topic")
        .order_by("-updated_at", "-id")[:50]
    )
    rows = []
    for sub in qs:
        student = sub.student
        topic = sub.topic
        rows.append(
            {
                "id": sub.pk,
                "student_id": sub.student_id,
                "student_name": (student.get_full_name() or student.email) if student else "",
                "student_email": student.email if student else "",
                "topic_id": sub.topic_id,
                "topic_title": (
                    (topic.title if topic else "")
                    or getattr(sub, "custom_topic_title", "")
                    or f"#{sub.pk}"
                ),
                "subject": getattr(topic, "category", "") or getattr(sub, "subject", "") or "ona_tili",
                "status": "GRADING_FAILED_RETRYABLE",
                "raw_status": sub.status,
                "error_message": str(getattr(sub, "error_message", "") or "")[:300],
                "word_count": int(getattr(sub, "word_count", 0) or 0),
                "updated_at": sub.updated_at.isoformat() if sub.updated_at else None,
            }
        )
    return Response({"count": len(rows), "results": rows}, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_essay_retry_ai_view(request, submission_id: int):
    """Superadmin-only 1-click AI grading retry for a GRADING_FAILED_RETRYABLE submission."""
    denied = _require_admin(request.user)
    if denied:
        return denied

    from apps.essays.models import EssaySubmission
    from apps.essays.services import start_grading
    from apps.exam_ecosystem.models import UnifiedExamResult

    submission = get_object_or_404(
        EssaySubmission.objects.select_related("student", "topic"),
        pk=submission_id,
    )
    if submission.status not in (
        EssaySubmission.Status.ERROR,
        EssaySubmission.Status.PENDING_TEACHER,
    ):
        return Response(
            {
                "code": "ESSAY_NOT_RETRYABLE",
                "detail": "Faqat xatolik yoki qayta urinish holatidagi esselarni qayta tekshirish mumkin.",
                "status": submission.status,
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    submission.status = EssaySubmission.Status.PENDING
    if hasattr(submission, "error_message"):
        submission.error_message = ""
        submission.save(update_fields=["status", "error_message", "updated_at"])
    else:
        submission.save(update_fields=["status", "updated_at"])

    UnifiedExamResult.objects.filter(essay_submission_id=submission.pk).update(
        status=UnifiedExamResult.Status.AI_PENDING,
    )

    result = start_grading(submission, fail_status=EssaySubmission.Status.ERROR)
    _record_rubric_audit(
        request.user,
        submission.pk,
        "essay_ai_retry",
        {
            "submission_id": submission.pk,
            "student_id": submission.student_id,
            "mode": result.get("mode", ""),
            "success": bool(result.get("success", True)),
        },
        reason=f"Admin retried AI grading for essay #{submission.pk}",
    )
    return Response(
        {
            "id": submission.pk,
            "status": "AI_PENDING",
            "mode": result.get("mode", ""),
            "enqueued": bool(result.get("success", True)),
        },
        status=status.HTTP_202_ACCEPTED,
    )

