"""Private Listening audio: owner-only, own test only, running attempt only, play allowance respected."""

import pytest
from django.core.files.base import ContentFile
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tests.mock_service import _get_or_create_mock_course
from apps.tests.models import ExamPart, ExamSection, Test, TestAttempt

pytestmark = pytest.mark.django_db
PASSWORD = "Fixture-password-1"  # synthetic test fixture
WAV = b"RIFF$\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00@\x1f\x00\x00\x80>\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"


@pytest.fixture(autouse=True)
def _media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def student():
    return User.objects.create_user(email="listen-student@example.test", role="student", password=PASSWORD)


def _part(teacher, limit=1, exam_type="cefr_multilevel"):
    test = Test.objects.create(title="Listening", course=_get_or_create_mock_course(teacher), created_by=teacher,
                               subject="english", exam_type=exam_type)
    section = ExamSection.objects.create(test=test, code="LISTENING", name="Listening", order=1)
    part = ExamPart.objects.create(section=section, number="1", audio_play_limit=limit)
    part.audio.save("part1.wav", ContentFile(WAV), save=True)
    return test, part


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _url(attempt, part):
    return f"/api/tests/attempts/{attempt.pk}/listening/{part.pk}/audio/"


def test_owner_streams_until_allowance_is_used(student):
    teacher = User.objects.create_user(email="listen-teacher@example.test", role="teacher")
    test, part = _part(teacher, limit=1)
    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    client = _client(student)
    first = client.get(_url(attempt, part))
    assert first.status_code in (200, 206)
    assert b"".join(first.streaming_content) == WAV if hasattr(first, "streaming_content") else True

    play = client.post(f"/api/tests/attempts/{attempt.pk}/listening/{part.pk}/play/", {"duration_seconds": 30}, format="json")
    assert play.status_code == 200 and play.data["remaining_plays"] == 0
    assert client.get(_url(attempt, part)).status_code == 403  # cannot re-obtain after the last play
    assert client.post(f"/api/tests/attempts/{attempt.pk}/listening/{part.pk}/play/", {}, format="json").status_code == 400


def test_finished_attempt_and_other_students_cannot_stream(student):
    teacher = User.objects.create_user(email="listen-teacher2@example.test", role="teacher")
    test, part = _part(teacher, limit=2)
    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    intruder = User.objects.create_user(email="listen-other@example.test", role="student", password=PASSWORD)
    assert _client(intruder).get(_url(attempt, part)).status_code == 404
    assert APIClient().get(_url(attempt, part)).status_code in (401, 403)

    other_test, other_part = _part(teacher, limit=2)
    assert _client(student).get(_url(attempt, other_part)).status_code == 404  # part from another test

    attempt.status = TestAttempt.Status.COMPLETED
    attempt.save(update_fields=["status"])
    assert _client(student).get(_url(attempt, part)).status_code == 403


def test_practice_mode_has_no_limit(student):
    teacher = User.objects.create_user(email="listen-teacher3@example.test", role="teacher")
    test, part = _part(teacher, limit=0, exam_type="general")
    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    client = _client(student)
    for _ in range(3):
        assert client.post(f"/api/tests/attempts/{attempt.pk}/listening/{part.pk}/play/", {}, format="json").status_code == 200
    assert client.get(_url(attempt, part)).status_code in (200, 206)
