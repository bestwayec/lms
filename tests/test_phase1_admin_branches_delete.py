from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import Course, Enrollment, StudentGroup
from apps.organizations.models import CenterBranch, LearningCenter
from apps.results.models import Certificate, Result
from apps.tests.models import Question, RashResultRevision, Test, TestAttempt
from apps.weekly_reports.models import WeeklyGroupReport


@pytest.mark.django_db
def test_panel_branches_lists_all_centers_branches_and_hard_delete(client):
    superadmin = User.objects.create_superuser(
        email="root-branches@example.com", password="Password123!", role="admin"
    )
    center = LearningCenter.objects.create(name="Alpha Academy", owner=superadmin, is_active=True)
    active_branch = CenterBranch.objects.create(center=center, name="Main Branch", is_active=True)
    inactive_branch = CenterBranch.objects.create(center=center, name="Old Branch", branch_code="", is_active=False)

    # Center admin linked only via learning_center should also see all branches of their center
    center_admin = User.objects.create_user(
        email="ca-branches@example.com", password="Password123!", role="center_admin", learning_center=center
    )
    student = User.objects.create_user(
        email="st-branch@example.com", password="Password123!", role="student", branch=inactive_branch
    )
    group = StudentGroup.objects.create(name="Bio-1", teacher=superadmin, branch=inactive_branch)

    client.force_authenticate(user=center_admin) if hasattr(client, "force_authenticate") else client.force_login(center_admin)
    resp = client.get("/api/v1/panel/branches/")
    assert resp.status_code == 200
    ids = {row["id"] for row in resp.json()}
    assert {active_branch.id, inactive_branch.id}.issubset(ids)
    matched = {row["id"]: row for row in resp.json()}
    assert matched[inactive_branch.id]["center_name"] == "Alpha Academy"

    client.force_login(superadmin)
    del_resp = client.delete(f"/api/v1/panel/branches/{inactive_branch.id}/?hard=1")
    assert del_resp.status_code == 200
    assert not CenterBranch.objects.filter(pk=inactive_branch.id).exists()
    student.refresh_from_db()
    group.refresh_from_db()
    assert student.branch is None
    assert group.branch is None


@pytest.mark.django_db
def test_superadmin_force_delete_blocked_teacher_and_self_guard(client):
    superadmin = User.objects.create_superuser(
        email="sa-users@example.com", password="Password123!", role="admin"
    )
    blocked_teacher = User.objects.create_user(
        email="blocked-teacher@example.com",
        password="Password123!",
        role="teacher",
        is_active=False,
    )
    other_admin = User.objects.create_user(
        email="other-admin@example.com",
        password="Password123!",
        role="admin",
        is_active=False,
        is_staff=True,
    )
    student = User.objects.create_user(email="student-u@example.com", password="Password123!", role="student")
    group = StudentGroup.objects.create(name="T-Group", teacher=blocked_teacher)
    group.students.add(student)
    course = Course.objects.create(title="Bio Course", teacher=blocked_teacher, subject="biology")
    test = Test.objects.create(title="Teacher Test", created_by=blocked_teacher, course=course, status="published")
    attempt = TestAttempt.objects.create(test=test, student=student, status="completed")
    Result.objects.create(
        attempt=attempt,
        test=test,
        course=course,
        student=student,
        total_questions=10,
        correct_answers=10,
        wrong_answers=0,
        unanswered=0,
        score=10,
        max_score=10,
        percentage=100,
        is_passed=True,
    )

    client.force_login(superadmin)

    # Cannot delete current self even with force=1
    self_preview = client.get(f"/api/v1/panel/users/{superadmin.id}/permanent-delete/?force=1")
    assert self_preview.status_code == 200
    assert self_preview.json()["eligible"] is False

    # Force preview & delete works on blocked teacher with active groups/tests/attempts/results
    prev = client.get(f"/api/v1/panel/users/{blocked_teacher.id}/permanent-delete/?force=1")
    assert prev.status_code == 200
    data = prev.json()
    assert data["eligible"] is True

    delete_resp = client.post(
        f"/api/v1/panel/users/{blocked_teacher.id}/permanent-delete/",
        data={
            "force": True,
            "reason": "Clean up deactivated teacher workspace",
            "confirmation": f"DELETE ACCOUNT {blocked_teacher.id}",
            "password": "Password123!",
            "review_token": data["review_token"],
        },
        content_type="application/json",
    )
    assert delete_resp.status_code == 204
    assert not User.objects.filter(pk=blocked_teacher.id).exists()
    assert not Test.objects.filter(pk=test.id).exists()
    assert AdministrativeAuditEvent.objects.filter(subject_id=blocked_teacher.id, action="account.force_delete").exists()

    # Force delete also allows superuser to delete blocked admin account
    adm_prev = client.get(f"/api/v1/panel/users/{other_admin.id}/permanent-delete/?force=1")
    assert adm_prev.json()["eligible"] is True
    adm_del = client.post(
        f"/api/v1/panel/users/{other_admin.id}/permanent-delete/",
        data={
            "force": True,
            "reason": "Remove decommissioned admin account",
            "confirmation": f"DELETE ACCOUNT {other_admin.id}",
            "password": "Password123!",
            "review_token": adm_prev.json()["review_token"],
        },
        content_type="application/json",
    )
    assert adm_del.status_code == 204
    assert not User.objects.filter(pk=other_admin.id).exists()


@pytest.mark.django_db
def test_resource_center_cascade_delete_unblocks_centers_groups_tests_reports_enrollments(client):
    superadmin = User.objects.create_superuser(
        email="sa-rc@example.com", password="Password123!", role="admin"
    )
    teacher = User.objects.create_user(email="rc-teacher@example.com", password="Password123!", role="teacher")
    student = User.objects.create_user(email="rc-student@example.com", password="Password123!", role="student")

    center = LearningCenter.objects.create(name="Cascade Center", owner=teacher)
    branch = CenterBranch.objects.create(center=center, name="Cascade Branch")
    group = StudentGroup.objects.create(name="Cascade Group", teacher=teacher, branch=branch)
    group.students.add(student)
    course = Course.objects.create(title="Cascade Course", teacher=teacher, subject="chemistry")
    enrollment = Enrollment.objects.create(student=student, course=course)
    test = Test.objects.create(title="Cascade Test", created_by=teacher, course=course, assigned_group=group, status="published")
    Question.objects.create(test=test, text="Q1", question_type="mcq", position=1)
    attempt = TestAttempt.objects.create(test=test, student=student, classroom_group=group, status="completed")
    result = Result.objects.create(
        attempt=attempt,
        test=test,
        course=course,
        student=student,
        total_questions=1,
        correct_answers=1,
        wrong_answers=0,
        unanswered=0,
        score=1,
        max_score=1,
        percentage=100,
        is_passed=True,
    )
    rev = RashResultRevision.objects.create(
        result=result,
        number=1,
        policy_version="v1",
        state="final",
        objective_raw=1,
    )
    Certificate.objects.create(
        result=result,
        student=student,
        test=test,
        course=course,
        rash_revision=rev,
    )
    now = timezone.now()
    report = WeeklyGroupReport.objects.create(
        group=group,
        period_start=now - timedelta(days=7),
        period_end=now,
        is_current=True,
        status="sent",
    )

    client.force_login(superadmin)

    # 1. Bulk cascade review + delete on weekly_group_reports (previously stuck at eligible: 0 / guard)
    rep_rev = client.post(
        "/api/v1/panel/resources/weekly_group_reports/bulk-review/",
        data={"ids": [report.id], "dependency_mode": "cascade"},
        content_type="application/json",
    ).json()
    assert rep_rev["eligible"] == [report.id]
    rep_del = client.post(
        "/api/v1/panel/resources/weekly_group_reports/bulk-delete/",
        data={
            "ids": [report.id],
            "dependency_mode": "cascade",
            "archived_only": True,
            "reason": "Clean obsolete sent weekly reports",
            "confirmation": "DELETE 1 weekly_group_reports",
            "password": "Password123!",
            "review_tokens": rep_rev["review_tokens"],
        },
        content_type="application/json",
    )
    assert rep_del.status_code == 200
    assert not WeeklyGroupReport.objects.filter(pk=report.id).exists()

    # 2. Bulk cascade review + delete on published, assigned test with Certificate/RashResultRevision
    test_rev = client.post(
        "/api/v1/panel/resources/tests/bulk-review/",
        data={"ids": [test.id], "dependency_mode": "cascade", "exam_records": True},
        content_type="application/json",
    ).json()
    assert test_rev["eligible"] == [test.id]
    assert test_rev["exam_records"] is True
    assert test_rev["remove_assignments"] is True
    test_del = client.post(
        "/api/v1/panel/resources/tests/bulk-delete/",
        data={
            "ids": [test.id],
            "dependency_mode": "cascade",
            "exam_records": True,
            "archived_only": True,
            "reason": "Force delete test and derived outcomes",
            "confirmation": "DELETE 1 tests",
            "password": "Password123!",
            "review_tokens": test_rev["review_tokens"],
        },
        content_type="application/json",
    )
    assert test_del.status_code == 200
    assert not Test.objects.filter(pk=test.id).exists()

    # 3. Single cascade review + delete on enrollment & center
    enr_plan = client.get(f"/api/v1/panel/resources/enrollments/{enrollment.id}/delete/?dependency_mode=cascade").json()
    assert enr_plan["eligible"] is True
    enr_del = client.post(
        f"/api/v1/panel/resources/enrollments/{enrollment.id}/delete/",
        data={
            "dependency_mode": "cascade",
            "reason": "Force remove enrollment",
            "confirmation": f"DELETE enrollments {enrollment.id}",
            "password": "Password123!",
            "review_token": enr_plan["review_token"],
        },
        content_type="application/json",
    )
    assert enr_del.status_code == 200
    assert not Enrollment.objects.filter(pk=enrollment.id).exists()

    cache.clear()
    ctr_plan = client.get(f"/api/v1/panel/resources/centers/{center.id}/delete/?dependency_mode=cascade").json()
    assert ctr_plan["eligible"] is True
    ctr_del = client.post(
        f"/api/v1/panel/resources/centers/{center.id}/delete/",
        data={
            "dependency_mode": "cascade",
            "reason": "Force remove center and child branches",
            "confirmation": f"DELETE centers {center.id}",
            "password": "Password123!",
            "review_token": ctr_plan["review_token"],
        },
        content_type="application/json",
    )
    assert ctr_del.status_code == 200
    assert not LearningCenter.objects.filter(pk=center.id).exists()
    assert not CenterBranch.objects.filter(pk=branch.id).exists()
    group.refresh_from_db()
    assert group.branch is None
