"""Telegram classroom 5.0: verified-only matching, join/leave sync, manual memberships kept, roster, summaries."""

from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.group_service import add_student_to_group
from apps.courses.invitation_service import review_join_request
from apps.courses.models import ClassroomTelegramMember, GroupJoinRequest, Homework, StudentGroup
from apps.courses.telegram_classroom import enqueue_teacher_summaries, sync_chat_member, telegram_roster
from apps.notifications import outbox
from apps.notifications.models import OutboxMessage

pytestmark = pytest.mark.django_db
CHAT = -100555


@pytest.fixture
def teacher():
    return User.objects.create_user(email="tgc-teacher@example.test", role="teacher", telegram_chat_id=9001,
                                    telegram_identity_verified_at=timezone.now())


@pytest.fixture
def group(teacher):
    return StudentGroup.objects.create(teacher=teacher, name="9-A", telegram_chat_id=CHAT)


def _student(email, tg=None, verified=True, **extra):
    return User.objects.create_user(email=email, role="student", telegram_chat_id=tg,
                                    telegram_identity_verified_at=timezone.now() if verified and tg else None, **extra)


def test_join_by_verified_student_creates_one_pending_request(group, teacher):
    student = _student("tgc-s1@example.test", tg=777)
    first = sync_chat_member(CHAT, 777, "member")
    again = sync_chat_member(CHAT, 777, "member")
    assert first["action"] == "join_request" and first["created"] is True
    assert again["created"] is False and again["request_id"] == first["request_id"]
    assert not group.students.filter(pk=student.pk).exists()  # never auto-added
    assert OutboxMessage.objects.filter(recipient=teacher, event="join_request_submitted").count() == 1


def test_unverified_or_unknown_telegram_users_are_never_matched(group):
    unverified = _student("tgc-u@example.test", tg=778, verified=False)
    assert sync_chat_member(CHAT, 778, "member")["action"] == "unlinked"
    assert sync_chat_member(CHAT, 4242, "member")["action"] == "unlinked"
    assert not GroupJoinRequest.objects.filter(student=unverified).exists()
    assert ClassroomTelegramMember.objects.filter(group=group, user__isnull=True).count() == 2
    assert sync_chat_member(CHAT, 1, "member", is_bot=True)["action"] == "ignored"
    assert sync_chat_member(-1, 777, "member")["action"] == "ignored"  # chat not linked


def test_leave_removes_only_telegram_origin_membership(group, teacher):
    via_tg = _student("tgc-tg@example.test", tg=801)
    manual = _student("tgc-manual@example.test", tg=802)
    add_student_to_group(group, manual, actor=teacher, reason="manual_add")

    request_id = sync_chat_member(CHAT, 801, "member")["request_id"]
    review_join_request(teacher, request_id, approved=True)
    assert group.students.filter(pk=via_tg.pk).exists()
    assert sync_chat_member(CHAT, 802, "member")["action"] == "verified_member"

    assert sync_chat_member(CHAT, 801, "left")["action"] == "removed"
    assert sync_chat_member(CHAT, 802, "kicked")["action"] == "kept_manual"
    assert not group.students.filter(pk=via_tg.pk).exists()
    assert group.students.filter(pk=manual.pk).exists()
    assert ClassroomTelegramMember.objects.get(group=group, telegram_user_id=802).status == "removed"


def test_leaving_cancels_pending_telegram_request(group):
    _student("tgc-p@example.test", tg=901)
    request_id = sync_chat_member(CHAT, 901, "member")["request_id"]
    assert sync_chat_member(CHAT, 901, "left")["action"] == "left"
    assert GroupJoinRequest.objects.get(pk=request_id).status == "cancelled"


def test_roster_and_api_scoping(group, teacher):
    in_chat = _student("tgc-r1@example.test", tg=1001)
    linked = _student("tgc-r2@example.test", tg=1002)
    plain = _student("tgc-r3@example.test")
    for s in (in_chat, linked, plain):
        add_student_to_group(group, s, actor=teacher, reason="manual_add")
    sync_chat_member(CHAT, 1001, "member")
    sync_chat_member(CHAT, 5555, "member")
    _student("tgc-r4@example.test", tg=1004)
    sync_chat_member(CHAT, 1004, "member")
    roster = telegram_roster(group)
    states = {r["id"]: r["state"] for r in roster["students"]}
    assert states == {in_chat.pk: "in_chat", linked.pk: "linked", plain.pk: "not_linked"}
    assert roster["unlinked_in_chat"] == 1 and roster["pending"][0]["source"] == "telegram"

    client = APIClient()
    client.force_authenticate(teacher)
    assert client.get(f"/api/v1/classroom/teacher/groups/{group.pk}/telegram/").json()["counts"]["in_chat"] == 1
    other = User.objects.create_user(email="tgc-other@example.test", role="teacher")
    client.force_authenticate(other)
    assert client.get(f"/api/v1/classroom/teacher/groups/{group.pk}/telegram/").status_code == 404
    client.force_authenticate(in_chat)
    assert client.get(f"/api/v1/classroom/teacher/groups/{group.pk}/telegram/").status_code == 404


def test_teacher_summary_is_private_deduplicated_and_localized(group, teacher):
    student = _student("tgc-sum@example.test", tg=1201)
    add_student_to_group(group, student, actor=teacher, reason="manual_add")
    now = timezone.now()
    hw = Homework.objects.create(group=group, title="Imlo", created_by=teacher, content_type="test",
                                 due_date=now - timedelta(hours=1))
    assert enqueue_teacher_summaries(now) == 1
    assert enqueue_teacher_summaries(now) == 0
    msg = OutboxMessage.objects.get(event="teacher_summary")
    card = outbox.render(msg)
    assert "Imlo" in card.text and "Boshlamagan: 1" in card.text
    teacher.language = "ru"
    teacher.save(update_fields=["language"])
    msg.refresh_from_db()
    assert "Не начали: 1" in outbox.render(msg).text
    teacher.language = "en"
    teacher.save(update_fields=["language"])
    msg.refresh_from_db()
    assert "Not started: 1" in outbox.render(msg).text
    hw.due_date = now - timedelta(days=3)
    hw.save(update_fields=["due_date"])
    assert enqueue_teacher_summaries(now) == 0


def test_student_cards_follow_account_language(group, teacher):
    student = _student("tgc-lang@example.test", tg=1301, language="en")
    add_student_to_group(group, student, actor=teacher, reason="manual_add")
    outbox.enqueue_group_welcome(group, student)
    card = outbox.render(OutboxMessage.objects.get(event="group_welcome", recipient=student))
    assert "Welcome to the classroom" in card.text and "9-A" in card.text
