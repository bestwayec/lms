"""Sprint 1 verification suite for GRANDEC Test Ecosystem 2.0."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.core.management import call_command
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, Profile, User
from apps.courses.models import Course, StudentGroup
from apps.exam_ecosystem.models import SubjectExamProfile, UnifiedExamResult
from apps.exam_ecosystem.profiles import ensure_default_subject_profiles
from apps.exam_ecosystem.services import sync_attempt_to_unified_result
from apps.organizations.models import LearningCenter
from apps.results.models import Result
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt
from apps.tests.services import SubmitAttemptService


@pytest.fixture
def eco_setup(db):
    ensure_default_subject_profiles()

    superadmin = User.objects.create_superuser(
        email="super@grandec.test",
        password="StrongPassword123!",
        first_name="Super",
        last_name="Admin",
        role=User.Role.ADMIN,
    )
    center_a_owner = User.objects.create_user(
        email="owner_a@grandec.test",
        password="StrongPassword123!",
        first_name="Owner",
        last_name="A",
        role=User.Role.CENTER_ADMIN,
    )
    center_b_owner = User.objects.create_user(
        email="owner_b@grandec.test",
        password="StrongPassword123!",
        first_name="Owner",
        last_name="B",
        role=User.Role.CENTER_ADMIN,
    )
    center_a = LearningCenter.objects.create(name="Center A", owner=center_a_owner)
    center_b = LearningCenter.objects.create(name="Center B", owner=center_b_owner)
    center_a_owner.learning_center = center_a
    center_a_owner.save(update_fields=["learning_center"])
    center_b_owner.learning_center = center_b
    center_b_owner.save(update_fields=["learning_center"])

    teacher_a = User.objects.create_user(
        email="teacher_a@grandec.test",
        password="StrongPassword123!",
        first_name="Teacher",
        last_name="A",
        role=User.Role.TEACHER,
        learning_center=center_a,
    )
    student = User.objects.create_user(
        email="student@grandec.test",
        password="StrongPassword123!",
        first_name="Test",
        last_name="Student",
        role=User.Role.STUDENT,
        learning_center=center_a,
    )
    student_b = User.objects.create_user(
        email="student_b@grandec.test",
        password="StrongPassword123!",
        first_name="Other",
        last_name="Student",
        role=User.Role.STUDENT,
        learning_center=center_b,
    )
    Profile.objects.get_or_create(user=student)
    Profile.objects.get_or_create(user=student_b)

    course = Course.objects.create(
        title="Ona tili Core",
        slug="ona-tili-core",
        description="Ona tili course for Sprint 1 tests",
        teacher=teacher_a,
        status=Course.Status.PUBLISHED,
    )
    StudentGroup.objects.create(name="Group A1", teacher=teacher_a, subject="uzbek")

    test_uz = Test.objects.create(
        title="Ona tili Rasch Mock",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        time_limit_minutes=120,
    )
    q1 = Question.objects.create(
        test=test_uz,
        text="Q1?",
        question_type=Question.QuestionType.SINGLE_CHOICE,
        points=Decimal("1.00"),
        position=1,
    )
    c1 = Choice.objects.create(question=q1, text="A", is_correct=True, position=1)
    Choice.objects.create(question=q1, text="B", is_correct=False, position=2)

    test_chem = Test.objects.create(
        title="Kimyo Rasch Mock",
        course=course,
        subject="chemistry",
        status=Test.Status.PUBLISHED,
        time_limit_minutes=120,
    )

    return {
        "superadmin": superadmin,
        "center_a": center_a,
        "center_b": center_b,
        "owner_a": center_a_owner,
        "owner_b": center_b_owner,
        "teacher_a": teacher_a,
        "student": student,
        "student_b": student_b,
        "course": course,
        "test_uz": test_uz,
        "test_chem": test_chem,
        "q1": q1,
        "c1": c1,
    }


def _client(user=None, lang="uz"):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    client.credentials(HTTP_ACCEPT_LANGUAGE=lang)
    return client


def test_subject_exam_profile_defaults_and_admin_patch_audit(eco_setup):
    assert SubjectExamProfile.objects.count() == 9
    for code in ("ona_tili", "ingliz_tili"):
        assert SubjectExamProfile.objects.get(subject_code=code).has_essay_module is True
    for code in ("kimyo", "biologiya", "huquq", "matematika", "fizika", "tarix", "geografiya"):
        assert SubjectExamProfile.objects.get(subject_code=code).has_essay_module is False

    # Non-admin must get 403
    student_res = _client(eco_setup["student"]).patch(
        "/api/v1/panel/ecosystem/subject-profiles/kimyo/",
        {"default_rasch_duration_minutes": 90},
        format="json",
    )
    assert student_res.status_code == 403

    # Superadmin can patch and audit event is recorded
    admin_res = _client(eco_setup["superadmin"]).patch(
        "/api/v1/panel/ecosystem/subject-profiles/kimyo/",
        {
            "default_rasch_duration_minutes": 90,
            "allowed_duration_presets": [30, 60, 90, 120],
            "allow_unlimited_practice": True,
        },
        format="json",
    )
    assert admin_res.status_code == 200
    assert admin_res.data["default_rasch_duration_minutes"] == 90
    assert admin_res.data["allowed_duration_presets"] == [30, 60, 90, 120]
    assert AdministrativeAuditEvent.objects.filter(
        actor_id=eco_setup["superadmin"].pk,
        action="subject_profile_update",
    ).exists()

    # Invalid duration rejected
    bad_res = _client(eco_setup["superadmin"]).patch(
        "/api/v1/panel/ecosystem/subject-profiles/kimyo/",
        {"default_rasch_duration_minutes": 999},
        format="json",
    )
    assert bad_res.status_code == 400
    assert bad_res.data["code"] == "INVALID_DURATION"


def test_active_subject_switch_and_409_attempt_lock(eco_setup):
    student = eco_setup["student"]
    c = _client(student, lang="en")

    # Normal switch succeeds
    res = c.patch(
        "/api/v1/profile/active-subject/",
        {"subject_code": "kimyo", "exam_type": "milliy_sertifikat", "target_grade": "A+"},
        format="json",
    )
    assert res.status_code == 200
    assert res.data["subject_code"] == "kimyo"
    assert res.data["subject_capabilities"]["has_essay_module"] is False

    # Exposed in /api/auth/me/ and /api/v1/auth/capabilities/
    me = c.get("/api/auth/me/")
    assert me.status_code == 200
    assert me.data["active_subject_code"] == "kimyo"
    assert me.data["subject_capabilities"]["has_essay_module"] is False

    caps = c.get("/api/v1/auth/capabilities/")
    assert caps.status_code == 200
    assert caps.data["active_subject_code"] == "kimyo"
    assert caps.data["subject_capabilities"]["has_essay_module"] is False

    # Active IN_PROGRESS attempt locks switching with 409 in uz/ru/en
    attempt = TestAttempt.objects.create(
        test=eco_setup["test_uz"],
        student=student,
        status=TestAttempt.Status.IN_PROGRESS,
    )
    for lang, expected_word in [("uz", "Faol"), ("ru", "активный"), ("en", "active")]:
        locked = _client(student, lang=lang).patch(
            "/api/v1/profile/active-subject/",
            {"subject_code": "ona_tili"},
            format="json",
        )
        assert locked.status_code == 409
        assert locked.data["code"] == "ACTIVE_ATTEMPT_IN_PROGRESS"
        assert locked.data["attempt_id"] == attempt.pk
        assert expected_word.lower() in locked.data["detail"].lower()

    # Legacy switch-subject endpoint also enforces the 409 lock
    legacy = _client(student, lang="uz").post(
        "/api/v1/profile/switch-subject/",
        {"subject": "uzbek"},
        format="json",
    )
    assert legacy.status_code == 409
    assert legacy.data["code"] == "ACTIVE_ATTEMPT_IN_PROGRESS"


def test_essay_subject_guard_allows_only_ona_tili_and_ingliz_tili(eco_setup):
    student = eco_setup["student"]

    for blocked in ("kimyo", "matematika", "huquq"):
        sw = _client(student, lang="en").patch(
            "/api/v1/profile/active-subject/",
            {"subject_code": blocked},
            format="json",
        )
        assert sw.status_code == 200

        res_custom = _client(student, lang="en").post(
            "/api/v1/essays/custom/",
            {"title": "Test Title", "text": "word " * 60},
            format="json",
        )
        assert res_custom.status_code == 403
        assert res_custom.data["code"] == "ESSAY_NOT_SUPPORTED_FOR_SUBJECT"
        assert res_custom.data["subject_code"] == blocked

        res_draft = _client(student, lang="ru").post(
            "/api/v1/essays/ielts/draft/",
            {"essay_text": "draft text", "task_type": "ielts_ac_task2"},
            format="json",
        )
        assert res_draft.status_code == 403
        assert res_draft.data["code"] == "ESSAY_NOT_SUPPORTED_FOR_SUBJECT"

        res_grade = _client(student, lang="uz").post(
            "/api/v1/essays/ielts/grade/",
            {"essay_text": "essay body"},
            format="json",
        )
        assert res_grade.status_code == 403
        assert res_grade.data["code"] == "ESSAY_NOT_SUPPORTED_FOR_SUBJECT"

    # Switching to ona_tili passes the subject guard (may return 400 for short text, never 403 ESSAY_NOT_SUPPORTED)
    for allowed in ("ona_tili", "ingliz_tili"):
        _client(student).patch(
            "/api/v1/profile/active-subject/",
            {"subject_code": allowed},
            format="json",
        )
        res = _client(student).post(
            "/api/v1/essays/ielts/draft/",
            {"essay_text": "allowed draft", "task_type": "ielts_ac_task2"},
            format="json",
        )
        assert res.status_code != 403


def test_unified_result_auto_sync_summary_bounded_queries_and_history(eco_setup):
    student = eco_setup["student"]
    other_student = eco_setup["student_b"]

    attempt = TestAttempt.objects.create(
        test=eco_setup["test_uz"],
        student=student,
        status=TestAttempt.Status.IN_PROGRESS,
    )
    ans = StudentAnswer.objects.create(attempt=attempt, question=eco_setup["q1"])
    ans.selected_choices.add(eco_setup["c1"])

    SubmitAttemptService.execute(attempt.pk, student)

    # Idempotent: calling sync twice NEVER duplicates rows
    sync_attempt_to_unified_result(attempt.pk)
    assert UnifiedExamResult.objects.filter(source_key=f"attempt:{attempt.pk}").count() == 1

    # Add a second result in chemistry so archive has 2 subjects
    chem_attempt = TestAttempt.objects.create(
        test=eco_setup["test_chem"],
        student=student,
        status=TestAttempt.Status.COMPLETED,
        completed_at=timezone.now(),
    )
    Result.objects.create(
        attempt=chem_attempt,
        student=student,
        test=eco_setup["test_chem"],
        course=eco_setup["course"],
        total_questions=10,
        correct_answers=8,
        wrong_answers=2,
        unanswered=0,
        score=Decimal("8.00"),
        max_score=Decimal("10.00"),
        percentage=Decimal("80.00"),
        is_passed=True,
        rasch_score=Decimal("64.50"),
        rasch_grade="A",
        rasch_mode="practice",
    )
    sync_attempt_to_unified_result(chem_attempt.pk)

    c = _client(student, lang="uz")
    with CaptureQueriesContext(connection) as ctx:
        summary = c.get("/api/v1/ecosystem/results/summary/?subject=ona_tili")
    assert summary.status_code == 200
    assert summary.data["subject_code"] == "ona_tili"
    assert summary.data["total_attempts"] == 1
    assert len(ctx) <= 8

    # All-subjects history preserves both ona_tili and kimyo
    hist = c.get("/api/v1/ecosystem/results/history/")
    assert hist.status_code == 200
    assert hist.data["total"] == 2
    assert hist.data["subject_counts"]["ona_tili"] == 1
    assert hist.data["subject_counts"]["kimyo"] == 1

    # Detail RBAC: owner can view, stranger gets 403
    row_id = hist.data["results"][0]["id"]
    assert c.get(f"/api/v1/ecosystem/results/{row_id}/").status_code == 200
    assert _client(other_student).get(f"/api/v1/ecosystem/results/{row_id}/").status_code == 403

    # Backfill dry-run & apply are idempotent
    call_command("backfill_unified_results")
    call_command("backfill_unified_results", "--apply")
    assert UnifiedExamResult.objects.filter(source_key=f"attempt:{attempt.pk}").count() == 1


def test_multi_tenant_center_overview_isolation(eco_setup):
    UnifiedExamResult.objects.create(
        user=eco_setup["student"],
        center=eco_setup["center_a"],
        teacher=eco_setup["teacher_a"],
        subject_code="ona_tili",
        source_mode="rasch_mock",
        status="GRADED",
        title="Mock A",
        source_key="attempt:synth-a",
        t_score_75=Decimal("68.00"),
        grade_label="A+",
        score_pct=Decimal("90.00"),
        completed_at=timezone.now(),
    )
    UnifiedExamResult.objects.create(
        user=eco_setup["student_b"],
        center=eco_setup["center_b"],
        subject_code="kimyo",
        source_mode="rasch_mock",
        status="GRADED",
        title="Mock B",
        source_key="attempt:synth-b",
        t_score_75=Decimal("55.00"),
        grade_label="B",
        score_pct=Decimal("70.00"),
        completed_at=timezone.now(),
    )

    # Center A owner sees ONLY Center A
    res_a = _client(eco_setup["owner_a"]).get("/api/v1/ecosystem/center/overview/")
    assert res_a.status_code == 200
    assert res_a.data["center_id"] == eco_setup["center_a"].pk
    assert res_a.data["submitted_exam_count"] == 1
    assert res_a.data["grade_distribution"]["A+"] == 1
    assert res_a.data["grade_distribution"]["B"] == 0

    # Cross-center request rejected with 403
    cross = _client(eco_setup["owner_a"]).get(
        f"/api/v1/ecosystem/center/overview/?center_id={eco_setup['center_b'].pk}"
    )
    assert cross.status_code == 403
    assert cross.data["code"] == "CENTER_ACCESS_DENIED"

    # Student rejected with 403
    assert _client(eco_setup["student"]).get("/api/v1/ecosystem/center/overview/").status_code == 403

    # Superadmin sees platform-wide and any specific center
    sup_all = _client(eco_setup["superadmin"]).get("/api/v1/ecosystem/center/overview/")
    assert sup_all.status_code == 200
    assert sup_all.data["scope"] == "platform"
    assert sup_all.data["submitted_exam_count"] == 2
    assert len(sup_all.data["centers"]) >= 2

    sup_b = _client(eco_setup["superadmin"]).get(
        f"/api/v1/ecosystem/center/overview/?center_id={eco_setup['center_b'].pk}"
    )
    assert sup_b.status_code == 200
    assert sup_b.data["submitted_exam_count"] == 1
    assert sup_b.data["grade_distribution"]["B"] == 1
