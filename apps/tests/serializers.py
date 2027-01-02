"""
Tests serializers — Test, Question, Attempt, SaveAnswer.

Architecture:
    - TestListSerializer: lightweight for list views.
    - TestDetailSerializer: nested questions + choices (for student view).
    - AttemptSerializer: attempt status + timer info.
    - SaveAnswerSerializer: validates choice_ids.
    - QuestionResultSerializer: per-question grading result.
"""

from __future__ import annotations

import logging

from typing import Any

from rest_framework import serializers

from .models import Choice, Question, Test, TestAttempt

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Choice Serializer
# ---------------------------------------------------------------------------


class ChoiceSerializer(serializers.ModelSerializer):
    """Variant serializer — student uchun is_correct yashirilgan."""

    class Meta:
        model = Choice
        fields = ["id", "text", "position"]


class ChoiceDetailSerializer(serializers.ModelSerializer):
    """Variant serializer — admin/teacher uchun is_correct ko'rinadi."""

    class Meta:
        model = Choice
        fields = ["id", "text", "is_correct", "position"]


# ---------------------------------------------------------------------------
# Question Serializers
# ---------------------------------------------------------------------------


class QuestionStudentSerializer(serializers.ModelSerializer):
    """
    Savol serializer — student ko'rinishi.
    To'g'ri javob yashirilgan, variantlar aralashtirilgan bo'lishi mumkin.
    """

    choices = ChoiceSerializer(many=True, read_only=True)

    class Meta:
        model = Question
        fields = [
            "id",
            "passage",
            "text",
            "question_type",
            "points",
            "position",
            "choices",
        ]


class QuestionAdminSerializer(serializers.ModelSerializer):
    """Savol serializer — admin/teacher ko'rinishi."""

    choices = ChoiceDetailSerializer(many=True, read_only=True)

    class Meta:
        model = Question
        fields = [
            "id",
            "text",
            "question_type",
            "points",
            "explanation",
            "position",
            "choices",
        ]


# ---------------------------------------------------------------------------
# Test Serializers
# ---------------------------------------------------------------------------


def _rng(seed: Any):
    """Per-attempt RNG: shuffled order is random per student but stable across
    refresh/resume (an unseeded shuffle reordered questions and options on every
    request, so 'question 5' could become 'question 2' mid-exam)."""
    import random

    return random.Random(str(seed)) if seed is not None else random.Random()


def _question_shuffle_group_key(q: Any) -> tuple[Any, ...] | None:
    """Group key for questions that must stay contiguous (e.g. shared reading passage)."""
    rp_id = getattr(q, "reading_passage_id", None)
    if rp_id:
        return ("rp", rp_id)
    grp_id = getattr(q, "group_id", None)
    if grp_id:
        return ("grp", grp_id)
    passage_txt = (getattr(q, "passage", "") or "").strip()
    if passage_txt:
        return ("txt", passage_txt[:120])
    return None


def _order_questions(queryset, shuffle: bool, seed: Any = None) -> list:
    """Deterministic order unless the test shuffles (passage- and section-aware)."""
    try:
        items = list(queryset)
        if not shuffle or len(items) <= 1:
            return items

        # Partition by section_id (preserving section order) so multi-section exams
        # never mix Listening/Reading/Writing questions across sections.
        section_order: list[Any] = []
        by_section: dict[Any, list[Any]] = {}
        for q in items:
            sec_key = getattr(q, "section_id", None)
            if sec_key not in by_section:
                section_order.append(sec_key)
                by_section[sec_key] = []
            by_section[sec_key].append(q)

        rng = _rng(f"q:{seed}" if seed is not None else None)
        ordered: list[Any] = []
        for sec_key in section_order:
            sec_items = by_section[sec_key]
            # Keep passage-grouped questions together in their authored order
            units: list[list[Any]] = []
            group_unit_idx: dict[tuple[Any, ...], int] = {}
            for q in sec_items:
                gkey = _question_shuffle_group_key(q)
                if gkey is None:
                    units.append([q])
                elif gkey in group_unit_idx:
                    units[group_unit_idx[gkey]].append(q)
                else:
                    group_unit_idx[gkey] = len(units)
                    units.append([q])
            rng.shuffle(units)
            for unit in units:
                ordered.extend(unit)
        return ordered
    except Exception as exc:
        logger.warning("Error ordering questions: %s", exc)
        return []


def _passage_payload(passage) -> dict[str, Any] | None:
    """Passage content for students — text only, never answer keys."""
    if not passage:
        return None
    try:
        if isinstance(passage, str):
            if not passage.strip():
                return None
            return {
                "id": 0,
                "title": "",
                "content": passage,
                "audio_url": "",
                "source": "",
                "order": 0,
            }
        return {
            "id": getattr(passage, "id", 0) or 0,
            "title": getattr(passage, "title", "") or "",
            "content": getattr(passage, "content", "") or "",
            "stimulus_ref": getattr(passage, "stimulus_ref", "") or "",
            "audio_url": getattr(passage, "audio_url", "") or "",
            "source": getattr(passage, "source", "") or "",
            "order": getattr(passage, "order", 0) or 0,
        }
    except Exception as exc:
        logger.warning("Error serializing passage: %s", exc)
        return None


_ANSWER_KEY_FIELDS = {
    "correct_answer", "correct_text", "answer", "answers", "accepted_answers",
    "explanation", "evidence", "is_correct", "answer_key",
}


def _student_safe_config(value):
    """Remove answer-bearing fields at every level of student-visible config."""
    if isinstance(value, dict):
        return {
            key: _student_safe_config(item)
            for key, item in value.items()
            if not isinstance(key, str) or key.lower() not in _ANSWER_KEY_FIELDS
        }
    if isinstance(value, list):
        return [_student_safe_config(item) for item in value]
    return value


def _student_question_payload(
    q,
    *,
    shuffle_choices: bool,
    saved: dict[str, Any] | None = None,
    seed: Any = None,
    allow_listening_hints: bool = False,
    practice_explanation: bool = False,
) -> dict[str, Any]:
    """One question for student APIs. NEVER includes answer keys:
    no is_correct, no accepted gap answers, no matching mappings.

    ``practice_explanation`` is the single exception: a practice/study attempt
    may carry the authored ``explanation`` so the student can learn in the
    moment. Graded (strict) attempts never set it.
    """
    saved = saved or {}
    try:
        choices = list(q.choices.all())
    except Exception:
        choices = []
    if shuffle_choices:
        _rng(f"c:{seed}:{q.id}" if seed is not None else None).shuffle(choices)

    passage_obj = getattr(q, "reading_passage", None)
    if not passage_obj and getattr(q, "passage", None):
        passage_obj = q.passage

    from django.core.files.storage import default_storage

    raw_config = getattr(q, "config", {}) or {}
    safe_config = _student_safe_config(raw_config) if isinstance(raw_config, dict) else {}

    q_image_url = ""
    if safe_config.get("image_path"):
        try:
            q_image_url = default_storage.url(str(safe_config["image_path"]))
        except Exception:
            q_image_url = ""
    option_image_urls: list[str] = []
    if isinstance(safe_config.get("option_images"), list):
        for p in safe_config["option_images"]:
            if p:
                try:
                    option_image_urls.append(default_storage.url(str(p)))
                except Exception:
                    option_image_urls.append("")
            else:
                option_image_urls.append("")

    raw_qtype = getattr(q, "question_type", "single") or "single"
    qtype_norm = raw_qtype.lower()

    explanation_text = ""
    if practice_explanation:
        explanation_text = (getattr(q, "explanation", "") or "").strip()

    payload: dict[str, Any] = {
        "id": getattr(q, "id", 0),
        "text": getattr(q, "text", "") or "",
        "question_type": raw_qtype,
        "points": getattr(q, "points", 1) or 1,
        "position": getattr(q, "position", 1) or 1,
        "section_id": getattr(q, "section_id", None),
        "group_id": getattr(q, "group_id", None),
        "passage": _passage_payload(passage_obj),
        "choices": [
            {
                "id": getattr(c, "id", 0),
                "text": getattr(c, "text", "") or "",
                "position": getattr(c, "position", 0) or 0,
            }
            for c in choices
        ],
        "config": safe_config,
        "multi_select": bool(safe_config.get("multiple_answers")) or qtype_norm == "multiple",
        **({"image_url": q_image_url} if q_image_url else {}),
        **({"option_images": option_image_urls} if any(option_image_urls) else {}),
        **({"table": safe_config["table"]} if isinstance(safe_config.get("table"), dict) else {}),
        **(
            {"subparts": [str(sp) for sp in safe_config["subparts"]]}
            if isinstance(safe_config.get("subparts"), list) and safe_config["subparts"]
            else {}
        ),
        **(
            {"audio_start_sec": getattr(q, "audio_start_sec", None)}
            if allow_listening_hints and getattr(q, "audio_start_sec", None) is not None
            else {}
        ),
        **({"explanation": explanation_text} if explanation_text else {}),
    }

    qtype = qtype_norm
    if qtype in ("gap_fill", "inline_gap_fill"):
        gap_blanks = getattr(q, "gap_blanks", None)
        try:
            payload["gaps"] = (
                [
                    {"position": pos}
                    for pos in sorted(
                        {getattr(b, "position", 1) for b in gap_blanks.all()}
                    )
                ]
                if gap_blanks
                else []
            )
        except Exception:
            payload["gaps"] = []
        payload["gap_answers"] = saved.get("gap_answers", {})
    elif qtype in ("matching", "matching_matrix"):
        matching_prompts = getattr(q, "matching_prompts", None)
        try:
            payload["prompts"] = (
                [
                    {
                        "id": getattr(p, "id", 0),
                        "text": getattr(p, "text", "") or "",
                        "position": getattr(p, "position", 0) or 0,
                    }
                    for p in sorted(
                        matching_prompts.all(), key=lambda p: getattr(p, "position", 0)
                    )
                ]
                if matching_prompts
                else []
            )
        except Exception:
            payload["prompts"] = []

        matching_options = getattr(q, "matching_options", None)
        try:
            options = list(matching_options.all()) if matching_options else []
        except Exception:
            options = []
        if shuffle_choices:
            _rng(f"m:{seed}:{q.id}" if seed is not None else None).shuffle(options)
        payload["matching_options"] = [
            {"id": getattr(o, "id", 0), "text": getattr(o, "text", "") or ""}
            for o in options
        ]
        payload["matching"] = saved.get("matching", {})
    elif qtype == "written":
        cfg = getattr(q, "config", None) or {}
        payload["written"] = {
            "min_words": int(cfg.get("min_words", 0) or 0),
            "max_words": int(cfg.get("max_words", 0) or 0),
        }
        payload["written_text"] = saved.get("written_text", "")
        payload["written_word_count"] = saved.get("written_word_count", 0)
    else:
        payload["selected_choice_ids"] = saved.get("selected_choice_ids", [])
        payload["text_answer"] = saved.get("text_answer", "")
    return payload


def _sections_payload(test, only_section_id: int | None = None) -> list[dict[str, Any]]:
    if not test or not hasattr(test, "sections"):
        return []
    try:
        sections = test.sections.order_by("order")
        if only_section_id:
            sections = sections.filter(id=only_section_id)
        return [
            {
                "id": getattr(s, "id", 0),
                "name": getattr(s, "name", "") or "",
                "code": getattr(s, "code", "") or "",
                "audio_url": getattr(s, "audio_url", "") or "",
                "order": getattr(s, "order", 0) or 0,
                "duration_minutes": getattr(s, "duration_minutes", 0) or 0,
                "weight": str(getattr(s, "weight", 1)),
            }
            for s in sections
        ]
    except Exception as exc:
        logger.warning("Error serializing sections: %s", exc)
        return []


def _structure_payload(
    test,
    only_part_id: int | None = None,
    attempt: Any = None,
) -> list[dict[str, Any]]:
    """CD-format layout (section → part → group) without any answer data.

    Empty for legacy tests that have no parts. ``only_part_id`` keeps a
    single part (free trial attempts).
    """
    from .listening_service import effective_play_limit

    allow_transcript = bool(
        attempt
        and (
            getattr(attempt, "study_mode", "") == "practice"
            or getattr(attempt, "mode", "") == "practice"
            or getattr(attempt, "status", "") in ("completed", "timeout")
        )
    )
    out = []
    sections = test.sections.order_by("order").prefetch_related("parts__groups")
    for s in sections:
        parts = [p for p in s.parts.all() if not only_part_id or p.id == only_part_id]
        if not parts:
            continue
        out.append(
            {
                "section_id": s.id,
                "code": s.code,
                "name": s.name,
                "duration_minutes": s.duration_minutes,
                "parts": [
                    {
                        "id": p.id,
                        "number": p.number,
                        "part_number": p.part_number or p.order,
                        "title": p.title,
                        "instructions": p.instructions,
                        "audio_url": (
                            f"/api/tests/attempts/{attempt.id}/listening/{p.id}/audio/"
                            if (attempt and p.audio)
                            else (p.audio.url if p.audio else "")
                        ),
                        "private_audio_url": (
                            f"/api/tests/attempts/{attempt.id}/listening/{p.id}/audio/"
                            if (attempt and p.audio)
                            else ""
                        ),
                        "audio_play_limit": effective_play_limit(attempt, p) if attempt else int(p.audio_play_limit or 0),
                        "transcript": p.transcript if allow_transcript else "",
                        "groups": [
                            {
                                "id": g.id,
                                "title": g.title,
                                "instructions": g.instructions,
                                "answer_rule": g.answer_rule,
                                "passage_id": g.passage_id,
                                "stimulus_ref": g.stimulus_ref or "",
                                "content_layout": g.content_layout or "",
                                "image_url": g.image.url if g.image else "",
                                "options_label": g.options_label,
                                "each_option_once": g.each_option_once,
                            }
                            for g in p.groups.all()
                        ],
                    }
                    for p in parts
                ],
            }
        )
    return out


def _passages_payload(test) -> list[dict[str, Any]]:
    if not test or not hasattr(test, "passages"):
        return []
    try:
        return [
            p
            for p in (_passage_payload(p) for p in test.passages.order_by("order"))
            if p is not None
        ]
    except Exception as exc:
        logger.warning("Error serializing passages: %s", exc)
        return []


def _cefr_scale(test) -> dict[str, Any] | None:
    """Multi-level pass rule for cards ("B1: average ≥ 38/75"); None otherwise."""
    if getattr(test, "exam_type", "") != "cefr_multilevel":
        return None
    from apps.tests import cefr_multilevel

    return cefr_multilevel.pass_rule()


class TestListSerializer(serializers.ModelSerializer):
    """Test list serializer — lightweight, serveralarda ishlatiladi."""

    cefr_scale = serializers.SerializerMethodField()
    preview_banner = serializers.SerializerMethodField()

    total_questions = serializers.IntegerField(read_only=True)
    course_title = serializers.CharField(
        source="course.title", read_only=True, default=""
    )
    category_slug = serializers.CharField(
        source="course.category.slug", read_only=True, default=""
    )
    category_name = serializers.CharField(
        source="course.category.name", read_only=True, default=""
    )
    subject = serializers.SerializerMethodField()
    exam_type = serializers.CharField(read_only=True)
    audio_url = serializers.SerializerMethodField()
    is_strict_mode = serializers.SerializerMethodField()
    has_pin = serializers.SerializerMethodField()
    strict_anti_cheat = serializers.SerializerMethodField()
    section_names = serializers.SerializerMethodField()
    my_status = serializers.SerializerMethodField()
    has_access = serializers.SerializerMethodField()
    access_reason = serializers.SerializerMethodField()
    subscription_price_uzs = serializers.SerializerMethodField()
    can_redeem_teacher_code = serializers.SerializerMethodField()

    class Meta:
        model = Test
        fields = [
            "id",
            "subject",
            "assessment_category",
            "section_names",
            "my_status",
            "title",
            "description",
            "course",
            "course_title",
            "category_slug",
            "category_name",
            "mock_code",
            "audio_url",
            "is_strict_mode",
            "exam_type",
            "difficulty",
            "time_limit_minutes",
            "is_timed",
            "available_from",
            "available_until",
            "max_attempts",
            "pass_percentage",
            "total_questions",
            "cefr_scale",
            "access_type",
            "audience_mode",
            "is_free",
            "has_pin",
            "strict_anti_cheat",
            "auto_archive_on_completion",
            "is_active",
            "status",
            "preview_banner",
            "has_access",
            "access_reason",
            "subscription_price_uzs",
            "can_redeem_teacher_code",
            "created_at",
        ]

    def get_cefr_scale(self, obj: Test) -> dict[str, Any] | None:
        return _cefr_scale(obj)

    def get_subject(self, obj: Test) -> str:
        return getattr(obj, "subject", "uzbek") or "uzbek"

    def get_audio_url(self, obj: Test) -> str:
        return getattr(obj, "audio_url", "") or ""

    def get_is_strict_mode(self, obj: Test) -> bool:
        return bool(getattr(obj, "is_strict_mode", False) or getattr(obj, "strict_anti_cheat", False))

    def get_has_pin(self, obj: Test) -> bool:
        return bool(obj.access_pin and obj.access_pin.strip())

    def get_strict_anti_cheat(self, obj: Test) -> bool:
        return bool(getattr(obj, "strict_anti_cheat", False) or getattr(obj, "is_strict_mode", False))

    def get_section_names(self, obj: Test) -> list[str]:
        return [s.name for s in obj.sections.all()]

    def get_preview_banner(self, obj: Test) -> str:
        """Banner shown to staff viewing draft/review/archived tests."""
        from apps.tests.access import TestAccessService

        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        result = TestAccessService.can_view(user, obj)
        if result.code in ("DRAFT", "REVIEW", "ARCHIVED"):
            return result.banner
        return ""

    def get_my_status(self, obj: Test) -> dict[str, Any]:
        """The caller's own state for this test (filled per page by TestListView)."""
        return (self.context.get("my_status") or {}).get(obj.pk, {"state": "none"})

    def _access_decision(self, obj: Test):
        cache_map = self.context.setdefault("_access_decision_map", {})
        if obj.pk not in cache_map:
            from apps.tests.access_policy import resolve_test_access

            request = self.context.get("request")
            user = getattr(request, "user", None) if request else None
            cache_map[obj.pk] = resolve_test_access(user, obj, action="view")
        return cache_map[obj.pk]

    def get_has_access(self, obj: Test) -> bool:
        return bool(self._access_decision(obj).allowed)

    def get_access_reason(self, obj: Test) -> str:
        return str(self._access_decision(obj).reason_code)

    def get_subscription_price_uzs(self, obj: Test) -> int:
        from apps.tests.access_codes import TEACHER_TESTS_MONTHLY_PRICE_UZS

        return TEACHER_TESTS_MONTHLY_PRICE_UZS

    def get_can_redeem_teacher_code(self, obj: Test) -> bool:
        return True


class TestDetailSerializer(serializers.ModelSerializer):
    """
    Test detail serializer — student uchun savollar bilan.
    shuffle_questions=True bo'lsa, savollar tartibi aralashtirilgan.
    """

    questions = serializers.SerializerMethodField()
    total_questions = serializers.IntegerField(read_only=True)
    total_points = serializers.IntegerField(read_only=True)
    has_time_limit = serializers.BooleanField(read_only=True)
    sections = serializers.SerializerMethodField()
    passages = serializers.SerializerMethodField()
    subject = serializers.SerializerMethodField()
    audio_url = serializers.SerializerMethodField()
    is_strict_mode = serializers.SerializerMethodField()
    has_pin = serializers.SerializerMethodField()
    requires_pin = serializers.SerializerMethodField()
    strict_anti_cheat = serializers.SerializerMethodField()
    assigned_group_name = serializers.SerializerMethodField()
    assigned_teacher_name = serializers.SerializerMethodField()
    cefr_scale = serializers.SerializerMethodField()
    free_trial = serializers.SerializerMethodField()
    has_cd_structure = serializers.SerializerMethodField()
    preview_banner = serializers.SerializerMethodField()

    class Meta:
        model = Test
        fields = [
            "id",
            "subject",
            "assessment_category",
            "exam_type",
            "has_cd_structure",
            "cefr_scale",
            "free_trial",
            "title",
            "description",
            "course",
            "audio_url",
            "is_strict_mode",
            "difficulty",
            "time_limit_minutes",
            "is_timed",
            "available_from",
            "available_until",
            "max_attempts",
            "pass_percentage",
            "total_questions",
            "total_points",
            "has_time_limit",
            "shuffle_questions",
            "shuffle_choices",
            "show_results_immediately",
            "access_type",
            "audience_mode",
            "is_free",
            "has_pin",
            "requires_pin",
            "strict_anti_cheat",
            "auto_archive_on_completion",
            "assigned_group",
            "assigned_group_name",
            "assigned_teacher",
            "assigned_teacher_name",
            "questions",
            "sections",
            "passages",
            "status",
            "preview_banner",
        ]

    def get_assigned_teacher_name(self, obj: Test) -> str:
        from apps.tests.national_mock import safe_public_display_name

        teacher = getattr(obj, "assigned_teacher", None) or getattr(obj, "created_by", None)
        if teacher is None and getattr(obj, "course_id", None):
            teacher = getattr(obj.course, "teacher", None)
        return safe_public_display_name(teacher) if teacher is not None else ""

    def get_subject(self, obj: Test) -> str:
        return getattr(obj, "subject", "uzbek") or "uzbek"

    def get_audio_url(self, obj: Test) -> str:
        return getattr(obj, "audio_url", "") or ""

    def get_is_strict_mode(self, obj: Test) -> bool:
        return bool(getattr(obj, "is_strict_mode", False) or getattr(obj, "strict_anti_cheat", False))

    def get_has_cd_structure(self, obj: Test) -> bool:
        """Section → part → group layout: runs on the CD exam engine (any subject)."""
        from .models import ExamPart

        return ExamPart.objects.filter(section__test=obj).exists()

    def get_has_pin(self, obj: Test) -> bool:
        return bool(obj.access_pin and obj.access_pin.strip())

    def get_requires_pin(self, obj: Test) -> bool:
        return bool(obj.access_pin and obj.access_pin.strip())

    def get_strict_anti_cheat(self, obj: Test) -> bool:
        return bool(getattr(obj, "strict_anti_cheat", False) or getattr(obj, "is_strict_mode", False))

    def get_assigned_group_name(self, obj: Test) -> str:
        return obj.assigned_group.name if obj.assigned_group else ""

    def get_cefr_scale(self, obj: Test) -> dict[str, Any] | None:
        return _cefr_scale(obj)

    def get_free_trial(self, obj: Test) -> dict[str, Any] | None:
        from apps.tests.trial import trial_info

        request = self.context.get("request")
        return trial_info(getattr(request, "user", None), obj)

    def get_questions(self, obj: Test) -> list[dict[str, Any]]:
        """
        Savollarni olish — shuffle=True bo'lsa tasodifiy tartibda.
        shuffle_choices=True bo'lsa variantlar ham aralashtiriladi.
        Kalitlar (to'g'ri javoblar) hech qachon chiqmaydi.
        """
        try:
            queryset = (
                obj.questions.select_related(
                    "section",
                    "reading_passage",
                )
                .prefetch_related(
                    "choices",
                    "gap_blanks",
                    "matching_prompts",
                    "matching_options",
                )
                .order_by("position")
            )
            questions_list = _order_questions(
                queryset, bool(getattr(obj, "shuffle_questions", False))
            )
            return [
                _student_question_payload(
                    q, shuffle_choices=bool(getattr(obj, "shuffle_choices", True))
                )
                for q in questions_list
            ]
        except Exception as exc:
            logger.exception(
                "Error serializing test questions for test %s: %s",
                getattr(obj, "id", None),
                exc,
            )
            return []

    def get_sections(self, obj: Test) -> list[dict[str, Any]]:
        return _sections_payload(obj)

    def get_passages(self, obj: Test) -> list[dict[str, Any]]:
        return _passages_payload(obj)

    def get_preview_banner(self, obj: Test) -> str:
        """Banner shown to staff viewing draft/review/archived tests."""
        from apps.tests.access import TestAccessService

        request = self.context.get("request")
        user = getattr(request, "user", None) if request else None
        result = TestAccessService.can_view(user, obj)
        if result.code in ("DRAFT", "REVIEW", "ARCHIVED"):
            return result.banner
        return ""


# ---------------------------------------------------------------------------
# Attempt Serializers
# ---------------------------------------------------------------------------


class AttemptCreateSerializer(serializers.Serializer):
    """Attempt yaratish uchun — faqat test_id kerak."""

    test_id = serializers.IntegerField(
        help_text="Boshlamoqchi bo'lgan test ID si.",
    )


class AttemptSerializer(serializers.ModelSerializer):
    """
    Attempt serializer — status, timer, scoring info.
    Student uchun asosiy ma'lumot manbai.
    """

    test_title = serializers.SerializerMethodField()
    subject = serializers.SerializerMethodField()
    audio_url = serializers.SerializerMethodField()
    is_strict_mode = serializers.SerializerMethodField()
    remaining_seconds = serializers.SerializerMethodField()
    time_limit_minutes = serializers.SerializerMethodField()
    total_questions = serializers.SerializerMethodField()
    answered_count = serializers.SerializerMethodField()
    server_time = serializers.SerializerMethodField()

    def get_server_time(self, obj: TestAttempt) -> str:
        from django.utils import timezone

        return timezone.now().isoformat()

    class Meta:
        model = TestAttempt
        fields = [
            "id",
            "test",
            "test_title",
            "subject",
            "audio_url",
            "is_strict_mode",
            "mode",
            "study_mode",
            "session_token",
            "last_revision",
            "content_version",
            "spec_version",
            "section_deadlines",
            "media_state",
            "server_time",
            "raw_score",
            "band_score",
            "cefr_level",
            "section_scores",
            "status",
            "started_at",
            "completed_at",
            "score",
            "percentage",
            "is_passed",
            "violation_count",
            "cheating_detected",
            "remaining_seconds",
            "time_limit_minutes",
            "total_questions",
            "answered_count",
        ]
        read_only_fields = fields

    def get_test_title(self, obj: TestAttempt) -> str:
        test = getattr(obj, "test", None)
        return getattr(test, "title", "") if test else ""

    def get_subject(self, obj: TestAttempt) -> str:
        test = getattr(obj, "test", None)
        return getattr(test, "subject", "uzbek") or "uzbek" if test else "uzbek"

    def get_audio_url(self, obj: TestAttempt) -> str:
        test = getattr(obj, "test", None)
        return getattr(test, "audio_url", "") or "" if test else ""

    def get_is_strict_mode(self, obj: TestAttempt) -> bool:
        if getattr(obj, "mode", None) == "practice":
            return False
        test = getattr(obj, "test", None)
        if test and (getattr(test, "is_strict_mode", False) or getattr(test, "strict_anti_cheat", False)):
            return True
        return getattr(obj, "mode", None) == "strict" 

    def get_time_limit_minutes(self, obj: TestAttempt) -> int:
        test = getattr(obj, "test", None)
        return getattr(test, "time_limit_minutes", 0) or 0 if test else 0

    def get_total_questions(self, obj: TestAttempt) -> int:
        test = getattr(obj, "test", None)
        return getattr(test, "total_questions", 0) or 0 if test else 0

    def get_remaining_seconds(self, obj: TestAttempt) -> int | None:
        """Qolgan vaqt (soniyalarda)."""
        return getattr(obj, "remaining_seconds", None)

    def get_answered_count(self, obj: TestAttempt) -> int:
        """Nechta savolga javob berilgan."""
        return obj.answers.count() if hasattr(obj, "answers") else 0


class AttemptDetailSerializer(serializers.ModelSerializer):
    """
    Attempt detail — savollar va javoblar bilan.
    Aktiv attempt uchun: savollar + oldingi javoblar.
    """

    test_title = serializers.SerializerMethodField()
    subject = serializers.SerializerMethodField()
    audio_url = serializers.SerializerMethodField()
    is_strict_mode = serializers.SerializerMethodField()
    remaining_seconds = serializers.SerializerMethodField()
    questions = serializers.SerializerMethodField()
    answered_count = serializers.SerializerMethodField()
    sections = serializers.SerializerMethodField()
    passages = serializers.SerializerMethodField()
    section_progress = serializers.SerializerMethodField()
    exam_type = serializers.SerializerMethodField()
    structure = serializers.SerializerMethodField()
    is_trial = serializers.SerializerMethodField()
    server_time = serializers.SerializerMethodField()
    rash_result_id = serializers.SerializerMethodField()
    linked_essay_topic = serializers.SerializerMethodField()
    max_tab_switches = serializers.SerializerMethodField()
    instant_feedback_enabled = serializers.SerializerMethodField()
    assessment_category = serializers.SerializerMethodField()

    def get_instant_feedback_enabled(self, obj: TestAttempt) -> bool:
        from .services import is_instant_practice_eligible

        return is_instant_practice_eligible(obj)

    def get_assessment_category(self, obj: TestAttempt) -> str:
        test = getattr(obj, "test", None)
        return getattr(test, "assessment_category", "") or "" if test else ""

    def get_max_tab_switches(self, obj: TestAttempt) -> int | None:
        test = getattr(obj, "test", None)
        return getattr(test, "max_tab_switches", None) if test else None

    def get_rash_result_id(self, obj):
        if obj.status == TestAttempt.Status.IN_PROGRESS or not hasattr(obj.test, "rash_package"):
            return None
        return getattr(getattr(obj, "result", None), "pk", None)

    def get_linked_essay_topic(self, obj: TestAttempt) -> dict[str, Any] | None:
        test = getattr(obj, "test", None)
        if test is None:
            return None
        topic = getattr(test, "linked_essay_topic", None)
        if topic is None and hasattr(test, "rash_package"):
            try:
                topic = getattr(test.rash_package, "essay_topic", None)
            except Exception:
                topic = None
        if topic is None:
            return None
        return {
            "id": topic.pk,
            "title": getattr(topic, "title", "") or "",
            "subject": getattr(topic, "subject", "") or getattr(test, "subject", "uzbek"),
            "time_limit_minutes": getattr(topic, "time_limit_minutes", None) or 45,
        }

    def get_is_trial(self, obj: TestAttempt) -> bool:
        return bool(obj.trial_part_id)

    def get_server_time(self, obj: TestAttempt) -> str:
        from django.utils import timezone

        return timezone.now().isoformat()

    class Meta:
        model = TestAttempt
        fields = [
            "id",
            "test",
            "test_title",
            "exam_type",
            "assessment_category",
            "instant_feedback_enabled",
            "mode",
            "study_mode",
            "session_token",
            "shuffle_seed",
            "last_revision",
            "content_version",
            "spec_version",
            "section_deadlines",
            "media_state",
            "server_time",
            "rash_result_id",
            "linked_essay_topic",
            "is_preview",
            "is_trial",
            "structure",
            "subject",
            "audio_url",
            "is_strict_mode",
            "max_tab_switches",
            "status",
            "started_at",
            "completed_at",
            "score",
            "percentage",
            "is_passed",
            "violation_count",
            "cheating_detected",
            "integrity_score",
            "tab_switch_count",
            "copy_attempt_count",
            "auto_submitted_for_integrity",
            "remaining_seconds",
            "questions",
            "answered_count",
            "sections",
            "passages",
            "section_progress",
        ]
        read_only_fields = fields

    def get_test_title(self, obj: TestAttempt) -> str:
        test = getattr(obj, "test", None)
        return getattr(test, "title", "") if test else ""

    def get_exam_type(self, obj: TestAttempt) -> str:
        return getattr(obj.test, "exam_type", "") or ""

    def get_structure(self, obj: TestAttempt) -> list[dict[str, Any]]:
        return _structure_payload(obj.test, only_part_id=obj.trial_part_id, attempt=obj)

    def get_subject(self, obj: TestAttempt) -> str:
        test = getattr(obj, "test", None)
        return getattr(test, "subject", "uzbek") or "uzbek" if test else "uzbek"

    def get_audio_url(self, obj: TestAttempt) -> str:
        test = getattr(obj, "test", None)
        return getattr(test, "audio_url", "") or "" if test else ""

    def get_is_strict_mode(self, obj: TestAttempt) -> bool:
        # A practice attempt is a study session even on an anti-cheat test: the
        # backend already refuses to log focus events for it, so the UI must not
        # warn the student either.
        if getattr(obj, "mode", None) == "practice":
            return False
        test = getattr(obj, "test", None)
        if not test:
            return False
        # `Test.save()` keeps the two flags in sync, but bulk `queryset.update()`
        # paths bypass it, so read both — mirroring AttemptSerializer above.
        return bool(getattr(test, "is_strict_mode", False) or getattr(test, "strict_anti_cheat", False))

    def get_remaining_seconds(self, obj: TestAttempt) -> int | None:
        return getattr(obj, "remaining_seconds", None)

    def get_answered_count(self, obj: TestAttempt) -> int:
        if not hasattr(obj, "answers"):
            return 0
        # Use prefetched cache when available to avoid an extra COUNT(*) query
        prefetched = getattr(obj, "_prefetched_objects_cache", None)
        if prefetched and "answers" in prefetched:
            return len(prefetched["answers"])
        return obj.answers.count()

    def get_sections(self, obj: TestAttempt) -> list[dict[str, Any]]:
        test = getattr(obj, "test", None)
        if not test:
            return []
        only = obj.trial_part.section_id if obj.trial_part_id else None
        return _sections_payload(test, only_section_id=only)

    def get_passages(self, obj: TestAttempt) -> list[dict[str, Any]]:
        test = getattr(obj, "test", None)
        return _passages_payload(test) if test else []

    def get_section_progress(self, obj: TestAttempt) -> list[dict[str, Any]]:
        out = []
        if not hasattr(obj, "section_progress"):
            return []
        try:
            prefetched = getattr(obj, "_prefetched_objects_cache", None)
            rows = (
                prefetched["section_progress"]
                if (prefetched and "section_progress" in prefetched)
                else obj.section_progress.select_related("section")
            )
            for progress in rows:
                out.append(
                    {
                        "section_id": getattr(progress, "section_id", None),
                        "remaining_seconds": getattr(
                            progress, "remaining_seconds", None
                        ),
                        "is_expired": bool(getattr(progress, "is_expired", False)),
                        "completed": getattr(progress, "completed_at", None)
                        is not None,
                    }
                )
        except Exception as exc:
            logger.warning(
                "Error getting section_progress for attempt %s: %s",
                getattr(obj, "id", None),
                exc,
            )
        return out

    def get_questions(self, obj: TestAttempt) -> list[dict[str, Any]]:
        """
        Savollar + oldingi javoblar bilan (barcha turlar).
        Student qaysi variantlarni tanlaganini ko'radi; kalitlar chiqmaydi.
        """
        try:
            test = getattr(obj, "test", None)
            if not test:
                return []
            from django.db.models import Prefetch
            from .models import GapBlank, MatchingOption, MatchingPrompt
            from .services import get_drill_question_ids, is_instant_practice_eligible

            drill_qids = get_drill_question_ids(obj)
            seed = obj.shuffle_seed or obj.pk
            if drill_qids is not None:
                q_map = {
                    q.pk: q
                    for q in Question.objects.filter(id__in=drill_qids)
                    .select_related("section", "reading_passage")
                    .prefetch_related(
                        Prefetch("choices", queryset=Choice.objects.order_by("position", "id")),
                        Prefetch("gap_blanks", queryset=GapBlank.objects.order_by("position", "id")),
                        Prefetch("matching_prompts", queryset=MatchingPrompt.objects.order_by("position", "id")),
                        Prefetch("matching_options", queryset=MatchingOption.objects.order_by("position", "id")),
                    )
                }
                questions_list = [q_map[qid] for qid in drill_qids if qid in q_map]
            else:
                questions = (
                    test.questions.select_related(
                        "section",
                        "reading_passage",
                    )
                    .prefetch_related(
                        Prefetch("choices", queryset=Choice.objects.order_by("position", "id")),
                        Prefetch("gap_blanks", queryset=GapBlank.objects.order_by("position", "id")),
                        Prefetch("matching_prompts", queryset=MatchingPrompt.objects.order_by("position", "id")),
                        Prefetch("matching_options", queryset=MatchingOption.objects.order_by("position", "id")),
                    )
                    .order_by("position", "id")
                )
                if obj.trial_part_id:
                    questions = questions.filter(group__part_id=obj.trial_part_id)

                questions_list = _order_questions(
                    questions, bool(getattr(test, "shuffle_questions", False)), seed=seed
                )

            # Oldingi javoblar xaritasi (prefetched cache'dan — N+1 query nol!)
            saved_map: dict[int, dict[str, Any]] = {}
            if hasattr(obj, "answers"):
                prefetched = getattr(obj, "_prefetched_objects_cache", None)
                if prefetched and "answers" in prefetched:
                    answers = list(prefetched["answers"])
                else:
                    answers = list(
                        obj.answers.prefetch_related(
                            "selected_choices",
                            "gap_responses",
                            "matching_responses",
                        )
                    )
                for answer in answers:
                    choice_ids = [c.id for c in answer.selected_choices.all()]
                    saved_map[answer.question_id] = {
                        "selected_choice_ids": choice_ids,
                        "text_answer": getattr(answer, "text_answer", "") or "",
                        "gap_answers": {
                            str(getattr(gr, "blank_position", "")): getattr(
                                gr, "response_text", ""
                            )
                            for gr in answer.gap_responses.all()
                        }
                        if hasattr(answer, "gap_responses")
                        else {},
                        "matching": {
                            str(getattr(mr, "prompt_id", "")): getattr(
                                mr, "selected_option_id", None
                            )
                            for mr in answer.matching_responses.all()
                        }
                        if hasattr(answer, "matching_responses")
                        else {},
                        "written_text": getattr(answer, "written_text", "") or "",
                        "written_word_count": getattr(answer, "written_word_count", 0)
                        or 0,
                    }

            ms = getattr(obj, "media_state", None)
            is_live_pin = bool(
                getattr(obj, "access_source", "") in ("pin_live", "live_pin")
                or (
                    isinstance(ms, dict)
                    and (
                        ms.get("live_pin_session_id")
                        or ms.get("live_session_id")
                        or ms.get("pin_code")
                        or ms.get("source_mode") in ("pin_live", "live_pin")
                    )
                )
            )
            is_practice = bool(
                not is_live_pin
                and (
                    is_instant_practice_eligible(obj)
                    or getattr(obj, "study_mode", "") == "practice"
                    or getattr(obj, "mode", "") == "practice"
                )
            )
            allow_hints = bool(
                is_practice or getattr(obj, "status", "") in ("completed", "timeout")
            )
            should_shuffle_options = bool(
                getattr(test, "shuffle_options", False)
                or getattr(test, "shuffle_choices", False)
            )
            return [
                _student_question_payload(
                    q,
                    shuffle_choices=should_shuffle_options,
                    saved=saved_map.get(q.id),
                    seed=seed,
                    allow_listening_hints=allow_hints,
                    practice_explanation=is_practice,
                )
                for q in questions_list
            ]
        except Exception as exc:
            logger.exception(
                "Error serializing questions for attempt %s: %s",
                getattr(obj, "id", None),
                exc,
            )
            return []


# ---------------------------------------------------------------------------
# SaveAnswer Serializer
# ---------------------------------------------------------------------------


class SaveAnswerSerializer(serializers.Serializer):
    """Javobni auto-save qilish uchun serializer (barcha savol turlari)."""

    question_id = serializers.IntegerField(
        help_text="Javob berilayotgan savol ID si.",
    )
    test_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Test ID si (ixtiyoriy tekshirish uchun).",
    )
    choice_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        default=list,
        help_text="Tanlangan variant ID lari ro'yxati (choice savollari uchun).",
    )
    selected_option_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Bitta variant tanlanganda (backward compat).",
    )
    selected_choice_id = serializers.IntegerField(
        required=False,
        allow_null=True,
        help_text="Bitta variant tanlanganda (backward compat).",
    )
    text_answer = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=500,
        help_text="Matnli javob (TEXT_MATCH savollari uchun).",
    )
    gap_answers = serializers.DictField(
        child=serializers.CharField(allow_blank=True, max_length=200),
        required=False,
        default=dict,
        help_text="GAP_FILL: {bo'shliq_pozitsiyasi: javob_matni}.",
    )
    matching = serializers.DictField(
        required=False,
        default=dict,
        help_text="MATCHING: {prompt_id: option_id}.",
    )
    written_text = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        help_text="WRITTEN qoralama matni (uzun; autosave).",
    )
    a_answer = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=200,
        help_text="DUAL_OPEN_CALC a-qism javobi",
    )
    b_answer = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=200,
        help_text="DUAL_OPEN_CALC b-qism javobi",
    )
    matrix_answers = serializers.DictField(
        required=False,
        default=dict,
        help_text="MATCHING_MATRIX javoblari {'1': 'A', '2': 'C', '3': 'D'}",
    )
    revision = serializers.IntegerField(
        required=False,
        min_value=0,
        default=None,
        allow_null=True,
        help_text="Monotonik javob reviziyasi (stale write himoyasi).",
    )
    session_token = serializers.CharField(
        required=False,
        allow_blank=True,
        default="",
        max_length=64,
        help_text="Faol imtihon sessiyasi qulf kaliti.",
    )
    annotations = serializers.DictField(
        required=False,
        default=None,
        allow_null=True,
        help_text="Savol yoki matn bo'yicha o'quvchi belgilari/izohlari.",
    )

    def validate(self, attrs):
        choice_ids = list(attrs.get("choice_ids") or [])
        single_opt = attrs.get("selected_option_id") or attrs.get("selected_choice_id")
        if single_opt and single_opt not in choice_ids:
            choice_ids.append(single_opt)
        attrs["choice_ids"] = choice_ids

        # Combine a_answer and b_answer if supplied for DUAL_OPEN_CALC
        a_ans = str(attrs.get("a_answer") or "").strip()
        b_ans = str(attrs.get("b_answer") or "").strip()
        if (a_ans or b_ans) and not attrs.get("text_answer"):
            attrs["text_answer"] = f"{a_ans}|{b_ans}"

        # Combine matrix_answers if supplied for MATCHING_MATRIX
        matrix = attrs.get("matrix_answers")
        if matrix and isinstance(matrix, dict) and not attrs.get("text_answer"):
            attrs["text_answer"] = ", ".join(f"{k}-{v}" for k, v in sorted(matrix.items()))
        return attrs

    def validate_choice_ids(self, value: list[int]) -> list[int]:
        """Choice ID lar musbat son ekanligini tekshirish."""
        if any(cid <= 0 for cid in value):
            raise serializers.ValidationError(
                "Variant ID lari musbat son bo'lishi kerak."
            )
        return value

    def validate_matching(self, value: dict) -> dict:
        """Matching mapping shakli: {prompt_id: option_id|null}."""
        cleaned: dict[int, int | None] = {}
        for raw_pid, raw_oid in (value or {}).items():
            try:
                pid = int(raw_pid)
            except (TypeError, ValueError):
                raise serializers.ValidationError("Prompt ID butun son bo'lishi kerak.")
            if pid <= 0:
                raise serializers.ValidationError(
                    "Prompt ID musbat son bo'lishi kerak."
                )
            if raw_oid in (None, ""):
                cleaned[pid] = None
                continue
            try:
                oid = int(raw_oid)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                raise serializers.ValidationError("Option ID butun son bo'lishi kerak.")
            if oid <= 0:
                raise serializers.ValidationError(
                    "Option ID musbat son bo'lishi kerak."
                )
            cleaned[pid] = oid
        return cleaned

    def validate_gap_answers(self, value: dict) -> dict:
        """Gap mapping shakli: {position: matn}."""
        cleaned: dict[int, str] = {}
        for raw_pos, raw_text in (value or {}).items():
            try:
                pos = int(raw_pos)
            except (TypeError, ValueError):
                raise serializers.ValidationError(
                    "Bo'shliq pozitsiyasi butun son bo'lishi kerak."
                )
            if pos < 0:
                raise serializers.ValidationError(
                    "Bo'shliq pozitsiyasi manfiy bo'lmasligi kerak."
                )
            cleaned[pos] = str(raw_text or "")[:200]
        return cleaned

