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
from apps.tests.rash_architecture import assessment_subject, assessment_subject_filter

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

        subject = assessment_subject(orig_test)
        weak_topics = {_topic(question, subject) for question in wrong_questions}
        existing = TestAttempt.objects.filter(
            student=request.user, status=TestAttempt.Status.IN_PROGRESS,
            access_source="revision", media_state__revision_of=attempt.pk,
        ).select_related("test").first()
        if existing and not existing.is_time_expired:
            return _practice_response(existing, weak_topics, status.HTTP_200_OK)

        retest = Test.objects.create(
            course=orig_test.course,
            subject=subject,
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
                config={"topic": _topic(src, subject)},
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


SPACED_REVIEW_INTERVAL_DAYS: dict[int, int] = {1: 1, 2: 3, 3: 7, 4: 14, 5: 30}


class MistakeVaultView(APIView):
    """
    GET /api/v1/tests/mistake-vault/
    GET /api/tests/mistake-vault/

    Student Mistake Notebook: collects incorrect and unanswered responses from
    authorized released results, supports filtering by topic, examination, date,
    and status (unresolved/resolved/bookmarked/due), preserves independent RASH
    a/b subparts, passage context, teacher feedback, spaced-review scheduling,
    and bookmark/resolved tracking.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        from django.db.models import Q
        from django.utils import timezone
        from django.utils.dateparse import parse_date
        from apps.tests.models import ReviewCard

        student = request.user
        now = timezone.now()
        subject = request.query_params.get("subject", "").strip().lower()
        topic_filter = request.query_params.get("topic", "").strip().lower()
        status_filter = request.query_params.get("status", "all").strip().lower()
        raw_test_id = request.query_params.get("test_id", "").strip()
        date_from = parse_date(request.query_params.get("date_from", "").strip())
        date_to = parse_date(request.query_params.get("date_to", "").strip())

        released_attempts = TestAttempt.objects.filter(
            student=student,
            status__in=RELEASED_STATUSES,
            result__isnull=False,
            is_preview=False,
            voided_at__isnull=True,
            test__show_results_immediately=True,
        ).exclude(access_source="revision").select_related("test").order_by("-completed_at", "-pk")
        if subject:
            released_attempts = released_attempts.filter(assessment_subject_filter(subject, "test__"))
        if raw_test_id.isdigit():
            released_attempts = released_attempts.filter(test_id=int(raw_test_id))
        if date_from:
            released_attempts = released_attempts.filter(completed_at__date__gte=date_from)
        if date_to:
            released_attempts = released_attempts.filter(completed_at__date__lte=date_to)

        attempts_list = list(released_attempts[:30])
        attempt_ids = [a.pk for a in attempts_list]
        attempts_by_id = {a.pk: a for a in attempts_list}

        answers_by_pair: dict[tuple[int, int], StudentAnswer] = {}
        if attempt_ids:
            for ans in (
                StudentAnswer.objects.filter(attempt_id__in=attempt_ids)
                .select_related("question__section", "question__reading_passage", "attempt__test")
                .prefetch_related(
                    "selected_choices",
                    Prefetch(
                        "question__choices",
                        queryset=Choice.objects.order_by("position", "pk"),
                        to_attr="ordered_choices",
                    ),
                )
            ):
                answers_by_pair[(ans.attempt_id, ans.question_id)] = ans

        # Collect incorrect AND unanswered objective questions across released attempts
        test_ids = list({a.test_id for a in attempts_list})
        questions_by_test: dict[int, list[Question]] = {}
        if test_ids:
            for q in (
                Question.objects.filter(test_id__in=test_ids, question_type__in=PRACTICE_QUESTION_TYPES)
                .select_related("section", "reading_passage")
                .prefetch_related(
                    Prefetch(
                        "choices",
                        queryset=Choice.objects.order_by("position", "pk"),
                        to_attr="ordered_choices",
                    ),
                )
                .order_by("position", "pk")
            ):
                questions_by_test.setdefault(q.test_id, []).append(q)

        cards_by_qid = {
            card.question_id: card
            for card in ReviewCard.objects.filter(student=student)
        }

        topic_counts: dict[str, int] = {}
        subject_counts: dict[str, int] = {}
        mistakes: list[dict[str, Any]] = []
        seen_q: set[int] = set()
        resolved_count = 0
        bookmarked_count = 0
        due_count = 0

        for att in attempts_list:
            att_subject = assessment_subject(att.test)
            for q in questions_by_test.get(att.test_id, []):
                if q.pk in seen_q:
                    continue
                ans = answers_by_pair.get((att.pk, q.pk))
                if ans is not None and ans.is_correct is True:
                    continue
                is_unanswered = ans is None or (
                    not ans.selected_choices.all()
                    and not (ans.text_answer or "").strip()
                )
                topic = _topic(q, att_subject)
                if topic_filter and topic.lower() != topic_filter:
                    continue

                card = cards_by_qid.get(q.pk)
                is_bookmarked = bool(card and card.is_bookmarked)
                is_resolved = bool(card and card.is_resolved)
                box = int(card.box) if card else 1
                interval_days = SPACED_REVIEW_INTERVAL_DAYS.get(box, 1)
                is_due = (not is_resolved) and (card is None or card.due_at <= now)

                if status_filter == "unresolved" and is_resolved:
                    continue
                if status_filter == "resolved" and not is_resolved:
                    continue
                if status_filter == "bookmarked" and not is_bookmarked:
                    continue
                if status_filter == "due" and not is_due:
                    continue

                seen_q.add(q.pk)
                subject_counts[att_subject] = subject_counts.get(att_subject, 0) + 1
                if is_resolved:
                    resolved_count += 1
                else:
                    topic_counts[topic] = topic_counts.get(topic, 0) + 1
                if is_bookmarked:
                    bookmarked_count += 1
                if is_due:
                    due_count += 1

                ordered_choices = getattr(q, "ordered_choices", [])
                correct_choices = [c.text for c in ordered_choices if c.is_correct]
                correct_answer = " / ".join(correct_choices) or (q.correct_text or "").replace("|", " / ")

                student_answer = ""
                if ans is not None:
                    chosen = [c.text for c in ans.selected_choices.all()]
                    student_answer = ", ".join(chosen) if chosen else (ans.text_answer or "").strip()

                cfg = q.config or {}
                passage = q.reading_passage
                mistakes.append(
                    {
                        "question_id": q.pk,
                        "question_number": cfg.get("rash_label") or cfg.get("number") or q.position,
                        "rash_label": cfg.get("rash_label") or "",
                        "question_text": q.text,
                        "subject": att_subject,
                        "topic": topic,
                        "test_id": att.test_id,
                        "test_title": att.test.title,
                        "attempt_id": att.pk,
                        "is_unanswered": is_unanswered,
                        "student_answer": student_answer,
                        "correct_answer": correct_answer,
                        "explanation": q.explanation or "",
                        "passage_title": passage.title if passage else "",
                        "passage_excerpt": (passage.content[:350] if passage else ""),
                        "fragment": cfg.get("rash_fragment") or "",
                        "teacher_feedback": (att.teacher_comment or "")[:500],
                        "is_bookmarked": is_bookmarked,
                        "is_resolved": is_resolved,
                        "resolved_at": card.resolved_at.isoformat() if (card and card.resolved_at) else None,
                        "note": card.note if card else "",
                        "box": box,
                        "interval_days": interval_days,
                        "next_review_at": card.due_at.isoformat() if card else None,
                        "is_due": is_due,
                        "reviews": int(card.reviews) if card else 0,
                        "lapses": int(card.lapses) if card else 0,
                        "date": (ans.answered_at if ans and ans.answered_at else att.completed_at),
                    }
                )
                if len(mistakes) >= 100:
                    break
            if len(mistakes) >= 100:
                break

        released_correct_qs = StudentAnswer.objects.filter(
            attempt__student=student,
            attempt__status__in=RELEASED_STATUSES,
            attempt__result__isnull=False,
            attempt__is_preview=False,
            attempt__voided_at__isnull=True,
            attempt__test__show_results_immediately=True,
            is_correct=True,
        ).exclude(attempt__access_source="revision")
        if subject:
            released_correct_qs = released_correct_qs.filter(assessment_subject_filter(subject, "attempt__test__"))
        correct_count = released_correct_qs.values("question_id").distinct().count()

        weak_topics_list = [
            {"topic": k, "error_count": v}
            for k, v in sorted(topic_counts.items(), key=lambda item: item[1], reverse=True)
        ]

        exams_seen = [
            {"test_id": tid, "title": next(a.test.title for a in attempts_list if a.test_id == tid)}
            for tid in dict.fromkeys(a.test_id for a in attempts_list)
        ]
        _ = (Q, attempts_by_id)  # keep linters clean

        return Response(
            {
                "unresolved_count": max(0, len(seen_q) - resolved_count),
                "resolved_count": resolved_count,
                "bookmarked_count": bookmarked_count,
                "due_count": due_count,
                "mastered_count": correct_count,
                "subject_counts": subject_counts,
                "spaced_review_intervals_days": SPACED_REVIEW_INTERVAL_DAYS,
                "weak_topics": weak_topics_list,
                "available_exams": exams_seen,
                "recent_mistakes": mistakes[:10],
                "mistakes": mistakes,
            },
            status=status.HTTP_200_OK,
        )



class MistakeItemActionView(APIView):
    """PATCH /api/v1/tests/mistake-vault/<question_id>/ — bookmark, mark resolved, or save note."""

    permission_classes = [IsAuthenticated]

    def patch(self, request: Request, question_id: int) -> Response:
        from django.utils import timezone
        from apps.core.validators import sanitize_text_xss
        from apps.tests.models import ReviewCard

        student = request.user
        # Verify the question belongs to one of this student's authorized released attempts.
        authorized_attempt = TestAttempt.objects.filter(
            student=student,
            status__in=RELEASED_STATUSES,
            result__isnull=False,
            is_preview=False,
            voided_at__isnull=True,
            test__show_results_immediately=True,
            test__questions__id=question_id,
        ).exclude(access_source="revision").select_related("test").first()
        if authorized_attempt is None:
            return Response({"detail": "Savol topilmadi yoki ko'rishga ruxsat yo'q."}, status=404)

        question = Question.objects.get(pk=question_id)
        card, _ = ReviewCard.objects.get_or_create(
            student=student,
            question=question,
            defaults={"subject": assessment_subject(authorized_attempt.test), "due_at": timezone.now()},
        )
        updates: list[str] = []
        if "is_bookmarked" in request.data:
            card.is_bookmarked = bool(request.data["is_bookmarked"])
            updates.append("is_bookmarked")
        if "is_resolved" in request.data:
            resolved = bool(request.data["is_resolved"])
            card.is_resolved = resolved
            card.resolved_at = timezone.now() if resolved else None
            updates.extend(["is_resolved", "resolved_at"])
        if "note" in request.data:
            card.note = sanitize_text_xss(str(request.data["note"] or "").strip())[:500]
            updates.append("note")
        if updates:
            card.save(update_fields=list(dict.fromkeys(updates)))
        return Response({
            "question_id": question_id,
            "is_bookmarked": card.is_bookmarked,
            "is_resolved": card.is_resolved,
            "resolved_at": card.resolved_at.isoformat() if card.resolved_at else None,
            "note": card.note,
        })


class MistakeRecordReviewView(APIView):
    """POST /api/v1/tests/mistake-vault/<question_id>/record-review/

    Transparent Leitner spaced-review progression (boxes 1..5 -> 1/3/7/14/30 days).
    Never mutates original examination results, RASH revisions, or certificates.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, question_id: int) -> Response:
        from datetime import timedelta
        from django.utils import timezone
        from apps.tests.models import ReviewCard

        student = request.user
        authorized_attempt = TestAttempt.objects.filter(
            student=student,
            status__in=RELEASED_STATUSES,
            result__isnull=False,
            is_preview=False,
            voided_at__isnull=True,
            test__show_results_immediately=True,
            test__questions__id=question_id,
        ).exclude(access_source="revision").select_related("test").first()
        if authorized_attempt is None:
            return Response({"detail": "Savol topilmadi yoki ko'rishga ruxsat yo'q."}, status=404)

        remembered = bool(request.data.get("remembered", True))
        now = timezone.now()
        question = Question.objects.get(pk=question_id)
        card, _ = ReviewCard.objects.get_or_create(
            student=student,
            question=question,
            defaults={"subject": assessment_subject(authorized_attempt.test), "due_at": now},
        )
        card.reviews = int(card.reviews or 0) + 1
        card.last_reviewed_at = now
        if remembered:
            card.box = min(5, int(card.box or 1) + 1)
        else:
            card.box = 1
            card.lapses = int(card.lapses or 0) + 1
            card.is_resolved = False
            card.resolved_at = None
        interval_days = SPACED_REVIEW_INTERVAL_DAYS.get(card.box, 1)
        card.due_at = now + timedelta(days=interval_days)
        card.save(
            update_fields=[
                "box", "reviews", "lapses", "last_reviewed_at", "due_at", "is_resolved", "resolved_at",
            ]
        )
        return Response({
            "question_id": question_id,
            "remembered": remembered,
            "box": card.box,
            "interval_days": interval_days,
            "next_review_at": card.due_at.isoformat(),
            "reviews": card.reviews,
            "lapses": card.lapses,
            "is_due": False,
            "is_resolved": card.is_resolved,
        })


class RetryMistakesView(APIView):
    """POST /api/v1/tests/mistake-vault/retry/ — launch an isolated Retry Mistakes practice attempt.

    Never modifies original examination results, RASH revisions, or certificates.
    """

    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request: Request) -> Response:
        from apps.tests.models import ReviewCard

        student = request.user
        subject = str(request.data.get("subject") or "").strip().lower()
        topic_filter = str(request.data.get("topic") or "").strip().lower()
        bookmarked_only = bool(request.data.get("bookmarked_only", False))
        raw_qids = request.data.get("question_ids")
        allowed_qids = {x for x in raw_qids if type(x) is int} if isinstance(raw_qids, list) else None
        raw_test_id = request.data.get("test_id")
        test_id_filter = raw_test_id if type(raw_test_id) is int else None

        released_attempts = TestAttempt.objects.filter(
            student=student,
            status__in=RELEASED_STATUSES,
            result__isnull=False,
            is_preview=False,
            voided_at__isnull=True,
            test__show_results_immediately=True,
        ).exclude(access_source="revision").select_related("test").order_by("-completed_at", "-pk")
        if subject:
            released_attempts = released_attempts.filter(assessment_subject_filter(subject, "test__"))
        if test_id_filter:
            released_attempts = released_attempts.filter(test_id=test_id_filter)

        attempts_list = list(released_attempts[:20])
        if not attempts_list:
            return Response({"has_mistakes": False, "message": "Qayta mashq uchun xatolar topilmadi."})

        attempt_ids = [a.pk for a in attempts_list]
        correct_pairs = set(
            StudentAnswer.objects.filter(attempt_id__in=attempt_ids, is_correct=True)
            .values_list("attempt_id", "question_id")
        )
        cards_by_qid = {c.question_id: c for c in ReviewCard.objects.filter(student=student)}

        selected: list[tuple[Question, Test]] = []
        seen_q: set[int] = set()
        selected_subject = subject
        for att in attempts_list:
            attempt_subject = assessment_subject(att.test)
            if selected_subject and attempt_subject != selected_subject:
                continue
            for q in (
                att.test.questions.filter(question_type__in=PRACTICE_QUESTION_TYPES)
                .select_related("section", "reading_passage")
                .prefetch_related("choices")
                .order_by("position", "pk")
            ):
                if q.pk in seen_q or (att.pk, q.pk) in correct_pairs:
                    continue
                if allowed_qids is not None and q.pk not in allowed_qids:
                    continue
                card = cards_by_qid.get(q.pk)
                if card and card.is_resolved and not allowed_qids:
                    continue
                if bookmarked_only and not (card and card.is_bookmarked):
                    continue
                if topic_filter and _topic(q, attempt_subject).lower() != topic_filter:
                    continue
                selected_subject = attempt_subject
                seen_q.add(q.pk)
                selected.append((q, att.test))
                if len(selected) >= 30:
                    break
            if len(selected) >= 30:
                break

        if not selected:
            return Response({"has_mistakes": False, "message": "Tanlangan filtr bo'yicha xatolar topilmadi."})

        first_test = selected[0][1]
        weak_topics = {_topic(q, selected_subject) for q, _ in selected}
        exam_type = (Test.ExamType.GENERAL if selected_subject == "english" else
                     Test.ExamType.NATIONAL_CERT if selected_subject == "uzbek" else first_test.exam_type)
        retest = Test.objects.create(
            course=first_test.course,
            subject=selected_subject,
            exam_type=exam_type,
            title=f"Xatolar daftari mashqi ({len(selected)} savol)"[:250],
            description="Xatolar daftaridan yaratilgan shaxsiy qayta mashq (asosiy natijalarga ta'sir qilmaydi).",
            time_limit_minutes=max(10, len(selected) * 2),
            pass_percentage=70,
            difficulty=first_test.difficulty,
            status=Test.Status.PUBLISHED,
            is_active=True,
            access_type=Test.AccessType.STUDENTS_ONLY,
            audience_mode=Test.AudienceMode.GROUP_ONLY,
            shuffle_choices=False,
        )
        passages: dict[int, ReadingPassage] = {}
        for pos, (src, orig_test) in enumerate(selected, start=1):
            sp = src.reading_passage
            if sp and sp.pk not in passages:
                passages[sp.pk] = ReadingPassage.objects.create(
                    test=retest, title=sp.title, content=sp.content,
                    audio_url=sp.audio_url, source=sp.source,
                )
            src_cfg = src.config or {}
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
                config={
                    "topic": _topic(src, selected_subject),
                    "rash_label": src_cfg.get("rash_label") or str(pos),
                    "rash_fragment": src_cfg.get("rash_fragment") or "",
                    "source_question_id": src.pk,
                },
            )
            Choice.objects.bulk_create([
                Choice(question=cloned, text=c.text, is_correct=c.is_correct, position=c.position)
                for c in src.choices.all()
            ])

        revision_attempt = TestAttempt.objects.create(
            test=retest,
            student=student,
            status=TestAttempt.Status.IN_PROGRESS,
            mode="practice",
            study_mode="practice",
            access_source="revision",
            media_state={"mistake_notebook_retry": True, "source_question_ids": [q.pk for q, _ in selected]},
        )
        return _practice_response(revision_attempt, weak_topics, status.HTTP_201_CREATED)


def _compute_result_weak_topics(result) -> tuple[list[dict[str, Any]], list[Any]]:
    """Aggregate weak topics/sections and return (top_3_weak_topics, missed_questions)."""
    attempt = result.attempt
    if attempt is None:
        return [], []
    subject = assessment_subject(result.test)
    answers_by_qid = {
        a.question_id: a
        for a in StudentAnswer.objects.filter(attempt=attempt).select_related("question")
    }
    stats: dict[str, dict[str, int]] = {}
    missed_questions: list[Any] = []
    questions = (
        result.test.questions.select_related("section")
        .prefetch_related("choices")
        .order_by("position", "pk")
    )
    for q in questions:
        topic_name = _topic(q, subject) or "Umumiy"
        bucket = stats.setdefault(topic_name, {"total": 0, "correct": 0, "missed": 0})
        bucket["total"] += 1
        ans = answers_by_qid.get(q.pk)
        if ans is not None and ans.is_correct:
            bucket["correct"] += 1
        else:
            bucket["missed"] += 1
            missed_questions.append(q)

    weak_rows: list[dict[str, Any]] = []
    for topic_name, counts in stats.items():
        if counts["missed"] <= 0:
            continue
        total = counts["total"]
        acc = round((counts["correct"] / total) * 100.0, 1) if total > 0 else 0.0
        weak_rows.append(
            {
                "topic": topic_name,
                "total": total,
                "correct": counts["correct"],
                "missed": counts["missed"],
                "accuracy_pct": acc,
            }
        )
    weak_rows.sort(key=lambda row: (row["accuracy_pct"], -row["missed"], row["topic"]))
    return weak_rows[:3], missed_questions


class ResultWeakTopicsView(APIView):
    """GET /api/v1/results/<result_id>/weak-topics/ — top 3 weakest topics for a student's own result."""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, result_id: int) -> Response:
        from apps.results.models import Result

        result = (
            Result.objects.select_related("student", "test", "attempt")
            .filter(pk=result_id)
            .first()
        )
        if result is None:
            return Response({"detail": "Result not found."}, status=status.HTTP_404_NOT_FOUND)
        if result.student_id != request.user.pk and not getattr(request.user, "is_superuser", False):
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)

        weak_topics, missed = _compute_result_weak_topics(result)
        return Response(
            {
                "result_id": result.pk,
                "weak_topics": weak_topics,
                "missed_count": len(missed),
                "has_mistakes": len(missed) > 0,
            }
        )


class ResultPracticeMistakesView(APIView):
    """POST /api/v1/results/<result_id>/practice-mistakes/ — student-scoped 1-click mistakes practice payload."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, result_id: int) -> Response:
        from apps.results.models import Result

        result = (
            Result.objects.select_related("student", "test", "attempt")
            .filter(pk=result_id)
            .first()
        )
        if result is None:
            return Response({"detail": "Result not found."}, status=status.HTTP_404_NOT_FOUND)
        if result.student_id != request.user.pk and not getattr(request.user, "is_superuser", False):
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)

        weak_topics, missed = _compute_result_weak_topics(result)
        if not missed:
            return Response(
                {
                    "has_mistakes": False,
                    "result_id": result.pk,
                    "message": "Tabriklaymiz! Bu testda xato yoki tashlab ketilgan savol yo‘q.",
                    "weak_topics": [],
                    "questions": [],
                }
            )

        subject = assessment_subject(result.test)
        payload_questions = []
        for q in missed:
            choices = [
                {"id": c.pk, "text": c.text, "is_correct": bool(c.is_correct)}
                for c in q.choices.all()
            ]
            payload_questions.append(
                {
                    "id": q.pk,
                    "text": q.text,
                    "question_type": q.question_type,
                    "explanation": q.explanation or "",
                    "topic": _topic(q, subject) or "Umumiy",
                    "choices": choices,
                }
            )

        return Response(
            {
                "has_mistakes": True,
                "result_id": result.pk,
                "test_title": result.test.title,
                "total_mistakes": len(payload_questions),
                "weak_topics": weak_topics,
                "questions": payload_questions,
            }
        )
