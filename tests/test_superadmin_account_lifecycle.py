"""Account anonymization, teacher reassignment, last-superadmin protection and live-session revocation."""

from datetime import timedelta
from unittest import mock

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.accounts.services.admin_accounts import revoke_account_sessions
from apps.courses.models import Course, GroupMembershipHistory, Homework, HomeworkSubmission, StudentGroup
from apps.courses.group_service import add_student_to_group
from apps.payments.models import PaymentHistory, SubscriptionPlan
from apps.tests.mock_service import _get_or_create_mock_course
from apps.tests.models import Test, TestAttempt

pytestmark = pytest.mark.django_db
PASSWORD = "Fixture-password-1"


@pytest.fixture(autouse=True)
def _clear_throttle():
    cache.clear()


@pytest.fixture
def owner():
    return User.objects.create_superuser(email="life-owner@example.test", password=PASSWORD)


@pytest.fixture
def teacher():
    return User.objects.create_user(email="life-teacher@example.test", role="teacher", password=PASSWORD,
                                    first_name="Aziza", last_name="Teacher")


@pytest.fixture
def successor():
    return User.objects.create_user(email="life-successor@example.test", role="teacher", password=PASSWORD)


@pytest.fixture
def student():
    user = User.objects.create_user(email="life-student@example.test", role="student", password=PASSWORD,
                                    first_name="Bekzod", last_name="Student")
    user.telegram_chat_id = 777000111
    user.telegram_username = "student_handle"
    user.telegram_identity_verified_at = timezone.now()
    user.save()
    user.profile.phone = "+998900000000"
    user.profile.save()
    return user


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_student_anonymization_removes_identity_and_keeps_history(owner, teacher, student):
    group = StudentGroup.objects.create(name="10-A", teacher=teacher)
    add_student_to_group(group, student, actor=teacher)
    test = Test.objects.create(title="History", course=_get_or_create_mock_course(teacher), created_by=teacher)
    attempt = TestAttempt.objects.create(test=test, student=student, status="completed")
    homework = Homework.objects.create(group=group, title="HW", test=test, created_by=teacher,
                                       due_date=timezone.now() + timedelta(days=1))
    HomeworkSubmission.objects.create(homework=homework, student=student)
    plan, _ = SubscriptionPlan.objects.update_or_create(plan_type="pro", defaults={"name": "PRO", "is_active": True})
    PaymentHistory.objects.create(user=student, plan=plan, amount=15, payment_method="fixture", status="completed")
    client = _client(owner)
    path = f"/api/v1/panel/users/{student.pk}/anonymize/"

    review = client.get(path).json()
    assert review["eligible"] is True
    assert review["retained"]["attempts"] == 1 and review["retained"]["payments"] == 1
    payload = {"reason": "Student requested erasure", "confirmation": f"ANONYMIZE {student.pk}", "password": PASSWORD}
    assert client.post(path, {**payload, "password": "wrong"}, format="json").status_code == 403
    assert client.post(path, {**payload, "confirmation": "ANONYMIZE"}, format="json").status_code == 400

    response = client.post(path, payload, format="json")

    assert response.status_code == 200
    student.refresh_from_db()
    assert student.email == f"anonymized-{student.pk}@deleted.invalid"
    assert (student.first_name, student.last_name, student.telegram_chat_id, student.telegram_username) == ("", "", None, None)
    assert not student.is_active and not student.has_usable_password() and student.anonymized_at
    assert student.profile.phone == ""
    attempt.refresh_from_db()
    assert attempt.student_id == student.pk
    assert HomeworkSubmission.objects.filter(student=student).count() == 1
    assert PaymentHistory.objects.filter(user=student).count() == 1
    assert not group.students.filter(pk=student.pk).exists()
    assert GroupMembershipHistory.objects.filter(student=student, group=group).exists()
    event = AdministrativeAuditEvent.objects.get(action="account.anonymized", subject_id=student.pk)
    assert event.details["retained"]["attempts"] == 1 and "life-student" not in str(event.details)
    assert client.get(path).json()["code"] == "already_anonymized"


def test_teacher_with_resources_must_be_reassigned_before_anonymization(owner, teacher, successor, student):
    group = StudentGroup.objects.create(name="11-B", teacher=teacher)
    add_student_to_group(group, student, actor=teacher)
    studio = Test.objects.create(title="Studio", course=_get_or_create_mock_course(teacher), created_by=teacher)
    course = Course.objects.create(title="Law 11", slug="law-11", teacher=teacher)
    course_test = Test.objects.create(title="Law quiz", course=course, created_by=teacher)
    attempt = TestAttempt.objects.create(test=studio, student=student, status="completed")
    client = _client(owner)
    anonymize = f"/api/v1/panel/users/{teacher.pk}/anonymize/"
    reassign = f"/api/v1/panel/users/{teacher.pk}/reassign-resources/"

    assert client.get(anonymize).json()["code"] == "owns_resources"
    preview = client.get(reassign).json()
    assert preview["owned"]["groups"] == 1 and preview["owned"]["tests"] == 2
    assert successor.pk in {c["id"] for c in preview["candidates"]}
    assert client.post(reassign, {"destination_id": student.pk, "reason": "Teacher leaving"}, format="json").status_code == 400

    moved = client.post(reassign, {"destination_id": successor.pk, "reason": "Teacher leaving the center"}, format="json")

    assert moved.status_code == 200
    assert moved.json()["owned"] == {"groups": 0, "tests": 0, "courses": 0}
    group.refresh_from_db()
    assert group.teacher == successor and group.students.filter(pk=student.pk).exists()
    assert Test.objects.filter(created_by=successor).count() == 2
    course_test.refresh_from_db()
    assert course_test.course_id == course.pk and Course.objects.get(pk=course.pk).teacher == successor
    attempt.refresh_from_db()
    assert attempt.test_id == studio.pk
    assert AdministrativeAuditEvent.objects.filter(action="account.resources_reassigned", subject_id=teacher.pk).exists()

    assert client.get(anonymize).json()["eligible"] is True
    done = client.post(anonymize, {
        "reason": "Teacher left the center", "confirmation": f"ANONYMIZE {teacher.pk}", "password": PASSWORD,
    }, format="json")
    assert done.status_code == 200
    teacher.refresh_from_db()
    assert teacher.anonymized_at and not teacher.is_active


def test_admin_accounts_cannot_be_anonymized(owner):
    other = User.objects.create_superuser(email="life-other-admin@example.test", password=PASSWORD)
    review = _client(owner).get(f"/api/v1/panel/users/{other.pk}/anonymize/").json()
    assert review == {**review, "eligible": False, "code": "protected_account"}


def test_superuser_accounts_are_protected_from_non_superusers(owner):
    deputy = User.objects.create_superuser(email="life-deputy@example.test", password=PASSWORD)
    admin = User.objects.create_user(email="life-role-admin@example.test", role="admin", password=PASSWORD)
    for path in (f"/api/v1/panel/users/{deputy.pk}/block/", f"/api/v1/panel/users/{owner.pk}/block/"):
        assert _client(admin).post(path, {"active": False}, format="json").status_code == 403
    # A superuser can block another superuser while at least one active superuser remains (the actor).
    assert _client(deputy).post(f"/api/v1/panel/users/{owner.pk}/block/", {"active": False}, format="json").status_code == 200
    assert User.objects.filter(is_superuser=True, is_active=True).count() == 1
    # Nobody can block themselves, so the last active superuser always remains.
    assert _client(deputy).post(f"/api/v1/panel/users/{deputy.pk}/block/", {"active": False}, format="json").status_code == 400


def test_revocation_disconnects_live_sockets_after_commit(django_capture_on_commit_callbacks, student):
    with mock.patch("apps.accounts.services.session_tokens.disconnect_account_sockets") as notify:
        with django_capture_on_commit_callbacks(execute=True):
            revoke_account_sessions(student)
            student.save(update_fields=["session_version"])
    notify.assert_called_once_with(student.pk)


def test_arena_consumer_closes_on_account_revoked():
    import asyncio

    from apps.arena.consumers import QuizArenaConsumer

    consumer = QuizArenaConsumer()
    consumer.close = mock.AsyncMock()
    asyncio.run(consumer.account_revoked({"type": "account.revoked"}))
    consumer.close.assert_awaited_once_with(code=4401)


def test_bot_commands_ignore_blocked_accounts(student):
    from apps.notifications.bot.chat_test import _user_for

    assert _user_for(student.telegram_chat_id) == student
    student.is_active = False
    student.save(update_fields=["is_active"])
    assert _user_for(student.telegram_chat_id) is None


def test_reassignment_rejects_teacher_from_another_center(owner, teacher):
    from apps.organizations.models import LearningCenter

    center_a = LearningCenter.objects.create(name="Center A", owner=owner)
    center_b = LearningCenter.objects.create(name="Center B", owner=owner)
    teacher.learning_center = center_a
    teacher.save(update_fields=["learning_center"])
    Course.objects.create(title="Center A course", slug="center-a-course", teacher=teacher)
    outsider = User.objects.create_user(email="life-outsider@example.test", role="teacher", learning_center=center_b)
    response = _client(owner).post(
        f"/api/v1/panel/users/{teacher.pk}/reassign-resources/",
        {"destination_id": outsider.pk, "reason": "Cross-center handover"}, format="json",
    )
    assert response.status_code == 400
    assert Course.objects.get(slug="center-a-course").teacher == teacher
    assert outsider.pk not in {c["id"] for c in _client(owner).get(
        f"/api/v1/panel/users/{teacher.pk}/reassign-resources/").json()["candidates"]}


def test_arena_system_account_review_names_dependencies_and_preserves_matches(owner, student, settings):
    from apps.arena.models import ArenaPlayer, ArenaRoom
    from apps.arena.services import create_bot_room

    room = create_bot_room(student)
    bot = room.bot_user
    client = _client(owner)
    url = f"/api/v1/panel/users/{bot.pk}/permanent-delete/"
    data = client.get(url).json()
    assert data["impact"] == {"groups": 0, "tests": 0, "assignments": 0, "students": 0}
    assert data["code"] == "system_account"
    assert data["system"] == {"kind": "arena", "fallback_enabled": True}
    assert data["actions"] == []
    dependencies = {row["type"]: row for row in data["dependencies"]}
    for label in ("arena.arenaroom", "arena.arenaplayer"):
        assert dependencies[label]["count"] == 1
        assert dependencies[label]["policy"] == "arena_history"
        assert not dependencies[label]["can_remove"]

    res = client.post(url, {
        "reason": "Checking a synthetic account cannot be deleted.",
        "password": PASSWORD, "confirmation": f"DELETE ACCOUNT {bot.pk}",
    }, format="json")
    assert res.status_code in (400, 409)
    settings.ARENA_BOT_ENABLED = False
    assert create_bot_room(student) is None
    assert not client.get(url).json()["system"]["fallback_enabled"]
    assert ArenaRoom.objects.filter(pk=room.pk).exists()
    assert ArenaPlayer.objects.filter(room=room, player=student).exists()


def test_bulk_archive_requires_current_password_and_preserves_unrelated_account(owner, teacher, successor, student):
    ids = [teacher.pk, successor.pk]
    client = _client(owner)
    url = "/api/v1/panel/users/lifecycle/"
    payload = {
        "action": "archive", "ids": ids, "confirmation": f"ARCHIVE {','.join(map(str, ids))}",
        "reason": "Archiving two synthetic eligible test accounts.", "password": "incorrect",
    }
    assert client.post(url, payload, format="json").status_code == 403
    assert User.objects.filter(pk__in=ids, is_active=True).count() == 2
    assert client.post(url, {**payload, "password": PASSWORD}, format="json").status_code == 200
    assert User.objects.filter(pk__in=ids, is_active=False).count() == 2
    assert User.objects.get(pk=student.pk).is_active
    assert AdministrativeAuditEvent.objects.filter(action="account.archive", subject_id__in=ids).count() == 2
