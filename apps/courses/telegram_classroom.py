"""Telegram classroom integration: membership sync, roster and teacher summaries.

Rules
-----
* A Telegram user is matched to a GRANDEC account only through a verified
  link (``User.telegram_chat_id`` with ``telegram_identity_verified_at``).
  Display names and usernames are never used.
* The Bot API cannot enumerate a group's historical members. GRANDEC only
  knows users it has seen through ``chat_member`` updates (the bot must be an
  administrator to receive them) and accounts linked to the classroom.
* Joining the Telegram chat never adds a student by itself: a verified
  student who is not yet a member gets a pending join request the teacher
  reviews.
* Leaving or being removed from the chat removes classroom membership only
  when that membership came from a Telegram join request. Memberships granted
  manually, by invitation link or by code are kept and flagged on the roster.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.courses.models import ClassroomTelegramMember, GroupJoinRequest, GroupMembershipHistory, StudentGroup

PRESENT_STATUSES = {"member", "administrator", "creator", "owner", "restricted"}
SYNC_REASON = "telegram_chat_left"


def verified_account(telegram_user_id: int):
    from apps.accounts.models import User

    return User.objects.filter(
        telegram_chat_id=telegram_user_id, telegram_identity_verified_at__isnull=False, is_active=True,
    ).first()


def _telegram_origin(group: StudentGroup, student, presence: ClassroomTelegramMember) -> bool:
    """True when the open membership was granted by approving a Telegram join request."""
    if not presence.join_request_id:
        return False
    latest = (
        GroupMembershipHistory.objects.filter(
            group=group, student=student, removed_at__isnull=True,
            action__in=(GroupMembershipHistory.Action.JOINED, GroupMembershipHistory.Action.REJOINED),
        ).order_by("-created_at", "-pk").first()
    )
    return bool(latest and (latest.metadata or {}).get("request_id") == presence.join_request_id)


@transaction.atomic
def sync_chat_member(chat_id: int, telegram_user_id: int, new_status: str, *, is_bot: bool = False) -> dict[str, Any]:
    """Apply one ``chat_member`` update. Idempotent: replaying an update changes nothing."""
    group = StudentGroup.objects.select_for_update().filter(telegram_chat_id=chat_id).first()
    if group is None or is_bot:
        return {"action": "ignored"}
    present = str(new_status).lower() in PRESENT_STATUSES
    status = ClassroomTelegramMember.Status.PRESENT if present else (
        ClassroomTelegramMember.Status.REMOVED if str(new_status).lower() in ("kicked", "banned")
        else ClassroomTelegramMember.Status.LEFT
    )
    user = verified_account(telegram_user_id)
    presence, _ = ClassroomTelegramMember.objects.select_for_update().get_or_create(
        group=group, telegram_user_id=telegram_user_id, defaults={"status": status, "user": user},
    )
    presence.status = status
    presence.user = user
    presence.save(update_fields=["status", "user", "last_event_at"])

    if user is None:
        return {"action": "unlinked", "group_id": group.pk}
    if user.role != "student" or group.status == StudentGroup.Status.ARCHIVED:
        return {"action": "not_applicable", "group_id": group.pk}

    is_member = group.students.filter(pk=user.pk).exists()
    if present:
        if is_member:
            return {"action": "verified_member", "group_id": group.pk}
        request = GroupJoinRequest.objects.filter(
            group=group, student=user, status=GroupJoinRequest.Status.PENDING,
        ).first()
        created = request is None
        if created:
            request = GroupJoinRequest.objects.create(group=group, student=user)
            from apps.notifications.outbox import enqueue_join_request_submitted

            enqueue_join_request_submitted(request)
        presence.join_request = request
        presence.save(update_fields=["join_request", "last_event_at"])
        return {"action": "join_request", "created": created, "request_id": request.pk, "group_id": group.pk}

    GroupJoinRequest.objects.filter(
        group=group, student=user, status=GroupJoinRequest.Status.PENDING, pk=presence.join_request_id,
    ).update(status=GroupJoinRequest.Status.CANCELLED, updated_at=timezone.now())
    if is_member and _telegram_origin(group, user, presence):
        from apps.courses.group_service import remove_student_from_group

        remove_student_from_group(
            group, user, actor=None, reason=SYNC_REASON,
            metadata={"source": "telegram", "telegram_status": str(new_status)[:20]},
        )
        return {"action": "removed", "group_id": group.pk}
    return {"action": "kept_manual" if is_member else "left", "group_id": group.pk}


def telegram_roster(group: StudentGroup) -> dict[str, Any]:
    """Students GRANDEC knows for this classroom, split by Telegram state."""
    presence = {
        p.user_id: p for p in ClassroomTelegramMember.objects.filter(group=group, user__isnull=False)
    }
    rows = []
    for student in group.students.order_by("first_name", "last_name", "email"):
        seen = presence.get(student.pk)
        linked = bool(student.telegram_chat_id and student.telegram_identity_verified_at)
        if seen and seen.status == ClassroomTelegramMember.Status.PRESENT:
            state = "in_chat"
        elif seen:
            state = "left_chat"
        elif linked:
            state = "linked"
        else:
            state = "not_linked"
        rows.append({
            "id": student.pk,
            "name": student.get_full_name() or student.email,
            "state": state,
            "telegram_linked": linked,
            "origin": "telegram" if seen and _telegram_origin(group, student, seen) else "manual",
        })
    pending = GroupJoinRequest.objects.filter(group=group, status=GroupJoinRequest.Status.PENDING).select_related("student")
    tg_requests = set(
        ClassroomTelegramMember.objects.filter(group=group, join_request__isnull=False).values_list("join_request_id", flat=True)
    )
    return {
        "group_id": group.pk,
        "telegram_linked": bool(group.telegram_chat_id),
        "chat_title": group.telegram_chat_title or "",
        "students": rows,
        "pending": [
            {"request_id": r.pk, "id": r.student_id, "name": r.student.get_full_name() or r.student.email,
             "source": "telegram" if r.pk in tg_requests else "web", "created_at": r.created_at}
            for r in pending.order_by("created_at")
        ],
        "unlinked_in_chat": ClassroomTelegramMember.objects.filter(
            group=group, user__isnull=True, status=ClassroomTelegramMember.Status.PRESENT,
        ).count(),
        "counts": {
            state: sum(1 for r in rows if r["state"] == state)
            for state in ("in_chat", "left_chat", "linked", "not_linked")
        },
    }


def enqueue_teacher_summaries(now=None) -> int:
    """Queue one private summary per classroom homework whose deadline passed in the last day."""
    from datetime import timedelta

    from apps.courses.models import Homework
    from apps.notifications.models import OutboxMessage
    from apps.notifications.outbox import enqueue

    now = now or timezone.now()
    count = 0
    due = Homework.objects.filter(
        group__isnull=False, status=Homework.Status.ACTIVE,
        due_date__lte=now, due_date__gt=now - timedelta(days=1),
    ).select_related("group__teacher", "created_by")
    for hw in due:
        teacher = hw.created_by or hw.group.teacher
        if teacher and enqueue(teacher, OutboxMessage.Event.TEACHER_SUMMARY, f"teacher_summary:{hw.pk}",
                               {"homework_id": hw.pk}):
            count += 1
    return count


def homework_summary(hw) -> dict[str, Any]:
    """Completion counts and average for a classroom homework (released grades only)."""
    from apps.courses.homework_service import derive_submission_status
    from apps.courses.models import HomeworkSubmission

    students = list(hw.group.students.all()) if hw.group_id else []
    subs = {s.student_id: s for s in HomeworkSubmission.objects.filter(homework=hw).select_related(
        "test_attempt", "result", "essay_submission")}
    counts = {"graded": 0, "awaiting_review": 0, "in_progress": 0, "not_started": 0}
    scores = []
    for student in students:
        status, score, _label = derive_submission_status(hw, subs.get(student.pk))
        key = {
            HomeworkSubmission.Status.GRADED: "graded",
            HomeworkSubmission.Status.AWAITING_REVIEW: "awaiting_review",
            HomeworkSubmission.Status.IN_PROGRESS: "in_progress",
        }.get(status, "not_started")
        counts[key] += 1
        if status == HomeworkSubmission.Status.GRADED and isinstance(score, (int, float)):
            scores.append(float(score))
    return {
        "students": len(students), **counts,
        "average": round(sum(scores) / len(scores), 1) if scores else None,
    }
