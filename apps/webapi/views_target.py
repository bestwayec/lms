"""Student Target Picker API — zero-migration persistence on ``Profile``.

GET   /api/v1/auth/target/ -> return saved target settings (localized in uz/ru/en)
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
from apps.core.locale import resolve_lang

TARGET_EXAM_TYPES_I18N: dict[str, dict[str, str]] = {
    "milliy_sertifikat": {"uz": "Milliy sertifikat", "ru": "Национальный сертификат", "en": "National Certificate"},
    "bmb": {"uz": "BMB", "ru": "BMB", "en": "BMB"},
    "attestatsiya": {"uz": "Attestatsiya", "ru": "Аттестация", "en": "Attestation"},
    "dtm": {"uz": "DTM", "ru": "ДТМ (ГЦТ)", "en": "DTM"},
}

TARGET_SUBJECTS_I18N: dict[str, dict[str, str]] = {
    "ona_tili": {"uz": "Ona tili", "ru": "Родной язык", "en": "Uzbek Language"},
    "matematika": {"uz": "Matematika", "ru": "Математика", "en": "Mathematics"},
    "ingliz_tili": {"uz": "Ingliz tili", "ru": "Английский язык", "en": "English"},
    "kimyo": {"uz": "Kimyo", "ru": "Химия", "en": "Chemistry"},
    "biologiya": {"uz": "Biologiya", "ru": "Биология", "en": "Biology"},
    "huquq": {"uz": "Huquq", "ru": "Право", "en": "Law"},
    "fizika": {"uz": "Fizika", "ru": "Физика", "en": "Physics"},
    "tarix": {"uz": "Tarix", "ru": "История", "en": "History"},
}

TARGET_EXAM_TYPES: dict[str, str] = {k: v["uz"] for k, v in TARGET_EXAM_TYPES_I18N.items()}
TARGET_SUBJECTS: dict[str, str] = {k: v["uz"] for k, v in TARGET_SUBJECTS_I18N.items()}

GOAL_WORD: dict[str, str] = {"uz": "Maqsad", "ru": "Цель", "en": "Target"}
INVALID_MSG: dict[str, str] = {
    "uz": "Noto'g'ri maqsad parametrlari.",
    "ru": "Неверные параметры цели.",
    "en": "Invalid target parameters.",
}

TARGET_GRADES: tuple[str, ...] = ("A+", "A", "B+", "B", "C+")

SUBJECT_TO_API_SUBJECT: dict[str, str] = {
    "ona_tili": "uzbek",
    "ingliz_tili": "english",
    "kimyo": "chemistry",
    "biologiya": "biology",
    "huquq": "law",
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


def serialize_student_target(profile: Profile | None, *, lang: str = "uz") -> dict[str, Any]:
    """Build canonical Student Target JSON from ``Profile`` localized in ``uz``/``ru``/``en``."""
    active_lang = resolve_lang(explicit=lang)
    prefs = getattr(profile, "subject_study_preferences", None)
    saved = prefs.get("student_target") if isinstance(prefs, dict) else None
    saved = saved if isinstance(saved, dict) else {}

    active_subj = getattr(profile, "active_subject", "uzbek") or "uzbek"
    raw_exam = str(saved.get("target_exam_type") or "").strip().lower()
    if raw_exam not in TARGET_EXAM_TYPES_I18N:
        existing_exam = str(getattr(profile, "exam_target", "") or "").lower()
        if "attest" in existing_exam:
            raw_exam = "attestatsiya"
        elif "dtm" in str(getattr(profile, "target_exam", "") or "").lower():
            raw_exam = "dtm"
        else:
            raw_exam = "milliy_sertifikat"

    raw_subj = str(saved.get("target_subject") or "").strip().lower()
    if raw_subj not in TARGET_SUBJECTS_I18N:
        raw_subj = API_SUBJECT_TO_TARGET_SUBJECT.get(active_subj, "ona_tili")

    raw_grade = str(saved.get("target_grade") or getattr(profile, "target_grade", "") or "A+").strip().upper()
    if raw_grade not in TARGET_GRADES:
        raw_grade = "A+"

    api_subject = SUBJECT_TO_API_SUBJECT.get(raw_subj, "uzbek")
    exam_labels = TARGET_EXAM_TYPES_I18N[raw_exam]
    subj_labels = TARGET_SUBJECTS_I18N[raw_subj]

    return {
        "target_exam_type": raw_exam,
        "target_subject": raw_subj,
        "target_grade": raw_grade,
        "api_subject": api_subject,
        "exam_type_label": exam_labels[active_lang],
        "subject_label": subj_labels[active_lang],
        "label": f"{subj_labels[active_lang]} · {exam_labels[active_lang]} · {GOAL_WORD[active_lang]}: {raw_grade}",
        "label_uz": f"{subj_labels['uz']} · {exam_labels['uz']} · Maqsad: {raw_grade}",
        "labels": {
            code: f"{subj_labels[code]} · {exam_labels[code]} · {GOAL_WORD[code]}: {raw_grade}"
            for code in ("uz", "ru", "en")
        },
        "lang": active_lang,
        "is_configured": bool(saved),
    }


class StudentTargetView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        profile, _ = Profile.objects.get_or_create(user=request.user)
        return Response(
            {
                **serialize_student_target(profile, lang=lang),
                "options": {
                    "exam_types": [{"value": k, "label": v[lang]} for k, v in TARGET_EXAM_TYPES_I18N.items()],
                    "subjects": [{"value": k, "label": v[lang]} for k, v in TARGET_SUBJECTS_I18N.items()],
                    "grades": list(TARGET_GRADES),
                },
            },
            status=status.HTTP_200_OK,
        )

    def patch(self, request: Request) -> Response:
        lang = resolve_lang(request)
        data = request.data if isinstance(request.data, dict) else {}
        profile, _ = Profile.objects.get_or_create(user=request.user)
        current = serialize_student_target(profile, lang=lang)

        exam_type = str(data.get("target_exam_type", current["target_exam_type"])).strip().lower()
        subject = str(data.get("target_subject", current["target_subject"])).strip().lower()
        grade = str(data.get("target_grade", current["target_grade"])).strip().upper()

        errors: dict[str, str] = {}
        if exam_type not in TARGET_EXAM_TYPES_I18N:
            errors["target_exam_type"] = ", ".join(TARGET_EXAM_TYPES_I18N)
        if subject not in TARGET_SUBJECTS_I18N:
            errors["target_subject"] = ", ".join(TARGET_SUBJECTS_I18N)
        if grade not in TARGET_GRADES:
            errors["target_grade"] = ", ".join(TARGET_GRADES)
        if errors:
            return Response({"detail": INVALID_MSG[lang], "code": "INVALID_TARGET", "errors": errors}, status=400)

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
        return Response(serialize_student_target(profile, lang=lang), status=status.HTTP_200_OK)
