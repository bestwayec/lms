import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.courses.group_service import add_student_to_group
from apps.courses.models import StudentGroup

pytestmark = pytest.mark.django_db
User = get_user_model()


def test_joining_group_focuses_student_subject_and_exposes_enrolled_subjects():
    teacher = User.objects.create_user(email="p4_t@example.com", password="p", role="teacher")
    student = User.objects.create_user(email="p4_s@example.com", password="p", role="student")
    group = StudentGroup.objects.create(name="Kimyo-1", teacher=teacher, subject="chemistry")

    joined, _ = add_student_to_group(group, student, actor=teacher, reason="invite_join")
    assert joined is True
    student.profile.refresh_from_db()
    assert student.profile.active_subject == "chemistry"
    assert student.profile.onboarding_completed is True

    api = APIClient()
    api.force_authenticate(student)
    me = api.get("/api/auth/me/")
    assert me.status_code == 200
    assert me.data["active_subject"] == "chemistry"
    assert me.data["enrolled_subjects"] == ["chemistry"]
