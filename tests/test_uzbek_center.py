"""Ona tili va adabiyot subject center: real released records, essays, catalogue and bookmarks."""

from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.tests.models import Choice, Question, ReviewCard, StudentAnswer, Test, TestAttempt
from apps.tests.services import SubmitAttemptService

pytestmark = pytest.mark.django_db
PASSWORD = "x-Fixture-1"  # synthetic test fixture
URL = "/api/v1/subjects/uzbek/center/"


@pytest.fixture
def student():
    return User.objects.create_user(email="uz-center@example.test", role="student", password=PASSWORD)


@pytest.fixture
def world(student):
    teacher = User.objects.create_user(email="uz-teacher@example.test", role="teacher")
    course = Course.objects.create(title="Ona tili", slug="uz-center", teacher=teacher)

    def make(title, category, released=True, topics=("imlo", "adabiyot", "sheriy_tahlil")):
        test = Test.objects.create(title=title, course=course, status="published", created_by=teacher,
                                   subject="uzbek", assessment_category=category, show_results_immediately=released,
                                   access_type="PUBLIC", audience_mode="PUBLIC_FREE")
        rows = []
        for i, topic in enumerate(topics):
            q = Question.objects.create(test=test, text=f"{title} {i}", question_type="single", position=i + 1,
                                        config={"topic": topic})
            rows.append((q, Choice.objects.create(question=q, text="ok", is_correct=True, position=0),
                         Choice.objects.create(question=q, text="no", is_correct=False, position=1)))
        return test, rows

    def take(test, rows, correct):
        attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
        for i, (q, right, wrong) in enumerate(rows):
            StudentAnswer.objects.create(attempt=attempt, question=q).selected_choices.add(right if i < correct else wrong)
        SubmitAttemptService.execute(attempt.pk, student)

    ms, ms_rows = make("MS mock", "national_cert")
    take(ms, ms_rows, 1)  # imlo right, adabiyot + sheriy_tahlil wrong
    hidden, hidden_rows = make("Hidden", "attestation", released=False)
    take(hidden, hidden_rows, 3)
    make("Attestation practice", "attestation")
    make("Biology", "national_cert")[0].__class__.objects.filter(title="Biology").update(subject="biology")
    return {"ms_rows": ms_rows, "hidden_rows": hidden_rows}


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_center_uses_released_records_and_rolls_topics_into_areas(student, world):
    data = _client(student).get(URL).json()
    areas = {a["area"]: a for a in data["areas"]}
    assert areas["spelling"] == {"area": "spelling", "correct": 1, "answered": 1, "accuracy": 100}
    assert areas["literature"]["answered"] == 2 and areas["literature"]["correct"] == 0
    assert data["learning"]["progress"]["results_total"] == 2  # graded results, released answers only
    assert sum(a["answered"] for a in data["areas"]) == 3  # hidden attempt's answers excluded
    assert {"sheriy_tahlil", "grammatika", "yozma_nutq"} <= set(data["topics"])
    assert data["profiles"]["ms_uzbek"]["tasks"] == 45
    assert data["profiles"]["attestation_general"]["status"] == "practice_approximation"


def test_catalogue_is_subject_specific(student, world):
    tracks = {t["key"]: t for t in _client(student).get(URL).json()["tracks"]}
    assert tracks["national_certificate"]["count"] == 1  # biology test excluded
    assert tracks["national_certificate"]["tests"][0]["attempted"] is True
    assert tracks["attestation"]["count"] == 2


def test_empty_student_gets_empty_state_not_demo_data():
    newcomer = User.objects.create_user(email="uz-new@example.test", role="student", password=PASSWORD)
    data = _client(newcomer).get(URL).json()
    assert data["areas"] == [] and data["history"] == [] and data["essays"]["criteria"] == []
    assert data["essays"]["graded_count"] == 0 and data["bookmarks"] == 0


def test_essay_criteria_come_from_graded_submissions_only(student, world):
    from apps.essays.models import EssayCriterionScore, EssaySubmission, EssayTopic

    topic = EssayTopic.objects.create(title="Vatan", subject="uzbek", description="d")
    graded = EssaySubmission.objects.create(student=student, topic=topic, essay_text="matn", status="graded",
                                            total_score=Decimal("18"), max_score=24)
    draft = EssaySubmission.objects.create(student=student, topic=topic, essay_text="matn", status="draft")
    EssayCriterionScore.objects.create(submission=graded, criterion_id=7, name="Imlo", score=Decimal("1.5"))
    EssayCriterionScore.objects.create(submission=draft, criterion_id=7, name="Imlo", score=Decimal("0"))
    essays = _client(student).get(URL).json()["essays"]
    assert essays["graded_count"] == 1
    assert essays["criteria"] == [{"criterion": 7, "name": "Imlo", "average": 1.5, "count": 1, "maximum": 2.0}]


def test_bookmarks_only_for_released_answers(student, world):
    client = _client(student)
    released_q = world["ms_rows"][0][0]
    hidden_q = world["hidden_rows"][0][0]
    assert client.post("/api/v1/learning/bookmarks/", {"question_id": hidden_q.pk}, format="json").status_code == 404
    first = client.post("/api/v1/learning/bookmarks/", {"question_id": released_q.pk}, format="json")
    assert first.status_code == 201
    assert client.post("/api/v1/learning/bookmarks/", {"question_id": released_q.pk}, format="json").status_code == 200
    assert ReviewCard.objects.filter(student=student, question=released_q).count() == 1
    other = User.objects.create_user(email="uz-other@example.test", role="student", password=PASSWORD)
    assert _client(other).post("/api/v1/learning/bookmarks/", {"question_id": released_q.pk}, format="json").status_code == 404
