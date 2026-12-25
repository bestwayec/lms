"""Profile-only Active Subject & Exam Direction API.

GET   /api/v1/profile/active-subject/
PATCH /api/v1/profile/active-subject/   (409 lock if IN_PROGRESS attempt exists)
"""

from __future__ import annotations

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Profile

from .i18n import eco_msg, exam_type_label, resolve_lang
from .profiles import (
    ALLOWED_EXAM_TYPES,
    ALLOWED_TARGET_GRADES,
    get_active_attempt_for_user,
    get_subject_capabilities,
    legacy_subject_for,
    list_subject_profiles,
    normalize_subject_code,
    resolve_user_active_subject_code,
)

EXAM_TYPE_TO_PROFILE_TARGET: dict[str, str] = {
    "milliy_sertifikat": Profile.ExamTarget.NATIONAL_CERTIFICATE,
    "bmb": Profile.ExamTarget.NATIONAL_CERTIFICATE,
    "attestatsiya": Profile.ExamTarget.ATTESTATION,
    "dtm": Profile.ExamTarget.NATIONAL_CERTIFICATE,
    "ielts": Profile.ExamTarget.IELTS,
    "multilevel": Profile.ExamTarget.MULTILEVEL,
}


def _resolve_exam_type_and_grade(profile: Profile, subject_code: str) -> tuple[str, str]:
    prefs = profile.subject_study_preferences if isinstance(profile.subject_study_preferences, dict) else {}
    target = prefs.get("student_target") if isinstance(prefs.get("student_target"), dict) else {}
    raw_exam = str(target.get("target_exam_type") or profile.target_exam or "").strip().lower()
    if raw_exam not in ALLOWED_EXAM_TYPES:
        raw_exam = "multilevel" if subject_code == "ingliz_tili" else "milliy_sertifikat"
    raw_grade = str(target.get("target_grade") or profile.target_grade or "A+").strip().upper()
    if raw_grade not in ALLOWED_TARGET_GRADES:
        raw_grade = "A+"
    return raw_exam, raw_grade


def _build_payload(user, *, lang: str) -> dict:
    profile, _ = Profile.objects.get_or_create(user=user)
    user.profile = profile
    code = resolve_user_active_subject_code(user)
    exam_type, target_grade = _resolve_exam_type_and_grade(profile, code)
    caps = get_subject_capabilities(user, lang=lang)
    active_attempt = get_active_attempt_for_user(user)
    available = list_subject_profiles(include_inactive=False, lang=lang)

    return {
        "subject_code": code,
        "legacy_subject": legacy_subject_for(code),
        "exam_type": exam_type,
        "exam_type_label": exam_type_label(exam_type, lang),
        "target_grade": target_grade,
        "subject_capabilities": caps,
        "available_subjects": available,
        "has_active_attempt": active_attempt is not None,
        "active_attempt_id": active_attempt.pk if active_attempt is not None else None,
        "exam_type_options": [
            {"value": et, "label": exam_type_label(et, lang)} for et in ALLOWED_EXAM_TYPES
        ],
        "target_grade_options": list(ALLOWED_TARGET_GRADES),
    }


class ActiveSubjectView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        return Response(_build_payload(request.user, lang=lang), status=status.HTTP_200_OK)

    def patch(self, request: Request) -> Response:
        lang = resolve_lang(request)
        data = request.data if isinstance(request.data, dict) else {}

        # Active Attempt Lock — reject switching subjects while an exam is running.
        active_attempt = get_active_attempt_for_user(request.user)
        if active_attempt is not None:
            return Response(
                {
                    "code": "ACTIVE_ATTEMPT_IN_PROGRESS",
                    "detail": eco_msg("ACTIVE_ATTEMPT_IN_PROGRESS", lang),
                    "attempt_id": active_attempt.pk,
                },
                status=status.HTTP_409_CONFLICT,
            )

        profile, _ = Profile.objects.get_or_create(user=request.user)
        request.user.profile = profile
        current_code = resolve_user_active_subject_code(request.user)
        current_exam, current_grade = _resolve_exam_type_and_grade(profile, current_code)

        raw_subject = data.get("subject_code", current_code)
        subject_code = normalize_subject_code(str(raw_subject or ""))
        if not subject_code:
            return Response(
                {"code": "SUBJECT_NOT_FOUND", "detail": eco_msg("SUBJECT_NOT_FOUND", lang)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        available_codes = {s["subject_code"] for s in list_subject_profiles(include_inactive=False, lang=lang)}
        if subject_code not in available_codes:
            return Response(
                {"code": "SUBJECT_NOT_FOUND", "detail": eco_msg("SUBJECT_NOT_FOUND", lang)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        exam_type = str(data.get("exam_type", current_exam)).strip().lower()
        if exam_type not in ALLOWED_EXAM_TYPES:
            return Response(
                {"code": "INVALID_EXAM_TYPE", "detail": eco_msg("INVALID_EXAM_TYPE", lang)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        target_grade = str(data.get("target_grade", current_grade)).strip().upper()
        if target_grade not in ALLOWED_TARGET_GRADES:
            return Response(
                {"code": "INVALID_TARGET_GRADE", "detail": eco_msg("INVALID_TARGET_GRADE", lang)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        legacy_subj = legacy_subject_for(subject_code)
        with transaction.atomic():
            locked = Profile.objects.select_for_update().get(pk=profile.pk)
            prefs = dict(locked.subject_study_preferences) if isinstance(locked.subject_study_preferences, dict) else {}
            prefs["active_subject_code"] = subject_code
            prefs["student_target"] = {
                "target_exam_type": exam_type,
                "target_subject": subject_code,
                "target_grade": target_grade,
            }
            locked.subject_study_preferences = prefs
            locked.active_subject = legacy_subj
            locked.exam_target = EXAM_TYPE_TO_PROFILE_TARGET[exam_type]
            locked.target_exam = exam_type
            locked.target_grade = target_grade
            if subject_code in ("matematika", "fizika", "tarix", "geografiya"):
                locked.sub_subject = subject_code
            else:
                locked.sub_subject = ""
            locked.onboarding_completed = True
            locked.save(
                update_fields=[
                    "subject_study_preferences",
                    "active_subject",
                    "exam_target",
                    "target_exam",
                    "target_grade",
                    "sub_subject",
                    "onboarding_completed",
                ]
            )
            request.user.profile = locked

        payload = _build_payload(request.user, lang=lang)
        payload["message"] = eco_msg("SUBJECT_SWITCHED", lang)
        return Response(payload, status=status.HTTP_200_OK)
