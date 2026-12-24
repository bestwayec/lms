"""Student Target Picker API — zero-migration persistence on ``Profile``.

GET   /api/v1/auth/target/ -> return saved target settings
PATCH /api/v1/auth/target/ -> validate & persist target_exam_type, target_subject, target_grade
"""

from __future__ import annotations

from typing import Any

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import Profile

TARGET_EXAM_TYPES: dict[str, str] = {
    "milliy_sertifikat": "Milliy sertifikat",
    "bmb": "BMB",
    "attestatsiya": "Attestatsiya",
    "dtm": "DTM",
}

TARGET_SUBJECTS: dict[str, str] = {
    "ona_tili": "Ona tili",
    "matematika": "Matematika",
    "ingliz_tili": "Ingliz tili",
    "kimyo": "Kimyo",
    "biologiya": "Biologiya",
    "huquq": "Huquq",
    "fizika": "Fizika",
    "tarix": "Tarix",
}

TARGET_GRADES: tuple[str, ...] = ("A+", "A", "B+", "B", "C+")

# Maps canonical Uzbek target_subject slugs to the 5 core Profile.active_subject slugs.
SUBJECT_TO_API_SUBJECT: dict[str, str] = {
    "ona_tili": "uzbek",
    "ingliz_tili": "english",
    "kimyo": "chemistry",
    "biologiya": "biology",
    "huquq": "law",
    # Extended subjects keep their exact slug in student_target + sub_subject
    "matematika": "uzbek",
    "fizika": "uzbek",
    "tarix": "uzbek",
}

API_SUBJECT_TO_TARGET_SUBJECT: dict[str, str] = {
    "uzbek": "ona_tili",
    "english": "ingliz_tili",
    "chemistry": "kimyo",
    "biology": "biologiya",
    "law": "huquq",
}

EXAM_TYPE_TO_PROFILE_TARGET: dict[str, str] = {
    "milliy_sertifikat": Profile.ExamTarget.NATIONAL_CERTIFICATE,
    "bmb": Profile.ExamTarget.NATIONAL_CERTIFICATE,
    "attestatsiya": Profile.ExamTarget.ATTESTATION,
    "dtm": Profile.ExamTarget.NATIONAL_CERTIFICATE,
}


def serialize_student_target(profile: Profile | None) -> dict[str, Any]:
    """Build canonical Student Target JSON from ``Profile``."""
    prefs = getattr(profile, "subject_study_preferences", None)
    saved = prefs.get("student_target") if isinstance(prefs, dict) else None
    saved = saved if isinstance(saved, dict) else {}

    active_subj = getattr(profile, "active_subject", "uzbek") or "uzbek"
    raw_exam = str(saved.get("target_exam_type") or "").strip().lower()
    if raw_exam not in TARGET_EXAM_TYPES:
        existing_exam = str(getattr(profile, "exam_target", "") or "").lower()
        if "attest" in existing_exam:
            raw_exam = "attestatsiya"
        elif "dtm" in str(getattr(profile, "target_exam", "") or "").lower():
            raw_exam = "dtm"
        else:
            raw_exam = "milliy_sertifikat"

    raw_subj = str(saved.get("target_subject") or "").strip().lower()
    if raw_subj not in TARGET_SUBJECTS:
        raw_subj = API_SUBJECT_TO_TARGET_SUBJECT.get(active_subj, "ona_tili")

    raw_grade = str(saved.get("target_grade") or getattr(profile, "target_grade", "") or "A+").strip().upper()
    if raw_grade not in TARGET_GRADES:
        raw_grade = "A+"

    api_subject = SUBJECT_TO_API_SUBJECT.get(raw_subj, "uzbek")
    exam_label = TARGET_EXAM_TYPES[raw_exam]
    subj_label = TARGET_SUBJECTS[raw_subj]

    return {
        "target_exam_type": raw_exam,
        "target_subject": raw_subj,
        "target_grade": raw_grade,
        "api_subject": api_subject,
        "exam_type_label": exam_label,
        "subject_label": subj_label,
        "label_uz": f"{subj_label} · {exam_label} · Maqsad: {raw_grade}",
        "is_configured": bool(saved),
    }


class StudentTargetView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        profile, _ = Profile.objects.get_or_create(user=request.user)
        return Response(
            {
                **serialize_student_target(profile),
                "options": {
                    "exam_types": [{"value": k, "label": v} for k, v in TARGET_EXAM_TYPES.items()],
                    "subjects": [{"value": k, "label": v} for k, v in TARGET_SUBJECTS.items()],
                    "grades": list(TARGET_GRADES),
                },
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request: Request) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        profile, _ = Profile.objects.get_or_create(user=request.user)
        current = serialize_student_target(profile)

        exam_type = str(data.get("target_exam_type", current["target_exam_type"])).strip().lower()
        subject = str(data.get("target_subject", current["target_subject"])).strip().lower()
        grade = str(data.get("target_grade", current["target_grade"])).strip().upper()

        errors: dict[str, str] = {}
        if exam_type not in TARGET_EXAM_TYPES:
            errors["target_exam_type"] = f"Ruxsat etilgan qiymatlar: {', '.join(TARGET_EXAM_TYPES)}"
        if subject not in TARGET_SUBJECTS:
            errors["target_subject"] = f"Ruxsat etilgan qiymatlar: {', '.join(TARGET_SUBJECTS)}"
        if grade not in TARGET_GRADES:
            errors["target_grade"] = f"Ruxsat etilgan qiymatlar: {', '.join(TARGET_GRADES)}"
        if errors:
            return Response({"detail": "Noto'g'ri maqsad parametrlari.", "errors": errors}, status=400)

        prefs = dict(profile.subject_study_preferences) if isinstance(profile.subject_study_preferences, dict) else {}
        prefs["student_target"] = {
            "target_exam_type": exam_type,
            "target_subject": subject,
            "target_grade": grade,
        }
        profile.subject_study_preferences = prefs
        profile.active_subject = SUBJECT_TO_API_SUBJECT[subject]
        profile.exam_target = (
            Profile.ExamTarget.IELTS
            if subject == "ingliz_tili" and exam_type in ("milliy_sertifikat", "bmb")
            else EXAM_TYPE_TO_PROFILE_TARGET[exam_type]
        )
        profile.target_exam = exam_type
        profile.target_grade = grade
        if subject in ("matematika", "fizika", "tarix"):
            profile.sub_subject = subject
        profile.onboarding_completed = True
        profile.save(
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
        return Response(serialize_student_target(profile), status=status.HTTP_200_OK)
