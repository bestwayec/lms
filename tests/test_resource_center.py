"""Superadmin Resource Center: platform-wide management with dependency-aware deletion."""

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import Category, Homework, StudentGroup, Subject
from apps.organizations.models import CenterBranch, LearningCenter
from apps.payments.models import PaymentHistory, SubscriptionPlan, UserSubscription
from apps.results.models import Result
from apps.tests.mock_service import _get_or_create_mock_course
from apps.tests.models import Question, Test, TestAttempt

pytestmark = pytest.mark.django_db
PASSWORD = "Fixture-password-1"
BASE = "/api/v1/panel/resources"


@pytest.fixture(autouse=True)
def _clear_throttle():
    cache.clear()


@pytest.fixture
def admin():
    return User.objects.create_superuser(email="rc-admin@example.test", password=PASSWORD)


@pytest.fixture
def teacher():
    return User.objects.create_user(email="rc-teacher@example.test", role="teacher", password=PASSWORD)


@pytest.fixture
def other_teacher():
    return User.objects.create_user(email="rc-teacher2@example.test", role="teacher", password=PASSWORD)


@pytest.fixture
def student():
    return User.objects.create_user(email="rc-student@example.test", role="student", password=PASSWORD)


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _delete(client, key, pk, **extra):
    body = {"reason": "Removing synthetic fixture", "confirmation": f"DELETE {key} {pk}", "password": PASSWORD}
    body.update(extra)
    return client.post(f"{BASE}/{key}/{pk}/delete/", body, format="json")


def test_catalogue_requires_platform_admin(admin, teacher, student):
    assert _client(teacher).get(f"{BASE}/").status_code == 403
    assert _client(student).get(f"{BASE}/groups/").status_code == 403
    assert APIClient().get(f"{BASE}/").status_code in (401, 403)
    response = _client(admin).get(f"{BASE}/")
    assert response.status_code == 200
    keys = {item["key"] for item in response.data["resources"]}
    assert {"groups", "centers", "branches", "courses", "subjects", "topics", "tests", "questions",
            "assignments", "lessons", "essay_topics", "feedback", "notifications", "plans"} <= keys


def test_unknown_resource_and_action_are_rejected(admin):
    client = _client(admin)
    assert client.get(f"{BASE}/users_secret/").status_code == 404
    group = StudentGroup.objects.create(teacher=admin, name="G")
    assert client.post(f"{BASE}/groups/{group.pk}/explode/", {"reason": "x" * 12}, format="json").status_code == 404


def test_global_search_and_record_audit_obey_panel_permissions(admin, teacher):
    client = _client(admin)
    created = client.post(f"{BASE}/groups/", {
        "fields": {"name": "Synthetic search marker", "teacher_id": teacher.pk},
        "reason": "Creating synthetic audit fixture",
    }, format="json")
    assert created.status_code == 201, created.data
    pk = created.data["id"]
    assert client.get(f"{BASE}/search/", {"q": "s"}).data["results"] == {}
    groups = client.get(f"{BASE}/search/", {"q": "search marker"}).data["results"]["groups"]
    assert [row["id"] for row in groups["results"]] == [pk]
    accounts = client.get(f"{BASE}/search/", {"q": teacher.email}).data["results"]["accounts"]
    assert accounts["results"][0]["editor"] == "/panel/users?q=rc-teacher%40example.test"
    assert client.get(f"{BASE}/accounts/{teacher.pk}/").status_code == 404
    detail = client.get(f"{BASE}/groups/{pk}/").data
    assert detail["audit"][0]["reason"] == "Creating synthetic audit fixture"
    assert detail["audit"][0]["actor_id"] == admin.pk
    assert _client(teacher).get(f"{BASE}/search/", {"q": "search marker"}).status_code == 403
    assert _client(teacher).get(f"{BASE}/groups/{pk}/").status_code == 403


def test_group_with_members_is_deletable_and_members_are_kept(admin, teacher, student):
    group = StudentGroup.objects.create(teacher=teacher, name="Fixture group")
    group.students.add(student)
    client = _client(admin)

    plan = client.get(f"{BASE}/groups/{group.pk}/delete/").data
    assert plan["eligible"] is True
    assert plan["confirmation"] == f"DELETE groups {group.pk}"
    assert any(d["category"] == "removed" for d in plan["dependencies"])

    assert _delete(client, "groups", group.pk, confirmation="DELETE groups 0").status_code == 400
    assert _delete(client, "groups", group.pk, password="wrong").status_code == 403
    assert StudentGroup.objects.filter(pk=group.pk).exists()

    response = _delete(client, "groups", group.pk)
    assert response.status_code == 200, response.data
    assert not StudentGroup.objects.filter(pk=group.pk).exists()
    assert User.objects.filter(pk__in=[student.pk, teacher.pk]).count() == 2
    event = AdministrativeAuditEvent.objects.get(action="resource.permanent_delete", subject_id=group.pk)
    assert event.actor_id == admin.pk and event.details["resource"] == "groups"


def test_group_with_student_history_is_retained_with_remedies(admin, teacher, student):
    group = StudentGroup.objects.create(teacher=teacher, name="History group")
    test = Test.objects.create(title="T", course=_get_or_create_mock_course(teacher), created_by=teacher)
    homework = Homework.objects.create(group=group, title="HW", test=test, created_by=teacher,
                                       due_date=timezone.now())
    from apps.courses.models import HomeworkSubmission

    HomeworkSubmission.objects.create(homework=homework, student=student)
    client = _client(admin)
    plan = client.get(f"{BASE}/groups/{group.pk}/delete/").data
    assert plan["eligible"] is False
    assert "history" in plan["retention"]
    assert {"archive", "transfer", "preserve_history"} <= set(plan["remedies"])
    history = next(b for b in plan["blockers"] if b["category"] == "history")
    assert history["model"] == "courses.homeworksubmission" and history["count"] == 1

    assert _delete(client, "groups", group.pk).status_code == 409
    assert StudentGroup.objects.filter(pk=group.pk).exists()

    archived = client.post(f"{BASE}/groups/{group.pk}/archive/", {"reason": "End of term archive"}, format="json")
    assert archived.status_code == 200 and archived.data["state"] == "archived"
    restored = client.post(f"{BASE}/groups/{group.pk}/restore/", {"reason": "Reopened for review"}, format="json")
    assert restored.data["state"] == "active"
    assert client.post(f"{BASE}/groups/{group.pk}/archive/", {"reason": "short"}, format="json").status_code == 400


def test_group_transfer_keeps_history_and_rejects_ineligible_owner(admin, teacher, other_teacher, student):
    group = StudentGroup.objects.create(teacher=teacher, name="Transfer group")
    client = _client(admin)
    owners = client.get(f"{BASE}/groups/{group.pk}/transfer/").data["owners"]
    assert other_teacher.pk in {o["id"] for o in owners}
    assert student.pk not in {o["id"] for o in owners}

    bad = client.post(f"{BASE}/groups/{group.pk}/transfer/",
                      {"owner_id": student.pk, "reason": "Teacher leaving the center"}, format="json")
    assert bad.status_code == 409
    ok = client.post(f"{BASE}/groups/{group.pk}/transfer/",
                     {"owner_id": other_teacher.pk, "reason": "Teacher leaving the center"}, format="json")
    assert ok.status_code == 200
    group.refresh_from_db()
    assert group.teacher_id == other_teacher.pk
    assert AdministrativeAuditEvent.objects.filter(action="resource.transfer", subject_id=group.pk).exists()


def test_transfer_respects_center_boundaries(admin, teacher, other_teacher):
    center = LearningCenter.objects.create(name="North", slug="north", owner=admin)
    other = LearningCenter.objects.create(name="South", slug="south", owner=admin)
    branch = CenterBranch.objects.create(center=center, name="Main", slug="main")
    teacher.learning_center = center
    teacher.save(update_fields=["learning_center"])
    other_teacher.learning_center = other
    other_teacher.save(update_fields=["learning_center"])
    group = StudentGroup.objects.create(teacher=teacher, name="Center group", branch=branch)
    response = _client(admin).post(f"{BASE}/groups/{group.pk}/transfer/",
                                   {"owner_id": other_teacher.pk, "reason": "Cross-center attempt"}, format="json")
    assert response.status_code == 409
    group.refresh_from_db()
    assert group.teacher_id == teacher.pk


def test_plan_with_payments_is_financially_retained(admin, student):
    plan_row = SubscriptionPlan.objects.filter(plan_type="family").first() or SubscriptionPlan.objects.create(
        name="Fixture family", plan_type="family", price_monthly=10, description="fixture")
    plan_row.is_active = plan_row.is_public = True
    plan_row.save()
    UserSubscription.objects.filter(plan=plan_row).delete()
    client = _client(admin)
    review = client.get(f"{BASE}/plans/{plan_row.pk}/delete/").data
    assert review["eligible"] is False
    assert any(b.get("detail") for b in review["blockers"])  # still on sale

    client.post(f"{BASE}/plans/{plan_row.pk}/archive/", {"reason": "Plan discontinued"}, format="json")
    plan_row.refresh_from_db()
    assert plan_row.is_active is False and plan_row.is_public is False
    UserSubscription.objects.create(user=student, plan=plan_row, expires_at=timezone.now())
    review = client.get(f"{BASE}/plans/{plan_row.pk}/delete/").data
    assert review["eligible"] is False
    assert "financial" in review["retention"]
    assert _delete(client, "plans", plan_row.pk).status_code == 409
    assert SubscriptionPlan.objects.filter(pk=plan_row.pk).exists()


def test_archived_test_bulk_deletion_retains_history(admin, teacher, student):
    course = _get_or_create_mock_course(teacher)
    empty = [Test.objects.create(title=f"Old {i}", course=course, created_by=teacher, status="archived")
             for i in range(3)]
    used = Test.objects.create(title="Used", course=course, created_by=teacher, status="archived")
    attempt = TestAttempt.objects.create(test=used, student=student)
    draft = Test.objects.create(title="Draft", course=course, created_by=teacher, status="draft")
    ids = [t.pk for t in empty] + [used.pk, draft.pk]
    client = _client(admin)

    review = client.post(f"{BASE}/tests/bulk-review/", {"ids": ids}, format="json").data
    assert set(review["eligible"]) >= {t.pk for t in empty}
    assert used.pk in {r["id"] for r in review["retained"]}
    assert review["confirmation"] == f"DELETE {len(ids)} tests"

    body = {"ids": ids, "reason": "Clean archived fixtures", "confirmation": review["confirmation"],
            "password": PASSWORD}
    assert client.post(f"{BASE}/tests/bulk-delete/", {**body, "password": "no"}, format="json").status_code == 403
    outcome = client.post(f"{BASE}/tests/bulk-delete/", body, format="json")
    assert outcome.status_code == 200, outcome.data
    assert outcome.data["deleted"] == 3
    reasons = {r["id"]: r["reason"] for r in outcome.data["retained"]}
    assert reasons[draft.pk] == "not_archived" and reasons[used.pk] == "blocked"
    assert not Test.objects.filter(pk__in=[t.pk for t in empty]).exists()
    assert TestAttempt.objects.filter(pk=attempt.pk).exists()
    assert Test.objects.filter(pk=draft.pk).exists()


def test_bulk_limits(admin):
    client = _client(admin)
    assert client.post(f"{BASE}/tests/bulk-review/", {"ids": []}, format="json").status_code == 400
    assert client.post(f"{BASE}/tests/bulk-review/", {"ids": list(range(1, 102))}, format="json").status_code == 400
    assert client.post(f"{BASE}/tests/bulk-review/", {"ids": ["1"]}, format="json").status_code == 400


def test_question_deletion_locked_after_attempts(admin, teacher, student):
    test = Test.objects.create(title="Locked", course=_get_or_create_mock_course(teacher), created_by=teacher)
    question = Question.objects.create(test=test, text="Q?")
    client = _client(admin)
    assert client.get(f"{BASE}/questions/{question.pk}/delete/").data["eligible"] is True
    TestAttempt.objects.create(test=test, student=student)
    plan = client.get(f"{BASE}/questions/{question.pk}/delete/").data
    assert plan["eligible"] is False
    assert plan["blockers"][0]["name"] == "assessment_locked"


def test_subject_and_topic_create_edit_delete(admin):
    client = _client(admin)
    created = client.post(f"{BASE}/topics/", {"reason": "Uzbek syllabus topic",
                                              "fields": {"name": "Imlo", "description": "Spelling"}}, format="json")
    assert created.status_code == 201, created.data
    parent = Category.objects.get(name="Imlo")
    child = client.post(f"{BASE}/topics/", {"reason": "Uzbek syllabus subtopic",
                                            "fields": {"name": "Qo'shma so'zlar imlosi", "parent_id": parent.pk}}, format="json")
    assert child.status_code == 201
    assert Category.objects.get(name="Qo'shma so'zlar imlosi").parent_id == parent.pk

    edited = client.patch(f"{BASE}/topics/{parent.pk}/", {"reason": "Rename topic for clarity",
                                                         "fields": {"name": "Imlo qoidalari"}}, format="json")
    assert edited.status_code == 200 and edited.data["title"] == "Imlo qoidalari"
    bad = client.patch(f"{BASE}/topics/{parent.pk}/", {"reason": "Rename topic for clarity",
                                                      "fields": {"slug": "x"}}, format="json")
    assert bad.status_code == 400

    plan = client.get(f"{BASE}/topics/{parent.pk}/delete/").data
    assert plan["eligible"] is True and plan["dependencies"][0]["count"] == 1  # the subtopic
    assert _delete(client, "topics", parent.pk).status_code == 200
    assert not Category.objects.exists()

    subject = Subject.objects.create(name="Kimyo", slug="chemistry")
    Test.objects.create(title="Uses subject", subject="chemistry", created_by=admin, course=_get_or_create_mock_course(admin))
    assert client.get(f"{BASE}/subjects/{subject.pk}/delete/").data["eligible"] is False


def test_payment_and_audit_records_survive_user_scoped_resources(admin, student):
    plan_row = SubscriptionPlan.objects.first() or SubscriptionPlan.objects.create(
        name="Fixture", plan_type="pro", price_monthly=10, description="fixture")
    PaymentHistory.objects.create(user=student, plan=plan_row, amount=1000)
    center = LearningCenter.objects.create(name="Fixture center", slug="fixture-center", owner=admin)
    student.learning_center = center
    student.save(update_fields=["learning_center"])
    client = _client(admin)
    plan = client.get(f"{BASE}/centers/{center.pk}/delete/").data
    detached = [d for d in plan["dependencies"] if d["category"] == "detached"]
    assert detached and detached[0]["model"] == "accounts.user"
    assert _delete(client, "centers", center.pk).status_code == 200
    student.refresh_from_db()
    assert student.learning_center_id is None
    assert PaymentHistory.objects.filter(user=student).count() == 1
    assert Result.objects.count() == 0
    assert AdministrativeAuditEvent.objects.filter(action="resource.permanent_delete").count() == 1


def test_list_search_and_state_filter(admin, teacher):
    StudentGroup.objects.create(teacher=teacher, name="Alpha")
    StudentGroup.objects.create(teacher=teacher, name="Beta", status="archived")
    client = _client(admin)
    assert client.get(f"{BASE}/groups/", {"q": "alp"}).data["count"] == 1
    assert client.get(f"{BASE}/groups/", {"state": "archived"}).data["results"][0]["title"] == "Beta"
    assert client.get(f"{BASE}/groups/", {"page_size": 1000}).data["page_size"] == 100


def test_unlink_telegram_action_is_audited_and_clears_presence(admin, teacher):
    from apps.courses.models import ClassroomTelegramMember

    group = StudentGroup.objects.create(teacher=teacher, name="TG linked", telegram_chat_id=-1001, telegram_chat_title="9-A")
    ClassroomTelegramMember.objects.create(group=group, telegram_user_id=55)
    client = _client(admin)
    row = client.get(f"{BASE}/groups/{group.pk}/").data
    assert row["actions"] == ["unlink_telegram"]
    assert client.post(f"{BASE}/groups/{group.pk}/actions/explode/", {"reason": "Reason long enough"}, format="json").status_code == 404
    done = client.post(f"{BASE}/groups/{group.pk}/actions/unlink_telegram/", {"reason": "Chat moved elsewhere"}, format="json")
    assert done.status_code == 200 and done.data["outcome"]["presence_rows_removed"] == 1
    group.refresh_from_db()
    assert group.telegram_chat_id is None
    assert AdministrativeAuditEvent.objects.filter(action="resource.unlink_telegram", subject_id=group.pk).exists()
    again = client.post(f"{BASE}/groups/{group.pk}/actions/unlink_telegram/", {"reason": "Chat moved elsewhere"}, format="json")
    assert again.status_code == 409
    assert _client(teacher).post(f"{BASE}/groups/{group.pk}/actions/unlink_telegram/", {"reason": "x" * 12}, format="json").status_code == 403


def test_attempts_with_results_are_retained_and_point_to_voiding(admin, teacher, student):
    from apps.tests.services import SubmitAttemptService

    test = Test.objects.create(title="Attempted", course=_get_or_create_mock_course(teacher), created_by=teacher,
                               status="published")
    attempt = TestAttempt.objects.create(test=test, student=student)
    SubmitAttemptService.execute(attempt.pk, student)
    plan = _client(admin).get(f"{BASE}/attempts/{attempt.pk}/delete/").data
    assert plan["eligible"] is False and "history" in plan["retention"]
    assert "void_attempt" in plan["remedies"]
    assert Result.objects.filter(attempt=attempt).exists()


def test_reviewed_result_removal_preserves_answers_and_reverses_linked_rewards(admin, teacher, student):
    from apps.accounts.gamification import award_educational_xp
    from apps.tests.models import ReviewCard, StudentAnswer
    from apps.tests.services import SubmitAttemptService

    case = Test.objects.create(title="Graded fixture", course=_get_or_create_mock_course(teacher), created_by=teacher)
    question = Question.objects.create(test=case, text="Answer to preserve")
    attempt = TestAttempt.objects.create(test=case, student=student)
    answer = StudentAnswer.objects.create(attempt=attempt, question=question, text_answer="Synthetic")
    SubmitAttemptService.execute(attempt.pk, student)
    result = Result.objects.get(attempt=attempt)
    card, _ = ReviewCard.objects.get_or_create(
        student=student, question=question, defaults={"subject": case.subject, "due_at": timezone.now()},
    )
    StudentAnswer.objects.filter(pk=answer.pk).update(is_correct=False)
    before = student.profile.xp_points
    award_educational_xp(student, "test_completed", f"attempt_{attempt.pk}", xp_amount=15)
    client = _client(admin)
    review = client.get(f"{BASE}/results/{result.pk}/delete/?exam_records=1").data
    assert review["eligible"]
    assert _delete(client, "results", result.pk, exam_records=True).status_code == 409
    assert _delete(client, "results", result.pk, exam_records=True, review_token=review["review_token"]).status_code == 200
    assert not Result.all_objects.filter(pk=result.pk).exists()
    assert StudentAnswer.objects.filter(pk=answer.pk).exists()
    assert not ReviewCard.objects.filter(pk=card.pk).exists()
    attempt.refresh_from_db()
    assert attempt.voided_at
    student.profile.refresh_from_db()
    assert student.profile.xp_points == before
    assert AdministrativeAuditEvent.objects.filter(action="resource.permanent_delete", subject_id=result.pk).exists()


def test_test_removal_requires_exact_review_and_preserves_other_tests(admin, teacher, student):
    from apps.tests.services import SubmitAttemptService

    course = _get_or_create_mock_course(teacher)
    case = Test.objects.create(title="Removed fixture", course=course, created_by=teacher)
    other = Test.objects.create(title="Retained fixture", course=course, created_by=teacher)
    attempt = TestAttempt.objects.create(test=case, student=student)
    SubmitAttemptService.execute(attempt.pk, student)
    # The exercise uses the finish workflow, then returns to an unpublished state.
    Test.objects.filter(pk=case.pk).update(status=Test.Status.DRAFT)
    client = _client(admin)
    url = f"{BASE}/tests/{case.pk}/delete/?exam_records=1"
    plan = client.get(url).data
    assert plan["eligible"]
    Question.objects.create(test=case, text="Added after review")
    declined = _delete(client, "tests", case.pk, exam_records=True, review_token=plan["review_token"])
    assert declined.status_code == 409
    assert declined.data["code"] == "review_changed"
    fresh = client.get(url).data
    assert any(row["model"] == "results.result" and row["count"] == 1 for row in fresh["dependencies"])
    assert _delete(client, "tests", case.pk, exam_records=True, review_token=fresh["review_token"]).status_code == 200
    assert not TestAttempt.objects.filter(pk=attempt.pk).exists()
    assert not Result.all_objects.filter(attempt_id=attempt.pk).exists()
    assert Test.objects.filter(pk=other.pk).exists()
    assert User.objects.filter(pk=student.pk).exists()


def test_platform_role_does_not_grant_cascading_assessment_deletion(admin, teacher, student):
    from apps.tests.services import SubmitAttemptService

    operator = User.objects.create_user(email="operator-no-superuser@example.test", password=PASSWORD, role="admin")
    exam = Test.objects.create(title="Protected results", course=_get_or_create_mock_course(teacher))
    attempt = TestAttempt.objects.create(student=student, test=exam)
    SubmitAttemptService.execute(attempt.pk, student)
    result = Result.objects.get(attempt=attempt)
    token = _client(admin).get(f"{BASE}/results/{result.pk}/delete/?exam_records=1").data["review_token"]
    rejected = _delete(_client(operator), "results", result.pk, exam_records=True, review_token=token)
    assert rejected.status_code == 403
    assert Result.objects.filter(pk=result.pk).exists()


def test_create_and_remove_group_through_resource_center(admin, teacher, student):
    client = _client(admin)
    created = client.post(f"{BASE}/groups/", {
        "reason": "Creating a disposable classroom fixture",
        "fields": {"name": "Created by owner", "teacher_id": teacher.pk},
    }, format="json")
    assert created.status_code == 201
    group = StudentGroup.objects.get(pk=created.data["id"])
    group.students.add(student)
    assert _delete(client, "groups", group.pk).status_code == 200
    assert User.objects.filter(pk=student.pk).exists()


def test_bulk_results_revalidate_all_records_before_committing(admin, teacher, student):
    from apps.tests.services import SubmitAttemptService

    course = _get_or_create_mock_course(teacher)
    ids = []
    for name in ("One fixture", "Two fixture"):
        exam = Test.objects.create(title=name, course=course)
        attempt = TestAttempt.objects.create(student=student, test=exam)
        SubmitAttemptService.execute(attempt.pk, student)
        ids.append(Result.objects.get(attempt=attempt).pk)
    client = _client(admin)
    review = client.post(f"{BASE}/results/bulk-review/", {"ids": ids, "exam_records": True}, format="json").json()
    assert review["eligible"] == ids
    data = {
        "ids": ids, "exam_records": True, "review_tokens": review["review_tokens"],
        "confirmation": review["confirmation"], "reason": "Removing two synthetic results", "password": PASSWORD,
    }
    stale = {"review_tokens": {**data["review_tokens"], str(ids[-1]): "forged"}}
    assert client.post(f"{BASE}/results/bulk-delete/", {**data, **stale}, format="json").status_code == 409
    assert Result.all_objects.filter(pk__in=ids).count() == 2
    assert client.post(f"{BASE}/results/bulk-delete/", data, format="json").status_code == 200
    assert not Result.all_objects.filter(pk__in=ids).exists()


def test_assigned_exam_removal_requires_selected_assignments(admin, teacher, student):
    from apps.courses.models import HomeworkSubmission
    from apps.tests.services import SubmitAttemptService

    group = StudentGroup.objects.create(teacher=teacher, name="Test classroom")
    group.students.add(student)
    exam = Test.objects.create(title="Assigned fixture", course=_get_or_create_mock_course(teacher), assigned_group=group,
                               status=Test.Status.DRAFT)
    homework = Homework.objects.create(group=group, test=exam, created_by=teacher, title=exam.title, due_date=timezone.now())
    attempt = TestAttempt.objects.create(test=exam, student=student, classroom_group=group, classroom_assignment=homework)
    SubmitAttemptService.execute(attempt.pk, student)
    HomeworkSubmission.objects.create(
        homework=homework, student=student, test_attempt=attempt, result=Result.objects.get(attempt=attempt),
    )
    client = _client(admin)
    url = f"{BASE}/tests/{exam.pk}/delete/?exam_records=1"
    assert not client.get(url).data["eligible"]
    plan = client.get(f"{url}&remove_assignments=1").data
    assert plan["eligible"], plan
    assert any(record["model"] == "courses.homeworksubmission" and record["category"] == "selected"
               for record in plan["dependencies"])
    assert _delete(client, "tests", exam.pk, exam_records=True, remove_assignments=True,
                   review_token=plan["review_token"]).status_code == 200
    assert not TestAttempt.objects.filter(pk=attempt.pk).exists()
    assert not Homework.objects.filter(pk=homework.pk).exists()
    assert group.students.filter(pk=student.pk).exists()


def test_group_exam_removal_requires_explicit_termination(admin, teacher, student):
    from apps.tests.models import StudentAnswer

    group = StudentGroup.objects.create(teacher=teacher, name="Scoped classroom")
    group.students.add(student)
    exam = Test.objects.create(title="Shared fixture", course=_get_or_create_mock_course(teacher), assigned_group=group)
    question = Question.objects.create(test=exam, text="Shared question")
    own = TestAttempt.objects.create(test=exam, student=student, classroom_group=group)
    answer = StudentAnswer.objects.create(attempt=own, question=question, text_answer="Saved work")
    other = TestAttempt.objects.create(test=exam, student=teacher, is_preview=True)
    client = _client(admin)
    url = f"{BASE}/groups/{group.pk}/delete/?exam_records=1&remove_assignments=1"
    assert not client.get(url).data["eligible"]
    assert _delete(client, "groups", group.pk).status_code == 409
    terminated = client.post(f"{BASE}/attempts/{own.pk}/actions/terminate_attempt/", {
        "reason": "Explicit synthetic exam termination", "confirmation": f"TERMINATE ATTEMPT {own.pk}", "password": PASSWORD,
    }, format="json")
    assert terminated.status_code == 200, terminated.data
    own.refresh_from_db()
    assert own.status == TestAttempt.Status.CANCELLED and own.voided_at
    assert StudentAnswer.objects.filter(pk=answer.pk).exists()
    plan = client.get(url).data
    assert plan["eligible"], plan
    assert _delete(client, "groups", group.pk, exam_records=True, remove_assignments=True,
                   review_token=plan["review_token"]).status_code == 200
    assert not TestAttempt.objects.filter(pk=own.pk).exists()
    assert TestAttempt.objects.filter(pk=other.pk).exists()
    assert User.objects.filter(pk=student.pk).exists()
    assert Test.objects.filter(pk=exam.pk, assigned_group=None).exists()


def test_bulk_reviewed_classroom_deletion_keeps_tests_and_accounts(admin, teacher, student):
    client = _client(admin)
    group_ids, test_ids, homework_ids = [], [], []
    course = _get_or_create_mock_course(teacher)
    for index in range(2):
        group = StudentGroup.objects.create(teacher=teacher, name=f"Bulk classroom {index}")
        group.students.add(student)
        test = Test.objects.create(title=f"Bulk fixture {index}", course=course, assigned_group=group)
        homework = Homework.objects.create(group=group, test=test, created_by=teacher, title=test.title, due_date=timezone.now())
        group_ids.append(group.pk)
        test_ids.append(test.pk)
        homework_ids.append(homework.pk)
    data = {"ids": group_ids, "exam_records": True, "remove_assignments": True}
    review = client.post(f"{BASE}/groups/bulk-review/", data, format="json").data
    assert review["eligible"] == group_ids
    payload = {**data, "confirmation": review["confirmation"], "review_tokens": review["review_tokens"],
               "reason": "Reviewed two synthetic classrooms", "password": PASSWORD}
    stale = {**payload, "review_tokens": {**payload["review_tokens"], group_ids[-1]: "expired"}}
    assert client.post(f"{BASE}/groups/bulk-delete/", stale, format="json").status_code == 409
    assert StudentGroup.objects.filter(pk__in=group_ids).count() == 2
    assert Homework.objects.filter(pk__in=homework_ids).count() == 2
    response = client.post(f"{BASE}/groups/bulk-delete/", payload, format="json")
    assert response.status_code == 200, response.data
    assert Test.objects.filter(pk__in=test_ids, assigned_group=None).count() == 2
    assert not StudentGroup.objects.filter(pk__in=group_ids).exists()
    assert not Homework.objects.filter(pk__in=homework_ids).exists()
    assert User.objects.filter(pk=student.pk).exists()


def test_revoked_certificate_cannot_be_verified_or_generated_again(admin, teacher, student):
    from apps.certificates.services.generation import generate_certificate
    from apps.results.models import Certificate
    from apps.tests.services import SubmitAttemptService

    exam = Test.objects.create(title="Certificate fixture", course=_get_or_create_mock_course(teacher))
    attempt = TestAttempt.objects.create(test=exam, student=student)
    SubmitAttemptService.execute(attempt.pk, student)
    result = Result.objects.get(attempt=attempt)
    certificate, _ = Certificate.objects.get_or_create(
        result=result, defaults={"student": student, "test": exam, "course": exam.course},
    )
    client = _client(admin)
    assert _delete(client, "certificates", certificate.pk).status_code == 409
    revoked = client.post(f"{BASE}/certificates/{certificate.pk}/actions/revoke_certificate/", {
        "reason": "Revoking a synthetic certificate", "confirmation": f"REVOKE CERTIFICATE {certificate.pk}", "password": PASSWORD,
    }, format="json")
    assert revoked.status_code == 200, revoked.data
    verify = APIClient().get(f"/api/certificates/verify/{certificate.certificate_number}/")
    assert verify.status_code == 422 and not verify.data["valid"]
    assert verify.data["status"] == "revoked"
    assert _delete(client, "certificates", certificate.pk).status_code == 200
    assert generate_certificate(result) == (None, False)
    result.refresh_from_db()
    assert result.certificate_withheld


def test_manual_result_keeps_provenance_without_creating_an_attempt(admin, teacher, student):
    from apps.results.models import ManualAssessmentResult

    exam = Test.objects.create(title="External assessment", course=_get_or_create_mock_course(teacher))
    client = _client(admin)
    payload = {
        "fields": {
            "student_id": student.pk, "test_id": exam.pk, "assessed_on": timezone.localdate().isoformat(),
            "source": "External school grade sheet", "score": "8.25", "max_score": "10.00",
            "criteria": "Reading | 8.25 | 10",
        },
        "reason": "Recording the external grade sheet",
    }
    operator = User.objects.create_user(email="ordinary-admin@example.test", role="admin")
    assert _client(operator).post(f"{BASE}/manual_results/", payload, format="json").status_code == 403
    created = client.post(f"{BASE}/manual_results/", payload, format="json")
    assert created.status_code == 201, created.data
    pk = created.data["id"]
    record = ManualAssessmentResult.objects.get(pk=pk)
    assert record.recorded_by == admin and record.assessment_label == exam.title
    assert record.criteria == [{"criterion": "Reading", "score": "8.25", "max_score": "10.00"}]
    assert not TestAttempt.objects.filter(test=exam).exists()
    assert not Result.objects.filter(test=exam).exists()
    rejected = client.patch(f"{BASE}/manual_results/{pk}/", {
        "fields": {"max_score": "5.00"}, "reason": "Applying a synthetic correction",
    }, format="json")
    assert rejected.status_code == 400
    change = client.patch(f"{BASE}/manual_results/{pk}/", {
        "fields": {"score": "8.50"}, "reason": "Applying the verified correction",
    }, format="json")
    assert change.status_code == 200, change.data
    assert client.get(f"{BASE}/manual_results/{pk}/").data["audit"][0]["action"] == "resource.edit"
    assert _delete(client, "manual_results", pk).status_code == 200
    assert User.objects.filter(pk=student.pk).exists()


def test_owner_creates_edits_and_deletes_center_branch_course_and_lessons(admin, teacher, student):
    client = _client(admin)
    reason = "Testing the reviewed lifecycle of disposable academic resources"

    def create(resource, fields, status=201):
        response = client.post(f"{BASE}/{resource}/", {"reason": reason, "fields": fields}, format="json")
        assert response.status_code == status, response.data
        return response.data.get("id")

    assert create("centers", {"name": "Wrong role", "owner_id": student.pk}, 400) is None
    center = create("centers", {"name": "Lifecycle center", "owner_id": admin.pk, "student_seat_limit": 15})
    branch = create("branches", {"name": "Lifecycle branch", "center_id": center})
    course = create("courses", {"title": "Lifecycle course", "teacher_id": teacher.pk, "description": "Fixture course"})
    module = create("modules", {"title": "Lifecycle module", "course_id": course})
    lesson = create("lessons", {"title": "Lifecycle lesson", "module_id": module, "position": 3})
    assert create("lessons", {"title": "Invalid lesson", "module_id": 2**80}, 400) is None

    for resource, record, field in [
        ("centers", center, "name"), ("branches", branch, "name"), ("courses", course, "title"),
        ("modules", module, "title"), ("lessons", lesson, "title"),
    ]:
        updated = client.patch(f"{BASE}/{resource}/{record}/", {
            "reason": reason, "fields": {field: f"Updated {resource}"},
        }, format="json")
        assert updated.status_code == 200, updated.data
        assert updated.data["title"] == f"Updated {resource}"
        details = client.get(f"{BASE}/{resource}/{record}/").data
        assert {event["action"].rsplit(".", 1)[-1] for event in details["audit"]} >= {"create", "edit"}

    for resource, record in [("lessons", lesson), ("modules", module), ("courses", course),
                             ("branches", branch), ("centers", center)]:
        removed = _delete(client, resource, record)
        assert removed.status_code == 200, removed.data
        assert client.get(f"{BASE}/{resource}/{record}/").status_code == 404
    assert User.objects.filter(pk__in=(teacher.pk, admin.pk, student.pk)).count() == 3


def test_owner_manages_draft_attendance_without_changing_closed_or_unrelated_records(admin, teacher, student):
    from apps.attendance.models import AttendanceRecord, AttendanceSession

    group = StudentGroup.objects.create(teacher=teacher, name="Disposable attendance group")
    group.students.add(student)
    client = _client(admin)
    url = f"{BASE}/attendance_sessions/"
    reason = "Verify the owner attendance lifecycle with disposable data"
    payload = {"reason": reason, "fields": {"group_id": group.pk, "lesson_date": "2026-10-01", "title": "Trial attendance"}}
    assert _client(teacher).post(url, payload, format="json").status_code == 403
    created = client.post(url, payload, format="json")
    assert created.status_code == 201, created.data
    session = AttendanceSession.objects.get(pk=created.data["id"])
    assert session.teacher == teacher and session.created_by == admin
    assert not session.records.exists()
    assert client.post(url, payload, format="json").status_code == 409

    closed = AttendanceSession.objects.create(group=group, teacher=teacher, lesson_date="2026-10-03", status="finalized")
    record = AttendanceRecord.objects.create(session=closed, student=student, status="present")
    assert client.patch(f"{url}{closed.pk}/", {"reason": reason, "fields": {"title": "Invalid edit"}}, format="json").status_code == 409
    assert _delete(client, "attendance_sessions", closed.pk).status_code == 409
    payload = {"reason": reason, "fields": {"title": "Renamed attendance", "lesson_date": "2026-10-02"}}
    updated = client.patch(f"{url}{session.pk}/", payload, format="json")
    assert updated.status_code == 200, updated.data
    assert updated.data["title"] == "Renamed attendance"
    assert {event["action"] for event in client.get(f"{url}{session.pk}/").data["audit"]} >= {"resource.create", "resource.edit"}
    plan = client.get(f"{url}{session.pk}/delete/").data
    assert plan["eligible"] is True
    assert _delete(client, "attendance_sessions", session.pk).status_code == 200
    assert not AttendanceSession.objects.filter(pk=session.pk).exists()
    assert group.students.filter(pk=student.pk).exists()
    assert AttendanceRecord.objects.filter(pk=record.pk).exists()


def test_cancel_conversion_stops_worker_checkpoint_before_reviewed_deletion(admin, teacher, student):
    from uuid import uuid4

    from apps.tests.models import ConversionJob, ConversionSource
    from apps.tests.tasks import _claim, _complete

    job = ConversionJob.objects.create(
        owner=teacher, request_key=uuid4(), subject="biology", mode="quick", total_sources=1,
    )
    source = ConversionSource.objects.create(job=job, position=0, filename="synthetic.txt", content=b"sample", size=6)
    claimed = _claim(job.pk)
    assert claimed is not None
    client = _client(admin)
    resource = "conversion_jobs"
    assert _delete(client, resource, job.pk).status_code == 409
    action = f"{BASE}/{resource}/{job.pk}/actions/cancel_conversion/"
    data = {"reason": "Cancelling a disposable conversion", "confirmation": f"CANCEL CONVERSION {job.pk}", "password": PASSWORD}
    assert _client(student).post(action, data, format="json").status_code == 403
    assert client.post(action, {**data, "password": "incorrect"}, format="json").status_code == 403
    assert client.post(action, data, format="json").status_code == 200
    _complete(claimed, source=source, extraction={"questions_count": 1})
    job.refresh_from_db()
    source.refresh_from_db()
    assert job.status == ConversionJob.Status.CANCELLED and job.run_id is None and source.extraction == {}
    assert _delete(client, resource, job.pk).status_code == 200
    assert not ConversionSource.objects.filter(pk=source.pk).exists()
    assert User.objects.filter(pk=teacher.pk).exists()
