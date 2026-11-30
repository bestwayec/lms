"""
Adaptive Re-Test Engine & Mistakes Workbench ("Xatolar ustida avto-mashq").

O'quvchi test topshirgach, uning xatolari shunchaki qolib ketmaydi:
1. /api/v1/tests/attempts/<id>/generate-retest/ — xato savollardan va zaif mavzulardan iborat
   maqsadli yangi mini-test va attempt yaratadi.
2. /api/v1/tests/mistake-vault/ — o'quvchining zaif nuqtalari va o'zlashtirilgan xatolari statistikasi.
"""

from __future__ import annotations

import logging
from typing import Any

from django.db import transaction
from django.db.models import Prefetch
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tests.ai_tutor import _detect_question_topic
from apps.tests.models import Choice, Question, ReadingPassage, StudentAnswer, Test, TestAttempt

logger = logging.getLogger(__name__)


RELEASED_STATUSES = (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT)
PRACTICE_QUESTION_TYPES = (
    Question.QuestionType.SINGLE_CHOICE,
    Question.QuestionType.MULTIPLE_CHOICE,
    Question.QuestionType.LEGACY_MULTIPLE,
    Question.QuestionType.TRUE_FALSE_NOT_GIVEN,
    Question.QuestionType.TEXT_MATCH,
)


def _topic(question, subject: str) -> str:
    tagged_topic = (question.config or {}).get("topic")
    if isinstance(tagged_topic, str) and tagged_topic:
        return tagged_topic
    section = question.section
    return _detect_question_topic(
        question.text, question.explanation, subject=subject,
        section_code=section.code if section else "",
        section_name=section.name if section else "",
    )


def _practice_response(attempt, weak_topics, response_status):
    return Response({
        "has_mistakes": True,
        "retest_test_id": attempt.test_id,
        "attempt_id": attempt.id,
        "total_questions": attempt.test.questions.count(),
        "weak_topics": sorted(weak_topics),
    }, status=response_status)


class GenerateRetestView(APIView):
    """
    POST /api/v1/tests/attempts/<attempt_id>/generate-retest/
    POST /api/tests/attempts/<attempt_id>/generate-retest/

    Talabaning ushbu urinishdagi barcha xato ishlangan savollari va zaif mavzulari
    asosida moslashtirilgan "Xatolar ustida mashq" testini yaratadi va attemptni ochadi.
    """

    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request: Request, attempt_id: int) -> Response:
        attempts = TestAttempt.objects.select_for_update()
        attempt = attempts.filter(pk=attempt_id).first()
        if not attempt:
            from apps.results.models import Result

            res_obj = Result.objects.filter(pk=attempt_id).first()
            if res_obj:
                attempt = attempts.filter(pk=res_obj.attempt_id).first()

        if not attempt:
            return Response(
                {"error": "Urinish topilmadi."}, status=status.HTTP_404_NOT_FOUND
            )

        # Xavfsizlik: faqat o'quvchining o'zi yoki admin
        if (
            attempt.student_id != request.user.id
            and not request.user.is_superuser
            and getattr(request.user, "role", None) != "admin"
        ):
            return Response(
                {
                    "error": "Siz faqat o'z urinishlaringiz bo'yicha qayta test generatsiya qila olasiz."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if (
            attempt.status not in RELEASED_STATUSES
            or attempt.is_preview
            or not attempt.test.show_results_immediately
            or not hasattr(attempt, "result")
        ):
            return Response({"code": "result_not_released"}, status=status.HTTP_403_FORBIDDEN)

        orig_test = attempt.test
        wrong_questions = [
            answer.question
            for answer in StudentAnswer.objects.filter(
                attempt=attempt, is_correct=False, question__question_type__in=PRACTICE_QUESTION_TYPES,
            ).select_related("question__section", "question__reading_passage").prefetch_related(
                "question__choices"
            ).order_by("question__position", "id")
        ]
        if not wrong_questions:
            return Response({
                "has_mistakes": False,
                "message": "Qayta mashq uchun mos savollar topilmadi.",
            })

        weak_topics = {_topic(question, orig_test.subject) for question in wrong_questions}
        existing = TestAttempt.objects.filter(
            student=request.user, status=TestAttempt.Status.IN_PROGRESS,
            access_source="revision", media_state__revision_of=attempt.pk,
        ).select_related("test").first()
        if existing and not existing.is_time_expired:
            return _practice_response(existing, weak_topics, status.HTTP_200_OK)

        retest = Test.objects.create(
            course=orig_test.course,
            subject=orig_test.subject,
            title=f"Xatolar ustida mashq: {orig_test.title}"[:250],
            description="Avvalgi urinishdagi xatolar bo'yicha shaxsiy mashq.",
            time_limit_minutes=max(10, len(wrong_questions) * 2),
            pass_percentage=70,
            difficulty=orig_test.difficulty,
            status=Test.Status.PUBLISHED,
            is_active=True,
            access_type=Test.AccessType.STUDENTS_ONLY,
            audience_mode=Test.AudienceMode.GROUP_ONLY,
            shuffle_choices=False,
        )

        passages = {}
        for pos, src in enumerate(wrong_questions, start=1):
            source_passage = src.reading_passage
            if source_passage and source_passage.pk not in passages:
                passages[source_passage.pk] = ReadingPassage.objects.create(
                    test=retest, title=source_passage.title, content=source_passage.content,
                    audio_url=source_passage.audio_url, source=source_passage.source,
                )
            cloned = Question.objects.create(
                test=retest,
                text=src.text,
                reading_passage=passages.get(src.reading_passage_id),
                passage=src.passage,
                question_type=src.question_type,
                points=src.points or 1,
                explanation=src.explanation,
                correct_text=src.correct_text,
                position=pos,
                config={"topic": _topic(src, orig_test.subject)},
            )
            Choice.objects.bulk_create([
                Choice(
                    question=cloned, text=choice.text, is_correct=choice.is_correct,
                    position=choice.position,
                )
                for choice in src.choices.all()
            ])

        revision_attempt = TestAttempt.objects.create(
            test=retest, student=request.user, status=TestAttempt.Status.IN_PROGRESS,
            mode="practice", study_mode="practice", access_source="revision",
            media_state={"revision_of": attempt.pk},
        )
        return _practice_response(revision_attempt, weak_topics, status.HTTP_201_CREATED)


class MistakeVaultView(APIView):
    """
    GET /api/v1/tests/mistake-vault/
    GET /api/tests/mistake-vault/

    O'quvchining barcha o'tgan testlardagi xatoliklari, zaif nuqtalari
    va o'zlashtirish darajasini monitoring qilish.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        student = request.user
        subject = request.query_params.get("subject", "").strip().lower()
        released = StudentAnswer.objects.filter(
            attempt__student=student,
            attempt__status__in=RELEASED_STATUSES,
            attempt__result__isnull=False,
            attempt__is_preview=False,
            attempt__test__show_results_immediately=True,
        )
        if subject:
            released = released.filter(attempt__test__subject=subject)
        wrong_answers = (
            released.filter(is_correct=False)
            .select_related("question__section", "attempt__test")
            .prefetch_related(Prefetch(
                "question__choices", queryset=Choice.objects.filter(is_correct=True),
                to_attr="review_correct_choices",
            ))
            .order_by("-answered_at", "-id")[:100]
        )

        topic_counts: dict[str, int] = {}
        recent_mistakes: list[dict[str, Any]] = []

        seen_q = set()
        for a in wrong_answers:
            if not a.question or a.question.id in seen_q:
                continue
            seen_q.add(a.question.id)
            topic = _topic(a.question, a.attempt.test.subject)
            topic_counts[topic] = topic_counts.get(topic, 0) + 1

            if len(recent_mistakes) < 10:
                choices = [c.text for c in a.question.review_correct_choices]
                recent_mistakes.append(
                    {
                        "question_id": a.question.id,
                        "question_text": a.question.text,
                        "topic": topic,
                        "test_title": a.attempt.test.title
                        if a.attempt and a.attempt.test
                        else "Test",
                        "correct_answer": " / ".join(choices) or a.question.correct_text,
                        "explanation": a.question.explanation,
                        "date": a.answered_at,
                    }
                )

        # To'g'ri ishlangan (o'zlashtirilgan) savollar soni
        correct_count = (
            released.filter(is_correct=True)
            .values("question_id")
            .distinct()
            .count()
        )

        weak_topics_list = [
            {"topic": k, "error_count": v}
            for k, v in sorted(
                topic_counts.items(), key=lambda item: item[1], reverse=True
            )
        ]

        return Response(
            {
                "unresolved_count": len(seen_q),
                "mastered_count": correct_count,
                "weak_topics": weak_topics_list,
                "recent_mistakes": recent_mistakes,
            },
            status=status.HTTP_200_OK,
        )
