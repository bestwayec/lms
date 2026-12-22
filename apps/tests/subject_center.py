"""Rasch subject center for all four RASH subjects (uzbek, chemistry, biology, law).

Everything comes from the student's own records: released answers and graded
results (``learning_service``), graded essay criteria, active classroom essay
assignments and the published catalogue visible to the student. Nothing is
estimated or filled in when there is no data.

All four subjects share one shape (``subject_center(student, subject)``):
history + calibrated history + weak_topics + recommendations + areas. Only the
area taxonomy and the optional essay block differ per subject.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from django.db.models import Avg, Count, OuterRef, Q, Subquery

from apps.tests.exam_profiles import PROFILES
from apps.tests.learning_service import counted_results, learning_overview, released_answers
from apps.tests.models import Question, ReviewCard, Test, TestAttempt
from apps.tests.rash_architecture import assessment_subject, assessment_subject_filter
from apps.tests.studio_service import TOPIC_AREAS, TOPICS_BY_SUBJECT

SUBJECT = "uzbek"
AREAS = ("grammar", "spelling", "literature", "reading", "writing", "mixed", "other")
# Mirrors apps.tests.studio_service.TOPIC_AREAS roll-ups per subject (equal depth for all 4 RASH subjects).
SUBJECT_AREAS: dict[str, tuple[str, ...]] = {
    "uzbek": AREAS,
    "chemistry": ("general", "inorganic", "organic", "calculation", "physical", "mixed", "other"),
    "biology": ("cell", "genetics", "botany", "zoology", "human", "ecology", "evolution", "mixed", "other"),
    "law": ("public", "civil", "criminal", "theory", "mixed", "other"),
}
TRACKS = (
    ("national_cert", "national_certificate"),
    ("attestation", "attestation"),
    ("topic_test", "topic_tests"),
    ("full_mock", "mock_exams"),
)
GRADED_ESSAY = ("graded", "ai_evaluated", "teacher_reviewed")


def _area(topic: str) -> str:
    return TOPIC_AREAS.get(topic, "other")


def area_progress(topics: list[dict[str, Any]], subject: str = SUBJECT) -> list[dict[str, Any]]:
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for row in topics:
        bucket = totals[_area(row["topic"])]
        bucket[0] += row["correct"]
        bucket[1] += row["answered"]
    return [
        {"area": area, "correct": c, "answered": n, "accuracy": round(100 * c / n)}
        for area in SUBJECT_AREAS.get((subject or SUBJECT).strip().lower(), AREAS)
        for c, n in [totals.get(area, [0, 0])]
        if n
    ]


def catalogue(student, subject: str = SUBJECT) -> list[dict[str, Any]]:
    from apps.tests.visibility import visible_tests

    base = visible_tests(
        Test.objects.filter(assessment_subject_filter(subject), status=Test.Status.PUBLISHED, is_active=True), student,
    ).annotate(n_questions=Count("questions"))
    done = set(TestAttempt.objects.filter(student=student, is_preview=False, test__subject=subject)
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


def essay_progress(student, subject: str = SUBJECT) -> dict[str, Any]:
    from apps.essays.models import EssayAssignment, EssayCriterionScore, EssaySubmission

    q_filter = Q(topic__subject=subject) | Q(topic__isnull=True) if subject == "uzbek" else Q(topic__subject=subject)
    graded = EssaySubmission.objects.filter(student=student, status__in=GRADED_ESSAY).filter(q_filter)
    criteria = (
        EssayCriterionScore.objects.filter(submission__in=graded)
        .values("criterion_id", "name")
        .annotate(average=Avg("score"), count=Count("pk"))
        .order_by("criterion_id")
    )
    recent = graded.order_by("-submitted_at", "-pk")[:5]
    assignments = EssayAssignment.objects.filter(
        is_active=True, group__students=student, topic__subject=subject,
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


def history(student, subject: str = SUBJECT, limit: int = 12) -> list[dict[str, Any]]:
    results = (
        counted_results(student, subject)
        .select_related("test")
        .prefetch_related("rash_revisions")
        .order_by("-calculated_at")[:limit]
    )
    rows = []
    for r in results:
        is_rash = r.scoring_version.startswith("rash:")
        rev = r.rash_revisions.first() if is_rash else None
        is_calibrated = bool(rev and rev.state == "final" and rev.score is not None and rev.calibration_id)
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


def _student_rash_workspace_sections(student, subject: str = SUBJECT) -> dict[str, Any]:
    from apps.courses.models import Homework
    from apps.results.models import Certificate
    from apps.tests.models import RashExamPackage, RashResultRevision, TestAttempt
    from apps.tests.visibility import visible_tests

    assigned_ids = set(
        Homework.objects.filter(
            test__subject=subject,
            status=Homework.Status.ACTIVE,
        )
        .filter(
            models_q_for_student_homework(student)
        )
        .values_list("test_id", flat=True)
    )

    visible_subject = list(
        visible_tests(Test.objects.filter(assessment_subject_filter(subject), status=Test.Status.PUBLISHED, is_active=True), student)
        .select_related("rash_package")
        .annotate(q_count=Count("questions", distinct=True))
        .order_by("-created_at")[:60]
    )
    attempted_ids = set(
        TestAttempt.objects.filter(student=student, test__subject=subject, is_preview=False, voided_at__isnull=True)
        .exclude(access_source="revision")
        .values_list("test_id", flat=True)
    )

    def _card(t: Test) -> dict[str, Any]:
        pkg = getattr(t, "rash_package", None)
        return {
            "id": t.pk,
            "title": t.title,
            "subject": t.subject,
            "questions": getattr(t, "q_count", 0),
            "time_limit_minutes": t.time_limit_minutes,
            "mode": pkg.mode if pkg else ("full" if t.assessment_category == Test.AssessmentCategory.FULL_MOCK else "practice"),
            "is_assigned": t.pk in assigned_ids,
            "is_pro": bool(t.access_type == Test.AccessType.PRO_ONLY or (pkg and pkg.source_origin == RashExamPackage.SourceOrigin.MANIFEST)),
            "attempted": t.pk in attempted_ids,
        }

    cards = [_card(t) for t in visible_subject]
    active_attempts = [
        {
            "attempt_id": a.pk,
            "test_id": a.test_id,
            "title": a.test.title,
            "started_at": a.started_at.isoformat() if a.started_at else None,
        }
        for a in TestAttempt.objects.filter(
            assessment_subject_filter(subject, "test__"),
            student=student,
            status=TestAttempt.Status.IN_PROGRESS,
            is_preview=False,
            voided_at__isnull=True,
        )
        .exclude(access_source="revision")
        .select_related("test")
        .order_by("-started_at")[:10]
    ]
    latest_revision = RashResultRevision.objects.filter(result_id=OuterRef("result_id")).values("pk")[:1]
    pending_reviews = [
        {
            "result_id": rev.result_id,
            "attempt_id": rev.result.attempt_id,
            "title": rev.result.test.title,
            "state": rev.state,
            "objective_raw": rev.objective_raw,
            "created_at": rev.created_at.isoformat() if rev.created_at else None,
        }
        for rev in RashResultRevision.objects.filter(
            assessment_subject_filter(subject, "result__test__"),
            pk=Subquery(latest_revision),
            result__student=student,
            result__attempt__is_preview=False,
            result__attempt__voided_at__isnull=True,
            state__in=(
                RashResultRevision.State.PENDING_ESSAY,
                RashResultRevision.State.REJECTED_ESSAY,
                RashResultRevision.State.PENDING_CALIBRATION,
            ),
        )
        .select_related("result__test")
        .order_by("-created_at", "-pk")[:15]
    ]

    certificates = [
        {
            "id": c.pk,
            "certificate_number": c.certificate_number,
            "test_title": c.test.title,
            "score": str(c.rash_revision.score) if c.rash_revision and c.rash_revision.score is not None else None,
            "level": c.rash_revision.level if c.rash_revision else "",
            "status": c.status,
            "verify_url": f"/verify/{c.certificate_number}",
            "download_url": f"/api/certificates/{c.pk}/download/",
        }
        for c in Certificate.objects.filter(
            assessment_subject_filter(subject, "test__"),
            student=student,
            rash_revision__isnull=False,
            revoked_at__isnull=True,
        )
        .select_related("test", "rash_revision")
        .order_by("-issued_at", "-pk")[:20]
    ]
    return {
        "assigned_exams": [c for c in cards if c["is_assigned"]],
        "pro_exams": [c for c in cards if c["is_pro"] and not c["is_assigned"]],
        "practice_exams": [c for c in cards if c["mode"] == "practice"],
        "full_mock_exams": [c for c in cards if c["mode"] == "full"],
        "active_attempts": active_attempts,
        "pending_reviews": pending_reviews,
        "certificates": certificates,
    }


def models_q_for_student_homework(student):
    from django.db.models import Q

    return Q(student=student) | Q(group__students=student, group__status="active")


def subject_center(student, subject: str = SUBJECT) -> dict[str, Any]:
    subj = (subject or SUBJECT).strip().lower()
    if subj not in ("uzbek", "chemistry", "biology", "law"):
        raise ValueError(f"Unsupported Rasch subject center: {subj}")
    learning = learning_overview(student, subj)
    hist = history(student, subject=subj)
    resolved_cards = (
        ReviewCard.objects.filter(student=student, subject=subj, is_resolved=True)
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
    sections = _student_rash_workspace_sections(student, subject=subj)
    profile_keys = [k for k in (f"ms_{subj}", "attestation_general") if k in PROFILES]
    return {
        "subject": subj,
        "learning": learning,
        "areas": area_progress(learning["topics"], subj),
        "topics": list(TOPICS_BY_SUBJECT.get(subj, [])),
        "tracks": catalogue(student, subject=subj),
        **sections,
        "essays": essay_progress(student, subject=subj),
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
        "bookmarks": ReviewCard.objects.filter(student=student, subject=subj).count(),
        "profiles": {
            key: {
                "version": PROFILES[key].version,
                "status": PROFILES[key].status,
                "tasks": PROFILES[key].total_tasks,
                "minutes": PROFILES[key].time_minutes,
            }
            for key in profile_keys
        },
    }


def uzbek_center(student) -> dict[str, Any]:
    return subject_center(student, "uzbek")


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
        defaults={"subject": assessment_subject(answered.attempt.test), "due_at": timezone.now()},
    )
