import json

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent
from apps.courses.models import GroupMembershipHistory, StudentGroup
from apps.payments.models import EntitlementAuditLog, SubscriptionPlan, TeacherSponsorship, UserSubscription

pytestmark = pytest.mark.django_db
User = get_user_model()


def _ensure_plans():
    pro, _ = SubscriptionPlan.objects.get_or_create(
        plan_type="pro",
        defaults={"name": "PRO", "price": 27000, "duration_days": 30, "is_active": True},
    )
    return pro


def test_teacher_can_grant_and_revoke_subscription_for_own_group_student():
    _ensure_plans()
    teacher = User.objects.create_user(email="p3_t1@example.com", password="p", role="teacher")
    other_teacher = User.objects.create_user(email="p3_t2@example.com", password="p", role="teacher")
    student = User.objects.create_user(email="p3_s1@example.com", password="p", role="student")
    outsider = User.objects.create_user(email="p3_s2@example.com", password="p", role="student")
    group = StudentGroup.objects.create(name="P3 Alpha", teacher=teacher, subject="uzbek")
    group.students.add(student)

    url = f"/api/classroom/teacher/groups/{group.id}/students/{student.id}/subscription/"
    outsider_url = f"/api/classroom/teacher/groups/{group.id}/students/{outsider.id}/subscription/"

    # Unauthorized roles & cross-teacher / out-of-group checks -> 403
    api = APIClient()
    api.force_authenticate(student)
    assert api.post(url, data=json.dumps({"plan_type": "pro", "days": 30}), content_type="application/json").status_code == 403

    api.force_authenticate(other_teacher)
    assert api.post(url, data=json.dumps({"plan_type": "pro", "days": 30}), content_type="application/json").status_code == 403

    api.force_authenticate(teacher)
    assert api.post(outsider_url, data=json.dumps({"plan_type": "pro", "days": 30}), content_type="application/json").status_code == 403

    # Owner teacher grants 30-day PRO to own group student
    res = api.post(url, data=json.dumps({"plan_type": "pro", "days": 30}), content_type="application/json")
    assert res.status_code == 200, res.json()
    payload = res.json()
    assert payload["is_active"] is True
    assert payload["plan_type"] == "pro"
    assert UserSubscription.objects.filter(user=student, status=UserSubscription.Status.ACTIVE).exists()
    assert TeacherSponsorship.objects.filter(student=student, group=group, is_active=True).exists()
    assert EntitlementAuditLog.objects.filter(actor=teacher, student=student).exists()
    assert AdministrativeAuditEvent.objects.filter(
        actor_id=teacher.pk, subject_id=student.pk, action="account.teacher_group_subscription_granted"
    ).exists()

    # Owner teacher revokes subscription
    rev = api.delete(url)
    assert rev.status_code == 200, rev.json()
    assert rev.json()["revoked"] is True
    assert not TeacherSponsorship.objects.filter(student=student, group=group, is_active=True).exists()
    assert AdministrativeAuditEvent.objects.filter(
        actor_id=teacher.pk, subject_id=student.pk, action="account.teacher_group_subscription_revoked"
    ).exists()


def test_teacher_can_remove_own_student_but_not_other_teachers_student():
    t1 = User.objects.create_user(email="rm_t1@example.com", password="p", role="teacher")
    t2 = User.objects.create_user(email="rm_t2@example.com", password="p", role="teacher")
    s1 = User.objects.create_user(email="rm_s1@example.com", password="p", role="student")
    group = StudentGroup.objects.create(name="P3 Beta", teacher=t1, subject="uzbek")
    group.students.add(s1)

    api = APIClient()
    api.force_authenticate(t2)
    r_forbidden = api.post(
        f"/api/classroom/teacher/groups/{group.id}/remove-student/",
        data=json.dumps({"student_id": s1.id}),
        content_type="application/json",
    )
    assert r_forbidden.status_code == 403
    assert group.students.filter(id=s1.id).exists()

    api.force_authenticate(t1)
    r_ok = api.post(
        f"/api/classroom/teacher/groups/{group.id}/remove-student/",
        data=json.dumps({"student_id": s1.id, "reason": "teacher_removal"}),
        content_type="application/json",
    )
    assert r_ok.status_code == 200, r_ok.json()
    assert not group.students.filter(id=s1.id).exists()
    assert GroupMembershipHistory.objects.filter(
        group=group, student=s1, action=GroupMembershipHistory.Action.REMOVED
    ).exists()
