"""All four RASH subjects (uzbek, chemistry, biology, law) share ONE 1PL Rasch flow.

enable_rash -> attempt -> SubmitAttemptService -> approved 1PL calibration ->
RashResultRevision(final, score, level) -> ResultDetailSerializer(rash payload) ->
SubjectCenter history (calibrated_rash) + weak_topics + recommendations + areas.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.results.models import Result
from apps.results.serializers import ResultDetailSerializer
from apps.tests.models import (
    Choice,
    Question,
    RashCalibration,
    RashExamPackage,
    RashExternalEssayScore,
    RashResultRevision,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rasch_core import MODEL_RASCH_1PL
from apps.tests.rash_subjects import requires_written_essay, spec_for_subject
from apps.tests.services import SubmitAttemptService

SUBJECTS = ("uzbek", "chemistry", "biology", "law")

# Weak topic (answered 3 times, 1 correct = 33% -> weak) + one extra topic per subject.
WEAK_TOPIC = {
    "uzbek": "imlo",
    "chemistry": "umumiy_kimyo",
    "biology": "sitologiya",
    "law": "konstitutsiyaviy_huquq",
}
EXTRA_TOPIC = {
    "uzbek": "grammatika",
    "chemistry": "stexiometriya",
    "biology": "genetika",
    "law": "fuqarolik_huquqi",
}
# TOPIC_AREAS roll-up expected in SubjectCenter.areas for the two topics above.
WEAK_AREA = {"uzbek": "spelling", "chemistry": "general", "biology": "cell", "law": "public"}
EXTRA_AREA = {"uzbek": "grammar", "chemistry": "calculation", "biology": "genetics", "law": "civil"}


def _build_full_package(test, subj, *, admin):
    spec = spec_for_subject(subj)
    assert spec is not None and spec.profile_key == f"ms_{subj}"
    now = timezone.now()
    package = RashExamPackage.objects.create(
        identifier=f"{subj}-parity-full",
        test=test,
        subject=subj,
        profile_key=spec.profile_key,
        mode=RashExamPackage.Mode.FULL,
        source_origin=RashExamPackage.SourceOrigin.STUDIO_PACKAGE,
        revision="1.0",
        source_digest="a" * 64,
        manifest_digest="b" * 64,
        attribution="GRANDEC",
        review_confirmed=True,
        distribution_confirmed=True,
        classroom_distribution_confirmed=True,
        published_at=now - timedelta(hours=1),
    )
    calibration = RashCalibration.objects.create(
        package=package,
        subject=subj,
        version="v1",
        status=RashCalibration.Status.APPROVED,
        approved_at=now - timedelta(minutes=30),
        approved_by=admin,
        model_type=MODEL_RASCH_1PL,
        dataset_digest="c" * 64,
        reference=f"Approved 1PL calibration for {subj}",
        mean=Decimal("0"),
        standard_deviation=Decimal("1"),
        difficulties={
            "Q1": "-1.5",
            "Q2": "1.5",
            "Q3": "1.5",
            "Q4": "1.5",
            "Q5": "-1.5",
            "Q6": "-1.5",
            "Q7": "-1.5",
            "Q8": "-1.5",
        },
        diagnostics={"warnings": []},
        eligible_count=60,
        synthetic=False,
    )
    return package, calibration


# (topic bucket, difficulty, is_correct): weak topic = 1/4 correct (25%), extra topic = 4/4.
ANSWER_PLAN = (
    ("weak", "-1.5", True),
    ("weak", "1.5", False),
    ("weak", "1.5", False),
    ("weak", "1.5", False),
    ("extra", "-1.5", True),
    ("extra", "-1.5", True),
    ("extra", "-1.5", True),
    ("extra", "-1.5", True),
)


def _build_rash_test(teacher, course, subj):
    test = Test.objects.create(
        title=f"{subj} parity full mock",
        course=course,
        created_by=teacher,
        subject=subj,
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
        enable_rash=True,
        status=Test.Status.PUBLISHED,
        show_results_immediately=True,
    )
    questions = []
    for idx, (bucket, _difficulty, _correct) in enumerate(ANSWER_PLAN, start=1):
        topic = WEAK_TOPIC[subj] if bucket == "weak" else EXTRA_TOPIC[subj]
        q = Question.objects.create(
            test=test,
            position=idx,
            text=f"{subj} Q{idx} ({topic})",
            question_type=Question.QuestionType.SINGLE_CHOICE,
            points=1,
            config={"rash_label": f"Q{idx}", "topic": topic, "rash_revision": True},
        )
        Choice.objects.create(question=q, text="To'g'ri", is_correct=True)
        Choice.objects.create(question=q, text="Noto'g'ri", is_correct=False)
        questions.append(q)
    return test, questions


def _run_rash_attempt(admin, teacher, student, subj):
    course = Course.objects.create(title=f"{subj} parity course", slug=f"{subj}-parity", teacher=teacher)
    test, questions = _build_rash_test(teacher, course, subj)
    package, calibration = _build_full_package(test, subj, admin=admin)

    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    for q, (_bucket, _difficulty, is_correct) in zip(questions, ANSWER_PLAN):
        answer = StudentAnswer.objects.create(attempt=attempt, question=q)
        answer.selected_choices.add(q.choices.get(is_correct=is_correct))

    if requires_written_essay(subj, package.mode):
        # Only uzbek full mock needs the 24-point essay; provide a verified external score.
        RashExternalEssayScore.objects.create(
            attempt=attempt,
            verified_score=Decimal("18.0"),
            status=RashExternalEssayScore.Status.APPROVED,
            revision=1,
        )

    SubmitAttemptService.execute(attempt.pk, student)
    attempt.refresh_from_db()
    result = Result.objects.get(attempt=attempt)
    return {
        "package": package,
        "calibration": calibration,
        "attempt": attempt,
        "result": result,
        "question_ids": [q.pk for q in questions],
    }


@pytest.mark.django_db
@pytest.mark.parametrize("subj", SUBJECTS)
def test_four_rash_subjects_share_calibrated_result_and_subject_center_history(subj):
    admin = User.objects.create_superuser(email=f"parity-admin-{subj}@example.test", password="pw")
    teacher = User.objects.create_user(email=f"parity-teacher-{subj}@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email=f"parity-student-{subj}@example.test", password="pw", role="student")

    ctx = _run_rash_attempt(admin, teacher, student, subj)
    attempt, result, calibration = ctx["attempt"], ctx["result"], ctx["calibration"]

    # 1) Attempt finished + result is graded and RASH-scored.
    assert attempt.status == TestAttempt.Status.COMPLETED
    assert result.grading_status == "graded"
    assert result.scoring_version.startswith("rash:")

    # 2) The authoritative revision is FINAL and calibrated (T = 50 + 10*theta scale, A+..C levels).
    rev = result.rash_revisions.order_by("-number").first()
    assert rev is not None
    assert rev.state == RashResultRevision.State.FINAL
    assert rev.calibration_id == calibration.pk
    assert rev.score is not None and rev.level in {"A+", "A", "B+", "B", "C+", "C"}
    assert rev.objective_raw == 5
    # T = 50 + 10 * theta: 5/8 correct with the calibrated difficulties lands above the C+ threshold (50).
    assert rev.score >= Decimal("50")
    if subj == "uzbek":
        # Uzbek full mock averages the objective T-score with the standardized verified essay (27 + 2*18 = 63).
        assert Decimal("50") <= rev.score <= Decimal("70")
        assert rev.level in {"C+", "B", "B+", "A", "A+"}
    else:
        # Chemistry / biology / law are pure objective 1PL: no essay, same T-scale and level cutoffs.
        assert Decimal("50") <= rev.score <= Decimal("60")
        assert rev.level == "C+"
    assert rev.official_national_equivalence is False
    if subj == "uzbek":
        assert rev.essay_raw == Decimal("18.0")
        assert rev.essay_standardized is not None
    else:
        assert rev.essay_raw is None
        assert rev.essay_standardized is None

    # 3) Student-facing result payload carries the same calibrated score, level and state.
    payload = ResultDetailSerializer(result).data
    rash = payload["rash_assessment"]
    assert rash is not None
    assert rash["state"] == "final"
    assert rash["calibration_version"] == "v1"
    assert Decimal(rash["score"]) == rev.score
    assert rash["level"] == rev.level
    assert rash["model_type"] == MODEL_RASCH_1PL
    assert rash["official_national_equivalence"] is False

    # 4) SubjectCenter history + weak topics + recommendations + areas all work identically.
    api = APIClient()
    api.force_authenticate(student)
    center_res = api.get(f"/api/v1/subjects/{subj}/center/")
    assert center_res.status_code == 200, center_res.data
    center = center_res.json()
    assert center["subject"] == subj

    calibrated_history = center["calibrated_grade_history"]
    assert len(calibrated_history) == 1
    row = calibrated_history[0]
    assert row["result_id"] == result.pk
    assert row["score_kind"] == "calibrated_rash"
    assert row["rash_state"] == "final"
    assert row["rash_level"] == rev.level
    assert row["calibrated_score"] == float(rev.score)
    assert row["test_id"] == attempt.test_id
    assert center["raw_practice_history"] == []

    weak_topics = center["learning"]["weak_topics"]
    assert any(t["topic"] == WEAK_TOPIC[subj] and t["accuracy"] == 25 for t in weak_topics), weak_topics
    assert all(t["topic"] != EXTRA_TOPIC[subj] for t in weak_topics)
    recommended_topics = [r["topic"] for r in center["recommendations"]]
    assert WEAK_TOPIC[subj] in recommended_topics
    areas = {row["area"]: row for row in center["areas"]}
    assert areas[WEAK_AREA[subj]] == {
        "area": WEAK_AREA[subj],
        "correct": 1,
        "answered": 4,
        "accuracy": 25,
    }, areas
    assert areas[EXTRA_AREA[subj]]["accuracy"] == 100
    assert center["profiles"][f"ms_{subj}"]["tasks"] > 0

    # 5) Five-subject isolation: no other subject center sees this result.
    for other in SUBJECTS:
        if other == subj:
            continue
        other_center = api.get(f"/api/v1/subjects/{other}/center/").json()
        assert other_center["history"] == []
        assert other_center["learning"]["weak_topics"] == []


@pytest.mark.django_db
@pytest.mark.parametrize("subj", SUBJECTS)
def test_enable_rash_toggle_creates_rasch_dynamic_test_for_every_rash_subject(subj):
    """Smart-create with enable_rash=True behaves the same for all 4 RASH subjects."""
    teacher = User.objects.create_user(email=f"toggle-teacher-{subj}@example.test", password="pw", role="teacher")
    api = APIClient()
    api.force_authenticate(teacher)
    resp = api.post(
        "/api/tests/smart-create/",
        {
            "test_title": f"{subj} 1-toggle RASH",
            "subject": subj,
            "duration_minutes": 60,
            "enable_rash": True,
            "questions": [
                {
                    "text": "Q1",
                    "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
                    "correct": "A",
                    "points": 1,
                },
                {
                    "text": "Q2",
                    "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
                    "correct": "B",
                    "points": 1,
                },
            ],
        },
        format="json",
    )
    assert resp.status_code in (200, 201), resp.data
    body = resp.json()
    assert body["enable_rash"] is True
    test = Test.objects.get(pk=body["test_id"])
    assert test.subject == subj
    assert test.enable_rash is True
    assert test.scoring_type == Test.ScoringType.RASCH_DYNAMIC
    assert test.time_limit_minutes == 60
    assert test.questions.count() == 2
