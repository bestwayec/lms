"""Admin Teacher Feature Grant API + User Capabilities endpoint.

Routes:
  GET  /api/v1/auth/capabilities/                 -> authenticated user's capabilities
  GET  /api/v1/panel/teachers/<id>/grants/        -> Admin only: list grants for teacher
  POST /api/v1/panel/teachers/<id>/grants/        -> Admin only: grant/update feature
  PATCH /api/v1/panel/teachers/<id>/grants/       -> Admin only: toggle/update feature
  DELETE /api/v1/panel/teachers/<id>/grants/      -> Admin only: revoke feature
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.models import AdministrativeAuditEvent, TeacherFeatureGrant, User
from apps.payments.entitlement_service import EntitlementService

from .permissions import IsPanelAdmin


def _serialize_grant(grant: TeacherFeatureGrant) -> dict:
    return {
        "id": grant.pk,
        "teacher_id": grant.teacher_id,
        "feature": grant.feature,
        "is_active": grant.is_active,
        "is_effective": grant.is_effective(),
        "granted_by_id": grant.granted_by_id,
        "expires_at": grant.expires_at.isoformat() if grant.expires_at else None,
        "monthly_scan_limit": grant.monthly_scan_limit,
        "scans_used_this_month": grant.effective_scans_used(),
        "allowed_subjects": grant.allowed_subjects or [],
        "notes": grant.notes or "",
        "updated_at": grant.updated_at.isoformat() if grant.updated_at else None,
    }


def _record_audit(actor: User, teacher: User, action: str, details: dict, reason: str = "") -> None:
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=teacher.pk,
        action=action[:40],
        reason=(reason or "")[:500],
        details=details,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def auth_capabilities_view(request):
    """Return canonical EntitlementService capability flags for the signed-in user."""
    from apps.core.locale import resolve_lang
    from apps.exam_ecosystem.profiles import get_subject_capabilities

    payload = dict(EntitlementService.get_capabilities(request.user))
    lang = resolve_lang(request)
    subj_caps = get_subject_capabilities(request.user, lang=lang)
    payload["active_subject_code"] = subj_caps["subject_code"]
    payload["subject_capabilities"] = subj_caps
    return Response(payload, status=status.HTTP_200_OK)


@api_view(["GET", "POST", "PATCH", "DELETE"])
@permission_classes([IsPanelAdmin])
def panel_teacher_grants_view(request, teacher_id: int):
    """Strict Admin RBAC CRUD for per-teacher feature grants (e.g. titul_omr)."""
    teacher = get_object_or_404(User, pk=teacher_id)

    if request.method == "GET":
        grants = TeacherFeatureGrant.objects.filter(teacher=teacher).order_by("feature")
        return Response(
            {
                "teacher_id": teacher.pk,
                "teacher_email": teacher.email,
                "teacher_role": teacher.role,
                "results": [_serialize_grant(g) for g in grants],
            }
        )

    feature = str(request.data.get("feature") or TeacherFeatureGrant.Feature.TITUL_OMR).strip()
    valid_features = {c[0] for c in TeacherFeatureGrant.Feature.choices}
    if feature not in valid_features:
        return Response(
            {"detail": f"Noto'g'ri feature qiymati: {feature}"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if request.method == "DELETE":
        grant = TeacherFeatureGrant.objects.filter(teacher=teacher, feature=feature).first()
        if grant is None:
            return Response({"detail": "Ruxsat topilmadi."}, status=status.HTTP_404_NOT_FOUND)
        grant.is_active = False
        grant.save(update_fields=["is_active", "updated_at"])
        _record_audit(
            request.user,
            teacher,
            "teacher_grant_revoke",
            {"feature": feature, "grant_id": grant.pk},
            reason=str(request.data.get("notes") or "Revoked by admin"),
        )
        return Response(_serialize_grant(grant), status=status.HTTP_200_OK)

    # POST / PATCH — create or update grant
    expires_raw = request.data.get("expires_at")
    expires_at = None
    if expires_raw not in (None, ""):
        parsed = parse_datetime(str(expires_raw))
        if parsed is None:
            return Response(
                {"detail": "expires_at ISO datetime formatida bo'lishi kerak."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        expires_at = parsed

    limit_raw = request.data.get("monthly_scan_limit")
    monthly_scan_limit = None
    if limit_raw not in (None, ""):
        try:
            monthly_scan_limit = int(limit_raw)
            if monthly_scan_limit < 0:
                raise ValueError
        except (TypeError, ValueError):
            return Response(
                {"detail": "monthly_scan_limit manfiy bo'lmagan butun son bo'lishi kerak."},
                status=status.HTTP_400_BAD_REQUEST,
            )

    is_active = bool(request.data.get("is_active", True))
    allowed_subjects = request.data.get("allowed_subjects")
    if allowed_subjects is None:
        allowed_subjects = []
    elif not isinstance(allowed_subjects, list):
        return Response(
            {"detail": "allowed_subjects ro'yxat bo'lishi kerak."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    notes = str(request.data.get("notes") or "")[:1000]

    grant, created = TeacherFeatureGrant.objects.update_or_create(
        teacher=teacher,
        feature=feature,
        defaults={
            "is_active": is_active,
            "granted_by": request.user,
            "expires_at": expires_at,
            "monthly_scan_limit": monthly_scan_limit,
            "allowed_subjects": allowed_subjects,
            "notes": notes,
        },
    )
    action = "teacher_grant_enable" if is_active else "teacher_grant_revoke"
    _record_audit(
        request.user,
        teacher,
        action,
        {
            "feature": feature,
            "grant_id": grant.pk,
            "created": created,
            "is_active": is_active,
            "expires_at": grant.expires_at.isoformat() if grant.expires_at else None,
            "monthly_scan_limit": monthly_scan_limit,
        },
        reason=notes,
    )
    return Response(
        _serialize_grant(grant),
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )
