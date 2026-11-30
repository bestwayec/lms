from uuid import uuid4

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, TeacherProfile, User
from apps.accounts.services.session_tokens import SessionRefreshToken
from apps.arena.models import Tournament
from apps.courses.invitation_service import create_group_invitation
from apps.courses.models import Course, GroupEnrollment, GroupMembershipHistory, StudentGroup
from apps.notifications.models import TelegramAuthToken
from apps.organizations.models import LearningCenter
from apps.payments.models import EntitlementAuditLog, PaymentHistory, SubscriptionPlan, UserSubscription
from apps.tests.models import Question, Test, TestAttempt

pytestmark = pytest.mark.django_db


@pytest.fixture
def owner():
    return User.objects.create_superuser(email="owner@example.test", password="Fixture-password-1")


@pytest.fixture
def teacher():
    return User.objects.create_user(email="teacher@example.test", role="teacher", password="Fixture-password-1")


@pytest.fixture
def student():
    return User.objects.create_user(email="student@example.test", role="student", password="Fixture-password-1")


@pytest.fixture
def assessment(teacher):
    course = Course.objects.create(title="Sample Course", slug="sample-course", teacher=teacher)
    test = Test.objects.create(title="Sample Assessment", course=course, status="archived", created_by=teacher)
    Question.objects.create(test=test, text="Sample question")
    return test


def test_permanent_deletion_requires_confirmation_reauthentication_and_reason(owner, teacher, assessment):
    cache.clear()
    client = APIClient()
    resource = f"/api/v1/panel/tests/{assessment.pk}/"
    path = resource + "permanent-delete/"
    payload = {"confirmation": f"DELETE {assessment.pk}", "reason": "Remove unused fixture", "password": "Fixture-password-1"}
    client.force_authenticate(teacher)
    assert client.get(path).status_code == 403
    assert client.post(path, payload).status_code == 403
    assert client.delete(resource).status_code == 409
    client.force_authenticate(owner)
    assert client.get(path).json()["impact"] == {
        "questions_count": 1, "attempts_count": 0, "results_count": 0, "assignments_count": 0,
    }
    for invalid, status in (({"reason": "short"}, 400), ({"confirmation": "DELETE"}, 400), ({"password": "wrong"}, 403)):
        assert client.post(path, {**payload, **invalid}).status_code == status
    assert Test.objects.filter(pk=assessment.pk).exists()
    assert not AdministrativeAuditEvent.objects.exists()
    assert client.post(path, payload).status_code == 204
    assert not Test.objects.filter(pk=assessment.pk).exists()
    event = AdministrativeAuditEvent.objects.get(action="test.permanent_delete", subject_id=assessment.pk)
    assert event.actor_id == owner.pk and event.reason == payload["reason"]
    assert event.details["questions_count"] == 1
    with pytest.raises(ValueError, match="append-only"):
        AdministrativeAuditEvent.objects.filter(pk=event.pk).update(reason="altered")


def test_deletion_retains_tournament_and_academic_history(owner, student, assessment):
    cache.clear()
    client = APIClient()
    client.force_authenticate(owner)
    path = f"/api/v1/panel/tests/{assessment.pk}/permanent-delete/"
    tournament = Tournament.objects.create(title="Event", test=assessment, scheduled_at=timezone.now())
    assert client.get(path).json()["eligible"] is False
    tournament.delete()
    attempt = TestAttempt.objects.create(test=assessment, student=student, status="completed")
    assert client.get(path).json()["impact"]["attempts_count"] == 1
    response = client.post(path, {"confirmation": f"DELETE {assessment.pk}", "reason": "Review withdrawal request", "password": "Fixture-password-1"})
    assert response.status_code == 409
    assert TestAttempt.objects.filter(pk=attempt.pk).exists()
    assert not AdministrativeAuditEvent.objects.exists()


def test_blocking_revokes_old_web_mini_app_and_refresh_credentials(owner, teacher, assessment):
    old_refresh = SessionRefreshToken.for_user(teacher)
    old_access = str(old_refresh.access_token)
    old_session = APIClient()
    old_session.force_login(teacher)
    admin = APIClient()
    admin.force_authenticate(owner)
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")
    profile = "/api/auth/me/"
    assert client.get(profile).status_code == 200
    path = f"/api/v1/panel/users/{teacher.pk}/block/"
    assert admin.post(path, {"active": False}, format="json").status_code == 200
    assert admin.post(path, {"active": False}, format="json").status_code == 200
    assert client.get(profile).status_code == 401
    assert client.post(f"/tma/api/tests/{assessment.pk}/start/").status_code == 401
    assert admin.post(path, {"active": True}, format="json").status_code == 200
    assert client.get(profile).status_code == 401
    assert old_session.get(profile).status_code == 401
    assert client.post("/api/auth/token/refresh/", {"refresh": str(old_refresh)}).status_code == 401
    teacher.refresh_from_db()
    new_access = str(SessionRefreshToken.for_user(teacher).access_token)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {new_access}")
    assert client.get(profile).status_code == 200
    assert AdministrativeAuditEvent.objects.filter(subject_id=teacher.pk, action="account.blocked").count() == 1


def test_platform_admin_cannot_block_owner_or_promote_another_platform_admin(owner, teacher):
    admin = User.objects.create_user(email="admin@example.test", role="admin", password="Fixture-password-1")
    client = APIClient()
    client.force_authenticate(admin)
    assert client.post(f"/api/v1/panel/users/{owner.pk}/block/").status_code == 403
    assert client.post(f"/api/v1/panel/users/{teacher.pk}/role/", {"role": "admin"}).status_code == 403
    client.force_authenticate(owner)
    assert client.post(f"/api/v1/panel/users/{owner.pk}/block/").status_code == 400
    assert client.post(f"/api/v1/panel/users/{owner.pk}/role/", {"role": "student"}).status_code == 400
    owner.refresh_from_db()
    assert owner.is_active and owner.is_superuser


def test_teacher_account_removal_retains_classroom_and_unrelated_students(owner, teacher, student, assessment):
    cache.clear()
    group = StudentGroup.objects.create(name="Retained Classroom", teacher=teacher)
    group.students.add(student)
    teacher.is_active = False
    teacher.save(update_fields=["is_active"])
    client = APIClient()
    client.force_authenticate(owner)
    path = f"/api/v1/panel/users/{teacher.pk}/permanent-delete/"
    preview = client.get(path).json()
    assert not preview["eligible"] and preview["code"] == "retained_history"
    assert preview["impact"] == {"groups": 1, "tests": 1, "assignments": 0, "students": 1}
    response = client.post(path, {"confirmation": f"DELETE ACCOUNT {teacher.pk}", "reason": "Review deletion fixture", "password": "Fixture-password-1"})
    assert response.status_code == 409
    assert group.students.filter(pk=student.pk).exists()
    assert Test.objects.filter(pk=assessment.pk).exists()


def test_unused_inactive_teacher_account_can_be_deleted_with_audit(owner, teacher, student):
    cache.clear()
    client = APIClient()
    client.force_authenticate(owner)
    path = f"/api/v1/panel/users/{teacher.pk}/permanent-delete/"
    payload = {"confirmation": f"DELETE ACCOUNT {teacher.pk}", "reason": "Unused synthetic account", "password": "Fixture-password-1"}
    assert client.get(path).json()["code"] == "account_active"
    assert client.post(path, payload).status_code == 409
    assert client.post(f"/api/v1/panel/users/{teacher.pk}/block/", {"active": False}, format="json").status_code == 200
    assert client.get(path).json()["eligible"] is True
    assert client.post(path, {**payload, "password": "wrong"}).status_code == 403
    assert client.post(path, payload).status_code == 204
    assert not User.objects.filter(pk=teacher.pk).exists()
    assert User.objects.filter(pk=student.pk).exists()
    assert AdministrativeAuditEvent.objects.filter(subject_id=teacher.pk, action="account.permanent_delete").exists()


def test_modern_invites_share_preview_and_join_policy(teacher, student):
    group = StudentGroup.objects.create(name="Sample Classroom", description="Private course notes", teacher=teacher)
    invitation = create_group_invitation(teacher, group.pk, target_student=student)
    preview = f"/api/v1/groups/join/{invitation.token}/"
    guest = APIClient()
    assert guest.get(preview).json() == {"requires_login": True}
    assert guest.post(preview).status_code == 401
    guest.force_authenticate(teacher)
    assert guest.get(preview).status_code == 404
    client = APIClient()
    client.force_authenticate(student)
    data = client.get(preview).json()
    assert data["id"] == group.pk and not data["description"] and "invite_code" not in data
    assert client.post(preview).json()["status"] == "SUCCESS"
    assert group.students.filter(pk=student.pk).count() == 1


def test_short_code_duplicate_requests_create_one_membership(teacher, student):
    group = StudentGroup.objects.create(name="Sample Code Classroom", teacher=teacher)
    invitation = create_group_invitation(teacher, group.pk, max_uses=10)
    client = APIClient()
    client.force_authenticate(student)
    path = f"/api/v1/groups/join/{invitation.code.lower()}/"
    assert client.post(path).json()["status"] == "SUCCESS"
    assert client.post(path).json()["status"] == "ALREADY_MEMBER"
    invitation.refresh_from_db()
    assert invitation.uses_count == 1
    assert GroupMembershipHistory.objects.filter(group=group, student=student).count() == 1


def test_incomplete_or_ambiguous_codes_never_select_an_invitation(teacher, student):
    group_one = StudentGroup.objects.create(name="First Classroom", teacher=teacher)
    group_two = StudentGroup.objects.create(name="Second Classroom", teacher=teacher)
    invitation = create_group_invitation(teacher, group_one.pk, code="SAMPLE")
    create_group_invitation(teacher, group_two.pk, code="sample")
    client = APIClient()
    client.force_authenticate(student)
    assert client.get("/api/v1/groups/join/%23/").status_code == 404
    assert client.post("/api/v1/groups/join/SAMPLE/").status_code == 400
    assert not student.student_groups.exists()
    assert client.post(f"/api/v1/groups/join/{invitation.token}/").json()["group_id"] == group_one.pk


def test_admin_transfers_membership_without_moving_academic_history(owner, teacher, student, assessment):
    from apps.courses.group_service import add_student_to_group

    original = StudentGroup.objects.create(name="Original Classroom", teacher=teacher)
    destination = StudentGroup.objects.create(name="New Classroom", teacher=teacher)
    outside_center = LearningCenter.objects.create(name="Other Center", slug="other-center", owner=owner)
    outside_teacher = User.objects.create_user(email="other@example.test", role="teacher", learning_center=outside_center)
    outside = StudentGroup.objects.create(name="Outside Classroom", teacher=outside_teacher)
    add_student_to_group(original, student)
    attempt = TestAttempt.objects.create(test=assessment, student=student, classroom_group=original, status="completed")
    client = APIClient()
    path = f"/api/v1/panel/users/{student.pk}/transfer-classroom/"
    payload = {"source_id": original.pk, "destination_id": destination.pk, "reason": "Fixture classroom change"}
    client.force_authenticate(teacher)
    assert client.post(path, payload, format="json").status_code == 403
    client.force_authenticate(owner)
    assert client.post(path, {**payload, "destination_id": outside.pk}, format="json").status_code == 409
    assert original.students.filter(pk=student.pk).exists()
    assert client.post(path, payload, format="json").status_code == 204
    assert not original.students.filter(pk=student.pk).exists()
    assert destination.students.filter(pk=student.pk).exists()
    assert TestAttempt.objects.get(pk=attempt.pk).classroom_group_id == original.pk
    assert AdministrativeAuditEvent.objects.filter(subject_id=student.pk, action="account.classroom_transferred").count() == 1


def test_telegram_disconnect_revokes_sessions_and_requires_an_alternate_login(owner, student):
    student.telegram_chat_id = 123456789
    student.telegram_identity_verified_at = timezone.now()
    student.set_unusable_password()
    student.save()
    pending_token = TelegramAuthToken.objects.create(token="fixture-login", user=student, is_verified=True)
    old_access = str(SessionRefreshToken.for_user(student).access_token)
    admin = APIClient()
    admin.force_authenticate(owner)
    path = f"/api/v1/panel/users/{student.pk}/disconnect-telegram/"
    assert admin.post(path, {"reason": "User requested disconnect"}).status_code == 409
    student.set_password("Fixture-password-1")
    student.save(update_fields=["password"])
    response = admin.post(path, {"reason": "User requested disconnect"})
    assert response.status_code == 200 and response.json()["telegram_status"] == "unlinked"
    pending_token.refresh_from_db()
    assert pending_token.consumed_at
    existing_client = APIClient()
    existing_client.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")
    assert existing_client.get("/api/auth/me/").status_code == 401


def test_subscription_grant_and_revocation_preserve_history_and_deduplicate(owner, student):
    SubscriptionPlan.objects.update_or_create(plan_type="premium", defaults={"name": "Premium", "is_active": True})
    client = APIClient()
    client.force_authenticate(owner)
    path = f"/api/v1/panel/users/{student.pk}/"
    payload = {"plan_type": "premium", "days": 45, "reason": "Fixture grant", "request_id": str(uuid4())}
    assert client.post(path + "grant-subscription/", payload).status_code == 200
    original = UserSubscription.objects.get(user=student).expires_at
    assert client.post(path + "grant-subscription/", payload).status_code == 200
    assert UserSubscription.objects.get(user=student).expires_at == original
    assert client.post(path + "grant-subscription/", {**payload, "days": 90}).status_code == 409
    for _ in range(2):
        assert client.post(path + "subscription/", {"reason": "Fixture grant removed"}).status_code == 200
    history = client.get(path + "subscription/").json()["history"]
    assert [item["action"] for item in history] == ["revoke_subscription", "activate_subscription"]
    assert not UserSubscription.objects.get(user=student).is_active


def test_subscription_history_lists_only_verified_platform_payments(owner, student):
    plan, _ = SubscriptionPlan.objects.update_or_create(plan_type="pro", defaults={"name": "PRO", "is_active": True})
    for status in (PaymentHistory.PaymentStatus.COMPLETED, PaymentHistory.PaymentStatus.PENDING):
        PaymentHistory.objects.create(user=student, plan=plan, amount=15, payment_method="fixture", status=status)
    client = APIClient()
    client.force_authenticate(owner)
    committed = client.get(f"/api/v1/panel/users/{student.pk}/subscription/").json()["verified_payments"]
    assert len(committed) == 1 and committed[0]["status"] == PaymentHistory.PaymentStatus.COMPLETED


def test_admin_teacher_license_allocation_is_audited_and_idempotent(owner, teacher):
    profile, _ = TeacherProfile.objects.get_or_create(teacher=teacher)
    before = profile.pro_quota_balance
    client = APIClient()
    path = f"/api/v1/panel/teachers/{teacher.pk}/allocate-quota/"
    payload = {"quota_type": "pro", "amount": 8, "reason": "Fixture license allocation", "request_id": str(uuid4())}
    client.force_authenticate(teacher)
    assert client.post(path, payload).status_code == 403
    client.force_authenticate(owner)
    for _ in range(2):
        assert client.post(path, payload).json()["pro_quota_balance"] == before + 8
    assert client.post(path, {**payload, "amount": 10}).status_code == 409
    assert AdministrativeAuditEvent.objects.filter(action="account.teacher_quota_allocated", subject_id=teacher.pk).count() == 1


def test_teacher_tuition_payment_and_subscription_use_separate_idempotent_actions(teacher, student):
    SubscriptionPlan.objects.update_or_create(plan_type="pro", defaults={"name": "PRO", "is_active": True})
    profile, _ = TeacherProfile.objects.get_or_create(teacher=teacher)
    profile.pro_quota_balance = 2
    profile.save(update_fields=["pro_quota_balance"])
    group = StudentGroup.objects.create(name="Sample Finance Classroom", teacher=teacher)
    group.students.add(student)
    enrollment = GroupEnrollment.objects.create(group=group, student=student)
    client = APIClient()
    client.force_authenticate(teacher)
    base = f"/api/v1/courses/groups/{group.pk}/"
    payment = {"student_id": student.pk, "request_id": str(uuid4()), "extend_days": 30}
    first = client.post(base + "record-payment/", payment)
    assert first.status_code == 200
    assert client.post(base + "record-payment/", payment).json()["next_payment_due"] == first.json()["next_payment_due"]
    assert not UserSubscription.objects.filter(user=student).exists()
    license_path = base + f"students/{student.pk}/activate-quota/"
    grant = {"plan_type": "pro", "request_id": str(uuid4())}
    for _ in range(2):
        assert client.post(license_path, grant).status_code == 200
    profile.refresh_from_db()
    enrollment.refresh_from_db()
    assert profile.pro_quota_balance == 1
    assert enrollment.next_payment_due.isoformat() == first.json()["next_payment_due"]
    assert EntitlementAuditLog.objects.filter(student=student, action="activate_subscription").count() == 1
