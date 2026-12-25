"""Large-group Teacher Exam Session & One-Click 1PL Rasch API views.

Routes:
  GET  /api/v1/teacher/groups/<group_id>/exams/
  POST /api/v1/teacher/groups/<group_id>/exams/open/
  GET  /api/v1/teacher/groups/<group_id>/exams/<test_id>/rasch-results/
  POST /api/v1/teacher/groups/<group_id>/exams/<test_id>/recalculate-rasch/
  GET  /api/v1/teacher/groups/<group_id>/exams/<test_id>/export-excel/
"""

from __future__ import annotations

import re

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.locale import resolve_lang
from apps.courses.models import Homework, StudentGroup
from apps.tests.group_rasch_service import (
    build_group_rasch_excel,
    build_group_rasch_report,
    can_manage_group,
    list_group_exams_summary,
)
from apps.tests.models import Test


def _safe_filename(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", (raw or "report")).strip("_")
    return cleaned[:48] or "group_rasch"


def _forbidden(request=None) -> Response:
    lang = resolve_lang(request) if request is not None else "uz"
    msgs = {
        "uz": "Faqat ushbu guruhning ustozi yoki administrator kira oladi.",
        "ru": "Доступ есть только у преподавателя этой группы или администратора.",
        "en": "Only the teacher of this group or an administrator can access this.",
    }
    return Response(
        {"detail": msgs[lang], "lang": lang},
        status=status.HTTP_403_FORBIDDEN,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def teacher_group_exams_list_view(request, group_id: int):
    """List exams linked to or available for a teacher's group."""
    group = get_object_or_404(StudentGroup, pk=group_id)
    if not can_manage_group(request.user, group):
        return _forbidden(request)
    return Response(
        {
            "group_id": group.pk,
            "group_name": group.name,
            "total_students": group.students.count(),
            "results": list_group_exams_summary(group),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def teacher_group_open_exam_view(request, group_id: int):
    """Open/assign any published exam for a specific group & return shareable links."""
    group = get_object_or_404(StudentGroup, pk=group_id)
    if not can_manage_group(request.user, group):
        return _forbidden(request)

    test_id = request.data.get("test_id")
    if not test_id:
        lang = resolve_lang(request)
        msg = {
            "uz": "test_id kiritilishi shart.",
            "ru": "Поле test_id обязательно.",
            "en": "test_id is required.",
        }[lang]
        return Response({"detail": msg, "lang": lang}, status=status.HTTP_400_BAD_REQUEST)
    test = get_object_or_404(Test, pk=test_id, is_active=True)

    # Create or reuse Homework link so the exam shows up inside the group cleanly
    hw, created = Homework.objects.get_or_create(
        group=group,
        test=test,
        defaults={
            "created_by": request.user,
            "title": test.title[:200],
            "due_date": timezone.now() + timezone.timedelta(days=7),
        },
    )

    invite_url = f"https://grandec.uz/tests/{test.pk}?group={group.pk}"
    telegram_url = f"https://t.me/uz_essaygrader_bot?start=test_{test.pk}_g_{group.pk}"
    return Response(
        {
            "ok": True,
            "created": created,
            "homework_id": hw.pk,
            "group_id": group.pk,
            "test_id": test.pk,
            "test_title": test.title,
            "invite_url": invite_url,
            "telegram_url": telegram_url,
            "total_students": group.students.count(),
        },
        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def teacher_group_rasch_results_view(request, group_id: int, test_id: int):
    """Return full group exam progress, Rasch results, missed items & item stats."""
    group = get_object_or_404(StudentGroup, pk=group_id)
    if not can_manage_group(request.user, group):
        return _forbidden(request)
    test = get_object_or_404(Test, pk=test_id)
    report = build_group_rasch_report(group, test, recalibrate=False, lang=resolve_lang(request))
    return Response(report, status=status.HTTP_200_OK)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def teacher_group_recalculate_rasch_view(request, group_id: int, test_id: int):
    """Run one-click 1PL Rasch calibration across ALL completed attempts in group/exam."""
    group = get_object_or_404(StudentGroup, pk=group_id)
    if not can_manage_group(request.user, group):
        return _forbidden(request)
    test = get_object_or_404(Test, pk=test_id)
    report = build_group_rasch_report(group, test, recalibrate=True, lang=resolve_lang(request))
    return Response(report, status=status.HTTP_200_OK)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def teacher_group_export_excel_view(request, group_id: int, test_id: int):
    """Download formula-safe 3-sheet .xlsx vedomost for the group exam."""
    group = get_object_or_404(StudentGroup, pk=group_id)
    if not can_manage_group(request.user, group):
        return _forbidden(request)
    test = get_object_or_404(Test, pk=test_id)
    lang = resolve_lang(request)
    report = build_group_rasch_report(group, test, recalibrate=False, lang=lang)
    xlsx_bytes = build_group_rasch_excel(report, lang=lang)
    fname = f"rasch_{_safe_filename(group.name)}_{test.pk}.xlsx"
    resp = HttpResponse(
        xlsx_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    resp["Content-Disposition"] = f'attachment; filename="{fname}"'
    return resp
