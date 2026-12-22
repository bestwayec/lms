"""Published assessment content stays stable under real attempts; new versions copy keys."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.tests.admin_test_service import duplicate_test
from apps.tests.models import (
    Choice, ExamPart, ExamSection, GapBlank, MatchingOption, MatchingPair, MatchingPrompt, Question,
    QuestionGroup, ReadingPassage, StudentAnswer, Test, TestAttempt,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin():
    return User.objects.create_superuser(email="versioning-admin@example.test", password="Fixture-password-1")


@pytest.fixture
def student():
    return User.objects.create_user(email="versioning-student@example.test", role="student", password="x-Fixture-1")


@pytest.fixture
def published(admin):
    course = Course.objects.create(title="Versioning", slug="versioning-course", teacher=admin)
    test = Test.objects.create(
        title="Biology quiz", course=course, status="published", created_by=admin,
        subject="biology", time_limit_minutes=30, mock_code="VERSION-1",
    )
    q = Question.objects.create(test=test, text="Cell powerhouse?", question_type="single", position=1)
    right = Choice.objects.create(question=q, text="Mitochondria", is_correct=True, position=0)
    Choice.objects.create(question=q, text="Ribosome", is_correct=False, position=1)
    return test, q, right


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_active_attempt_blocks_question_answer_key_and_timing_changes(admin, student, published):
    test, question, right = published
    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    answer = StudentAnswer.objects.create(attempt=attempt, question=question)
    answer.selected_choices.add(right)
    client = _client(admin)
    base = f"/api/v1/panel/tests/{test.pk}/"

    listing = client.get(base + "questions/").json()
    assert listing["content_lock"] == {"code": "active_attempts", "attempts": {"in_progress": 1, "total": 1}}

    edit = client.patch(base + f"questions/{question.pk}/", {"choices": [{"text": "Ribosome", "is_correct": True}]},
                        format="json")
    assert edit.status_code == 409 and edit.json()["code"] == "active_attempts"
    assert client.delete(base + f"questions/{question.pk}/").status_code == 409
    assert client.post(base + "questions/", {"text": "Extra", "question_type": "single"}, format="json").status_code == 409
    assert client.post(base + "sections/", {"name": "Extra", "code": "X"}, format="json").status_code == 409
    assert client.post(base + "passages/", {"content": "Extra"}, format="json").status_code == 409
    timing = client.patch(base, {"time_limit_minutes": 5}, format="json")
    assert timing.status_code == 409 and "time_limit_minutes" in timing.json()["detail"]

    # Non-sensitive metadata can still be corrected while students work.
    assert client.patch(base, {"description": "Clarified instructions"}, format="json").status_code == 200

    right.refresh_from_db()
    test.refresh_from_db()
    assert right.is_correct and test.time_limit_minutes == 30
    assert list(answer.selected_choices.values_list("pk", flat=True)) == [right.pk]
    assert Question.objects.filter(pk=question.pk).exists()


def test_finished_attempts_keep_history_and_unlock_timing(admin, student, published):
    test, question, _ = published
    TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.COMPLETED)
    client = _client(admin)
    base = f"/api/v1/panel/tests/{test.pk}/"
    assert client.get(base + "questions/").json()["content_lock"]["code"] == "has_attempts"
    assert client.delete(base + f"questions/{question.pk}/").status_code == 409
    assert client.patch(base, {"time_limit_minutes": 45}, format="json").status_code == 200


def test_preview_attempts_do_not_lock_authoring(admin, published):
    test, question, _ = published
    TestAttempt.objects.create(test=test, student=admin, status=TestAttempt.Status.IN_PROGRESS, is_preview=True)
    client = _client(admin)
    assert client.get(f"/api/v1/panel/tests/{test.pk}/questions/").json()["content_lock"] is None
    response = client.patch(f"/api/v1/panel/tests/{test.pk}/questions/{question.pk}/", {"text": "Edited"}, format="json")
    assert response.status_code == 200


def test_new_version_copies_answer_keys_structure_and_leaves_history(admin, student, published):
    test, question, _ = published
    question.correct_text = "mitochondria"
    question.config = {"studio_type": "mcq", "explain": True}
    question.save()
    section = ExamSection.objects.create(test=test, name="Reading", code="READING", order=1)
    passage = ReadingPassage.objects.create(test=test, section=section, content="Passage text", order=1)
    part = ExamPart.objects.create(section=section, number="1", order=1)
    group = QuestionGroup.objects.create(part=part, passage=passage, order=1)
    gap = Question.objects.create(test=test, section=section, group=group, reading_passage=passage,
                                  text="Fill ___", question_type="gap_fill", position=2)
    GapBlank.objects.create(question=gap, position=1, answer_text="cell")
    match = Question.objects.create(test=test, text="Match", question_type="matching", position=3)
    prompt = MatchingPrompt.objects.create(question=match, text="DNA", position=0)
    option = MatchingOption.objects.create(question=match, text="Nucleus", position=0)
    MatchingPair.objects.create(prompt=prompt, correct_option=option)
    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.COMPLETED)

    response = _client(admin).post(f"/api/v1/panel/tests/{test.pk}/duplicate/")
    assert response.status_code == 201
    copy = Test.objects.get(pk=response.json()["id"])

    assert copy.status == "draft" and copy.mock_code is None and copy.subject == "biology"
    assert copy.time_limit_minutes == 30 and copy.created_by == admin
    copied_q = copy.questions.get(position=1)
    assert copied_q.correct_text == "mitochondria" and copied_q.config == question.config
    assert list(copied_q.choices.values_list("text", "is_correct")) == [("Mitochondria", True), ("Ribosome", False)]
    copied_gap = copy.questions.get(position=2)
    assert copied_gap.section.test_id == copy.pk and copied_gap.reading_passage.test_id == copy.pk
    assert copied_gap.group.part.section_id == copied_gap.section_id
    assert copied_gap.group.passage_id == copied_gap.reading_passage_id
    assert list(copied_gap.gap_blanks.values_list("answer_text", flat=True)) == ["cell"]
    copied_pair = MatchingPair.objects.get(prompt__question__test=copy)
    assert copied_pair.correct_option.question.test_id == copy.pk and copied_pair.correct_option.text == "Nucleus"

    # The original keeps its attempt and the copy starts without history.
    assert attempt.test_id == test.pk and not copy.attempts.exists()
    assert test.questions.count() == copy.questions.count() == 3


def test_duplicate_helper_titles_new_version(admin, published):
    test, _, _ = published
    assert duplicate_test(test, admin, title="Biology quiz v2").title == "Biology quiz v2"
