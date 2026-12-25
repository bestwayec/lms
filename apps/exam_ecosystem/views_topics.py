"""Topical Mastery & Anti-Pigeonholing Drill API views."""

from __future__ import annotations

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .mastery import build_topic_drill_attempt, get_topics_overview


class TopicsOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        subject_param = request.query_params.get("subject")
        payload = get_topics_overview(request.user, subject_code=subject_param)
        return Response(payload, status=status.HTTP_200_OK)


class StartTopicDrillView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        subject_code = data.get("subject") or data.get("subject_code")
        mode = str(data.get("mode") or "recommended").strip().lower()
        topic_slugs = data.get("topic_slugs") if isinstance(data.get("topic_slugs"), list) else None
        difficulty = str(data.get("difficulty") or "all").strip().lower()
        try:
            count = int(data.get("question_count") or 10)
        except (TypeError, ValueError):
            count = 10
        try:
            payload = build_topic_drill_attempt(
                request.user,
                subject_code=subject_code,
                mode=mode,
                topic_slugs=topic_slugs,
                difficulty=difficulty,
                question_count=count,
            )
        except ValueError as exc:
            return Response({"code": str(exc), "detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload, status=status.HTTP_201_CREATED)
