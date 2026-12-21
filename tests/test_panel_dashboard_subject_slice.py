"""Admin Command Center dashboard: the 5-subject slice mirrors every subject equally."""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Profile, User
from apps.courses.models import Course, StudentGroup
from apps.tests.models import Test

SUBJECTS = ("uzbek", "chemistry", "biology", "law", "english")


def _profile(user, **fields):
    profile, _ = Profile.objects.get_or_create(user=user)
    for key, value in fields.items():
        setattr(profile, key, value)
    profile.save()
    return profile


@pytest.mark.django_db
def test_dashboard_subject_breakdown_covers_five_equal_subjects():
    admin = User.objects.create_superuser(email="slice-admin@example.test", password="pw")
    teacher = User.objects.create_user(email="slice-teacher@example.test", password="pw", role="teacher")
    course = Course.objects.create(title="Slice course", slug="slice-course", teacher=teacher)

    chem_student = User.objects.create_user(email="slice-chem@example.test", password="pw", role="student")
    _profile(chem_student, active_subject="chemistry", exam_target="national_certificate", onboarding_completed=True)
    law_student = User.objects.create_user(email="slice-law@example.test", password="pw", role="student")
    _profile(law_student, active_subject="law", exam_target="undecided", onboarding_completed=False)

    StudentGroup.objects.create(name="Chem-1", subject="chemistry", teacher=teacher)
    StudentGroup.objects.create(name="Law-1", subject="law", teacher=teacher)

    chem_test = Test.objects.create(
        title="Kimyo RASH", course=course, subject="chemistry", status=Test.Status.PUBLISHED
    )
    Test.objects.create(title="Huquq RASH", course=course, subject="law", status=Test.Status.DRAFT)

    client = APIClient()
    client.force_authenticate(admin)
    res = client.get("/api/v1/panel/dashboard/")
    assert res.status_code == 200
    rows = res.json()["subject_breakdown"]
    assert [row["subject"] for row in rows] == list(SUBJECTS)

    by_subject = {row["subject"]: row for row in rows}
    chem = by_subject["chemistry"]
    assert chem["students"] == 1
    assert chem["onboarded"] == 1
    assert chem["groups"] == 1
    assert chem["tests"] == 1
    assert chem["published_tests"] == 1
    targets = {t["key"]: t["count"] for t in chem["exam_targets"]}
    assert targets["national_certificate"] == 1
    assert set(targets) == {"national_certificate", "attestation", "ielts", "multilevel", "undecided"}

    law = by_subject["law"]
    assert law["students"] == 1
    assert law["groups"] == 1
    assert law["tests"] == 1
    assert law["published_tests"] == 0

    # Profiles default to "uzbek", so admin + teacher remain there; every subject still appears.
    uzbek = by_subject["uzbek"]
    assert uzbek["students"] == 2 and uzbek["groups"] == 0 and uzbek["tests"] == 0
    for subj in ("biology", "english"):
        row = by_subject[subj]
        assert row["students"] == 0 and row["groups"] == 0 and row["tests"] == 0
    for row in rows:
        assert len(row["exam_targets"]) == 5

    # Recent tests expose a real question count for quick content management.
    recent = {item["id"]: item for item in res.json()["recent_tests"]}
    assert chem_test.pk in recent
    assert recent[chem_test.pk]["q_count"] == 0
