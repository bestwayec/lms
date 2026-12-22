"""Superadmin attempt review, void, regrade and answer-key correction."""

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import Course
from apps.notifications.models import OutboxMessage
from apps.results.models import Result
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt
from apps.tests.services import SubmitAttemptService

pytestmark = pytest.mark.django_db
PASSWORD = "Fixture-password-1"


@pytest.fixture(autouse=True)
def _clear_throttle():
    cache.clear()


@pytest.fixture
def admin():
    return User.objects.create_user(email="attempt-admin@example.test", role="admin", password=PASSWORD)


@pytest.fixture
def student():
    return User.objects.create_user(email="attempt-student@example.test", role="student", password=PASSWORD)


@pytest.fixture
def graded(admin, student):
    course = Course.objects.create(title="Law", slug="attempt-law", teacher=admin)
    test = Test.objects.create(title="Law quiz", course=course, status="published", created_by=admin,
                               subject="law", pass_percentage=50)
    q1 = Question.objects.create(test=test, text="Q1", question_type="single", position=1)
    right1 = Choice.objects.create(question=q1, text="Right", is_correct=True, position=0)
    Choice.objects.create(question=q1, text="Wrong", is_correct=False, position=1)
    q2 = Question.objects.create(test=test, text="Q2 (wrong key)", question_type="single", position=2)
    keyed = Choice.objects.create(question=q2, text="Keyed", is_correct=True, position=0)
    actual = Choice.objects.create(question=q2, text="Actually right", is_correct=False, position=1)
    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    StudentAnswer.objects.create(attempt=attempt, question=q1).selected_choices.add(right1)
    StudentAnswer.objects.create(attempt=attempt, question=q2).selected_choices.add(actual)
    SubmitAttemptService.execute(attempt.pk, student)
    attempt.refresh_from_db()
    return test, attempt, q2, keyed, actual


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_review_lists_answers_result_and_permissions(admin, student, graded):
    test, attempt, *_ = graded
    path = f"/api/v1/panel/attempts/{attempt.pk}/"
    assert _client(student).get(path).status_code == 403
    review = _client(admin).get(path).json()
    assert review["result"]["correct_answers"] == 1 and review["can_void"] and review["can_regrade"]
    assert [a["selected"] for a in review["answers"]] == [["Right"], ["Actually right"]]
    listing = _client(admin).get(f"/api/v1/panel/tests/{test.pk}/attempts/").json()
    assert listing["results"][0]["id"] == attempt.pk and listing["results"][0]["percentage"] == "50.00"


def test_void_keeps_answers_and_original_result_but_stops_counting(admin, student, graded):
    _, attempt, *_ = graded
    path = f"/api/v1/panel/attempts/{attempt.pk}/"
    payload = {"action": "void", "reason": "Impersonation reported", "confirmation": f"VOID {attempt.pk}",
               "password": PASSWORD}
    assert _client(admin).post(path, {**payload, "password": "nope"}, format="json").status_code == 403
    assert _client(admin).post(path, {**payload, "confirmation": "VOID"}, format="json").status_code == 400

    response = _client(admin).post(path, payload, format="json")

    assert response.status_code == 200
    attempt.refresh_from_db()
    assert attempt.status == TestAttempt.Status.CANCELLED and attempt.voided_at and attempt.void_reason
    assert StudentAnswer.objects.filter(attempt=attempt).count() == 2
    assert not Result.objects.filter(attempt=attempt).exists()
    kept = Result.all_objects.get(attempt=attempt)
    assert kept.grading_status == "voided" and kept.score > 0
    event = AdministrativeAuditEvent.objects.get(action="attempt.voided", subject_id=attempt.pk)
    assert event.details["result_before"]["correct_answers"] == 1
    assert OutboxMessage.objects.filter(recipient=student, event="result_corrected").exists()
    assert _client(admin).post(path, payload, format="json").status_code == 409


def test_answer_key_correction_regrades_and_keeps_history(admin, student, graded):
    test, attempt, question, keyed, actual = graded
    original = Result.objects.get(attempt=attempt)
    assert original.correct_answers == 1
    original_time = original.time_taken_seconds
    path = f"/api/v1/panel/tests/{test.pk}/questions/{question.pk}/correct-key/"
    payload = {"correct_choice_ids": [actual.pk], "reason": "Answer key was wrong",
               "confirmation": f"CORRECT KEY {question.pk}", "password": PASSWORD}
    assert _client(admin).post(path, {**payload, "correct_choice_ids": [actual.pk, keyed.pk]},
                               format="json").status_code == 409

    response = _client(admin).post(path, payload, format="json")

    assert response.status_code == 200 and response.json()["changed"] == 1
    keyed.refresh_from_db()
    actual.refresh_from_db()
    assert actual.is_correct and not keyed.is_correct
    updated = Result.objects.get(attempt=attempt)
    assert updated.correct_answers == 2 and updated.time_taken_seconds == original_time
    attempt.refresh_from_db()
    assert attempt.status == TestAttempt.Status.COMPLETED
    regrade = AdministrativeAuditEvent.objects.get(action="attempt.regraded", subject_id=attempt.pk)
    assert regrade.details["result_before"]["correct_answers"] == 1
    assert regrade.details["result_after"]["correct_answers"] == 2
    assert AdministrativeAuditEvent.objects.filter(action="question.key_corrected", subject_id=question.pk).exists()
    assert StudentAnswer.objects.filter(attempt=attempt).count() == 2


def test_regrade_without_changes_does_not_notify(admin, student, graded):
    _, attempt, *_ = graded
    path = f"/api/v1/panel/attempts/{attempt.pk}/"
    response = _client(admin).post(path, {"action": "regrade", "reason": "Verify stored score",
                                          "confirmation": f"REGRADE {attempt.pk}", "password": PASSWORD},
                                   format="json")
    assert response.status_code == 200 and response.json()["outcome"]["changed"] is False
    assert not OutboxMessage.objects.filter(event="result_corrected").exists()


def test_key_correction_waits_for_active_attempts(admin, student, graded):
    test, _, question, _, actual = graded
    other = User.objects.create_user(email="attempt-other@example.test", role="student")
    TestAttempt.objects.create(test=test, student=other, status=TestAttempt.Status.IN_PROGRESS)
    response = _client(admin).post(f"/api/v1/panel/tests/{test.pk}/questions/{question.pk}/correct-key/", {
        "correct_choice_ids": [actual.pk], "reason": "Answer key was wrong",
        "confirmation": f"CORRECT KEY {question.pk}", "password": PASSWORD}, format="json")
    assert response.status_code == 409 and response.json()["code"] == "active_attempts"
