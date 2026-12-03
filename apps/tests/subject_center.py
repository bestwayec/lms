"""Ona tili va adabiyot subject center (student view).

Everything comes from the student's own records: released answers and graded
results (``learning_service``), graded essay criteria, active classroom essay
assignments and the published catalogue visible to the student. Nothing is
estimated or filled in when there is no data.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from django.db.models import Avg, Count, Q

from apps.tests.exam_profiles import PROFILES
from apps.tests.learning_service import counted_results, learning_overview, released_answers
from apps.tests.models import Question, ReviewCard, Test, TestAttempt
from apps.tests.studio_service import TOPIC_AREAS, TOPICS_BY_SUBJECT

SUBJECT = "uzbek"
AREAS = ("grammar", "spelling", "literature", "reading", "writing", "mixed", "other")
TRACKS = (
    ("national_cert", "national_certificate"),
    ("attestation", "attestation"),
    ("topic_test", "topic_tests"),
    ("full_mock", "mock_exams"),
)
GRADED_ESSAY = ("graded", "ai_evaluated", "teacher_reviewed")


def _area(topic: str) -> str:
    return TOPIC_AREAS.get(topic, "other")


def area_progress(topics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in topics:
        bucket = totals[_area(row["topic"])]
        bucket[0] += row["correct"]
        bucket[1] += row["answered"]
    return [
        {"area": area, "correct": c, "answered": n, "accuracy": round(100 * c / n)}
        for area in AREAS
        for c, n in [totals.get(area, [0, 0])]
        if n
    ]


def catalogue(student) -> list[dict[str, Any]]:
    from apps.tests.visibility import visible_tests

    base = visible_tests(
        Test.objects.filter(status=Test.Status.PUBLISHED, is_active=True, subject=SUBJECT), student,
    ).annotate(n_questions=Count("questions"))
    done = set(TestAttempt.objects.filter(student=student, is_preview=False, test__subject=SUBJECT)
               .values_list("test_id", flat=True))
    tracks = []
    for category, key in TRACKS:
        qs = base.filter(assessment_category=category).order_by("-created_at")
        tracks.append({
            "key": key,
            "category": category,
            "count": qs.count(),
            "tests": [
                {"id": t.pk, "title": t.title, "questions": t.n_questions,
                 "time_limit_minutes": t.time_limit_minutes, "attempted": t.pk in done}
                for t in qs[:4]
            ],
        })
    return tracks


def essay_progress(student) -> dict[str, Any]:
    from apps.essays.models import EssayAssignment, EssayCriterionScore, EssaySubmission

    graded = EssaySubmission.objects.filter(student=student, status__in=GRADED_ESSAY).filter(
        Q(topic__subject=SUBJECT) | Q(topic__isnull=True)
    )
    criteria = (
        EssayCriterionScore.objects.filter(submission__in=graded)
        .values("criterion_id", "name")
        .annotate(average=Avg("score"), count=Count("pk"))
        .order_by("criterion_id")
    )
    recent = graded.order_by("-submitted_at", "-pk")[:5]
    assignments = EssayAssignment.objects.filter(
        is_active=True, group__students=student, topic__subject=SUBJECT,
    ).select_related("topic").order_by("due_at")[:5]
    return {
        "graded_count": graded.count(),
        "criteria": [
            {"criterion": c["criterion_id"], "name": c["name"],
             "average": round(float(c["average"]), 2), "count": c["count"],
             "maximum": float(EssayCriterionScore.CRITERION_MAX_SCORES.get(c["criterion_id"], 2))}
            for c in criteria
        ],
        "recent": [
            {"id": s.pk, "title": s.topic.title if s.topic_id else (s.custom_title or ""),
             "score": _score(s), "max_score": s.max_score, "status": s.status,
             "teacher_verified": s.status == "teacher_reviewed", "submitted_at": s.submitted_at}
            for s in recent
        ],
        "assignments": [
            {"id": a.pk, "topic_id": a.topic_id, "title": a.topic.title, "due_at": a.due_at}
            for a in assignments
        ],
    }


def _score(submission):
    value = submission.final_score if submission.final_score is not None else submission.total_score
    return float(value) if value is not None else None


def history(student, limit: int = 12) -> list[dict[str, Any]]:
    results = (
        counted_results(student, SUBJECT)
        .select_related("test")
        .prefetch_related("rash_revisions")
        .order_by("-calculated_at")[:limit]
    )
    rows = []
    for r in results:
        is_rash = r.scoring_version.startswith("rash:")
        rev = r.rash_revisions.first() if is_rash else None
        is_calibrated = bool(rev and rev.state == "final" and rev.score is not None)
        rows.append({
            "result_id": r.pk,
            "test_id": r.test_id,
            "title": r.test.title,
            "category": r.test.assessment_category,
            "score_kind": "calibrated_rash" if is_calibrated else "raw_practice",
            "percentage": float(r.percentage or 0),
            "objective_raw": rev.objective_raw if rev else r.correct_answers,
            "total_questions": r.total_questions,
            "calibrated_score": float(rev.score) if is_calibrated else None,
            "rash_level": rev.level if is_calibrated else "",
            "rash_state": rev.state if rev else "practice",
            "calculated_at": r.calculated_at,
        })
    return rows


def uzbek_center(student) -> dict[str, Any]:
    learning = learning_overview(student, SUBJECT)
    hist = history(student)
    resolved_cards = (
        ReviewCard.objects.filter(student=student, subject=SUBJECT, is_resolved=True)
        .select_related("question")
        .order_by("-resolved_at", "-pk")[:8]
    )
    recommendations = [
        {
            "topic": row["topic"],
            "accuracy": row["accuracy"],
            "reason": "verified_topic_accuracy",
            "action": "retry_mistakes",
        }
        for row in learning.get("weak_topics", [])[:5]
    ]
    return {
        "subject": SUBJECT,
        "learning": learning,
        "areas": area_progress(learning["topics"]),
        "topics": list(TOPICS_BY_SUBJECT[SUBJECT]),
        "tracks": catalogue(student),
        "essays": essay_progress(student),
        "history": hist,
        "raw_practice_history": [h for h in hist if h["score_kind"] == "raw_practice"],
        "calibrated_grade_history": [h for h in hist if h["score_kind"] == "calibrated_rash"],
        "recently_resolved_mistakes": [
            {
                "question_id": c.question_id,
                "question_text": c.question.text[:140],
                "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
            }
            for c in resolved_cards
        ],
        "recommendations": recommendations,
        "bookmarks": ReviewCard.objects.filter(student=student, subject=SUBJECT).count(),
        "profiles": {key: {"version": PROFILES[key].version, "status": PROFILES[key].status,
                           "tasks": PROFILES[key].total_tasks, "minutes": PROFILES[key].time_minutes}
                     for key in ("ms_uzbek", "attestation_general")},
    }


def bookmark_question(student, question_id: int) -> tuple[ReviewCard, bool]:
    """Save a question to the student's revision deck.

    Only questions the student already answered in a released, non-voided
    attempt can be saved, so bookmarking never reveals unreleased material.
    """
    from django.utils import timezone

    answered = released_answers(student).filter(question_id=question_id).select_related("attempt__test").first()
    if answered is None:
        raise ValueError("Only questions from your released results can be saved.")
    question = Question.objects.get(pk=question_id)
    return ReviewCard.objects.get_or_create(
        student=student, question=question,
        defaults={"subject": answered.attempt.test.subject, "due_at": timezone.now()},
    )
