"""Tests for apps/tests/access.py — unified TestAccessService."""

import pytest
from django.contrib.auth import get_user_model

from apps.tests.access import TestAccessService
from apps.tests.models import Test

User = get_user_model()


@pytest.fixture
def admin_user(db):
    return User.objects.create_user(
        email="admin_access@grandec.uz",
        password="ValidPassword123!",
        role="admin",
    )


@pytest.fixture
def teacher_user(db):
    return User.objects.create_user(
        email="teacher_access@grandec.uz",
        password="ValidPassword123!",
        role="teacher",
    )


@pytest.fixture
def student_user(db):
    return User.objects.create_user(
        email="student_access@grandec.uz",
        password="ValidPassword123!",
        role="student",
    )


@pytest.fixture
def draft_test(db, teacher_user):
    from apps.courses.models import Course

    course = Course.objects.create(teacher=teacher_user, title="C", slug="c")
    return Test.objects.create(
        title="Draft Test",
        course=course,
        status=Test.Status.DRAFT,
        subject="uzbek",
    )


@pytest.fixture
def review_test(db, teacher_user):
    from apps.courses.models import Course

    course = Course.objects.create(teacher=teacher_user, title="C2", slug="c2")
    return Test.objects.create(
        title="Review Test",
        course=course,
        status=Test.Status.REVIEW,
        subject="uzbek",
    )


@pytest.fixture
def published_test(db, teacher_user):
    from apps.courses.models import Course

    course = Course.objects.create(teacher=teacher_user, title="C3", slug="c3")
    return Test.objects.create(
        title="Published Test",
        course=course,
        status=Test.Status.PUBLISHED,
        subject="uzbek",
    )


@pytest.fixture
def archived_test(db, teacher_user):
    from apps.courses.models import Course

    course = Course.objects.create(teacher=teacher_user, title="C4", slug="c4")
    return Test.objects.create(
        title="Archived Test",
        course=course,
        status=Test.Status.ARCHIVED,
        subject="uzbek",
    )


# -- can_view ---------------------------------------------------------------


def test_student_cannot_view_draft(student_user, draft_test):
    res = TestAccessService.can_view(student_user, draft_test)
    assert res.allowed is False
    assert res.code == "DRAFT"


def test_student_cannot_view_review(student_user, review_test):
    res = TestAccessService.can_view(student_user, review_test)
    assert res.allowed is False
    assert res.code == "REVIEW"


def test_student_cannot_view_archived(student_user, archived_test):
    res = TestAccessService.can_view(student_user, archived_test)
    assert res.allowed is False
    assert res.code == "ARCHIVED"


def test_student_can_view_published(student_user, published_test):
    res = TestAccessService.can_view(student_user, published_test)
    assert res.allowed is True


def test_admin_can_view_all(
    admin_user, draft_test, review_test, published_test, archived_test
):
    for test in (draft_test, review_test, published_test, archived_test):
        res = TestAccessService.can_view(admin_user, test)
        assert res.allowed is True, f"admin should view {test.status}"


def test_teacher_can_view_all(
    teacher_user, draft_test, review_test, published_test, archived_test
):
    for test in (draft_test, review_test, published_test, archived_test):
        res = TestAccessService.can_view(teacher_user, test)
        assert res.allowed is True, f"teacher should view {test.status}"


def test_unauthenticated_cannot_view(student_user, published_test):
    res = TestAccessService.can_view(None, published_test)
    assert res.allowed is False
    assert res.code == "AUTH_REQUIRED"


# -- can_start --------------------------------------------------------------


def test_student_cannot_start_draft(student_user, draft_test):
    res = TestAccessService.can_start(student_user, draft_test)
    assert res.allowed is False
    assert res.code == "DRAFT"


def test_student_can_start_published(student_user, published_test):
    res = TestAccessService.can_start(student_user, published_test)
    assert res.allowed is True


def test_admin_can_start_draft_preview(admin_user, draft_test):
    res = TestAccessService.can_start(admin_user, draft_test)
    assert res.allowed is True


# -- can_publish ------------------------------------------------------------


def test_cannot_publish_zero_questions(db, teacher_user):
    from apps.courses.models import Course

    course = Course.objects.create(teacher=teacher_user, title="C5", slug="c5")
    test = Test.objects.create(
        title="Empty Test",
        course=course,
        status=Test.Status.DRAFT,
        subject="uzbek",
    )
    res = TestAccessService.can_publish(test)
    assert res.allowed is False
    assert res.code == "QUESTIONS_REQUIRED"


def test_can_publish_with_questions(db, teacher_user):
    from apps.courses.models import Course

    course = Course.objects.create(teacher=teacher_user, title="C6", slug="c6")
    test = Test.objects.create(
        title="Valid Test",
        course=course,
        status=Test.Status.DRAFT,
        subject="uzbek",
    )
    from apps.tests.models import Question, Choice

    q = Question.objects.create(
        test=test, text="Savol?", position=1, points=1,
    )
    Choice.objects.create(question=q, text="A", is_correct=True, position=1)
    Choice.objects.create(question=q, text="B", is_correct=False, position=2)

    res = TestAccessService.can_publish(test)
    assert res.allowed is True


# -- filter_viewable --------------------------------------------------------


def test_filter_viewable_student_only_published(db, student_user, draft_test, published_test):
    from apps.tests.models import Test

    qs = Test.objects.all()
    filtered = TestAccessService.filter_viewable(qs, student_user)
    ids = set(filtered.values_list("id", flat=True))
    assert published_test.id in ids
    assert draft_test.id not in ids


def test_filter_viewable_admin_sees_all(db, admin_user, draft_test, published_test, archived_test):
    from apps.tests.models import Test

    qs = Test.objects.all()
    filtered = TestAccessService.filter_viewable(qs, admin_user)
    ids = set(filtered.values_list("id", flat=True))
    assert draft_test.id in ids
    assert published_test.id in ids
    assert archived_test.id in ids


def test_filter_viewable_guest_only_published(db, draft_test, published_test):
    from apps.tests.models import Test

    qs = Test.objects.all()
    filtered = TestAccessService.filter_viewable(qs, None)
    ids = set(filtered.values_list("id", flat=True))
    assert published_test.id in ids
    assert draft_test.id not in ids
