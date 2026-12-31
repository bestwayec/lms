"""Who may see a test (catalogue entry and content) — one rule shared by list and detail.

Mirrors the membership rules ``StartAttemptService`` already enforces when a student starts
a ``STUDENTS_ONLY`` test, so what a user can *see* never exceeds what they can *take*:

* platform admins / superusers: everything;
* the author (``created_by`` / ``course.teacher``) and the teacher of the group a test is
  assigned to: everything, drafts included, and the question content;
* everybody else: **active** tests that are not ``STUDENTS_ONLY``; ``STUDENTS_ONLY`` tests only
  for members of the assigned group (``assigned_group`` or a studio ``Homework`` group) or, when
  nothing is assigned, students of a group owned by the test's teacher.

Everything is expressed with subqueries (``pk__in`` / ``..._id__in``), never joins, so adding it
to a queryset cannot multiply rows or corrupt ``Count()`` annotations.
"""

from __future__ import annotations

from django.db.models import Q, QuerySet

from apps.accounts.access import is_platform_admin
from apps.courses.models import Homework, StudentGroup

from .models import Test


def _is_admin(user) -> bool:
    return bool(
        user is not None
        and getattr(user, "is_authenticated", False)
        and (is_platform_admin(user) or getattr(user, "is_superuser", False))
    )


def _authenticated(user) -> bool:
    return bool(user is not None and getattr(user, "is_authenticated", False))


def staff_q(user) -> Q:
    """Tests the user authored, is assigned to, or teaches through an assigned group."""
    if not _authenticated(user):
        return Q(pk__in=[])
    return (
        Q(created_by_id=user.pk)
        | Q(assigned_teacher_id=user.pk)
        | Q(course__teacher_id=user.pk)
        | Q(assigned_group__teacher_id=user.pk)
        | Q(pk__in=Homework.objects.filter(group__teacher_id=user.pk, test__isnull=False).values("test_id"))
    )


def member_q(user) -> Q:
    """Classroom tests the user belongs to via active explicit assignment (Homework or assigned_group)."""
    if not _authenticated(user):
        return Q(pk__in=[])
    my_groups = StudentGroup.objects.filter(students=user, status=StudentGroup.Status.ACTIVE)
    return (
        Q(assigned_group_id__in=my_groups.values("pk"))
        | Q(
            pk__in=Homework.objects.filter(
                Homework.recipient_q(user),
                test__isnull=False,
                status=Homework.Status.ACTIVE,
            ).values("test_id")
        )
    )


def live_pin_q(user) -> Q:
    """Tests the user joined via a teacher's Live PIN session (excluding kicked)."""
    if not _authenticated(user):
        return Q(pk__in=[])
    from apps.exam_ecosystem.models import LivePinParticipant

    session_test_ids = (
        LivePinParticipant.objects.filter(user=user)
        .exclude(status=LivePinParticipant.Status.KICKED)
        .values("session__test_id")
    )
    return Q(pk__in=session_test_ids)


def attempted_q(user) -> Q:
    """Tests the user already has a non-preview attempt on (subquery, no joins)."""
    if not _authenticated(user):
        return Q(pk__in=[])
    from .models import TestAttempt

    attempt_test_ids = TestAttempt.objects.filter(student=user, is_preview=False).values("test_id")
    return Q(pk__in=attempt_test_ids)


def visible_tests(queryset: QuerySet, user) -> QuerySet:
    """Restrict *queryset* of ``Test`` to what *user* may see in a catalogue or open directly."""
    if _is_admin(user):
        return queryset

    from .access_codes import active_teacher_code_q
    from .access_policy import effective_audience_q, premium_test_subjects

    # The effective audience (legacy access_type wins for STUDENTS_ONLY / PRO_ONLY),
    # computed exactly like access_policy.normalize_audience_mode — OR-ing the raw
    # fields made every STUDENTS_ONLY test with the default audience_mode public.
    aud = effective_audience_q()
    managed = Q(rash_package__isnull=False)
    reviewed = Q(
        rash_package__review_confirmed=True, rash_package__distribution_confirmed=True,
        rash_package__editorial_issues=[], rash_package__published_at__isnull=False, rash_package__superseded_at__isnull=True,
    )
    published_active = Q(is_active=True, status="published") & (~managed | reviewed)
    paid_full_test = Q(
        is_free=False,
        assessment_category__in=[
            Test.AssessmentCategory.FULL_MOCK,
            Test.AssessmentCategory.NATIONAL_CERT,
        ],
    )
    public_free = published_active & aud["PUBLIC_FREE"] & ~managed & ~paid_full_test
    if not _authenticated(user):
        return queryset.filter(public_free)

    members = member_q(user)
    classroom = (
        published_active
        & (aud["GROUP_ONLY"] | aud["GROUP_AND_SUBSCRIBERS"] | managed | paid_full_test)
        & members
    )
    code_unlocked = published_active & active_teacher_code_q(user)
    live_pin_unlocked = published_active & live_pin_q(user)
    prior_public_attempt = published_active & aud["PUBLIC_FREE"] & ~managed & attempted_q(user)
    paid_catalog = published_active & (
        aud["GROUP_AND_SUBSCRIBERS"]
        | aud["SUBSCRIBERS_ONLY"]
        | managed
        | (aud["PUBLIC_FREE"] & paid_full_test)
    )
    allowed = public_free | classroom | code_unlocked | live_pin_unlocked | prior_public_attempt
    subjects = premium_test_subjects(user)
    if subjects is None:
        allowed |= paid_catalog
    elif subjects:
        allowed |= paid_catalog & Q(subject__in=subjects)
    return queryset.filter(allowed | staff_q(user))


def can_see_test_content(user, test: Test) -> bool:
    """Questions and passages are for the test's staff; students get them through their attempt."""
    if _is_admin(user):
        return True
    if not _authenticated(user):
        return False
    return Test.objects.filter(pk=test.pk).filter(staff_q(user)).exists()
