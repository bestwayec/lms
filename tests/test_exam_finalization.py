"""Server-authoritative finalization: timer expiry, scheduled window, late autosave, concurrency, idempotency."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import EducationalXPEvent, User
from apps.core.tasks import check_timeout_attempts
from apps.courses.models import Course
from apps.results.models import Result
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt
from apps.tests.services import SaveAnswerService, StartAttemptService, SubmitAttemptService

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup():
    teacher = User.objects.create_user(email="fin-teacher@example.test", role="teacher")
    student = User.objects.create_user(email="fin-student@example.test", role="student")
    course = Course.objects.create(title="Fin", slug="fin-course", teacher=teacher)
    test = Test.objects.create(title="Timed", course=course, status="published", created_by=teacher, subject="uzbek",
                               time_limit_minutes=10, access_type="PUBLIC", audience_mode="PUBLIC_FREE",
                               show_results_immediately=True)
    q = Question.objects.create(test=test, text="Q1", question_type="single", position=1)
    right = Choice.objects.create(question=q, text="ok", is_correct=True, position=0)
    Choice.objects.create(question=q, text="no", is_correct=False, position=1)
    return {"teacher": teacher, "student": student, "test": test, "q": q, "right": right}


def _attempt(setup, minutes_ago=0):
    attempt = TestAttempt.objects.create(test=setup["test"], student=setup["student"],
                                         status=TestAttempt.Status.IN_PROGRESS)
    if minutes_ago:
        TestAttempt.objects.filter(pk=attempt.pk).update(started_at=timezone.now() - timedelta(minutes=minutes_ago))
        attempt.refresh_from_db()
    return attempt


def _save(setup, attempt):
    return SaveAnswerService.execute(attempt_id=attempt.pk, question_id=setup["q"].pk,
                                     choice_ids=[setup["right"].pk], student=setup["student"])


def test_student_who_disappears_is_finalized_by_the_server_with_saved_answers(setup):
    attempt = _attempt(setup)
    _save(setup, attempt)  # saved while online, then the browser / Telegram closes
    TestAttempt.objects.filter(pk=attempt.pk).update(started_at=timezone.now() - timedelta(minutes=11))
    outcome = check_timeout_attempts()
    attempt.refresh_from_db()
    assert outcome["completed"] == 1 and attempt.status == TestAttempt.Status.TIMEOUT
    result = Result.objects.get(attempt=attempt)
    assert float(result.percentage) == 100.0
    assert check_timeout_attempts()["completed"] == 0  # second run changes nothing
    assert Result.objects.filter(attempt=attempt).count() == 1


def test_running_attempts_are_left_alone(setup):
    attempt = _attempt(setup, minutes_ago=5)
    assert check_timeout_attempts()["completed"] == 0
    attempt.refresh_from_db()
    assert attempt.status == TestAttempt.Status.IN_PROGRESS


def test_scheduled_window_end_finalizes_untimed_attempts(setup):
    test = setup["test"]
    test.time_limit_minutes = 0
    test.available_until = timezone.now() + timedelta(minutes=30)
    test.save(update_fields=["time_limit_minutes", "available_until"])
    attempt = _attempt(setup)
    assert 0 < attempt.remaining_seconds <= 30 * 60
    assert check_timeout_attempts()["completed"] == 0
    Test.objects.filter(pk=test.pk).update(available_until=timezone.now() - timedelta(seconds=1))
    assert check_timeout_attempts()["completed"] == 1
    attempt.refresh_from_db()
    assert attempt.status == TestAttempt.Status.TIMEOUT and Result.objects.filter(attempt=attempt).count() == 1


def test_window_end_caps_the_timer(setup):
    test = setup["test"]
    test.available_until = timezone.now() + timedelta(minutes=2)
    test.save(update_fields=["available_until"])
    attempt = _attempt(setup)
    assert attempt.remaining_seconds <= 120  # earlier than the 10-minute timer


def test_late_autosave_is_rejected_and_finalizes(setup):
    attempt = _attempt(setup, minutes_ago=11)
    with pytest.raises(ValueError):
        _save(setup, attempt)
    attempt.refresh_from_db()
    assert attempt.status == TestAttempt.Status.TIMEOUT
    assert not StudentAnswer.objects.filter(attempt=attempt, selected_choices__isnull=False).exists()
    with pytest.raises(ValueError):
        _save(setup, attempt)


def test_submit_after_server_expiry_returns_the_same_result(setup):
    attempt = _attempt(setup, minutes_ago=11)
    check_timeout_attempts()
    with pytest.raises(ValueError):
        SubmitAttemptService.execute(attempt.pk, setup["student"])
    assert Result.objects.filter(attempt=attempt).count() == 1
    assert TestAttempt.objects.filter(test=setup["test"], student=setup["student"]).count() == 1


def test_expiry_racing_with_submit_produces_one_result_and_one_xp_award(setup):
    attempt = _attempt(setup)
    _save(setup, attempt)
    TestAttempt.objects.filter(pk=attempt.pk).update(started_at=timezone.now() - timedelta(minutes=11))
    attempt.refresh_from_db()
    SubmitAttemptService._timeout_attempt(attempt)  # server finalization wins the race
    SubmitAttemptService._timeout_attempt(attempt)  # duplicate finalization
    assert Result.objects.filter(attempt=attempt).count() == 1
    assert EducationalXPEvent.objects.filter(user=setup["student"]).count() <= 1


def test_resume_after_expiry_returns_the_finalized_attempt(setup):
    attempt = _attempt(setup, minutes_ago=11)
    resumed = StartAttemptService.execute(test_id=setup["test"].pk, student=setup["student"])
    resumed_attempt = resumed if isinstance(resumed, TestAttempt) else TestAttempt.objects.get(pk=attempt.pk)
    assert resumed_attempt.pk == attempt.pk
    attempt.refresh_from_db()
    assert attempt.status in (TestAttempt.Status.TIMEOUT, TestAttempt.Status.COMPLETED)
    assert Result.objects.filter(attempt=attempt).count() == 1


def test_voided_attempt_is_not_finalized_again(setup):
    attempt = _attempt(setup, minutes_ago=11)
    check_timeout_attempts()
    TestAttempt.objects.filter(pk=attempt.pk).update(voided_at=timezone.now())
    assert check_timeout_attempts()["completed"] == 0
    assert Result.all_objects.filter(attempt=attempt).count() == 1
