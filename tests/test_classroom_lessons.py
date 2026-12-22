"""Classroom lesson authoring, publication to members and protected lesson files."""

from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.core.private_files import is_private_media_name
from apps.courses.group_service import add_student_to_group, remove_student_from_group
from apps.courses.models import Homework, Lesson, StudentGroup

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _media(tmp_path):
    with override_settings(MEDIA_ROOT=str(tmp_path)):
        yield


@pytest.fixture
def teacher():
    return User.objects.create_user(email="lesson-teacher@example.test", role="teacher", password="x-Fixture-1")


@pytest.fixture
def member(teacher):
    return User.objects.create_user(email="lesson-member@example.test", role="student", password="x-Fixture-1")


@pytest.fixture
def outsider():
    return User.objects.create_user(email="lesson-outsider@example.test", role="student", password="x-Fixture-1")


@pytest.fixture
def group(teacher, member):
    group = StudentGroup.objects.create(name="Chemistry 9", teacher=teacher)
    add_student_to_group(group, member, actor=teacher)
    return group


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _create(client, group, **extra):
    payload = {
        "title": "Moles and molar mass",
        "body": "<p>Read §4</p><script>alert(1)</script>",
        "url": "https://example.test/moles",
        "due_date": (timezone.now() + timedelta(days=2)).isoformat(),
        "attachment": SimpleUploadedFile("worksheet.pdf", b"%PDF-1.4 lesson", content_type="application/pdf"),
        **extra,
    }
    return client.post(f"/api/v1/school/groups/{group.pk}/lessons/", payload, format="multipart")


def test_teacher_creates_and_publishes_lesson_with_private_file(teacher, member, outsider, group):
    response = _create(_client(teacher), group)

    assert response.status_code == 201
    lesson = Lesson.objects.get(pk=response.json()["lesson_id"])
    assert "<script>" not in lesson.content_body and lesson.module.course.teacher == teacher
    assert is_private_media_name(lesson.attachment.name)
    homework = Homework.objects.get(pk=response.json()["id"])
    assert homework.group == group and homework.content_type == "lesson" and homework.status == "active"

    content = _client(teacher).get(f"/api/v1/school/groups/{group.pk}/content/").json()["lessons"]
    assert content[0]["lesson_id"] == lesson.pk and content[0]["has_attachment"] is True

    path = f"/api/v1/lessons/{lesson.pk}/attachment/"
    download = _client(member).get(path)
    assert download.status_code == 200 and "no-store" in download["Cache-Control"]
    assert b"".join(download.streaming_content) == b"%PDF-1.4 lesson"
    assert _client(outsider).get(path).status_code == 404
    assert APIClient().get(path).status_code in (401, 403)

    detail = _client(member).get(f"/api/v1/school/student/homeworks/{homework.pk}/").json()
    assert detail["content_details"]["lesson_attachment"] == path


def test_former_member_and_unopened_lessons_are_protected(teacher, member, group):
    future = {"start_date": (timezone.now() + timedelta(days=1)).isoformat()}
    response = _create(_client(teacher), group, **future)
    path = f"/api/v1/lessons/{response.json()['lesson_id']}/attachment/"
    assert _client(member).get(path).status_code == 404  # not opened yet
    Homework.objects.filter(pk=response.json()["id"]).update(start_date=timezone.now() - timedelta(minutes=1))
    assert _client(member).get(path).status_code == 200
    remove_student_from_group(group, member, actor=teacher)
    assert _client(member).get(path).status_code == 404


def test_only_classroom_staff_create_and_edit_lessons(teacher, member, group):
    other_teacher = User.objects.create_user(email="lesson-other@example.test", role="teacher", password="x-Fixture-1")
    assert _create(_client(other_teacher), group).status_code == 404
    assert _create(_client(member), group).status_code == 403
    created = _create(_client(teacher), group).json()
    lesson_path = f"/api/v1/school/lessons/{created['lesson_id']}/"
    assert _client(other_teacher).patch(lesson_path, {"title": "Hijacked"}, format="json").status_code == 403

    edited = _client(teacher).patch(lesson_path, {"title": "Moles (revised)", "remove_attachment": "true"}, format="multipart")

    assert edited.status_code == 204
    lesson = Lesson.objects.get(pk=created["lesson_id"])
    assert lesson.title == "Moles (revised)" and not lesson.attachment
    assert Homework.objects.get(pk=created["id"]).title == "Moles (revised)"


def test_lesson_validation_and_idempotent_retry(teacher, group):
    client = _client(teacher)
    assert _create(client, group, url="javascript:alert(1)").status_code == 400
    bad_file = SimpleUploadedFile("run.exe", b"MZ", content_type="application/octet-stream")
    assert _create(client, group, attachment=bad_file).status_code == 400
    first = _create(client, group, idempotency_key="lesson-retry-1")
    again = _create(client, group, idempotency_key="lesson-retry-1")
    assert first.status_code == 201 and again.status_code == 200
    assert first.json()["id"] == again.json()["id"]
    assert Lesson.objects.count() == 1
