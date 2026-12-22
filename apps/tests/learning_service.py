"""Learning intelligence from real, released assessment history.

Only answers from finished, non-preview, non-voided attempts whose results are
released to the student are used. Recommendations are deterministic rules; no
AI scores or invented progress numbers are produced.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.db import transaction
from django.db.models import Avg, Count
from django.utils import timezone

from apps.results.models import Result
from apps.tests.models import Choice, LearningGoal, Question, ReviewCard, StudentAnswer, Test, TestAttempt
from apps.tests.rash_architecture import answers_released_filter, assessment_subject, assessment_subject_filter

RELEASED = (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT)
REVIEWABLE_TYPES = (
    Question.QuestionType.SINGLE_CHOICE,
    Question.QuestionType.MULTIPLE_CHOICE,
    Question.QuestionType.LEGACY_MULTIPLE,
    Question.QuestionType.TRUE_FALSE_NOT_GIVEN,
    Question.QuestionType.TEXT_MATCH,
)
# Leitner intervals in days for boxes 1..5.
INTERVALS = {1: 1, 2: 3, 3: 7, 4: 14, 5: 30}
SUBJECTS = ("uzbek", "english", "chemistry", "biology", "law")


def released_answers(student, subject: str = ""):
    qs = StudentAnswer.objects.filter(
        attempt__student=student,
        attempt__status__in=RELEASED,
        attempt__is_preview=False,
        attempt__voided_at__isnull=True,
        attempt__result__isnull=False,
    ).filter(answers_released_filter("attempt__")).exclude(attempt__access_source="revision")
    return qs.filter(assessment_subject_filter(subject, "attempt__test__")) if subject else qs


def counted_results(student, subject: str = ""):
    qs = Result.objects.filter(
        student=student,
        attempt__is_preview=False,
        attempt__voided_at__isnull=True,
        grading_status="graded",
    ).exclude(attempt__access_source="revision")
    return qs.filter(assessment_subject_filter(subject, "test__")) if subject else qs


# ---------------------------------------------------------------------------
# Goals
# ---------------------------------------------------------------------------
def save_goal(student, subject: str, *, target_percentage: int, weekly_tests: int, target_date=None) -> LearningGoal:
    if subject not in SUBJECTS:
        raise ValueError("Unknown subject.")
    if not 1 <= int(target_percentage) <= 100 or not 1 <= int(weekly_tests) <= 50:
        raise ValueError("Target must be 1–100% and 1–50 tests per week.")
    goal, _ = LearningGoal.objects.update_or_create(
        student=student, subject=subject,
        defaults={"target_percentage": int(target_percentage), "weekly_tests": int(weekly_tests), "target_date": target_date},
    )
    return goal


# ---------------------------------------------------------------------------
# Progress, weak topics and recommendations
# ---------------------------------------------------------------------------
def _topic_of(question: Question, subject: str) -> str:
    from apps.tests.views_mistakes import _topic

    return _topic(question, subject)


def topic_stats(student, subject: str, days: int = 90) -> list[dict[str, Any]]:
    since = timezone.now() - timedelta(days=days)
    answers = released_answers(student, subject).filter(attempt__completed_at__gte=since).select_related(
        "question__section", "attempt__test",
    ).order_by("-answered_at")[:1500]
    stats: dict[str, list[int]] = {}
    for answer in answers:
        if answer.question_id is None or answer.is_correct is None:
            continue
        topic = _topic_of(answer.question, assessment_subject(answer.attempt.test))
        bucket = stats.setdefault(topic, [0, 0])
        bucket[0] += int(bool(answer.is_correct))
        bucket[1] += 1
    rows = [
        {"topic": topic, "correct": c, "answered": n, "accuracy": round(100 * c / n)}
        for topic, (c, n) in stats.items() if n
    ]
    return sorted(rows, key=lambda r: (r["accuracy"], -r["answered"]))


def _window_average(student, subject: str, start, end) -> float | None:
    agg = counted_results(student, subject).filter(calculated_at__gte=start, calculated_at__lt=end).aggregate(
        avg=Avg("percentage"), n=Count("pk"),
    )
    return round(float(agg["avg"]), 1) if agg["n"] else None


def _next_difficulty(average: float | None) -> str:
    if average is None:
        return Test.Difficulty.EASY
    if average >= 80:
        return Test.Difficulty.HARD
    if average >= 60:
        return Test.Difficulty.MEDIUM
    return Test.Difficulty.EASY


def recommended_tests(student, subject: str, difficulty: str, limit: int = 3) -> list[dict[str, Any]]:
    from apps.tests.visibility import visible_tests

    done = TestAttempt.objects.filter(student=student, is_preview=False).values("test_id")
    base = visible_tests(
        Test.objects.filter(assessment_subject_filter(subject), status=Test.Status.PUBLISHED, is_active=True), student,
    ).exclude(pk__in=done)
    picks = list(base.filter(difficulty=difficulty).order_by("-created_at")[:limit])
    if len(picks) < limit:
        picks += list(base.exclude(pk__in=[t.pk for t in picks]).order_by("-created_at")[: limit - len(picks)])
    return [{"id": t.pk, "title": t.title, "difficulty": t.difficulty} for t in picks]


def learning_overview(student, subject: str) -> dict[str, Any]:
    now = timezone.now()
    goal = LearningGoal.objects.filter(student=student, subject=subject).first()
    week_start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    this_week = counted_results(student, subject).filter(calculated_at__gte=week_start).count()
    recent = _window_average(student, subject, now - timedelta(days=30), now)
    previous = _window_average(student, subject, now - timedelta(days=60), now - timedelta(days=30))
    total = counted_results(student, subject).count()
    topics = topic_stats(student, subject)
    weak = [t for t in topics if t["answered"] >= 3 and t["accuracy"] < 60][:5]
    review_cards = ReviewCard.objects.filter(assessment_subject_filter(subject, "question__test__"), student=student)
    due = review_cards.filter(due_at__lte=now, is_resolved=False).count()
    difficulty = _next_difficulty(recent)
    recommendations: list[dict[str, Any]] = []
    if due:
        recommendations.append({"kind": "review", "count": due})
    for topic in weak[:3]:
        recommendations.append({"kind": "topic", "topic": topic["topic"], "accuracy": topic["accuracy"]})
    if goal and this_week < goal.weekly_tests:
        recommendations.append({"kind": "weekly_goal", "remaining": goal.weekly_tests - this_week})
    tests = recommended_tests(student, subject, difficulty)
    if tests:
        recommendations.append({"kind": "tests", "difficulty": difficulty, "tests": tests})
    return {
        "subject": subject,
        "goal": goal and {
            "target_percentage": goal.target_percentage, "weekly_tests": goal.weekly_tests,
            "target_date": goal.target_date,
        },
        "progress": {
            "results_total": total,
            "this_week": this_week,
            "average_30d": recent,
            "average_prev_30d": previous,
            "trend": None if recent is None or previous is None else round(recent - previous, 1),
            "goal_gap": None if goal is None or recent is None else round(goal.target_percentage - recent, 1),
        },
        "topics": topics[:12],
        "weak_topics": weak,
        "review_due": due,
        "review_total": review_cards.count(),
        "next_difficulty": difficulty,
        "recommendations": recommendations,
    }


# ---------------------------------------------------------------------------
# Spaced repetition (Leitner)
# ---------------------------------------------------------------------------
def sync_review_cards(student, subject: str = "") -> int:
    """Create cards for released mistakes across all 5 subjects without Uzbek-only assumptions."""
    wrong = (
        released_answers(student, subject)
        .filter(is_correct=False, question__question_type__in=REVIEWABLE_TYPES)
        .select_related("attempt__test")
        .order_by("-answered_at")[:500]
    )
    existing = set(ReviewCard.objects.filter(student=student).values_list("question_id", flat=True))
    now = timezone.now()
    seen_new: set[int] = set()
    cards: list[ReviewCard] = []
    for ans in wrong:
        qid = ans.question_id
        if not qid or qid in existing or qid in seen_new:
            continue
        seen_new.add(qid)
        cards.append(
            ReviewCard(
                student=student,
                question_id=qid,
                subject=assessment_subject(ans.attempt.test),
                due_at=now,
            )
        )
    ReviewCard.objects.bulk_create(cards, ignore_conflicts=True)
    return len(cards)


def due_cards(student, subject: str = "", limit: int = 10) -> list[dict[str, Any]]:
    qs = ReviewCard.objects.filter(
        student=student, due_at__lte=timezone.now(), is_resolved=False,
    ).select_related("question__test", "question__section")
    if subject:
        qs = qs.filter(assessment_subject_filter(subject, "question__test__"))
    cards = list(qs.order_by("due_at", "box")[:limit])
    choices: dict[int, list[Choice]] = {}
    if cards:
        for c in Choice.objects.filter(question_id__in=[card.question_id for card in cards]).order_by("position", "pk"):
            choices.setdefault(c.question_id, []).append(c)
    out = []
    for card in cards:
        card_subject = assessment_subject(card.question.test)
        out.append({
            "id": card.pk,
            "question_id": card.question_id,
            "box": card.box,
            "subject": card_subject,
            "topic": _topic_of(card.question, card_subject),
            "question": {
                "text": card.question.text,
                "type": card.question.question_type,
                "passage": (card.question.passage or "")[:1500],
                "choices": [{"id": c.pk, "text": c.text} for c in choices.get(card.question_id, [])],
            },
        })
    return out


def _correct(question: Question, choice_ids: list[int], text: str, *, subject: str = "") -> bool:
    keys = set(question.choices.filter(is_correct=True).values_list("pk", flat=True))
    if keys:
        return set(choice_ids) == keys
    accepted_list = [k.strip() for k in (question.correct_text or "").split("|") if k.strip()]
    if not accepted_list:
        return False
    subj = subject or (assessment_subject(question.test) if question.test_id else "uzbek")
    if subj != "english":
        from apps.tests.rash_subjects import check_subject_short_answer

        return check_subject_short_answer(text, accepted_list, subject=subj)
    accepted = {k.lower() for k in accepted_list}
    return text.strip().lower() in accepted


@transaction.atomic
def answer_card(student, card_id: int, *, choice_ids: list[int] | None = None, text: str = "") -> dict[str, Any]:
    card = (
        ReviewCard.objects.select_for_update()
        .select_related("question__test")
        .get(pk=card_id, student=student)
    )
    now = timezone.now()
    if card.due_at > now:
        raise ValueError("This card is not due yet.")
    card_subject = assessment_subject(card.question.test) if card.question.test_id else (card.subject or "uzbek")
    correct = _correct(card.question, [int(i) for i in (choice_ids or [])], text or "", subject=card_subject)
    card.reviews += 1
    card.last_reviewed_at = now
    if correct:
        card.box = min(card.box + 1, 5)
    else:
        card.box = 1
        card.lapses += 1
        card.is_resolved = False
        card.resolved_at = None
    card.due_at = now + timedelta(days=INTERVALS[card.box])
    card.save(update_fields=["box", "due_at", "reviews", "lapses", "last_reviewed_at", "is_resolved", "resolved_at"])
    q = card.question
    return {
        "correct": correct,
        "box": card.box,
        "subject": card_subject,
        "next_due": card.due_at,
        "correct_choice_ids": sorted(q.choices.filter(is_correct=True).values_list("pk", flat=True)),
        "correct_text": q.correct_text if not q.choices.exists() else "",
        "explanation": q.explanation,
    }

