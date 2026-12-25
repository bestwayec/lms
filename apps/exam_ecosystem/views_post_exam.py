"""Post-Exam Teacher Insights, Weak-Topic Homework & Center Analytics API views."""

from __future__ import annotations

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.courses.models import StudentGroup

from .i18n import eco_msg, resolve_lang
from .post_exam import (
    assign_weak_topic_homework,
    build_center_analytics_excel,
    can_manage_group_eco,
    get_center_analytics,
    get_group_post_exam_insights,
)


class GroupPostExamInsightsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, group_id: int) -> Response:
        group = get_object_or_404(StudentGroup, pk=group_id)
        if not can_manage_group_eco(request.user, group):
            return Response(
                {"code": "TIME_CONTROL_DENIED", "detail": eco_msg("TIME_CONTROL_DENIED", resolve_lang(request))},
                status=status.HTTP_403_FORBIDDEN,
            )
        raw_tid = request.query_params.get("test_id")
        test_id = int(raw_tid) if str(raw_tid or "").isdigit() else None
        return Response(get_group_post_exam_insights(group, test_id=test_id), status=status.HTTP_200_OK)


class AssignWeakTopicHomeworkView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request, group_id: int) -> Response:
        group = get_object_or_404(StudentGroup, pk=group_id)
        if not can_manage_group_eco(request.user, group):
            return Response(
                {"code": "TIME_CONTROL_DENIED", "detail": eco_msg("TIME_CONTROL_DENIED", resolve_lang(request))},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data if isinstance(request.data, dict) else {}
        source_tid = int(data["test_id"]) if str(data.get("test_id") or "").isdigit() else None
        source_live = int(data["live_session_id"]) if str(data.get("live_session_id") or "").isdigit() else None
        topic_slugs = data.get("topic_slugs") if isinstance(data.get("topic_slugs"), list) else None
        due_raw = data.get("due_at")
        due_at = parse_datetime(str(due_raw)) if due_raw else None
        hw = assign_weak_topic_homework(
            teacher=request.user,
            group=group,
            source_test_id=source_tid,
            source_live_session_id=source_live,
            topic_slugs=topic_slugs,
            question_count=int(data.get("question_count") or 15),
            difficulty=str(data.get("difficulty") or "mixed"),
            title=str(data.get("title") or ""),
            due_at=due_at,
        )
        return Response(
            {
                "id": hw.pk,
                "group_id": group.pk,
                "title": hw.title,
                "topic_slugs": hw.topic_slugs_json,
                "question_count": hw.question_count,
                "difficulty": hw.difficulty,
                "due_at": hw.due_at.isoformat() if hw.due_at else None,
            },
            status=status.HTTP_201_CREATED,
        )


class CenterAnalyticsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        center_id = request.query_params.get("center_id")
        payload, code = get_center_analytics(request.user, center_id=center_id, lang=lang)
        return Response(payload, status=code)


class CenterExportExcelView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request):
        lang = resolve_lang(request)
        center_id = request.query_params.get("center_id")
        payload, code = get_center_analytics(request.user, center_id=center_id, lang=lang)
        if code != 200:
            return Response(payload, status=code)
        xlsx = build_center_analytics_excel(payload)
        resp = HttpResponse(
            xlsx,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        scope_tag = payload.get("center_id") or "platform"
        resp["Content-Disposition"] = f'attachment; filename="grandec_center_{scope_tag}.xlsx"'
        return resp
