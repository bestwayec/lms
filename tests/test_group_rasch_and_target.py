"""Tests for Large-Group 1PL Rasch Calibration, Student Target Picker,
clean teacher roster filtering, and honest delete-impact quota metadata.
"""

from __future__ import annotations

import io
import uuid

import openpyxl
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import TeacherProfile, User
from apps.accounts.services.admin_accounts import account_dependency_report
from apps.courses.models import Course, StudentGroup
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt


def _make_user(email: str, role: str = "student", **extra) -> User:
    return User.objects.create_user(
        email=email,
        password="StrongPassword123!",
        role=role,
        first_name=extra.pop("first_name", email.split("@")[0].title()),
        last_name=extra.pop("last_name", "Test"),
        **extra,
    )


@pytest.mark.django_db
def test_large_group_30_students_45_items_rasch_calibration_excel_and_rbac():
    suffix = uuid.uuid4().hex[:6]
    teacher = _make_user(f"t_owner_{suffix}@grandec.test", role="teacher", first_name="Owner", last_name="Teacher")
    other_teacher = _make_user(f"t_other_{suffix}@grandec.test", role="teacher", first_name="Other", last_name="Teacher")

    course = Course.objects.create(title="Ona tili MS", teacher=teacher, subject="uzbek")
    group = StudentGroup.objects.create(name=f"MS-Guruh-{suffix}", teacher=teacher, subject="uzbek")
    test = Test.objects.create(
        title="Milliy Sertifikat Mock #1",
        course=course,
        created_by=teacher,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        is_active=True,
        time_limit_minutes=150,
    )

    # Create 45 questions: 1..35 single-choice + 36..45 dual-part open (36a..45b = 55 scorable items)
    mc_questions: list[tuple[Question, Choice, Choice]] = []
    for pos in range(1, 36):
        q = Question.objects.create(
            test=test,
            text=f"Savol {pos} matni",
            question_type="single",
            position=pos,
            points=1,
        )
        c_ok = Choice.objects.create(question=q, text="To'g'ri javob", is_correct=True, position=0)
        c_bad = Choice.objects.create(question=q, text="Noto'g'ri javob", is_correct=False, position=1)
        mc_questions.append((q, c_ok, c_bad))

    dual_questions: list[Question] = []
    for pos in range(36, 46):
        q = Question.objects.create(
            test=test,
            text=f"Ochiq savol {pos}: a) birinchi qiymat; b) ikkinchi qiymat",
            question_type="dual_open_calc",
            position=pos,
            points=2,
        )
        Choice.objects.create(question=q, text=f"{pos}|ok", is_correct=True, position=0)
        dual_questions.append(q)

    # Enroll 30 students with increasing raw scores (0..29 MC correct + proportional dual items)
    students: list[User] = []
    attempts: list[TestAttempt] = []
    for idx in range(30):
        st = _make_user(
            f"st_{idx:02d}_{suffix}@grandec.test",
            role="student",
            first_name=f"Student{idx:02d}",
            last_name="=SUM(1,1)" if idx == 0 else f"Family{idx:02d}",
        )
        group.students.add(st)
        students.append(st)

        att = TestAttempt.objects.create(
            student=st,
            test=test,
            status=TestAttempt.Status.COMPLETED,
            completed_at=timezone.now(),
            is_preview=False,
        )
        attempts.append(att)

        target_mc_correct = min(35, idx + 3) if idx > 0 else 0  # student 0 intentionally gets 0/55!
        for q_idx, (q, c_ok, c_bad) in enumerate(mc_questions):
            ans = StudentAnswer.objects.create(
                attempt=att,
                question=q,
                is_correct=(q_idx < target_mc_correct),
            )
            ans.selected_choices.add(c_ok if q_idx < target_mc_correct else c_bad)

        target_dual_correct = 0 if idx == 0 else (idx // 3)
        for d_idx, q in enumerate(dual_questions):
            pos = q.position
            if d_idx < target_dual_correct:
                StudentAnswer.objects.create(attempt=att, question=q, text_answer=f"{pos}|ok", is_correct=True)
            else:
                StudentAnswer.objects.create(attempt=att, question=q, text_answer="wrong|bad", is_correct=False)

    # RBAC: another teacher MUST get 403 on every group Rasch endpoint
    other_client = APIClient()
    other_client.force_authenticate(other_teacher)
    assert other_client.get(f"/api/v1/teacher/groups/{group.pk}/exams/").status_code == 403
    assert other_client.post(f"/api/v1/teacher/groups/{group.pk}/exams/open/", {"test_id": test.pk}).status_code == 403
    assert other_client.get(f"/api/v1/teacher/groups/{group.pk}/exams/{test.pk}/rasch-results/").status_code == 403
    assert other_client.post(f"/api/v1/teacher/groups/{group.pk}/exams/{test.pk}/recalculate-rasch/").status_code == 403
    assert other_client.get(f"/api/v1/teacher/groups/{group.pk}/exams/{test.pk}/export-excel/").status_code == 403

    # Owner teacher workflow
    client = APIClient()
    client.force_authenticate(teacher)

    open_res = client.post(f"/api/v1/teacher/groups/{group.pk}/exams/open/", {"test_id": test.pk}, format="json")
    assert open_res.status_code in (200, 201)
    assert f"test_{test.pk}_g_{group.pk}" in open_res.json()["telegram_url"]

    recalc_res = client.post(f"/api/v1/teacher/groups/{group.pk}/exams/{test.pk}/recalculate-rasch/")
    assert recalc_res.status_code == 200
    payload = recalc_res.json()

    assert payload["stats"]["total_students"] == 30
    assert payload["stats"]["submitted_count"] == 30
    assert payload["stats"]["pending_count"] == 0
    assert payload["stats"]["is_calibrated"] is True
    assert payload["stats"]["calibration_mode"] == "To'liq 1PL Rasch"
    assert payload["exam"]["total_items"] == 55
    assert "36a" in payload["exam"]["item_keys"] and "45b" in payload["exam"]["item_keys"]
    assert payload["recalibrated"] is True

    # Monotonicity check: higher raw_score must never produce lower Rasch theta / score
    by_raw = sorted(payload["students"], key=lambda r: (r["raw_score"], r["student_id"]))
    for prev, curr in zip(by_raw, by_raw[1:]):
        if curr["raw_score"] > prev["raw_score"]:
            assert curr["rasch_theta"] >= prev["rasch_theta"]
            assert curr["rasch_score"] >= prev["rasch_score"]

    # Score == 0 student must list ALL 55 missed items (never empty!)
    zero_row = next(r for r in payload["students"] if r["raw_score"] == 0)
    assert len(zero_row["missed_questions"]) == 55
    assert "1" in zero_row["missed_questions"]
    assert "36a" in zero_row["missed_questions"]
    assert "45b" in zero_row["missed_questions"]
    assert "Rasch" in zero_row["grade_reason"]

    # All 30 attempts were persisted with Rasch grade & score
    persisted = TestAttempt.objects.filter(pk__in=[a.pk for a in attempts])
    assert persisted.exclude(rasch_grade="").count() == 30

    # Excel export produces valid 3-sheet formula-safe .xlsx
    xlsx_res = client.get(f"/api/v1/teacher/groups/{group.pk}/exams/{test.pk}/export-excel/")
    assert xlsx_res.status_code == 200
    assert "spreadsheetml" in xlsx_res["Content-Type"]
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_res.content))
    assert wb.sheetnames == ["Natijalar", "Savollar tahlili", "Guruh xulosasi"]
    ws1 = wb["Natijalar"]
    assert ws1.max_row == 31  # 1 header + 30 students
    # Ensure formula injection name is neutralized
    names_col = [ws1.cell(r, 2).value for r in range(2, 32)]
    assert not any(isinstance(v, str) and v.startswith("=SUM") for v in names_col)


@pytest.mark.django_db
def test_student_target_api_persistence_and_dashboard_sync():
    suffix = uuid.uuid4().hex[:6]
    student = _make_user(f"target_st_{suffix}@grandec.test", role="student")
    teacher = _make_user(f"target_tch_{suffix}@grandec.test", role="teacher")
    course = Course.objects.create(title="Kimyo kursi", teacher=teacher, subject="chemistry")
    Test.objects.create(
        title="Kimyo Milliy Sertifikat Mock",
        course=course,
        created_by=teacher,
        subject="chemistry",
        status=Test.Status.PUBLISHED,
        is_active=True,
        audience_mode="PUBLIC_FREE",
        time_limit_minutes=120,
    )

    client = APIClient()
    client.force_authenticate(student)

    bad = client.patch(
        "/api/v1/auth/target/",
        {"target_exam_type": "invalid_type", "target_subject": "kimyo", "target_grade": "A+"},
        format="json",
    )
    assert bad.status_code == 400

    res = client.patch(
        "/api/v1/auth/target/",
        {"target_exam_type": "milliy_sertifikat", "target_subject": "kimyo", "target_grade": "A+"},
        format="json",
    )
    assert res.status_code == 200
    body = res.json()
    assert body["target_exam_type"] == "milliy_sertifikat"
    assert body["target_subject"] == "kimyo"
    assert body["target_grade"] == "A+"
    assert body["api_subject"] == "chemistry"
    assert "Kimyo" in body["label_uz"]

    dash = client.get("/api/v1/dashboard/?subject=chemistry")
    assert dash.status_code == 200
    d = dash.json()
    assert d["student_target"]["target_subject"] == "kimyo"
    assert d["student_target"]["target_grade"] == "A+"
    assert any("Kimyo Milliy Sertifikat Mock" in ex["title"] for ex in d["available_exams"])


@pytest.mark.django_db
def test_panel_teachers_hides_pure_admins_and_delete_report_excludes_integer_quotas():
    suffix = uuid.uuid4().hex[:6]
    admin = _make_user(
        f"pure_admin_{suffix}@grandec.test",
        role="admin",
        first_name="Grandec",
        last_name="Superadmin",
        is_superuser=True,
        is_staff=True,
    )
    teacher = _make_user(f"real_tch_{suffix}@grandec.test", role="teacher", first_name="Real", last_name="Ustoz")
    TeacherProfile.objects.create(teacher=teacher, pro_quota_balance=25, premium_quota_balance=10)

    report = account_dependency_report(teacher, code="eligible")
    dep_types = [d["type"] for d in report["dependencies"]]
    assert "accounts.teacherprofile.pro_quota_balance" not in dep_types
    assert "accounts.teacherprofile.premium_quota_balance" not in dep_types
    assert report["quotas"] == {"pro_quota_balance": 25, "premium_quota_balance": 10}

    client = APIClient()
    client.force_authenticate(admin)
    res = client.get("/api/v1/panel/teachers/")
    assert res.status_code == 200
    emails = {row["email"] for row in res.json()["results"]}
    assert teacher.email in emails
    assert admin.email not in emails
