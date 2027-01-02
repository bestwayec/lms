"""Topical Mastery, Anti-Pigeonholing Drill & Admin Curriculum Topic Manager API views."""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .i18n import resolve_lang
from .mastery import (
    TopicDrillError,
    build_topic_drill_attempt,
    clean_slug_text,
    get_subject_topic_catalog,
    get_topics_overview,
)
from .models import CurriculumTopic
from .permissions import IsEcosystemSuperadmin
from .profiles import normalize_subject_code

_DRILL_ERROR_MESSAGES: dict[str, dict[str, str]] = {
    "NO_DRILL_QUESTIONS": {
        "uz": "Bu mavzu bo‘yicha hali savollar qo‘shilmagan. Tez orada yangi mashqlar joylanadi.",
        "ru": "По этой теме пока нет доступных вопросов. Новые задания скоро появятся.",
        "en": "No practice questions are available for this topic yet. New questions are coming soon.",
    },
    "DRILL_REQUIRES_PLAN": {
        "uz": "Bu mavzudagi savollar faqat Pro/Premium obuna yoki ustoz kodi orqali ochiladi.",
        "ru": "Вопросы по этой теме доступны только по подписке Pro/Premium или коду учителя.",
        "en": "Questions for this topic require a Pro/Premium plan or a teacher access code.",
    },
}


class TopicsOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        subject_param = request.query_params.get("subject")
        lang = resolve_lang(request)
        payload = get_topics_overview(request.user, subject_code=subject_param, lang=lang)
        return Response(payload, status=status.HTTP_200_OK)


class StartTopicDrillView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        lang = resolve_lang(request)
        data = request.data if isinstance(request.data, dict) else {}
        subject_code = data.get("subject") or data.get("subject_code")
        raw_mode = str(data.get("mode") or "").strip().lower()
        topic_slugs_raw = data.get("topic_slugs")
        topic_slugs: list[str] | None = None
        if isinstance(topic_slugs_raw, list):
            topic_slugs = [str(x).strip() for x in topic_slugs_raw if str(x).strip()]
        elif isinstance(data.get("topic_slug"), str) and data.get("topic_slug", "").strip():
            topic_slugs = [data["topic_slug"].strip()]
        mode = raw_mode or ("manual" if topic_slugs else "recommended")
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
        except TopicDrillError as exc:
            msg_map = _DRILL_ERROR_MESSAGES.get(exc.code, {})
            detail = msg_map.get(lang) or msg_map.get("uz") or exc.detail
            return Response(
                {"code": exc.code, "detail": detail},
                status=exc.http_status,
            )
        except ValueError as exc:
            code = str(exc)
            msg_map = _DRILL_ERROR_MESSAGES.get(code, {})
            detail = msg_map.get(lang) or msg_map.get("uz") or code
            return Response({"code": code, "detail": detail}, status=status.HTTP_400_BAD_REQUEST)
        return Response(payload, status=status.HTTP_201_CREATED)


def _serialize_curriculum_topic(topic: CurriculumTopic) -> dict:
    return {
        "id": topic.pk,
        "subject_code": topic.subject_code,
        "slug": topic.slug,
        "title_uz": topic.title_uz,
        "title_ru": topic.title_ru,
        "title_en": topic.title_en,
        "section_title": topic.section_title,
        "sort_order": topic.sort_order,
        "is_active": topic.is_active,
    }


class PanelCurriculumTopicsView(APIView):
    """GET/POST /api/v1/panel/curriculum-topics/ — Admin Topic Manager."""

    permission_classes = [IsEcosystemSuperadmin]

    def get(self, request: Request) -> Response:
        lang = resolve_lang(request)
        raw_subj = request.query_params.get("subject") or "ona_tili"
        code = normalize_subject_code(raw_subj) or "ona_tili"
        catalog = get_subject_topic_catalog(code, lang=lang)
        return Response({"subject_code": code, "results": catalog}, status=status.HTTP_200_OK)

    def post(self, request: Request) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        code = normalize_subject_code(str(data.get("subject_code") or data.get("subject") or "ona_tili")) or "ona_tili"
        title_uz = str(data.get("title_uz") or data.get("name") or data.get("title") or "").strip()[:200]
        if not title_uz:
            return Response(
                {"code": "TITLE_REQUIRED", "detail": "Mavzu nomi kiritilishi shart."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        raw_slug = str(data.get("slug") or title_uz).strip()
        slug = clean_slug_text(raw_slug)
        if not slug:
            return Response(
                {"code": "INVALID_SLUG", "detail": "Mavzu kodi (slug) noto'g'ri."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        title_ru = str(data.get("title_ru") or "").strip()[:200]
        title_en = str(data.get("title_en") or "").strip()[:200]
        section_title = str(data.get("section_title") or data.get("category") or "").strip()[:160]
        try:
            sort_order = max(0, min(999, int(data.get("sort_order") or 100)))
        except (TypeError, ValueError):
            sort_order = 100

        obj, created = CurriculumTopic.objects.update_or_create(
            subject_code=code,
            slug=slug,
            defaults={
                "title_uz": title_uz,
                "title_ru": title_ru,
                "title_en": title_en,
                "section_title": section_title,
                "sort_order": sort_order,
                "is_active": True,
            },
        )
        return Response(
            _serialize_curriculum_topic(obj),
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class PanelCurriculumTopicDetailView(APIView):
    """PATCH/DELETE /api/v1/panel/curriculum-topics/<int:pk>/ — Rename, reorder, or remove custom topic."""

    permission_classes = [IsEcosystemSuperadmin]

    def patch(self, request: Request, pk: int) -> Response:
        topic = get_object_or_404(CurriculumTopic, pk=pk)
        data = request.data if isinstance(request.data, dict) else {}
        updated_fields: list[str] = []

        for field, max_len in (
            ("title_uz", 200),
            ("title_ru", 200),
            ("title_en", 200),
            ("section_title", 160),
        ):
            if field in data:
                val = str(data.get(field) or "").strip()[:max_len]
                if field == "title_uz" and not val:
                    continue
                setattr(topic, field, val)
                updated_fields.append(field)
        if "category" in data and "section_title" not in data:
            topic.section_title = str(data.get("category") or "").strip()[:160]
            updated_fields.append("section_title")
        if "name" in data and "title_uz" not in data:
            val = str(data.get("name") or "").strip()[:200]
            if val:
                topic.title_uz = val
                updated_fields.append("title_uz")
        if "sort_order" in data:
            try:
                topic.sort_order = max(0, min(999, int(data["sort_order"])))
                updated_fields.append("sort_order")
            except (TypeError, ValueError):
                pass
        if "is_active" in data:
            topic.is_active = bool(data["is_active"])
            updated_fields.append("is_active")

        if updated_fields:
            topic.save(update_fields=[*set(updated_fields), "updated_at"])
        return Response(_serialize_curriculum_topic(topic), status=status.HTTP_200_OK)

    def delete(self, request: Request, pk: int) -> Response:
        topic = get_object_or_404(CurriculumTopic, pk=pk)
        topic.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
