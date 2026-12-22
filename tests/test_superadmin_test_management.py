"""Superadmin test management: dependency review, ownership transfer, assignment removal."""

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import Course, Homework, HomeworkSubmission, StudentGroup
from apps.organizations.models import LearningCenter
from apps.tests.mock_service import _get_or_create_mock_course
from apps.tests.models import Question, Test, TestAttempt

pytestmark = pytest.mark.django_db
PASSWORD = "Fixture-password-1"


@pytest.fixture(autouse=True)
def _clear_throttle():
    cache.clear()


@pytest.fixture
def owner():
    return User.objects.create_superuser(email="mgmt-owner@example.test", password=PASSWORD)


@pytest.fixture
def teacher():
    return User.objects.create_user(email="mgmt-teacher@example.test", role="teacher", password=PASSWORD)


@pytest.fixture
def successor():
    return User.objects.create_user(email="mgmt-successor@example.test", role="teacher", password=PASSWORD)


@pytest.fixture
def student():
    return User.objects.create_user(email="mgmt-student@example.test", role="student", password=PASSWORD)


@pytest.fixture
def studio_test(teacher):
    test = Test.objects.create(
        title="Chemistry draft", course=_get_or_create_mock_course(teacher), status="draft", created_by=teacher,
    )
    Question.objects.create(test=test, text="H2O?")
    return test


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _homework(test, group, teacher, **extra):
    return Homework.objects.create(
        group=group, title="Assigned", test=test, created_by=teacher,
        due_date=timezone.now() + timedelta(days=3), **extra,
    )


def test_management_endpoints_are_platform_admin_only(teacher, studio_test):
    client = _client(teacher)
    base = f"/api/v1/panel/tests/{studio_test.pk}/"
    assert client.get(base + "management/").status_code == 403
    assert client.post(base + "transfer-owner/", {"owner_id": teacher.pk, "reason": "x" * 12}, format="json").status_code == 403
    assert client.post(base + "remove-assignments/", {}, format="json").status_code == 403


def test_plan_explains_dependencies_and_lawful_options(owner, teacher, student, studio_test):
    group = StudentGroup.objects.create(name="9-A", teacher=teacher)
    unused = _homework(studio_test, group, teacher)
    worked = _homework(studio_test, group, teacher)
    HomeworkSubmission.objects.create(homework=worked, student=student)
    TestAttempt.objects.create(test=studio_test, student=student, status=TestAttempt.Status.IN_PROGRESS)

    plan = _client(owner).get(f"/api/v1/panel/tests/{studio_test.pk}/management/").json()

    assert plan["owner"]["id"] == teacher.pk
    assert plan["impact"]["in_progress_attempts"] == 1
    assert plan["impact"]["removable_assignments"] == 1 and plan["impact"]["retained_assignments"] == 1
    assert [a["id"] for a in plan["removable_assignments"]] == [unused.pk]
    assert set(plan["blockers"]) >= {"academic_history", "assignments_with_work", "assignments"}
    assert plan["options"]["permanent_delete"] is False
    assert plan["options"]["archive"] and plan["options"]["remove_assignments"] and plan["options"]["new_version"]
    assert teacher.pk not in {c["id"] for c in plan["candidate_owners"]}


def test_ownership_transfer_moves_studio_test_and_keeps_history(owner, teacher, successor, student, studio_test):
    attempt = TestAttempt.objects.create(test=studio_test, student=student, status=TestAttempt.Status.COMPLETED)
    client = _client(owner)
    path = f"/api/v1/panel/tests/{studio_test.pk}/transfer-owner/"
    assert client.post(path, {"owner_id": successor.pk, "reason": "short"}, format="json").status_code == 400
    assert client.post(path, {"owner_id": student.pk, "reason": "Teacher left the center"}, format="json").status_code == 409

    response = client.post(path, {"owner_id": successor.pk, "reason": "Teacher left the center"}, format="json")

    assert response.status_code == 200 and response.json()["owner"]["id"] == successor.pk
    studio_test.refresh_from_db()
    assert studio_test.created_by == successor and studio_test.course.teacher == successor
    attempt.refresh_from_db()
    assert attempt.test_id == studio_test.pk and attempt.student == student
    event = AdministrativeAuditEvent.objects.get(action="test.ownership_transferred", subject_id=studio_test.pk)
    assert event.details["previous_owner_id"] == teacher.pk and event.details["owner_id"] == successor.pk
    # The previous author no longer manages the test.
    assert _client(teacher).get(f"/api/v1/panel/tests/{studio_test.pk}/").status_code == 403
    assert _client(successor).get(f"/api/v1/panel/tests/{studio_test.pk}/").status_code == 200


def test_transfer_rejects_owner_from_another_center(owner, teacher, studio_test):
    center_a = LearningCenter.objects.create(name="Center A", owner=owner)
    center_b = LearningCenter.objects.create(name="Center B", owner=owner)
    teacher.learning_center = center_a
    teacher.save(update_fields=["learning_center"])
    outsider = User.objects.create_user(email="mgmt-outsider@example.test", role="teacher", learning_center=center_b)
    group = StudentGroup.objects.create(name="A group", teacher=teacher)
    _homework(studio_test, group, teacher)

    response = _client(owner).post(
        f"/api/v1/panel/tests/{studio_test.pk}/transfer-owner/",
        {"owner_id": outsider.pk, "reason": "Cross-center attempt"}, format="json",
    )

    assert response.status_code == 409
    studio_test.refresh_from_db()
    assert studio_test.created_by == teacher


def test_remove_assignments_requires_reauth_and_keeps_worked_assignments(owner, teacher, student, studio_test):
    group = StudentGroup.objects.create(name="9-B", teacher=teacher)
    unused = _homework(studio_test, group, teacher)
    worked = _homework(studio_test, group, teacher)
    HomeworkSubmission.objects.create(homework=worked, student=student)
    attempted = _homework(studio_test, group, teacher)
    TestAttempt.objects.create(test=studio_test, student=student, status="completed", classroom_assignment=attempted)
    studio_test.assigned_group = group
    studio_test.save(update_fields=["assigned_group"])
    client = _client(owner)
    path = f"/api/v1/panel/tests/{studio_test.pk}/remove-assignments/"
    payload = {"reason": "Clean up unused work", "confirmation": f"REMOVE ASSIGNMENTS {studio_test.pk}", "password": PASSWORD}

    assert client.post(path, {**payload, "password": "wrong"}, format="json").status_code == 403
    assert client.post(path, {**payload, "confirmation": "REMOVE"}, format="json").status_code == 400
    assert Homework.objects.filter(pk=unused.pk).exists()

    response = client.post(path, payload, format="json")

    assert response.status_code == 200
    assert response.json()["outcome"] == {"removed": 1, "retained": 2, "detached_group": True}
    assert not Homework.objects.filter(pk=unused.pk).exists()
    assert Homework.objects.filter(pk__in=[worked.pk, attempted.pk]).count() == 2
    assert HomeworkSubmission.objects.filter(homework=worked).exists()
    studio_test.refresh_from_db()
    assert studio_test.assigned_group is None
    event = AdministrativeAuditEvent.objects.get(action="test.assignments_removed")
    assert event.details["removed_homework_ids"] == [unused.pk] and event.reason == payload["reason"]


def test_clearing_assignments_enables_permanent_deletion(owner, teacher, studio_test):
    group = StudentGroup.objects.create(name="9-C", teacher=teacher)
    _homework(studio_test, group, teacher)
    client = _client(owner)
    base = f"/api/v1/panel/tests/{studio_test.pk}/"
    assert client.get(base + "management/").json()["options"]["permanent_delete"] is False

    client.post(base + "remove-assignments/", {
        "reason": "Clean up unused work", "confirmation": f"REMOVE ASSIGNMENTS {studio_test.pk}", "password": PASSWORD,
    }, format="json")

    assert client.get(base + "management/").json()["options"]["permanent_delete"] is True
    deleted = client.post(base + "permanent-delete/", {
        "reason": "Remove unused draft", "confirmation": f"DELETE {studio_test.pk}", "password": PASSWORD,
    }, format="json")
    assert deleted.status_code == 204 and not Test.objects.filter(pk=studio_test.pk).exists()


def test_course_tests_keep_their_course_on_transfer(owner, teacher, successor):
    course = Course.objects.create(title="Biology 10", slug="biology-10", teacher=teacher)
    test = Test.objects.create(title="Course quiz", course=course, status="draft", created_by=teacher)
    _client(owner).post(
        f"/api/v1/panel/tests/{test.pk}/transfer-owner/",
        {"owner_id": successor.pk, "reason": "Course handover"}, format="json",
    )
    test.refresh_from_db()
    assert test.created_by == successor and test.course_id == course.pk
