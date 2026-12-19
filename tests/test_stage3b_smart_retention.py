"""Stage 3B tests: duration_minutes==0, mistakes-practice RBAC, empty mistakes, weak-topic aggregation."""

from __future__ import annotations

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.results.models import Result
from apps.tests.models import (
    Choice,
    ExamSection,
    AttemptSectionProgress,
    Question,
    StudentAnswer,
    Test,
    TestAttempt,
)


def _auth(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


@pytest.fixture
def teacher(db):
    return User.objects.create_user(
        email="t_s3b@grandec.test", password="Password123!", role=User.Role.TEACHER, is_active=True
    )


@pytest.fixture
def student_a(db):
    return User.objects.create_user(
        email="sa_s3b@grandec.test", password="Password123!", role=User.Role.STUDENT, is_active=True
    )


@pytest.fixture
def student_b(db):
    return User.objects.create_user(
        email="sb_s3b@grandec.test", password="Password123!", role=User.Role.STUDENT, is_active=True
    )


@pytest.mark.django_db
def test_zero_duration_is_untimed_and_never_expires(teacher, student_a):
    course = Course.objects.create(title="Untimed Course", teacher=teacher, status=Course.Status.PUBLISHED)
    test = Test.objects.create(
        title="Untimed Test",
        course=course,
        created_by=teacher,
        status=Test.Status.PUBLISHED,
        time_limit_minutes=0,
    )
    sec = ExamSection.objects.create(test=test, name="Reading", order=1, duration_minutes=0)
    attempt = TestAttempt.objects.create(
        test=test,
        student=student_a,
        status=TestAttempt.Status.IN_PROGRESS,
        started_at=timezone.now() - timezone.timedelta(hours=5),
    )
    prog = AttemptSectionProgress.objects.create(attempt=attempt, section=sec)

    assert test.has_time_limit is False
    assert attempt.deadline is None
    assert attempt.remaining_seconds is None
    assert attempt.is_time_expired is False
    assert prog.is_expired is False


@pytest.mark.django_db
def test_weak_topics_and_mistakes_practice_rbac_and_empty_case(teacher, student_a, student_b):
    course = Course.objects.create(title="Retention Course", teacher=teacher, status=Course.Status.PUBLISHED)
    test = Test.objects.create(
        title="Retention Test",
        course=course,
        created_by=teacher,
        status=Test.Status.PUBLISHED,
        subject="uzbek",
        enable_rash=True,
    )
    q1 = Question.objects.create(test=test, text="Q1", question_type=Question.QuestionType.SINGLE_CHOICE, position=1, config={"topic": "Imlo"})
    c1a = Choice.objects.create(question=q1, text="A", is_correct=True, position=1)
    c1b = Choice.objects.create(question=q1, text="B", is_correct=False, position=2)

    q2 = Question.objects.create(test=test, text="Q2", question_type=Question.QuestionType.SINGLE_CHOICE, position=2, config={"topic": "Morfologiya"})
    c2a = Choice.objects.create(question=q2, text="A", is_correct=True, position=1)
    c2b = Choice.objects.create(question=q2, text="B", is_correct=False, position=2)

    q3 = Question.objects.create(test=test, text="Q3", question_type=Question.QuestionType.SINGLE_CHOICE, position=3, config={"topic": "Sintaksis"})
    c3a = Choice.objects.create(question=q3, text="A", is_correct=True, position=1)
    Choice.objects.create(question=q3, text="B", is_correct=False, position=2)

    q4 = Question.objects.create(test=test, text="Q4", question_type=Question.QuestionType.SINGLE_CHOICE, position=4, config={"topic": "Adabiyot"})
    c4a = Choice.objects.create(question=q4, text="A", is_correct=True, position=1)
    Choice.objects.create(question=q4, text="B", is_correct=False, position=2)

    # Attempt with 2 wrong (Imlo, Morfologiya) and 1 skipped (Sintaksis), 1 right (Adabiyot)
    att = TestAttempt.objects.create(test=test, student=student_a, status=TestAttempt.Status.COMPLETED)
    a1 = StudentAnswer.objects.create(attempt=att, question=q1, is_correct=False)
    a1.selected_choices.add(c1b)
    a2 = StudentAnswer.objects.create(attempt=att, question=q2, is_correct=False)
    a2.selected_choices.add(c2b)
    a4 = StudentAnswer.objects.create(attempt=att, question=q4, is_correct=True)
    a4.selected_choices.add(c4a)
    res = Result.objects.create(
        attempt=att, student=student_a, test=test, course=course,
        total_questions=4, correct_answers=1, wrong_answers=2, unanswered=1,
        score=1, max_score=4, percentage=25, is_passed=False,
    )

    # Anonymous -> 401
    assert APIClient().get(f"/api/v1/results/{res.pk}/weak-topics/").status_code == 401
    assert APIClient().post(f"/api/v1/results/{res.pk}/practice-mistakes/").status_code == 401

    # Another student -> 403
    assert _auth(student_b).get(f"/api/v1/results/{res.pk}/weak-topics/").status_code == 403
    assert _auth(student_b).post(f"/api/v1/results/{res.pk}/practice-mistakes/").status_code == 403

    # Owner student -> 200 with top 3 weakest topics
    r_wt = _auth(student_a).get(f"/api/v1/results/{res.pk}/weak-topics/")
    assert r_wt.status_code == 200
    assert r_wt.data["has_mistakes"] is True
    assert r_wt.data["missed_count"] == 3
    assert len(r_wt.data["weak_topics"]) == 3
    returned_topics = {row["topic"] for row in r_wt.data["weak_topics"]}
    assert returned_topics == {"Imlo", "Morfologiya", "Sintaksis"}

    r_pm = _auth(student_a).post(f"/api/v1/results/{res.pk}/practice-mistakes/")
    assert r_pm.status_code == 200
    assert r_pm.data["has_mistakes"] is True
    assert len(r_pm.data["questions"]) == 3

    # Empty mistakes graceful response (100% score)
    att_ok = TestAttempt.objects.create(test=test, student=student_b, status=TestAttempt.Status.COMPLETED)
    for q, c in ((q1, c1a), (q2, c2a), (q3, c3a), (q4, c4a)):
        ans = StudentAnswer.objects.create(attempt=att_ok, question=q, is_correct=True)
        ans.selected_choices.add(c)
    res_ok = Result.objects.create(
        attempt=att_ok, student=student_b, test=test, course=course,
        total_questions=4, correct_answers=4, wrong_answers=0, unanswered=0,
        score=4, max_score=4, percentage=100, is_passed=True,
    )
    r_empty = _auth(student_b).post(f"/api/v1/results/{res_ok.pk}/practice-mistakes/")
    assert r_empty.status_code == 200
    assert r_empty.data["has_mistakes"] is False
    assert r_empty.data["questions"] == []
    assert r_empty.data["weak_topics"] == []
