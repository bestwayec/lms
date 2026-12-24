"""Zero-PII AI Exam Result Analysis API.

POST /api/v1/results/<int:result_id>/ai-analysis/

RBAC:
  - Result owner (student)
  - Platform admin / superuser
  - Teacher of a group the student belongs to (or test creator)
  - Everyone else: 403 Forbidden
"""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.accounts.access import is_platform_admin
from apps.courses.models import StudentGroup
from apps.results.models import Result
from apps.tests.ai_analysis import analyze_exam_result, build_anonymized_summary
from apps.tests.rasch_engine import RaschEngine
from apps.webapi.permissions_entitlements import RequiresProOrPremium


class _AiAnalysisThrottle(UserRateThrottle):
    scope = "essay-submit"


def _can_view_result(user, result: Result) -> bool:
    if not user or not user.is_authenticated:
        return False
    if result.student_id == user.pk:
        return True
    if is_platform_admin(user) or getattr(user, "is_superuser", False):
        return True
    if getattr(user, "role", None) == "teacher":
        if result.test and result.test.created_by_id == user.pk:
            return True
        if StudentGroup.objects.filter(teacher=user, students=result.student_id).exists():
            return True
    return False


@api_view(["POST", "GET"])
@permission_classes([IsAuthenticated, RequiresProOrPremium])
@throttle_classes([_AiAnalysisThrottle])
def result_ai_analysis_view(request, result_id: int):
    """Return cached or freshly generated zero-PII AI exam analysis."""
    result = get_object_or_404(
        Result.objects.select_related("test", "student", "attempt"),
        pk=result_id,
    )
    if not _can_view_result(request.user, result):
        return Response(
            {"detail": "Ushbu natija tahlilini ko'rishga ruxsat yo'q."},
            status=status.HTTP_403_FORBIDDEN,
        )

    section_scores = list(result.section_scores.all()) if hasattr(result, "section_scores") else []
    strong_topics: list[str] = []
    missed_topics: list[str] = []
    for s in section_scores:
        maximum = float(s.maximum or 0)
        if maximum <= 0:
            continue
        pct = (float(s.earned or 0) / maximum) * 100.0
        name = str(s.section_name or s.section_code or "")
        if pct >= 70.0:
            strong_topics.append(name)
        else:
            missed_topics.append(name)

    student = result.student
    context_pii = {
        "first_name": getattr(student, "first_name", ""),
        "last_name": getattr(student, "last_name", ""),
        "full_name": student.get_full_name() if hasattr(student, "get_full_name") else "",
        "username": getattr(student, "username", ""),
        "email": getattr(student, "email", ""),
        "phone": getattr(student, "phone", ""),
        "telegram_id": getattr(student, "telegram_id", ""),
    }

    is_calibrated = False
    try:
        is_calibrated = RaschEngine.is_calibrated(result.test_id)
    except Exception:
        is_calibrated = False

    total_q = max(int(result.total_questions or 0), 1)
    accuracy_pct = (int(result.correct_answers or 0) / total_q) * 100.0
    level = str(result.rasch_grade or "")

    summary = build_anonymized_summary(
        subject=getattr(result.test, "subject", "uzbek"),
        raw_score=float(result.score or 0),
        max_score=float(result.max_score or 0),
        percentage=float(result.percentage or 0),
        accuracy_pct=accuracy_pct,
        level=level,
        is_calibrated=is_calibrated,
        missed_topics=missed_topics,
        strong_topics=strong_topics,
        context_pii=context_pii,
    )

    force_refresh = request.method == "POST" and str(request.data.get("refresh", "")).lower() in ("1", "true")
    payload = analyze_exam_result(
        cache_key_id=f"result:{result.pk}",
        summary=summary,
        force_refresh=force_refresh,
    )
    http_status = status.HTTP_200_OK if payload.get("ok") else status.HTTP_503_SERVICE_UNAVAILABLE
    return Response(payload, status=http_status)
