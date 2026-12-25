"""RBAC & subject-capability guards for GRANDEC Test Ecosystem 2.0."""

from __future__ import annotations

from django.http import JsonResponse
from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.accounts.access import is_platform_admin

from .i18n import eco_msg, resolve_lang
from .profiles import is_essay_supported_for_user


class EssayNotSupportedForSubjectError(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "ESSAY_NOT_SUPPORTED_FOR_SUBJECT"

    def __init__(self, subject_code: str, lang: str = "uz"):
        detail = {
            "code": "ESSAY_NOT_SUPPORTED_FOR_SUBJECT",
            "detail": eco_msg("ESSAY_NOT_SUPPORTED_FOR_SUBJECT", lang),
            "subject_code": subject_code,
        }
        super().__init__(detail=detail, code="ESSAY_NOT_SUPPORTED_FOR_SUBJECT")


def _is_staff_reviewer(user) -> bool:
    """Teachers, center admins, and platform admins remain unrestricted for review/grading."""
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return bool(
        is_platform_admin(user)
        or getattr(user, "is_superuser", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "role", "") in ("teacher", "admin", "center_admin")
    )


def essay_subject_guard_response(request, *, drf: bool = True):
    """Return a 403 Response/JsonResponse if a student's active subject forbids essays."""
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False) or _is_staff_reviewer(user):
        return None
    allowed, subject_code = is_essay_supported_for_user(user)
    if allowed:
        return None
    lang = resolve_lang(request)
    payload = {
        "code": "ESSAY_NOT_SUPPORTED_FOR_SUBJECT",
        "detail": eco_msg("ESSAY_NOT_SUPPORTED_FOR_SUBJECT", lang),
        "subject_code": subject_code,
    }
    if drf:
        return Response(payload, status=status.HTTP_403_FORBIDDEN)
    return JsonResponse(payload, status=403)


class RequiresEssaySupportedSubject(BasePermission):
    """Allow student essay creation/submission ONLY for subjects with has_essay_module=True."""

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        if _is_staff_reviewer(user):
            return True
        allowed, subject_code = is_essay_supported_for_user(user)
        if allowed:
            return True
        raise EssayNotSupportedForSubjectError(subject_code, lang=resolve_lang(request))


class IsEcosystemSuperadmin(BasePermission):
    """Strict Superadmin / Platform Admin gate for SubjectExamProfile edits."""

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        return bool(is_platform_admin(user) or getattr(user, "is_superuser", False))
