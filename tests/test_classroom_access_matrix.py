"""Classroom access policy matrix + tenant scope (Priority 3/4).

Teacher A owns Group A and assigns a private 30-question test:
FREE members of Group A may take it (no quota); outsiders may not, PRO or
not; Group B only if separately assigned; removed students lose future
access but keep results; a center admin administers only their own center.
"""

from datetime import timedelta
from unittest import mock

import pytest
from django.test import override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.courses.group_service import remove_student_from_group
from apps.courses.homework_service import cancel_teacher_homework, create_unified_homework
from apps.courses.models import Course, StudentGroup
from apps.organizations.models import LearningCenter
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.payments.subscriptions import grant_subscription
from apps.tests.access_policy import resolve_test_access
from apps.tests.models import Test
from apps.tests.visibility import visible_tests


def mk(email, role="student", center=None):
    return User.objects.create_user(email=email, password="p", role=role, learning_center=center)


@pytest.fixture
def world(db):
    owner = mk("own@x.uz", "center_admin")
    ca = LearningCenter.objects.create(name="A", slug="ca", owner=owner)
    cb = LearningCenter.objects.create(name="B", slug="cb", owner=mk("ownb@x.uz", "center_admin"))
    t_a = mk("ta@x.uz", "teacher", ca)
    t_b = mk("tb@x.uz", "teacher", cb)
    admin_a = mk("aa@x.uz", "center_admin", ca)
    admin_b = mk("ab@x.uz", "center_admin", cb)
    free_member = mk("fm@x.uz", center=ca)
    pro_outsider = mk("po@x.uz", center=cb)
    free_outsider = mk("fo@x.uz")
    b_student = mk("bs@x.uz", center=cb)
    ga = StudentGroup.objects.create(name="GA", teacher=t_a)
    ga.students.add(free_member)
    gb = StudentGroup.objects.create(name="GB", teacher=t_b)
    gb.students.add(b_student)
    course = Course.objects.create(teacher=t_a, title="C", slug="c-a")
    test = Test.objects.create(
        course=course, created_by=t_a, title="Ona tili attestatsiya", status="published", is_active=True,
        access_type=Test.AccessType.STUDENTS_ONLY,  # audience_mode keeps its PUBLIC_FREE default
        max_attempts=0,
    )
    hw, _ = create_unified_homework(t_a, title="Attestatsiya", group_id=ga.id, test_id=test.id,
                                    due_date=timezone.now() + timedelta(days=2))
    return locals()


def allowed(user, test, action="start"):
    return resolve_test_access(user, test, action=action)


def grant_pro(world, subjects=()):
    plan, _ = SubscriptionPlan.objects.update_or_create(
        plan_type="pro", defaults={"name": "PRO", "premium_test_subjects": list(subjects)},
    )
    grant_subscription(
        user=world["pro_outsider"], plan=plan, days=30, kind="admin", reason="test",
        source=UserSubscription.Source.ADMIN, payment_method="test", actor=mk("platform@x.uz", "admin"),
    )


@pytest.mark.django_db
def test_access_matrix(world):
    w = world
    d = allowed(w["free_member"], w["test"])
    assert d.allowed and d.access_source == "classroom" and d.consumes_quota is False
    assert not allowed(w["free_outsider"], w["test"]).allowed
    assert not allowed(w["b_student"], w["test"]).allowed
    grant_pro(w)
    assert not allowed(w["pro_outsider"], w["test"]).allowed
    assert not allowed(w["t_b"], w["test"]).allowed


@pytest.mark.django_db
def test_paid_catalog_only_when_explicitly_published(world):
    w = world
    Test.objects.filter(pk=w["test"].pk).update(access_type="PUBLIC", audience_mode="GROUP_AND_SUBSCRIBERS")
    w["test"].refresh_from_db()
    grant_pro(w)
    assert allowed(w["pro_outsider"], w["test"]).allowed
    assert not allowed(w["free_outsider"], w["test"]).allowed
    assert allowed(w["free_member"], w["test"]).allowed


@pytest.mark.django_db
def test_subject_subscription_controls_visibility_and_new_starts(world):
    grant_pro(world, ("law",))
    student = world["pro_outsider"]
    test = world["test"]
    test.access_type = Test.AccessType.PUBLIC
    test.audience_mode = "SUBSCRIBERS_ONLY"
    test.save(update_fields=["access_type", "audience_mode"])
    qs = Test.objects.filter(pk=test.pk)
    assert not visible_tests(qs, student).exists()
    assert not allowed(student, test).allowed

    test.subject = "law"
    test.save(update_fields=["subject"])
    assert visible_tests(qs, student).exists()
    assert allowed(student, test).allowed

    from apps.notifications.bot.chat_test import _start
    from apps.tests.services import StartAttemptService

    attempt = StartAttemptService.execute(test_id=test.id, student=student)
    UserSubscription.objects.filter(user=student).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert not visible_tests(qs, student).exists()
    assert not allowed(student, test).allowed
    assert _start(student, test.id) == (attempt.pk, "")


@pytest.mark.django_db
def test_group_b_only_when_separately_assigned(world):
    w = world
    assert not allowed(w["b_student"], w["test"]).allowed
    # Teacher B cannot assign Teacher A's private test.
    with pytest.raises(PermissionError):
        create_unified_homework(w["t_b"], title="x", group_id=w["gb"].id, test_id=w["test"].id,
                                due_date=timezone.now() + timedelta(days=1))
    # Teacher A assigning it to a second group of theirs works.
    gb2 = StudentGroup.objects.create(name="GA2", teacher=w["t_a"])
    gb2.students.add(w["b_student"])
    create_unified_homework(w["t_a"], title="y", group_id=gb2.id, test_id=w["test"].id,
                            due_date=timezone.now() + timedelta(days=1))
    assert allowed(w["b_student"], w["test"]).allowed


@pytest.mark.django_db
def test_removed_student_loses_future_access(world):
    w = world
    remove_student_from_group(w["ga"], w["free_member"], actor=w["t_a"])
    assert not allowed(w["free_member"], w["test"]).allowed


@pytest.mark.django_db
def test_cancelled_assignment_does_not_hide_an_active_one(world):
    w = world
    hw2, _ = create_unified_homework(w["t_a"], title="z", group_id=w["ga"].id, test_id=w["test"].id,
                                     due_date=timezone.now() + timedelta(days=3))
    cancel_teacher_homework(w["t_a"], hw2.id)  # newest is cancelled; the first is active
    assert allowed(w["free_member"], w["test"]).allowed


@pytest.mark.django_db
def test_center_admin_scope(world):
    w = world
    assert allowed(w["admin_a"], w["test"]).allowed  # own center
    d = allowed(w["admin_b"], w["test"])
    assert not d.allowed and d.reason_code != "ALLOWED_ADMIN"


@pytest.mark.django_db
def test_catalog_hides_students_only_test_with_default_audience(world):
    w = world
    qs = Test.objects.filter(pk=w["test"].pk)
    assert not visible_tests(qs, None).exists()
    assert not visible_tests(qs, w["free_outsider"]).exists()
    assert not visible_tests(qs, w["admin_b"]).exists()
    assert visible_tests(qs, w["free_member"]).exists()
    assert visible_tests(qs, w["t_a"]).exists()


@pytest.mark.django_db
def test_resume_is_never_charged_or_paywalled_and_retake_is_quota_checked(world):
    from apps.payments.entitlements import QuotaDenied
    from apps.tests.models import TestAttempt
    from apps.tests.services import StartAttemptService, TestAccessDeniedError

    w = world
    Test.objects.filter(pk=w["test"].pk).update(access_type="PUBLIC", audience_mode="PUBLIC_FREE")
    student = w["free_outsider"]
    first = StartAttemptService.execute(test_id=w["test"].id, student=student)
    # Quota is now used up (FREE = 1). Resuming the same attempt still works and charges nothing.
    with mock.patch("apps.payments.entitlements.enforce_test_quota") as charge:
        again = StartAttemptService.execute(test_id=w["test"].id, student=student)
        assert again.id == first.id and charge.call_count == 0
    TestAttempt.objects.filter(id=first.id).update(status="completed")
    # A new (public) attempt is a new start: refused once the free quota is spent.
    with pytest.raises((TestAccessDeniedError, QuotaDenied)):
        StartAttemptService.execute(test_id=w["test"].id, student=student)


@pytest.mark.django_db
def test_classroom_start_does_not_consume_free_quota(world):
    from apps.tests.services import StartAttemptService

    w = world
    with mock.patch("apps.payments.entitlements.enforce_test_quota") as charge:
        StartAttemptService.execute(test_id=w["test"].id, student=w["free_member"])
    assert charge.call_count == 0


@pytest.mark.django_db
def test_center_admin_sees_own_teachers_groups_without_branches(world):
    """Many centers have no branches: the admin must still see their teachers' groups — and only theirs."""
    from apps.courses.teacher_workspace_service import get_teacher_groups

    w = world
    ids_a = set(get_teacher_groups(w["admin_a"]).values_list("id", flat=True))
    ids_b = set(get_teacher_groups(w["admin_b"]).values_list("id", flat=True))
    assert w["ga"].id in ids_a and w["gb"].id not in ids_a
    assert w["gb"].id in ids_b and w["ga"].id not in ids_b


@pytest.mark.django_db
def test_assigned_attempt_never_uses_public_allowance_across_channels(world):
    from rest_framework.test import APIClient
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.notifications.bot.chat_test import _start
    from apps.payments.entitlements import get_remaining_limits
    from apps.tests.services import StartAttemptService

    student = world["free_member"]
    test = world["test"]
    public_test = Test.objects.create(
        course=world["course"], title="Public practice",
        status="published", audience_mode="PUBLIC_FREE",
    )
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(student)}")
    initial = get_remaining_limits(student)["test"]["remaining"]
    response = client.post(f"/api/tests/{test.id}/start/")
    assert response.status_code == 201, response.json()
    first_id = response.json()["id"]
    assert get_remaining_limits(student)["test"]["remaining"] == initial

    StartAttemptService.execute(test_id=public_test.id, student=student)
    assert get_remaining_limits(student)["test"]["remaining"] == initial - 1
    response = client.post(f"/tma/api/tests/{test.id}/start/")
    assert response.status_code == 200, response.json()
    assert response.json()["attempt_id"] == first_id
    assert _start(student, test.id) == (first_id, "")

    # Starting a different assignment still works after commercial quota is gone.
    second = Test.objects.create(
        course=world["course"], title="Second assignment", status="published",
        access_type=Test.AccessType.STUDENTS_ONLY, assigned_group=world["ga"],
    )
    assert _start(student, second.id)[0] is not None
    assert get_remaining_limits(student)["test"]["remaining"] == initial - 1


@pytest.mark.django_db(transaction=True)
@override_settings(SUBSCRIPTION_DEFAULT_TEST_LIMIT=1)
def test_competing_public_starts_reserve_the_last_allowance_once(world):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from django.db import connection, connections

    from apps.payments.entitlements import QuotaDenied
    from apps.tests.models import TestAttempt
    from apps.tests.services import StartAttemptService

    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL student row locks")

    student = world["free_outsider"]
    tests = [
        Test.objects.create(course=world["course"], title=title, status="published", audience_mode="PUBLIC_FREE")
        for title in ("Practice A", "Practice B")
    ]
    rendezvous = Barrier(2)

    def start(test_id):
        try:
            rendezvous.wait(timeout=10)
            return StartAttemptService.execute(test_id=test_id, student=student).pk
        except QuotaDenied:
            return None
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(start, [test.pk for test in tests]))
    assert sum(attempt_id is not None for attempt_id in outcomes) == 1
    assert TestAttempt.objects.filter(student=student, test__in=tests).count() == 1


@pytest.mark.django_db
def test_individual_assignment_does_not_grant_the_rest_of_the_group(world):
    from apps.courses.homework_service import get_student_homework_list

    member = world["free_member"]
    other = world["free_outsider"]
    group = world["ga"]
    group.students.add(other)
    private_test = Test.objects.create(
        course=world["course"], created_by=world["t_a"], title="Individual quiz",
        status="published", access_type=Test.AccessType.STUDENTS_ONLY,
    )
    hw, _ = create_unified_homework(
        world["t_a"], title="Individual assignment", group_id=group.pk, student_id=member.pk,
        test_id=private_test.pk, due_date=timezone.now() + timedelta(days=1),
    )
    assert allowed(member, private_test).allowed
    assert not allowed(other, private_test).allowed
    assert not resolve_test_access(other, private_test, assignment=hw).allowed
    assert not visible_tests(Test.objects.filter(pk=private_test.pk), other).exists()
    assert hw.pk not in {item["id"] for item in get_student_homework_list(other)}

    remove_student_from_group(group, member, actor=world["t_a"])
    assert not allowed(member, private_test).allowed


@pytest.mark.django_db
def test_channel_resume_finalizes_expired_attempt_with_saved_answers(world):
    from rest_framework.test import APIClient
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.results.models import Result
    from apps.tests.models import Choice, Question, TestAttempt
    from apps.tests.services import SaveAnswerService, StartAttemptService

    test = world["test"]
    test.time_limit_minutes = 5
    test.save(update_fields=["time_limit_minutes"])
    question = Question.objects.create(test=test, text="Saved question?")
    choice = Choice.objects.create(question=question, text="Correct", is_correct=True)
    student = world["free_member"]
    attempt = StartAttemptService.execute(test_id=test.pk, student=student)
    SaveAnswerService.execute(attempt.pk, question.pk, choice_ids=[choice.pk], student=student)
    TestAttempt.objects.filter(pk=attempt.pk).update(started_at=timezone.now() - timedelta(minutes=6))

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(student)}")
    response = client.post(f"/tma/api/tests/{test.pk}/start/")
    assert response.status_code == 200, response.json()
    assert response.json()["attempt_id"] == attempt.pk
    assert response.json()["attempt_status"] == TestAttempt.Status.TIMEOUT
    assert response.json()["questions"] == []
    assert Result.objects.get(attempt=attempt).correct_answers == 1
    assert TestAttempt.objects.filter(test=test, student=student).count() == 1


@pytest.mark.django_db
def test_tma_autosave_preserves_newer_web_answer(world):
    from rest_framework.test import APIClient
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.tests.models import Choice, Question, StudentAnswer
    from apps.tests.services import SaveAnswerService, StartAttemptService

    student = world["free_member"]
    test = world["test"]
    question = Question.objects.create(test=test, text="Which one?")
    a = Choice.objects.create(question=question, text="A", position=1, is_correct=True)
    b = Choice.objects.create(question=question, text="B", position=2)
    attempt = StartAttemptService.execute(test_id=test.pk, student=student)

    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(student)}")
    started = client.post(f"/tma/api/tests/{test.pk}/start/").json()
    assert started["attempt_id"] == attempt.pk
    body = {
        "attempt_id": attempt.pk, "question_id": question.pk,
        "choice_ids": [a.pk], "expected_revision": started["questions"][0]["revision"],
        "session_token": started["session_token"],
    }
    path = f"/tma/api/tests/{test.pk}/answer/"
    saved = client.post(path, body, format="json")
    assert saved.status_code == 200 and saved.json()["revision"] > 0
    SaveAnswerService.execute(attempt.pk, question.pk, choice_ids=[b.pk], student=student)
    body["expected_revision"] = saved.json()["revision"]
    conflict = client.post(path, body, format="json")
    assert conflict.status_code == 409 and conflict.json()["code"] == "STALE_REVISION"
    stored = StudentAnswer.objects.get(attempt=attempt, question=question)
    assert list(stored.selected_choices.values_list("pk", flat=True)) == [b.pk]
