"""
Teacher-owned test assignment using the Unified Homework Engine.

Ensures strict authorization, group validation, and synchronizes
with the Unified Homework Engine while preventing test hijack across groups.
"""

from __future__ import annotations

from datetime import timedelta
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.attendance.services import teacher_groups
from apps.courses.homework_service import create_unified_homework
from apps.courses.models import Homework
from apps.tests.models import Test

class AssignmentError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def available_tests(actor, group=None):
    """
    Returns tests available for teacher assignment.
    Filters tests created by the teacher or belonging to courses taught by the teacher.
    """
    from apps.accounts.access import is_platform_admin

    qs = Test.objects.filter(is_active=True, status=Test.Status.PUBLISHED)
    if not is_platform_admin(actor):
        qs = qs.filter(Q(created_by=actor) | Q(course__teacher=actor))
    if group is not None:
        qs = qs.filter(Q(assigned_group__isnull=True) | Q(assigned_group=group))
    return qs.distinct().order_by("title", "id")


@transaction.atomic
def assign_test(actor, group_id: int, test_id: int, due_days: int = 3):
    """
    Assigns a test to a student group and synchronizes with Unified Homework Engine.
    Serializes concurrent confirmations and prevents moving another group's test.
    """
    from apps.accounts.access import is_platform_admin

    if (
        not actor.is_active
        or not actor.telegram_identity_verified_at
        or not (actor.role == "teacher" or is_platform_admin(actor))
    ):
        raise AssignmentError("assignment_reverify")

    group = teacher_groups(actor).filter(pk=group_id).first()
    if group is None:
        raise AssignmentError("assignment_group_missing")

    test = (
        Test.objects.select_for_update(of=("self",))
        .filter(pk=test_id, is_active=True, status=Test.Status.PUBLISHED)
        .filter(Q(created_by=actor) | Q(course__teacher=actor))
        .first()
    )
    if test is None:
        raise AssignmentError("assignment_test_missing")

    if test.assigned_group_id is not None and test.assigned_group_id != group.id:
        raise AssignmentError("assignment_other_group")

    if test.assigned_group_id == group.id and Homework.objects.filter(
        group=group, test=test, student__isnull=True, status=Homework.Status.ACTIVE,
    ).exists():
        return test, False

    if test.assigned_group_id is None:
        test.assigned_group = group
        test.save(update_fields=["assigned_group"])

    # Synchronize with Unified Homework Engine
    due_date = timezone.now() + timedelta(days=max(1, due_days))
    title = f"{test.title} (Vazifa)"[:200]
    try:
        _, created = create_unified_homework(
            actor,
            title=title,
            due_date=due_date,
            group_id=group.id,
            test_id=test.id,
            description=test.description or "",
        )
    except (ValueError, PermissionError) as exc:
        raise AssignmentError("assignment_rejected") from exc

    return test, created
