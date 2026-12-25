"""Neon Final Audit suite: Superadmin Full Control, RBAC 403 matrix, Audit Trail & Formula-Safe Exports."""

from __future__ import annotations

import io
from decimal import Decimal
from unittest.mock import patch

import openpyxl
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, TeacherFeatureGrant, User
from apps.courses.models import Course, StudentGroup
from apps.essays.models import EssayRubric, EssaySubmission, EssayTopic
from apps.exam_ecosystem.live_pin import create_live_session, join_live_session
from apps.exam_ecosystem.models import LivePinSession, UnifiedExamResult
from apps.organizations.models import LearningCenter
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt


def _client(user=None, lang="uz"):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    c.credentials(HTTP_ACCEPT_LANGUAGE=lang)
    return c


@pytest.fixture
def neon_env(db):
    superadmin = User.objects.create_superuser(
        email="neon_super@grandec.test",
        password="StrongPassword123!",
        first_name="Neon",
        last_name="Superadmin",
        role=User.Role.ADMIN,
    )
    center_owner = User.objects.create_user(
        email="neon_center_admin@grandec.test",
        password="StrongPassword123!",
        first_name="Center",
        last_name="Director",
        role=User.Role.CENTER_ADMIN,
    )
    center_a = LearningCenter.objects.create(name="Neon Alpha Center", owner=center_owner)
    center_b = LearningCenter.objects.create(name="Neon Beta Center", owner=superadmin)
    center_owner.learning_center = center_a
    center_owner.save(update_fields=["learning_center"])

    teacher_a = User.objects.create_user(
        email="neon_teacher_a@grandec.test",
        password="StrongPassword123!",
        first_name="=SUM(1,2)",
        last_name="TeacherA",
        role=User.Role.TEACHER,
        learning_center=center_a,
    )
    teacher_b = User.objects.create_user(
        email="neon_teacher_b@grandec.test",
        password="StrongPassword123!",
        first_name="Teacher",
        last_name="Beta",
        role=User.Role.TEACHER,
        learning_center=center_b,
    )
    student = User.objects.create_user(
        email="neon_student@grandec.test",
        password="StrongPassword123!",
        first_name="Sardor",
        last_name="Aliyev",
        role=User.Role.STUDENT,
        learning_center=center_a,
    )

    course = Course.objects.create(
        title="Neon Course",
        slug="neon-course",
        description="Neon audit course",
        teacher=teacher_a,
        status=Course.Status.PUBLISHED,
    )
    group = StudentGroup.objects.create(name="Neon Group A", teacher=teacher_a, subject="uzbek")
    group.students.add(student)

    test = Test.objects.create(
        title="Neon Rasch Exam",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        difficulty=Test.Difficulty.MEDIUM,
        time_limit_minutes=60,
    )
    q1 = Question.objects.create(
        test=test,
        text="Q1?",
        question_type=Question.QuestionType.SINGLE_CHOICE,
        points=Decimal("1.00"),
        position=1,
    )
    q1_a = Choice.objects.create(question=q1, text="A opt", is_correct=True, position=0)
    q1_b = Choice.objects.create(question=q1, text="B opt", is_correct=False, position=1)

    q2 = Question.objects.create(
        test=test,
        text="Q2 open?",
        question_type=Question.QuestionType.SHORT_ANSWER,
        points=Decimal("1.00"),
        position=2,
        correct_text="42",
    )

    return {
        "superadmin": superadmin,
        "center_owner": center_owner,
        "center_a": center_a,
        "center_b": center_b,
        "teacher_a": teacher_a,
        "teacher_b": teacher_b,
        "student": student,
        "group": group,
        "test": test,
        "q1": q1,
        "q1_a": q1_a,
        "q1_b": q1_b,
        "q2": q2,
    }


def test_superadmin_subject_profiles_and_rbac(neon_env):
    url = "/api/v1/panel/ecosystem/subject-profiles/kimyo/"
    assert _client(neon_env["student"]).get(url).status_code == 403
    assert _client(neon_env["teacher_a"]).patch(url, {"default_rasch_duration_minutes": 90}, format="json").status_code == 403

    sa = _client(neon_env["superadmin"])
    res = sa.patch(
        url,
        {"default_rasch_duration_minutes": 150, "has_essay_module": False},
        format="json",
    )
    assert res.status_code == 200
    assert res.json()["default_rasch_duration_minutes"] == 150
    assert AdministrativeAuditEvent.objects.filter(action="subject_profile_update").exists()


def test_superadmin_bulk_and_single_time_control_and_rbac(neon_env):
    att = TestAttempt.objects.create(
        test=neon_env["test"],
        student=neon_env["student"],
        status=TestAttempt.Status.IN_PROGRESS,
        deadline_at=timezone.now() + timezone.timedelta(minutes=30),
    )

    single_url = f"/api/v1/ecosystem/attempts/{att.pk}/time-control/"
    bulk_url = f"/api/v1/ecosystem/exams/{neon_env['test'].pk}/bulk-time-control/"
    active_url = f"/api/v1/ecosystem/exams/{neon_env['test'].pk}/active-attempts/"

    # Strict 403 for student & non-owning teacher_b
    for actor in (neon_env["student"], neon_env["teacher_b"]):
        c = _client(actor)
        assert c.get(active_url).status_code == 403
        assert c.post(single_url, {"action": "pause"}, format="json").status_code == 403
        assert c.post(bulk_url, {"action": "add_minutes", "minutes": 5}, format="json").status_code == 403

    # Superadmin has FULL control over teacher_a's exam attempts
    sa = _client(neon_env["superadmin"])
    assert sa.get(active_url).json()["active_count"] == 1
    assert sa.post(bulk_url, {"action": "pause"}, format="json").status_code == 200
    assert sa.post(bulk_url, {"action": "resume"}, format="json").status_code == 200
    assert sa.post(single_url, {"action": "set_remaining_minutes", "minutes": 45}, format="json").status_code == 200
    res_fin = sa.post(single_url, {"action": "force_finish"}, format="json")
    assert res_fin.status_code == 200
    assert AdministrativeAuditEvent.objects.filter(action="time_force_finish", subject_id=att.pk).exists()


def test_superadmin_controls_another_teachers_live_pin_session_and_rbac(neon_env):
    session = create_live_session(
        host_teacher=neon_env["teacher_a"],
        test=neon_env["test"],
        group=neon_env["group"],
        title="Teacher A Live",
        duration_minutes=60,
    )
    join_live_session(session.pin_code, neon_env["student"])

    list_url = "/api/v1/ecosystem/live/sessions/"
    host_url = f"/api/v1/ecosystem/live/sessions/{session.pin_code}/host/"
    ctrl_url = f"/api/v1/ecosystem/live/sessions/{session.pin_code}/control/"
    cal_url = f"/api/v1/ecosystem/live/sessions/{session.pin_code}/calibrate/"
    xlsx_url = f"/api/v1/ecosystem/live/sessions/{session.pin_code}/export-excel/"

    # Student and non-owning teacher_b are blocked
    assert _client(neon_env["student"]).get(list_url).status_code == 403
    assert _client(neon_env["student"]).get(host_url).status_code == 403
    assert _client(neon_env["teacher_b"]).get(host_url).status_code == 403
    assert _client(neon_env["teacher_b"]).post(ctrl_url, {"action": "start"}, format="json").status_code == 403
    assert _client(neon_env["teacher_b"]).post(cal_url).status_code == 403
    assert _client(neon_env["teacher_b"]).get(xlsx_url).status_code == 403

    # Superadmin sees all platform live sessions and controls every step
    sa = _client(neon_env["superadmin"])
    listed = sa.get(list_url)
    assert listed.status_code == 200
    pins = [r["pin_code"] for r in listed.json()["results"]]
    assert session.pin_code in pins

    snap = sa.get(host_url).json()
    assert snap["group_id"] == neon_env["group"].pk
    assert snap["host_teacher_id"] == neon_env["teacher_a"].pk

    assert sa.post(ctrl_url, {"action": "lock_lobby"}, format="json").json()["status"] == LivePinSession.Status.LOBBY_LOCKED
    assert sa.post(ctrl_url, {"action": "unlock_lobby"}, format="json").json()["status"] == LivePinSession.Status.LOBBY_OPEN
    assert sa.post(ctrl_url, {"action": "start"}, format="json").json()["status"] == LivePinSession.Status.RUNNING
    assert sa.post(ctrl_url, {"action": "pause"}, format="json").json()["status"] == LivePinSession.Status.PAUSED
    assert sa.post(ctrl_url, {"action": "resume"}, format="json").json()["status"] == LivePinSession.Status.RUNNING
    assert sa.post(ctrl_url, {"action": "add_minutes", "minutes": 7}, format="json").status_code == 200
    assert sa.post(ctrl_url, {"action": "toggle_reveal_answers"}, format="json").json()["reveal_answers"] is True
    assert sa.post(ctrl_url, {"action": "end_session"}, format="json").json()["status"] == LivePinSession.Status.ENDED

    cal = sa.post(cal_url)
    assert cal.status_code == 200
    xlsx = sa.get(xlsx_url)
    assert xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx.content))
    assert len(wb.sheetnames) == 3


def test_superadmin_exam_diagnostics_inline_key_edit_and_regrade_with_rbac(neon_env):
    att = TestAttempt.objects.create(
        test=neon_env["test"],
        student=neon_env["student"],
        status=TestAttempt.Status.COMPLETED,
    )
    ans1 = StudentAnswer.objects.create(attempt=att, question=neon_env["q1"], is_correct=False)
    ans1.selected_choices.add(neon_env["q1_b"])
    StudentAnswer.objects.create(attempt=att, question=neon_env["q2"], text_answer="42", is_correct=True)

    diag_url = f"/api/v1/ecosystem/exams/{neon_env['test'].pk}/diagnostics/"
    regrade_url = f"/api/v1/ecosystem/exams/{neon_env['test'].pk}/regrade/"

    for actor in (neon_env["student"], neon_env["teacher_b"]):
        c = _client(actor)
        assert c.get(diag_url).status_code == 403
        assert c.post(regrade_url, {}, format="json").status_code == 403

    sa = _client(neon_env["superadmin"])
    diag = sa.get(diag_url)
    assert diag.status_code == 200
    items = diag.json()["item_diagnostics"]
    assert len(items) == 2
    assert items[0]["question_id"] == neon_env["q1"].pk
    assert items[0]["current_correct_answer"] == "A"

    # Inline key edit: flip Q1 correct key from A -> B and regrade
    regrade = sa.post(
        regrade_url,
        {"key_updates": [{"question_id": neon_env["q1"].pk, "correct_answer": "B"}]},
        format="json",
    )
    assert regrade.status_code == 200
    body = regrade.json()
    assert body["regraded_count"] == 1
    assert body["updated_keys"][0]["correct_answer"] == "B"
    ans1.refresh_from_db()
    assert ans1.is_correct is True
    assert AdministrativeAuditEvent.objects.filter(action="exam_regrade", subject_id=neon_env["test"].pk).exists()


def test_superadmin_essay_rubric_crud_and_failed_ai_retry_with_rbac(neon_env):
    rubrics_url = "/api/v1/panel/essay-rubrics/"
    failed_url = "/api/v1/panel/essay-rubrics/failed-submissions/"

    topic = EssayTopic.objects.create(
        title="Neon Essay Topic",
        description="Describe modern education.",
        category="ona_tili",
        is_active=True,
    )
    failed_sub = EssaySubmission.objects.create(
        student=neon_env["student"],
        topic=topic,
        essay_text="Sample essay text with enough content for retry.",
        word_count=120,
        status=EssaySubmission.Status.ERROR,
        error_message="Provider timeout",
    )
    retry_url = f"/api/v1/panel/essay-rubrics/submissions/{failed_sub.pk}/retry-ai/"

    # Strict 403 for student & teacher
    for actor in (neon_env["student"], neon_env["teacher_a"]):
        c = _client(actor)
        assert c.get(rubrics_url).status_code == 403
        assert c.post(rubrics_url, {"name": "X", "slug": "x"}, format="json").status_code == 403
        assert c.get(failed_url).status_code == 403
        assert c.post(retry_url).status_code == 403

    sa = _client(neon_env["superadmin"])
    created = sa.post(
        rubrics_url,
        {
            "name": "Neon Ona Tili Rubric",
            "slug": "neon-ona-tili",
            "subject": "uzbek",
            "language": "uz",
            "is_active": True,
            "criteria": [
                {"code": "content", "name": "Mazmun", "max_score": 12, "order": 1, "is_active": True},
                {"code": "grammar", "name": "Imlo", "max_score": 12, "order": 2, "is_active": True},
            ],
        },
        format="json",
    )
    assert created.status_code == 201
    rid = created.json()["id"]
    assert created.json()["max_total_score"] == 24.0

    patched = sa.patch(f"{rubrics_url}{rid}/", {"is_active": False}, format="json")
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False

    assert sa.delete(f"{rubrics_url}{rid}/").status_code == 204
    assert not EssayRubric.objects.filter(pk=rid).exists()

    # Failed submissions list + 1-click AI retry
    failed_res = sa.get(failed_url)
    assert failed_res.status_code == 200
    assert any(row["id"] == failed_sub.pk and row["status"] == "GRADING_FAILED_RETRYABLE" for row in failed_res.json()["results"])

    with patch("apps.essays.services.start_grading", return_value={"success": True, "mode": "celery"}) as mock_grade:
        retried = sa.post(retry_url)
    assert retried.status_code == 202
    assert retried.json()["status"] == "AI_PENDING"
    mock_grade.assert_called_once()
    assert AdministrativeAuditEvent.objects.filter(action="essay_ai_retry", subject_id=failed_sub.pk).exists()
    assert AdministrativeAuditEvent.objects.filter(action="essay_rubric_create", subject_id=rid).exists()


def test_superadmin_center_analytics_excel_teacher_center_titul_and_audit_trail(neon_env):
    UnifiedExamResult.objects.create(
        source_key=f"neon:res:{neon_env['student'].pk}",
        user=neon_env["student"],
        center=neon_env["center_a"],
        teacher=neon_env["teacher_a"],
        group=neon_env["group"],
        exam=neon_env["test"],
        subject_code="ona_tili",
        source_mode=UnifiedExamResult.SourceMode.RASCH_MOCK,
        status=UnifiedExamResult.Status.GRADED,
        raw_score=18,
        max_score=20,
        score_pct=90.0,
        accuracy_pct=90.0,
        t_score_75=67.5,
        grade_label="A",
        completed_at=timezone.now(),
    )

    # Center analytics & formula-safe Excel
    assert _client(neon_env["student"]).get("/api/v1/ecosystem/center/analytics/").status_code == 403
    assert _client(neon_env["center_owner"]).get(f"/api/v1/ecosystem/center/analytics/?center_id={neon_env['center_b'].pk}").status_code == 403

    sa = _client(neon_env["superadmin"])
    ana = sa.get("/api/v1/ecosystem/center/analytics/?center_id=all")
    assert ana.status_code == 200
    assert ana.json()["completed_exams"] >= 1

    xlsx = sa.get("/api/v1/ecosystem/center/export-excel/?center_id=all")
    assert xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx.content))
    ws_teachers = wb["Ustozlar"]
    teacher_names = [ws_teachers.cell(r, 2).value for r in range(2, ws_teachers.max_row + 1)]
    # Formula-injection check: "=SUM(1,2) TeacherA" MUST be prefixed with "'"
    assert any(isinstance(v, str) and v.startswith("'=SUM(1,2)") for v in teacher_names)

    # Superadmin assigns teacher_a to center_b + grants Titul with limit & expiry
    assign_res = sa.post(
        "/api/v1/panel/teachers/assign/",
        {
            "teacher_id": neon_env["teacher_a"].pk,
            "branch_id": None,
            "center_id": neon_env["center_b"].pk,
            "subject": "uzbek",
            "can_create_test": True,
            "can_create_essay_topic": True,
            "is_active": True,
        },
        format="json",
    )
    assert assign_res.status_code == 200
    assert assign_res.json()["teacher"]["center_id"] == neon_env["center_b"].pk

    grant_res = sa.post(
        f"/api/v1/panel/teachers/{neon_env['teacher_a'].pk}/grants/",
        {
            "feature": TeacherFeatureGrant.Feature.TITUL_OMR,
            "is_active": True,
            "monthly_scan_limit": 250,
            "expires_at": "2027-06-01T23:59:59Z",
        },
        format="json",
    )
    assert grant_res.status_code in (200, 201)
    assert grant_res.json()["monthly_scan_limit"] == 250
    assert grant_res.json()["expires_at"] is not None

    # Audit events endpoint: strict IsEcosystemSuperadmin (403 for student, teacher, center_admin)
    audit_url = "/api/v1/panel/ecosystem/audit-events/"
    for non_super in (neon_env["student"], neon_env["teacher_a"], neon_env["center_owner"]):
        assert _client(non_super).get(audit_url).status_code == 403

    audit_res = sa.get(f"{audit_url}?action=teacher_grant_enable&limit=50")
    assert audit_res.status_code == 200
    audit_body = audit_res.json()
    assert audit_body["count"] >= 1
    assert all(ev["action"] == "teacher_grant_enable" for ev in audit_body["results"])
    assert audit_body["results"][0]["actor_email"] == neon_env["superadmin"].email
