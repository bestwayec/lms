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
from apps.payments.models import EntitlementAuditLog, SubscriptionPlan, UserSubscription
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
