"""Learning path: goals, real progress, weak topics, recommendations and Leitner review."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.tests.models import Choice, Question, ReviewCard, StudentAnswer, Test, TestAttempt
from apps.tests.services import SubmitAttemptService

pytestmark = pytest.mark.django_db


@pytest.fixture
def student():
    return User.objects.create_user(email="path-student@example.test", role="student", password="x-Fixture-1")


@pytest.fixture
def setup(student):
    teacher = User.objects.create_user(email="path-teacher@example.test", role="teacher")
    course = Course.objects.create(title="Bio", slug="path-bio", teacher=teacher)

    def make_test(title, released=True, difficulty="easy"):
        test = Test.objects.create(title=title, course=course, status="published", created_by=teacher,
                                   subject="biology", difficulty=difficulty, show_results_immediately=released,
                                   access_type="PUBLIC", audience_mode="PUBLIC_FREE")
        qs = []
        for i in range(3):
            q = Question.objects.create(test=test, text=f"{title} Q{i}", question_type="single", position=i + 1,
                                        config={"topic": "genetika"})
            right = Choice.objects.create(question=q, text="right", is_correct=True, position=0)
            wrong = Choice.objects.create(question=q, text="wrong", is_correct=False, position=1)
            qs.append((q, right, wrong))
        return test, qs

    def take(test, qs, correct_count):
        attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
        for i, (q, right, wrong) in enumerate(qs):
            StudentAnswer.objects.create(attempt=attempt, question=q).selected_choices.add(right if i < correct_count else wrong)
        SubmitAttemptService.execute(attempt.pk, student)
        return attempt

    released, rq = make_test("Released")
    take(released, rq, 1)
    hidden, hq = make_test("Unreleased", released=False)
    take(hidden, hq, 0)
    fresh, _ = make_test("Fresh easy")
    return {"released": rq, "hidden": hq, "fresh": fresh}


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_overview_uses_released_results_only(student, setup):
    client = _client(student)
    data = client.get("/api/v1/learning/overview/", {"subject": "biology"}).json()
    assert data["progress"]["results_total"] == 2
    genetika = next(t for t in data["topics"] if t["topic"] == "genetika")
    assert genetika["answered"] == 3 and genetika["correct"] == 1  # unreleased answers excluded
    assert data["weak_topics"][0]["topic"] == "genetika"
    assert data["review_due"] == 2  # only the released mistakes
    kinds = [r["kind"] for r in data["recommendations"]]
    assert kinds[0] == "review" and "topic" in kinds
    tests = next(r for r in data["recommendations"] if r["kind"] == "tests")
    assert [t["title"] for t in tests["tests"]] == ["Fresh easy"] and tests["difficulty"] == "easy"


def test_goal_is_persistent_and_validated(student, setup):
    client = _client(student)
    path = "/api/v1/learning/overview/"
    assert client.put(path, {"subject": "biology", "target_percentage": 0, "weekly_tests": 3}, format="json").status_code == 400
    data = client.put(path, {"subject": "biology", "target_percentage": 85, "weekly_tests": 5,
                             "target_date": "2027-05-01"}, format="json").json()
    assert data["goal"]["target_percentage"] == 85
    assert any(r["kind"] == "weekly_goal" and r["remaining"] == 3 for r in data["recommendations"])
    assert client.get(path, {"subject": "biology"}).json()["goal"]["weekly_tests"] == 5


def test_leitner_review_promotes_and_resets(student, setup):
    client = _client(student)
    cards = client.get("/api/v1/learning/review/", {"subject": "biology"}).json()["results"]
    assert len(cards) == 2 and all("is_correct" not in c for card in cards for c in card["question"]["choices"])
    first = cards[0]
    right_id = next(c["id"] for c in first["question"]["choices"] if c["text"] == "right")
    answer = client.post(f"/api/v1/learning/review/{first['id']}/answer/", {"choice_ids": [right_id]}, format="json").json()
    assert answer["correct"] is True and answer["box"] == 2 and answer["correct_choice_ids"] == [right_id]
    # Not due again yet.
    assert client.post(f"/api/v1/learning/review/{first['id']}/answer/", {"choice_ids": [right_id]}, format="json").status_code == 409
    ReviewCard.objects.filter(pk=first["id"]).update(due_at=timezone.now() - timedelta(minutes=1))
    wrong_id = next(c["id"] for c in first["question"]["choices"] if c["text"] == "wrong")
    reset = client.post(f"/api/v1/learning/review/{first['id']}/answer/", {"choice_ids": [wrong_id]}, format="json").json()
    assert reset["correct"] is False and reset["box"] == 1
    card = ReviewCard.objects.get(pk=first["id"])
    assert card.lapses == 1 and card.reviews == 2


def test_cards_are_private(student, setup):
    other = User.objects.create_user(email="path-other@example.test", role="student")
    card_id = _client(student).get("/api/v1/learning/review/", {"subject": "biology"}).json()["results"][0]["id"]
    assert _client(other).post(f"/api/v1/learning/review/{card_id}/answer/", {"choice_ids": []}, format="json").status_code == 404


def test_historical_english_profile_takes_precedence_over_stored_subject(student, setup):
    client = _client(student)
    question = setup["released"][1][0]
    test = question.test
    # Submitting now syncs the Mistake Notebook, so the card may already exist;
    # what matters here is that its stored subject is the stale, wrong one.
    ReviewCard.objects.update_or_create(
        student=student,
        question=question,
        defaults={"subject": "uzbek", "due_at": timezone.now()},
    )
    Test.objects.filter(pk=test.pk).update(subject="uzbek", exam_type=Test.ExamType.IELTS_ACADEMIC)

    uzbek = client.get("/api/v1/subjects/uzbek/center/").json()
    assert uzbek["history"] == []
    assert not any(row["id"] == test.pk for row in uzbek["practice_exams"])
    assert uzbek["learning"]["review_due"] == 0
    english = client.get("/api/v1/learning/overview/", {"subject": "english"}).json()
    assert english["progress"]["results_total"] == 1
    assert english["review_due"] == 2
    reviewed = client.get("/api/v1/learning/review/", {"subject": "english"}).json()["results"]
    assert {card["subject"] for card in reviewed} == {"english"}
    retry = client.post("/api/v1/tests/mistake-vault/retry/", {"subject": "english"}, format="json").json()
    retest = Test.objects.get(pk=retry["retest_test_id"])
    assert retest.subject == "english"
    assert retest.exam_type == Test.ExamType.GENERAL
    test.refresh_from_db()
    assert test.subject == "uzbek"


def test_submit_feeds_mistake_notebook(student, setup):
    """Mistakes are banked when the attempt is submitted, not only once /learning is opened."""
    released = [q for q, _right, _wrong in setup["released"]]
    hidden = [q for q, _right, _wrong in setup["hidden"]]

    # Two of the three released answers were wrong; the withheld test contributes none.
    assert set(ReviewCard.objects.filter(student=student).values_list("question_id", flat=True)) == {
        released[1].pk,
        released[2].pk,
    }
    assert not ReviewCard.objects.filter(question__in=hidden).exists()


def test_practice_attempt_feeds_notebook_when_results_are_withheld(student, setup):
    """Practice mode reveals every explanation inline, so its mistakes stay reviewable."""
    hidden = [q for q, _right, _wrong in setup["hidden"]]
    attempt = TestAttempt.objects.create(
        test=hidden[0].test,
        student=student,
        status=TestAttempt.Status.IN_PROGRESS,
        mode=TestAttempt.Mode.PRACTICE,
        study_mode=TestAttempt.Mode.PRACTICE,
    )
    for question, _right, wrong in setup["hidden"]:
        StudentAnswer.objects.create(attempt=attempt, question=question).selected_choices.add(wrong)

    SubmitAttemptService.execute(attempt.pk, student)

    assert set(
        ReviewCard.objects.filter(student=student, question__in=hidden).values_list("question_id", flat=True)
    ) == {q.pk for q in hidden}
