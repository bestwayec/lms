from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course, StudentGroup
from apps.organizations.models import CenterBranch, LearningCenter
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.payments.subscriptions import grant_subscription
from apps.results.models import Certificate, Result
from apps.tests.ai_converter import save_converted_test
from apps.tests.models import (
    Question,
    RashExamPackage,
    RashResultRevision,
    Test,
    TestAttempt,
)

pytestmark = pytest.mark.django_db


def _api(user: User) -> APIClient:
    c = APIClient()
    c.force_authenticate(user=user)
    return c


def test_non_superuser_admin_cannot_hard_delete_branch():
    admin = User.objects.create_user(email="ns-admin@example.com", password="Password123!", role="admin")
    center = LearningCenter.objects.create(name="Guard Center", owner=admin)
    branch = CenterBranch.objects.create(center=center, name="Protected Branch", is_active=True)

    resp = _api(admin).delete(f"/api/v1/panel/branches/{branch.id}/?hard=1")
    assert resp.status_code == 403
    branch.refresh_from_db()
    assert branch.is_active is True


def test_force_delete_test_view_accepts_review_token_and_clears_voided_and_successor_protections():
    superadmin = User.objects.create_superuser(email="sa-prot@example.com", password="Password123!", role="admin")
    teacher = User.objects.create_user(email="t-prot@example.com", password="Password123!", role="teacher")
    student = User.objects.create_user(email="s-prot@example.com", password="Password123!", role="student")
    course = Course.objects.create(title="Prot Course", teacher=teacher, subject="uzbek")
    t1 = Test.objects.create(title="Base RASH Test", created_by=teacher, course=course, status="published")
    t2 = Test.objects.create(title="Successor RASH Test", created_by=teacher, course=course, status="published")
    pkg1 = RashExamPackage.objects.create(
        test=t1, identifier="RASH-T1", subject="uzbek", mode="practice", revision="v1"
    )
    pkg2 = RashExamPackage.objects.create(
        test=t2, identifier="RASH-T2", subject="uzbek", mode="practice", revision="v2", supersedes=pkg1
    )
    attempt = TestAttempt.objects.create(test=t1, student=student, status="completed")
    voided_res = Result.all_objects.create(
        attempt=attempt,
        test=t1,
        course=course,
        student=student,
        total_questions=1,
        correct_answers=1,
        wrong_answers=0,
        unanswered=0,
        score=Decimal("1"),
        max_score=Decimal("1"),
        percentage=Decimal("100"),
        is_passed=True,
        grading_status="voided",
    )
    rev = RashResultRevision.objects.create(
        result=voided_res, number=1, policy_version="v1", state="final", objective_raw=1
    )
    Certificate.objects.create(result=voided_res, student=student, test=t1, course=course, rash_revision=rev)

    client = _api(superadmin)
    prev = client.get(f"/api/v1/panel/tests/{t1.id}/permanent-delete/?force=1")
    assert prev.status_code == 200
    token = prev.json()["review_token"]
    assert token

    # Without review_token, rejected with 409
    no_tok = client.post(
        f"/api/v1/panel/tests/{t1.id}/permanent-delete/",
        data=json.dumps({
            "force": True,
            "reason": "Clean obsolete test with voided results",
            "confirmation": f"DELETE {t1.id}",
            "password": "Password123!",
        }),
        content_type="application/json",
    )
    assert no_tok.status_code == 409

    # With review_token, clears voided result PROTECT links and external successor supersedes FK
    ok = client.post(
        f"/api/v1/panel/tests/{t1.id}/permanent-delete/",
        data=json.dumps({
            "force": True,
            "reason": "Clean obsolete test with voided results",
            "confirmation": f"DELETE {t1.id}",
            "password": "Password123!",
            "review_token": token,
        }),
        content_type="application/json",
    )
    assert ok.status_code == 204
    assert not Test.objects.filter(pk=t1.id).exists()
    pkg2.refresh_from_db()
    assert pkg2.supersedes is None


def test_force_delete_account_clears_voided_results_and_external_successor_package():
    superadmin = User.objects.create_superuser(email="sa-acc@example.com", password="Password123!", role="admin")
    teacher = User.objects.create_user(email="t-acc@example.com", password="Password123!", role="teacher", is_active=False)
    other_teacher = User.objects.create_user(email="t-other@example.com", password="Password123!", role="teacher")
    student = User.objects.create_user(email="s-acc@example.com", password="Password123!", role="student")

    c1 = Course.objects.create(title="C1", teacher=teacher, subject="uzbek")
    c2 = Course.objects.create(title="C2", teacher=other_teacher, subject="uzbek")
    t1 = Test.objects.create(title="T1", created_by=teacher, course=c1, status="published")
    t2 = Test.objects.create(title="T2", created_by=other_teacher, course=c2, status="published")
    pkg1 = RashExamPackage.objects.create(test=t1, identifier="ACC-T1", subject="uzbek", mode="practice", revision="v1")
    pkg2 = RashExamPackage.objects.create(
        test=t2, identifier="ACC-T2", subject="uzbek", mode="practice", revision="v2", supersedes=pkg1
    )
    att = TestAttempt.objects.create(test=t1, student=student, status="completed")
    vres = Result.all_objects.create(
        attempt=att,
        test=t1,
        course=c1,
        student=student,
        total_questions=1,
        correct_answers=1,
        wrong_answers=0,
        unanswered=0,
        score=Decimal("1"),
        max_score=Decimal("1"),
        percentage=Decimal("100"),
        is_passed=True,
        grading_status="voided",
    )
    rev = RashResultRevision.objects.create(result=vres, number=1, policy_version="v1", state="final", objective_raw=1)
    Certificate.objects.create(result=vres, student=student, test=t1, course=c1, rash_revision=rev)

    client = _api(superadmin)
    prev = client.get(f"/api/v1/panel/users/{teacher.id}/permanent-delete/?force=1").json()
    assert prev["eligible"] is True
    resp = client.post(
        f"/api/v1/panel/users/{teacher.id}/permanent-delete/",
        data=json.dumps({
            "force": True,
            "reason": "Remove deactivated teacher with voided RASH records",
            "confirmation": f"DELETE ACCOUNT {teacher.id}",
            "password": "Password123!",
            "review_token": prev["review_token"],
        }),
        content_type="application/json",
    )
    assert resp.status_code == 204
    assert not User.objects.filter(pk=teacher.id).exists()
    pkg2.refresh_from_db()
    assert pkg2.supersedes is None


def test_simple_json_import_handles_bom_noncontiguous_keys_zero_duration_and_string_false_rash():
    teacher = User.objects.create_user(email="json-edge@example.com", password="Password123!", role="teacher")
    client = _api(teacher)

    payload = {
        "title": "O‘zbek tilida to‘liq test",
        "subject": "uzbek",
        "duration_minutes": 0,
        "enable_rash": "false",
        "questions": [
            {
                "text": "Ma’no so‘zidagi belgi?",
                "options": {"A": "Tutuq belgisi", "C": "Vergul"},
                "correct": "C",
            }
        ],
    }
    bom_text = "\ufeff" + json.dumps(payload, ensure_ascii=False)
    res = client.post(
        "/api/v1/teacher/studio/import-file/",
        data=json.dumps({"content": bom_text}),
        content_type="application/json",
    )
    assert res.status_code == 200, res.data
    assert res.data["source"]["kind"] == "json"
    assert res.data["duration_minutes"] == 0
    assert res.data["enable_rash"] is False
    # Non-contiguous key C remapped to sequential slot B
    assert res.data["blocks"][0]["questions"][0]["options"] == ["Tutuq belgisi", "Vergul"]
    assert res.data["blocks"][0]["questions"][0]["answer"] == "B"

    # Also accepts pre-parsed JSON dict in `content`
    res_dict = client.post(
        "/api/v1/teacher/studio/import-file/",
        data=json.dumps({"content": payload}),
        content_type="application/json",
    )
    assert res_dict.status_code == 200
    assert res_dict.data["blocks"][0]["questions"][0]["answer"] == "B"


def test_save_converted_test_validates_group_points_duplicates_and_string_false_rash():
    t1 = User.objects.create_user(email="conv-t1@example.com", password="Password123!", role="teacher")
    t2 = User.objects.create_user(email="conv-t2@example.com", password="Password123!", role="teacher")
    other_group = StudentGroup.objects.create(name="Other G", teacher=t2, subject="uzbek")

    with pytest.raises(ValueError):
        save_converted_test(
            t1,
            {
                "title": "Bad Group",
                "assigned_group_id": other_group.id,
                "questions": [{"text": "Q?", "options": {"A": "1", "B": "2"}, "correct": "A"}],
            },
        )

    out = save_converted_test(
        t1,
        {
            "title": "Robust Save",
            "duration_minutes": -10,
            "pass_percentage": 150,
            "enable_rash": "false",
            "questions": [
                {
                    "text": "Q with dup options?",
                    "options": ["Same", "Same"],
                    "answer": "A",
                    "points": "not-a-number",
                }
            ],
        },
    )
    test = Test.objects.get(pk=out["test_id"])
    assert test.enable_rash is False
    assert test.time_limit_minutes == 0
    assert test.pass_percentage == 100
    assert test.questions.first().choices.count() == 2


def test_teacher_cannot_revoke_students_self_paid_or_other_groups_subscription_and_bad_student_id_400():
    pro, _ = SubscriptionPlan.objects.get_or_create(
        plan_type="pro",
        defaults={"name": "PRO", "price": 27000, "duration_days": 30, "is_active": True},
    )
    admin = User.objects.create_superuser(email="adm-sub@example.com", password="Password123!", role="admin")
    t1 = User.objects.create_user(email="t1-sub@example.com", password="Password123!", role="teacher")
    t2 = User.objects.create_user(email="t2-sub@example.com", password="Password123!", role="teacher")
    student = User.objects.create_user(email="s-sub@example.com", password="Password123!", role="student")
    g1 = StudentGroup.objects.create(name="G1", teacher=t1, subject="uzbek")
    g2 = StudentGroup.objects.create(name="G2", teacher=t2, subject="uzbek")
    g1.students.add(student)
    g2.students.add(student)

    # Self-paid subscription must NOT be revocable by teacher
    grant_subscription(
        user=student,
        plan=pro,
        days=30,
        kind="admin",
        source=UserSubscription.Source.WEBSITE,
        actor=admin,
        reason="Student purchased on website",
    )
    c1 = _api(t1)
    assert c1.delete(f"/api/classroom/teacher/groups/{g1.id}/students/{student.id}/subscription/").status_code == 403
    assert UserSubscription.objects.get(user=student).is_active is True

    # Non-integer student_id in remove-student returns 400 instead of 500
    bad_rm = c1.post(
        f"/api/classroom/teacher/groups/{g1.id}/remove-student/",
        data=json.dumps({"student_id": "abc"}),
        content_type="application/json",
    )
    assert bad_rm.status_code == 400

    # Boolean days in subscription grant returns 400 instead of silently granting 1 day
    bad_days = c1.post(
        f"/api/classroom/teacher/groups/{g1.id}/students/{student.id}/subscription/",
        data=json.dumps({"plan_type": "pro", "days": True}),
        content_type="application/json",
    )
    assert bad_days.status_code == 400


def test_enterprise_dashboard_counts_only_active_users_and_exposes_branch_is_active():
    admin = User.objects.create_superuser(email="ent-adm@example.com", password="Password123!", role="admin")
    center = LearningCenter.objects.create(name="Sync Center", owner=admin, is_active=True)
    active_b = CenterBranch.objects.create(center=center, name="Active B", is_active=True)
    inactive_b = CenterBranch.objects.create(center=center, name="Inactive B", is_active=False)
    User.objects.create_user(
        email="act-s@example.com", password="p", role="student", learning_center=center, branch=active_b, is_active=True
    )
    User.objects.create_user(
        email="inact-s@example.com", password="p", role="student", learning_center=center, branch=active_b, is_active=False
    )

    resp = _api(admin).get(f"/api/v1/enterprise/dashboard/?center_id={center.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["stats"]["total_students"] == 1
    by_id = {b["id"]: b for b in data["branches"]}
    assert by_id[active_b.id]["is_active"] is True
    assert by_id[inactive_b.id]["is_active"] is False
