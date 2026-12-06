"""Phase 3A Exit Gate: Superadmin Full Control 6.0 (Lifecycle, Permanent Delete, Reconciliation & Safeguards)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import os
import time
import uuid

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, EducationalXPEvent, User
from apps.arena.models import ArenaQuestion, ArenaRoom, Tournament, TournamentParticipant
from apps.attendance.models import (
    AttendanceAuditLog,
    AttendanceRecord,
    AttendanceSession,
    GroupNotificationDestination,
)
from apps.courses.group_service import add_student_to_group
from apps.courses.models import (
    Category,
    ClassroomTelegramMember,
    Course,
    Homework,
    HomeworkSubmission,
    Lesson,
    Module,
    StudentGroup,
    Subject,
)
from apps.essays.models import EssayAssignment, EssaySubmission, EssayTopic
from apps.organizations.models import CenterBranch, LearningCenter
from apps.payments.models import PaymentHistory, SubscriptionPlan, UserSubscription
from apps.results.models import Certificate, ManualAssessmentResult, Result
from apps.speaking.models import SpeakingTopic
from apps.tests.models import (
    Choice,
    ConversionJob,
    ConversionSource,
    ExamScoringProfile,
    ExamWrittenBridge,
    Question,
    RashCalibration,
    RashExamPackage,
    ReviewCard,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.reconciliation import reconcile_academic_change
from apps.tests.services import SubmitAttemptService
from apps.tuition.models import StudentTuition
from apps.vocabulary.models import GrammarCategory, GrammarExercise, VocabularyPack
from apps.weekly_reports.models import WeeklyGroupReport, WeeklyReportDelivery, WeeklyStudentReport
from apps.weekly_reports.services import previous_week_bounds

pytestmark = pytest.mark.django_db
PASSWORD = "Superadmin-Phase3A-Password-1!"
RC_BASE = "/api/v1/panel/resources"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture
def superadmin():
    return User.objects.create_superuser(email="p3a-superadmin@example.test", password=PASSWORD)


@pytest.fixture
def regular_admin():
    return User.objects.create_user(
        email="p3a-staffadmin@example.test",
        role=User.Role.ADMIN,
        is_staff=True,
        password=PASSWORD,
    )


@pytest.fixture
def teacher():
    return User.objects.create_user(email="p3a-teacher@example.test", role=User.Role.TEACHER, password=PASSWORD)


@pytest.fixture
def teacher_b():
    return User.objects.create_user(email="p3a-teacher-b@example.test", role=User.Role.TEACHER, password=PASSWORD)


@pytest.fixture
def student():
    return User.objects.create_user(email="p3a-student@example.test", role=User.Role.STUDENT, password=PASSWORD)


@pytest.fixture
def unrelated_student():
    return User.objects.create_user(email="p3a-unrelated@example.test", role=User.Role.STUDENT, password=PASSWORD)


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _rc_delete(client, resource: str, pk: int, **extra):
    cache.clear()
    payload = {
        "reason": "Phase 3A verified administrative permanent deletion",
        "confirmation": f"DELETE {resource} {pk}",
        "password": PASSWORD,
    }
    payload.update(extra)
    return client.post(f"{RC_BASE}/{resource}/{pk}/delete/", payload, format="json")


# ---------------------------------------------------------------------------
# 1. User Lifecycle: Students, Teachers & Administrators (CRUD + Permanent Delete + Last Superadmin Guard)
# ---------------------------------------------------------------------------
def test_user_crud_and_permanent_delete_across_student_teacher_admin_roles(
    superadmin, regular_admin, teacher, unrelated_student
):
    owner = _client(superadmin)
    staff = _client(regular_admin)

    # Non-superuser staff CANNOT create admin/superuser accounts
    denied_admin = staff.post(
        "/api/v1/panel/users/",
        {
            "email": "blocked-admin@example.test",
            "password": PASSWORD,
            "role": "admin",
            "reason": "Attempting unauthorized privilege escalation",
        },
        format="json",
    )
    assert denied_admin.status_code == 403

    # Superadmin creates Student, Teacher, and Administrator accounts
    created_ids = {}
    for role, extra in (
        ("student", {"first_name": "Ali", "last_name": "Valiyev"}),
        ("teacher", {"first_name": "Dilnoza", "last_name": "Karimova"}),
        ("admin", {"first_name": "Temp", "last_name": "Operator", "is_staff": True}),
    ):
        resp = owner.post(
            "/api/v1/panel/users/",
            {
                "email": f"p3a-created-{role}@example.test",
                "password": PASSWORD,
                "role": role,
                "reason": f"Provisioning Phase 3A {role} lifecycle account",
                **extra,
            },
            format="json",
        )
        assert resp.status_code == 201, resp.data
        created_ids[role] = resp.data["id"]

        # Read detail (never leaks password hash or auth tokens)
        detail = owner.get(f"/api/v1/panel/users/{created_ids[role]}/")
        assert detail.status_code == 200
        assert "password" not in detail.data
        assert any(ev["action"] == "account.created" for ev in detail.data["audit"])

        # Update profile
        upd = owner.patch(
            f"/api/v1/panel/users/{created_ids[role]}/",
            {"first_name": f"Updated-{role}"},
            format="json",
        )
        assert upd.status_code == 200
        assert upd.data["first_name"] == f"Updated-{role}"

    # Permanently delete each created account after deactivating + fresh impact preview token
    for role, uid in created_ids.items():
        cache.clear()
        path = f"/api/v1/panel/users/{uid}/permanent-delete/"
        # Active accounts are rejected first
        active_preview = owner.get(path).data
        assert active_preview["eligible"] is False
        assert active_preview["code"] == "account_active"

        # Deactivate account
        assert owner.post(f"/api/v1/panel/users/{uid}/block/", {"active": False}, format="json").status_code == 200

        # Fresh preview exposes impact_digest and review_token
        preview = owner.get(path).data
        assert preview["eligible"] is True
        assert preview["impact_digest"]
        assert preview["review_token"]

        # Stale/missing review_token rejected for admin & whenever review_token key is supplied
        stale = owner.post(
            path,
            {
                "reason": "Removing disposable Phase 3A test account",
                "confirmation": f"DELETE ACCOUNT {uid}",
                "password": PASSWORD,
                "review_token": "forged-stale-token",
            },
            format="json",
        )
        assert stale.status_code == 409
        assert stale.data["code"] == "review_changed"

        # Valid deletion succeeds and creates immutable audit record
        deleted = owner.post(
            path,
            {
                "reason": "Removing disposable Phase 3A test account",
                "confirmation": f"DELETE ACCOUNT {uid}",
                "password": PASSWORD,
                "review_token": preview["review_token"],
            },
            format="json",
        )
        assert deleted.status_code == 204
        assert not User.objects.filter(pk=uid).exists()
        assert AdministrativeAuditEvent.objects.filter(
            subject_id=uid, action="account.permanent_delete"
        ).exists()

    # Unrelated users survived completely untouched
    assert User.objects.filter(pk__in=[superadmin.pk, teacher.pk, unrelated_student.pk]).count() == 3


def test_last_active_superadmin_and_audit_actor_strictly_protected(superadmin):
    owner = _client(superadmin)

    # Last active superadmin cannot self-block, self-demote, or self-delete
    assert owner.post(f"/api/v1/panel/users/{superadmin.pk}/block/", {"active": False}, format="json").status_code == 400
    assert owner.post(f"/api/v1/panel/users/{superadmin.pk}/role/", {"role": "student"}, format="json").status_code == 400
    preview = owner.get(f"/api/v1/panel/users/{superadmin.pk}/permanent-delete/").data
    assert preview["eligible"] is False
    assert preview["code"] == "protected_account"
    assert owner.post(
        f"/api/v1/panel/users/{superadmin.pk}/permanent-delete/",
        {
            "reason": "Attempt deleting last active superadmin",
            "confirmation": f"DELETE ACCOUNT {superadmin.pk}",
            "password": PASSWORD,
        },
        format="json",
    ).status_code == 400

    # Admin who authored audit events cannot be permanently deleted (audit provenance retained)
    auditor_admin = User.objects.create_user(
        email="p3a-auditor@example.test", role=User.Role.ADMIN, is_staff=True, is_active=False, password=PASSWORD
    )
    AdministrativeAuditEvent.objects.create(
        actor_id=auditor_admin.pk, subject_id=0, action="test.audit_provenance", reason="Authored audit record"
    )
    audit_preview = owner.get(f"/api/v1/panel/users/{auditor_admin.pk}/permanent-delete/").data
    assert audit_preview["eligible"] is False
    assert audit_preview["code"] == "retained_audit_actor"


# ---------------------------------------------------------------------------
# 2. Reviewed Dependency Handling: Reassignment, Detachment, Cascade & Bulk Ops
# ---------------------------------------------------------------------------
def test_reviewed_dependency_reassignment_detachment_cascade_and_bulk_ops(
    superadmin, teacher, teacher_b, student, unrelated_student
):
    owner = _client(superadmin)

    # --- A. Reassignment Mode (Center -> Center, Branch -> Branch within same center, Course -> Course) ---
    c1 = LearningCenter.objects.create(name="North Center", slug="p3a-north", owner=superadmin, is_active=True)
    c2 = LearningCenter.objects.create(name="South Center", slug="p3a-south", owner=superadmin, is_active=True)
    b1 = CenterBranch.objects.create(center=c1, name="North B1", slug="p3a-nb1", is_active=True)
    b2 = CenterBranch.objects.create(center=c1, name="North B2", slug="p3a-nb2", is_active=True)
    b_south = CenterBranch.objects.create(center=c2, name="South B1", slug="p3a-sb1", is_active=True)
    grp = StudentGroup.objects.create(name="North Group", teacher=teacher, branch=b1)
    student.learning_center = c1
    student.branch = b1
    student.save(update_fields=["learning_center", "branch"])

    # Cross-center branch reassignment is strictly rejected (tenant isolation)
    cross_center = owner.get(
        f"{RC_BASE}/branches/{b1.pk}/delete/?dependency_mode=reassign&reassign_to_id={b_south.pk}"
    )
    assert cross_center.status_code == 409
    assert cross_center.data["code"] == "cross_center_reassign"

    # Same-center branch reassignment preview & execution
    b_plan = owner.get(
        f"{RC_BASE}/branches/{b1.pk}/delete/?dependency_mode=reassign&reassign_to_id={b2.pk}"
    ).data
    assert b_plan["eligible"] is True
    assert b_plan["impact_summary"]["reassigned_count"] >= 2
    assert b_plan["review_token"]

    # Missing token rejected
    assert _rc_delete(owner, "branches", b1.pk, dependency_mode="reassign", reassign_to_id=b2.pk).status_code == 409

    # Valid reassigned delete moves group + student to b2 cleanly
    b_del = _rc_delete(
        owner,
        "branches",
        b1.pk,
        dependency_mode="reassign",
        reassign_to_id=b2.pk,
        review_token=b_plan["review_token"],
    )
    assert b_del.status_code == 200, b_del.data
    assert not CenterBranch.objects.filter(pk=b1.pk).exists()
    grp.refresh_from_db()
    student.refresh_from_db()
    assert grp.branch_id == b2.pk
    assert student.branch_id == b2.pk

    # Center reassignment clears _center_guard and moves b2 + student to c2
    assert owner.get(f"{RC_BASE}/centers/{c1.pk}/delete/").data["eligible"] is False
    c_plan = owner.get(
        f"{RC_BASE}/centers/{c1.pk}/delete/?dependency_mode=reassign&reassign_to_id={c2.pk}"
    ).data
    assert c_plan["eligible"] is True
    c_del = _rc_delete(
        owner,
        "centers",
        c1.pk,
        dependency_mode="reassign",
        reassign_to_id=c2.pk,
        review_token=c_plan["review_token"],
    )
    assert c_del.status_code == 200, c_del.data
    assert not LearningCenter.objects.filter(pk=c1.pk).exists()
    b2.refresh_from_db()
    student.refresh_from_db()
    assert b2.center_id == c2.pk
    assert student.learning_center_id == c2.pk

    # Course reassignment preserves Module & Test
    course_old = Course.objects.create(title="Old Course", slug="p3a-old-course", teacher=teacher)
    course_new = Course.objects.create(title="New Course", slug="p3a-new-course", teacher=teacher)
    mod = Module.objects.create(course=course_old, title="Module 1", position=1)
    course_test = Test.objects.create(title="Moved Test", course=course_old, created_by=teacher, status="draft")
    cr_plan = owner.get(
        f"{RC_BASE}/courses/{course_old.pk}/delete/?dependency_mode=reassign&reassign_to_id={course_new.pk}"
    ).data
    assert cr_plan["eligible"] is True
    assert _rc_delete(
        owner,
        "courses",
        course_old.pk,
        dependency_mode="reassign",
        reassign_to_id=course_new.pk,
        review_token=cr_plan["review_token"],
    ).status_code == 200
    mod.refresh_from_db()
    course_test.refresh_from_db()
    assert mod.course_id == course_new.pk
    assert course_test.course_id == course_new.pk

    # --- B. Detachment Mode (Group detaches members, Telegram link, assigned Test, VocabularyPack) ---
    detach_group = StudentGroup.objects.create(
        name="Detach Classroom", teacher=teacher, telegram_chat_id=-100999888, telegram_chat_title="Detach Chat"
    )
    detach_group.students.add(student)
    ClassroomTelegramMember.objects.create(group=detach_group, telegram_user_id=10101, user=student)
    assigned_test = Test.objects.create(
        title="Assigned Detached Test", course=course_new, created_by=teacher, assigned_group=detach_group
    )
    vpack = VocabularyPack.objects.create(
        teacher=teacher, group=detach_group, title="Detached Vocab", raw_words_text="atom"
    )

    d_plan = owner.get(f"{RC_BASE}/groups/{detach_group.pk}/delete/?dependency_mode=detach").data
    assert d_plan["eligible"] is True
    assert d_plan["impact_summary"]["detached_count"] >= 3
    d_del = _rc_delete(
        owner, "groups", detach_group.pk, dependency_mode="detach", review_token=d_plan["review_token"]
    )
    assert d_del.status_code == 200, d_del.data
    assert not StudentGroup.objects.filter(pk=detach_group.pk).exists()
    assigned_test.refresh_from_db()
    vpack.refresh_from_db()
    assert assigned_test.assigned_group_id is None
    assert vpack.group_id is None
    assert User.objects.filter(pk=student.pk).exists()

    # --- C. Eligible Cascading Removal Mode (Tournament with participants, Stale WeeklyReport with delivery) ---
    tourn = Tournament.objects.create(
        title="Finished Cup",
        test=course_test,
        scheduled_at=timezone.now() - timedelta(days=1),
        status=Tournament.Status.FINISHED,
    )
    TournamentParticipant.objects.create(tournament=tourn, user=student, score=Decimal("10.00"))
    # Default mode blocks because TournamentParticipant is academic history
    assert owner.get(f"{RC_BASE}/tournaments/{tourn.pk}/delete/").data["eligible"] is False
    # Cascade mode allows reviewed removal with fresh token
    t_plan = owner.get(f"{RC_BASE}/tournaments/{tourn.pk}/delete/?dependency_mode=cascade").data
    assert t_plan["eligible"] is True
    assert t_plan["impact_summary"]["selected_count"] == 1
    assert _rc_delete(
        owner, "tournaments", tourn.pk, dependency_mode="cascade", review_token=t_plan["review_token"]
    ).status_code == 200
    assert not Tournament.objects.filter(pk=tourn.pk).exists()
    assert not TournamentParticipant.objects.filter(tournament_id=tourn.pk).exists()
    assert User.objects.filter(pk=student.pk).exists()

    # --- D. Bulk Operations (bulk-review, bulk-delete atomic rollback on stale token, bulk-action transfer) ---
    g_bulk_1 = StudentGroup.objects.create(name="Bulk G1", teacher=teacher)
    g_bulk_2 = StudentGroup.objects.create(name="Bulk G2", teacher=teacher)
    transfer_res = owner.post(
        f"{RC_BASE}/groups/bulk-action/",
        {
            "ids": [g_bulk_1.pk, g_bulk_2.pk],
            "action": "transfer",
            "owner_id": teacher_b.pk,
            "reason": "Reassigning two groups to successor teacher",
        },
        format="json",
    )
    assert transfer_res.status_code == 200
    assert transfer_res.data["count"] == 2
    assert StudentGroup.objects.filter(pk__in=[g_bulk_1.pk, g_bulk_2.pk], teacher=teacher_b).count() == 2

    bulk_ids = [g_bulk_1.pk, g_bulk_2.pk]
    breview = owner.post(f"{RC_BASE}/groups/bulk-review/", {"ids": bulk_ids}, format="json").data
    assert set(breview["eligible"]) == set(bulk_ids)
    assert len(breview["review_tokens"]) == 2

    # Stale token in batch rolls back the entire batch atomically
    bad_tokens = {str(g_bulk_1.pk): breview["review_tokens"][g_bulk_1.pk], str(g_bulk_2.pk): "bad-token"}
    bad_bulk = owner.post(
        f"{RC_BASE}/groups/bulk-delete/",
        {
            "ids": bulk_ids,
            "archived_only": False,
            "review_tokens": bad_tokens,
            "confirmation": breview["confirmation"],
            "reason": "Testing atomic rollback on stale bulk token",
            "password": PASSWORD,
        },
        format="json",
    )
    assert bad_bulk.status_code == 409
    assert StudentGroup.objects.filter(pk__in=bulk_ids).count() == 2

    # Valid bulk delete removes both cleanly
    good_tokens = {str(k): v for k, v in breview["review_tokens"].items()}
    ok_bulk = owner.post(
        f"{RC_BASE}/groups/bulk-delete/",
        {
            "ids": bulk_ids,
            "archived_only": False,
            "review_tokens": good_tokens,
            "confirmation": breview["confirmation"],
            "reason": "Removing two reviewed disposable classrooms",
            "password": PASSWORD,
        },
        format="json",
    )
    assert ok_bulk.status_code == 200
    assert ok_bulk.data["deleted"] == 2
    assert not StudentGroup.objects.filter(pk__in=bulk_ids).exists()
    assert User.objects.filter(pk=unrelated_student.pk).exists()


# ---------------------------------------------------------------------------
# 3. Full Business Resource Coverage: Exam Profiles, Essays, Homework, Attendance,
#    Telegram, Vocabulary & Grammar, Arena, Conversion, Calibration & Weekly Reports
# ---------------------------------------------------------------------------
def test_full_resource_matrix_crud_and_eligible_permanent_delete(superadmin, teacher, student):
    owner = _client(superadmin)
    reason = "Phase 3A end-to-end business resource CRUD verification"

    course = Course.objects.create(title="Matrix Course", slug="p3a-matrix-course", teacher=teacher)
    group = StudentGroup.objects.create(name="Matrix Group", teacher=teacher)
    group.students.add(student)
    test = Test.objects.create(title="Matrix Test", course=course, created_by=teacher, status="draft", subject="chemistry")
    q = Question.objects.create(test=test, text="Initial Q?", points=2, position=1)

    # Question edit + delete (when test has no attempts)
    q_edit = owner.patch(
        f"{RC_BASE}/questions/{q.pk}/",
        {"reason": reason, "fields": {"text": "Updated Q?", "points": 3}},
        format="json",
    )
    assert q_edit.status_code == 200
    q.refresh_from_db()
    assert q.text == "Updated Q?" and q.points == 3

    # Exam scoring profile CRUD + verified active guard
    prof = owner.post(
        f"{RC_BASE}/exam_templates/",
        {
            "reason": reason,
            "fields": {
                "name": "Chem Cert Profile",
                "version": "2026-v1",
                "is_active": True,
                "is_verified": True,
                "certificate_min_percentage": 65,
            },
        },
        format="json",
    )
    assert prof.status_code == 201, prof.data
    prof_id = prof.data["id"]
    assert owner.get(f"{RC_BASE}/exam_templates/{prof_id}/delete/").data["eligible"] is False
    assert owner.patch(
        f"{RC_BASE}/exam_templates/{prof_id}/",
        {"reason": reason, "fields": {"is_active": False}},
        format="json",
    ).status_code == 200
    prof_plan = owner.get(f"{RC_BASE}/exam_templates/{prof_id}/delete/").data
    assert prof_plan["eligible"] is True
    assert _rc_delete(owner, "exam_templates", prof_id, review_token=prof_plan["review_token"]).status_code == 200
    assert not ExamScoringProfile.objects.filter(pk=prof_id).exists()

    # Subjects & Topics
    subj = owner.post(f"{RC_BASE}/subjects/", {"reason": reason, "fields": {"name": "Fizika", "position": 9}}, format="json")
    assert subj.status_code == 201
    subj_id = subj.data["id"]
    assert _rc_delete(owner, "subjects", subj_id).status_code == 200
    assert not Subject.objects.filter(pk=subj_id).exists()

    # Essays: Topic, Assignment, Submission
    et = owner.post(
        f"{RC_BASE}/essay_topics/",
        {"reason": reason, "fields": {"title": "Literary Analysis", "description": "Write 250 words", "subject": "uzbek"}},
        format="json",
    )
    assert et.status_code == 201, et.data
    et_id = et.data["id"]
    ea = owner.post(
        f"{RC_BASE}/essay_assignments/",
        {"reason": reason, "fields": {"topic_id": et_id, "group_id": group.pk, "instructions": "Due Friday"}},
        format="json",
    )
    assert ea.status_code == 201, ea.data
    ea_id = ea.data["id"]
    esub = EssaySubmission.objects.create(
        student=student, topic_id=et_id, essay_text="Draft essay text", status=EssaySubmission.Status.DRAFT
    )
    esub_plan = owner.get(f"{RC_BASE}/essay_submissions/{esub.pk}/delete/").data
    assert esub_plan["eligible"] is True
    assert _rc_delete(owner, "essay_submissions", esub.pk, review_token=esub_plan["review_token"]).status_code == 200
    assert _rc_delete(owner, "essay_assignments", ea_id).status_code == 200
    assert _rc_delete(owner, "essay_topics", et_id).status_code == 200

    # Speaking Topic CRUD
    sp = owner.post(
        f"{RC_BASE}/speaking_topics/",
        {"reason": reason, "fields": {"title": "Describe a book", "part": "part2", "prompt": "Talk for 2 minutes"}},
        format="json",
    )
    assert sp.status_code == 201, sp.data
    sp_id = sp.data["id"]
    assert owner.patch(f"{RC_BASE}/speaking_topics/{sp_id}/", {"reason": reason, "fields": {"difficulty": "hard"}}, format="json").status_code == 200
    assert _rc_delete(owner, "speaking_topics", sp_id).status_code == 200
    assert not SpeakingTopic.objects.filter(pk=sp_id).exists()

    # Homework Assignment & HomeworkSubmission CRUD
    hw = owner.post(
        f"{RC_BASE}/assignments/",
        {"reason": reason, "fields": {"group_id": group.pk, "title": "Lab HW", "content_type": "custom"}},
        format="json",
    )
    assert hw.status_code == 201, hw.data
    hw_id = hw.data["id"]
    hsub = HomeworkSubmission.objects.create(homework_id=hw_id, student=student, status=HomeworkSubmission.Status.SUBMITTED)
    assert owner.patch(
        f"{RC_BASE}/homework_submissions/{hsub.pk}/",
        {"reason": reason, "fields": {"status": "graded", "score": "9.00", "max_score": "10.00"}},
        format="json",
    ).status_code == 200
    hsub_plan = owner.get(f"{RC_BASE}/homework_submissions/{hsub.pk}/delete/").data
    assert hsub_plan["eligible"] is True
    assert _rc_delete(owner, "homework_submissions", hsub.pk, review_token=hsub_plan["review_token"]).status_code == 200
    assert _rc_delete(owner, "assignments", hw_id).status_code == 200

    # Attendance Session & Attendance Record CRUD + AttendanceAuditLog + Finalized Guard
    asess = owner.post(
        f"{RC_BASE}/attendance_sessions/",
        {"reason": reason, "fields": {"group_id": group.pk, "lesson_date": "2026-11-10", "title": "Draft Reg"}},
        format="json",
    )
    assert asess.status_code == 201, asess.data
    asess_id = asess.data["id"]
    arec = owner.post(
        f"{RC_BASE}/attendance_records/",
        {"reason": reason, "fields": {"session_id": asess_id, "student_id": student.pk, "status": "present"}},
        format="json",
    )
    assert arec.status_code == 201, arec.data
    arec_id = arec.data["id"]
    assert owner.patch(
        f"{RC_BASE}/attendance_records/{arec_id}/",
        {"reason": reason, "fields": {"status": "late", "late_minutes": 10}},
        format="json",
    ).status_code == 200
    assert AttendanceAuditLog.objects.filter(record_id=arec_id).exists()
    arec_plan = owner.get(f"{RC_BASE}/attendance_records/{arec_id}/delete/").data
    assert arec_plan["eligible"] is True
    assert _rc_delete(owner, "attendance_records", arec_id, review_token=arec_plan["review_token"]).status_code == 200
    # AttendanceAuditLog survives intact with record=NULL and protects its parent session from audit-log cascade deletion
    assert AttendanceAuditLog.objects.filter(session_id=asess_id, record__isnull=True).exists()
    assert owner.get(f"{RC_BASE}/attendance_sessions/{asess_id}/delete/").data["eligible"] is False
    clean_sess = owner.post(
        f"{RC_BASE}/attendance_sessions/",
        {"reason": reason, "fields": {"group_id": group.pk, "lesson_date": "2026-11-12", "title": "Empty Draft"}},
        format="json",
    )
    assert clean_sess.status_code == 201
    assert _rc_delete(owner, "attendance_sessions", clean_sess.data["id"]).status_code == 200

    # Telegram destination (negative 64-bit supergroup chat_id) & Telegram member CRUD
    tg_dest = owner.post(
        f"{RC_BASE}/telegram_destinations/",
        {
            "reason": reason,
            "fields": {
                "group_id": group.pk,
                "chat_id": -1001234567890,
                "title": "Parent Notice Group",
                "destination_type": "parent_public",
                "is_approved": True,
            },
        },
        format="json",
    )
    assert tg_dest.status_code == 201, tg_dest.data
    tg_dest_id = tg_dest.data["id"]
    tg_dest_plan = owner.get(f"{RC_BASE}/telegram_destinations/{tg_dest_id}/delete/").data
    assert _rc_delete(owner, "telegram_destinations", tg_dest_id, review_token=tg_dest_plan["review_token"]).status_code == 200
    assert not GroupNotificationDestination.objects.filter(pk=tg_dest_id).exists()

    tg_mem = ClassroomTelegramMember.objects.create(group=group, telegram_user_id=778899, user=student)
    assert owner.patch(f"{RC_BASE}/telegram_members/{tg_mem.pk}/", {"reason": reason, "fields": {"status": "left"}}, format="json").status_code == 200
    assert _rc_delete(owner, "telegram_members", tg_mem.pk).status_code == 200

    # Vocabulary & Grammar CRUD + Reassign
    vp = owner.post(
        f"{RC_BASE}/vocabulary_packs/",
        {"reason": reason, "fields": {"teacher_id": teacher.pk, "title": "Unit 1", "raw_words_text": "apple\nbanana", "word_count": 2}},
        format="json",
    )
    assert vp.status_code == 201, vp.data
    assert _rc_delete(owner, "vocabulary_packs", vp.data["id"]).status_code == 200

    gc1 = owner.post(
        f"{RC_BASE}/grammar_categories/",
        {"reason": reason, "fields": {"title": "Present Simple", "cefr_level": "A2"}},
        format="json",
    )
    gc2 = owner.post(
        f"{RC_BASE}/grammar_categories/",
        {"reason": reason, "fields": {"title": "Past Simple", "cefr_level": "A2"}},
        format="json",
    )
    assert gc1.status_code == 201 and gc2.status_code == 201
    ge = owner.post(
        f"{RC_BASE}/grammar_exercises/",
        {
            "reason": reason,
            "fields": {
                "category_id": gc1.data["id"],
                "prompt": "She ___ to school.",
                "options": ["go", "goes", "going"],
                "correct_answer": "goes",
            },
        },
        format="json",
    )
    assert ge.status_code == 201, ge.data
    ge_id = ge.data["id"]
    # Reassign exercise from gc1 -> gc2 and permanently delete gc1
    gc_plan = owner.get(
        f"{RC_BASE}/grammar_categories/{gc1.data['id']}/delete/?dependency_mode=reassign&reassign_to_id={gc2.data['id']}"
    ).data
    assert gc_plan["eligible"] is True
    assert _rc_delete(
        owner,
        "grammar_categories",
        gc1.data["id"],
        dependency_mode="reassign",
        reassign_to_id=gc2.data["id"],
        review_token=gc_plan["review_token"],
    ).status_code == 200
    assert GrammarExercise.objects.get(pk=ge_id).category_id == gc2.data["id"]
    ge_plan = owner.get(f"{RC_BASE}/grammar_exercises/{ge_id}/delete/").data
    assert _rc_delete(owner, "grammar_exercises", ge_id, review_token=ge_plan["review_token"]).status_code == 200
    gc2_plan = owner.get(f"{RC_BASE}/grammar_categories/{gc2.data['id']}/delete/").data
    assert _rc_delete(owner, "grammar_categories", gc2.data["id"], review_token=gc2_plan["review_token"]).status_code == 200
    assert not GrammarCategory.objects.filter(pk__in=[gc1.data["id"], gc2.data["id"]]).exists()

    # Arena Room, ArenaQuestion & Live Guards
    room = ArenaRoom.objects.create(player1=student, status=ArenaRoom.Status.WAITING)
    aq = owner.post(
        f"{RC_BASE}/arena_questions/",
        {
            "reason": reason,
            "fields": {
                "room_id": room.pk,
                "question_text": "2+2?",
                "option_a": "3",
                "option_b": "4",
                "option_c": "5",
                "option_d": "6",
                "correct_answer": "b",
            },
        },
        format="json",
    )
    assert aq.status_code == 201, aq.data
    # Live room blocks question edit/delete and room delete
    ArenaRoom.objects.filter(pk=room.pk).update(status=ArenaRoom.Status.STARTED)
    assert owner.get(f"{RC_BASE}/arena_rooms/{room.pk}/delete/").data["eligible"] is False
    assert owner.patch(f"{RC_BASE}/arena_questions/{aq.data['id']}/", {"reason": reason, "fields": {"points": 20}}, format="json").status_code == 409
    # Finished room allows deletion
    ArenaRoom.objects.filter(pk=room.pk).update(status=ArenaRoom.Status.FINISHED)
    aq_plan = owner.get(f"{RC_BASE}/arena_questions/{aq.data['id']}/delete/").data
    assert _rc_delete(owner, "arena_questions", aq.data["id"], review_token=aq_plan["review_token"]).status_code == 200
    rm_plan = owner.get(f"{RC_BASE}/arena_rooms/{room.pk}/delete/").data
    assert _rc_delete(owner, "arena_rooms", room.pk, review_token=rm_plan["review_token"]).status_code == 200
    assert not ArenaQuestion.objects.filter(pk=aq.data["id"]).exists()

    # Calibration records: APPROVED blocked, DRAFT/REJECTED eligible delete with review_token
    pkg = RashExamPackage.objects.create(
        identifier="p3a-chem-pkg", test=test, subject="chemistry", mode="full", revision="v1"
    )
    approved_cal = RashCalibration.objects.create(
        package=pkg, subject="chemistry", version="v1-approved", status=RashCalibration.Status.APPROVED,
        model_type="rasch_1pl", dataset_digest="a" * 64, reference="Approved ref",
        mean=Decimal("0"), standard_deviation=Decimal("1"), difficulties={"1": 0.0},
        diagnostics={}, eligible_count=100, approved_at=timezone.now(), approved_by=superadmin,
    )
    draft_cal = RashCalibration.objects.create(
        package=pkg, subject="chemistry", version="v2-draft", status=RashCalibration.Status.DRAFT,
        model_type="rasch_1pl", dataset_digest="b" * 64, reference="Draft ref",
        mean=Decimal("0"), standard_deviation=Decimal("1"), difficulties={"1": 0.0},
        diagnostics={}, eligible_count=50,
    )
    assert owner.get(f"{RC_BASE}/rash_calibrations/{approved_cal.pk}/delete/").data["eligible"] is False
    assert _rc_delete(owner, "rash_calibrations", approved_cal.pk).status_code == 409
    dcal_plan = owner.get(f"{RC_BASE}/rash_calibrations/{draft_cal.pk}/delete/").data
    assert dcal_plan["eligible"] is True
    assert _rc_delete(owner, "rash_calibrations", draft_cal.pk, review_token=dcal_plan["review_token"]).status_code == 200
    assert not RashCalibration.objects.filter(pk=draft_cal.pk).exists()
    assert RashCalibration.objects.filter(pk=approved_cal.pk).exists()

    # Generated Weekly Reports: active sent blocked, stale/superseded cascade deletes delivery cleanly
    p_start, p_end = previous_week_bounds()
    sent_rep = WeeklyGroupReport.objects.create(
        group=group, period_start=p_start, period_end=p_end, version=1, is_current=True, status="sent", is_stale=False
    )
    assert owner.get(f"{RC_BASE}/weekly_group_reports/{sent_rep.pk}/delete/").data["eligible"] is False

    stale_rep = WeeklyStudentReport.objects.create(
        student=student, period_start=p_start, period_end=p_end, version=1, is_current=True, status="sent", is_stale=True
    )
    WeeklyReportDelivery.objects.create(
        student_report=stale_rep, recipient=student, channel="dashboard", dedup_key="p3a-rep-deliv-1"
    )
    rep_plan = owner.get(f"{RC_BASE}/weekly_student_reports/{stale_rep.pk}/delete/?dependency_mode=cascade").data
    assert rep_plan["eligible"] is True
    assert _rc_delete(
        owner, "weekly_student_reports", stale_rep.pk, dependency_mode="cascade", review_token=rep_plan["review_token"]
    ).status_code == 200
    assert not WeeklyStudentReport.objects.filter(pk=stale_rep.pk).exists()


# ---------------------------------------------------------------------------
# 4. Administrative Actions & Post-Mutation Reconciliation
#    (XP, Rankings, Homework, Certificates, Revision Cards, Calibration Eligibility)
# ---------------------------------------------------------------------------
def test_grade_correction_manual_result_and_full_reconciliation_idempotency(superadmin, teacher, student):
    owner = _client(superadmin)
    course = Course.objects.create(title="Recon Course", slug="p3a-recon-course", teacher=teacher)
    group = StudentGroup.objects.create(name="Recon Group", teacher=teacher)
    add_student_to_group(group, student)
    test = Test.objects.create(
        title="Recon Chem Exam", course=course, created_by=teacher,
        status="published", subject="chemistry", pass_percentage=50,
    )
    q1 = Question.objects.create(test=test, text="Q1?", question_type="single", position=1, points=1)
    q1_ok = Choice.objects.create(question=q1, text="Right", is_correct=True, position=0)
    Choice.objects.create(question=q1, text="Wrong", is_correct=False, position=1)
    q2 = Question.objects.create(test=test, text="Q2?", question_type="single", position=2, points=1)
    Choice.objects.create(question=q2, text="Right2", is_correct=True, position=0)
    q2_bad = Choice.objects.create(question=q2, text="Wrong2", is_correct=False, position=1)

    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS, classroom_group=group)
    ans1 = StudentAnswer.objects.create(attempt=attempt, question=q1)
    ans1.selected_choices.add(q1_ok)
    ans2 = StudentAnswer.objects.create(attempt=attempt, question=q2)
    ans2.selected_choices.add(q2_bad)
    SubmitAttemptService.execute(attempt.pk, student)
    attempt.refresh_from_db()
    result = Result.objects.get(attempt=attempt)
    assert result.percentage == Decimal("50.00") and result.is_passed is True

    pkg = RashExamPackage.objects.create(
        identifier="p3a-recon-pkg", test=test, subject="chemistry", mode="full", revision="v1",
        distribution_confirmed=True, review_confirmed=True, published_at=timezone.now(),
    )
    draft_cal = RashCalibration.objects.create(
        package=pkg, subject="chemistry", version="v1-recon-draft", status=RashCalibration.Status.DRAFT,
        model_type="rasch_1pl", dataset_digest="c" * 64, reference="Recon draft",
        mean=Decimal("0"), standard_deviation=Decimal("1"), difficulties={"Q1": 0.0, "Q2": 0.0},
        diagnostics={}, eligible_count=1,
    )

    # Seed Revision card for wrong q2, Certificate, HomeworkSubmission, XP, and ranking cache version
    ReviewCard.objects.get_or_create(student=student, question=q2, defaults={"subject": "chemistry", "due_at": timezone.now()})
    cert, _ = Certificate.objects.get_or_create(
        result=result, defaults={"student": student, "test": test, "course": course, "status": Certificate.Status.GENERATED}
    )
    hw = Homework.objects.create(group=group, test=test, title="Recon HW", created_by=teacher, due_date=timezone.now() + timedelta(days=2))
    hsub = HomeworkSubmission.objects.create(
        homework=hw, student=student, test_attempt=attempt, result=result,
        status=HomeworkSubmission.Status.GRADED, is_completed=True, score=Decimal("50.00"), max_score=Decimal("100.00"),
    )
    EducationalXPEvent.objects.create(user=student, event_type="test_completed", reference_id=f"attempt_{attempt.pk}", xp_amount=30)
    student.profile.xp_points = 30
    student.profile.weekly_xp = 30
    student.profile.save(update_fields=["xp_points", "weekly_xp"])
    cache.set("grandec:platform_lb_ver", 1, timeout=None)

    # 1) Superadmin direct grade correction on StudentAnswer (flip ans2 wrong -> right, ans1 right -> wrong)
    #    First flip ans2 -> correct: Result jumps to 100%, ReviewCard for q2 is PRUNED!
    fix = owner.patch(
        f"{RC_BASE}/student_answers/{ans2.pk}/",
        {"reason": "Superadmin verified alternative answer key on Q2", "fields": {"is_correct": True}},
        format="json",
    )
    assert fix.status_code == 200, fix.data
    result.refresh_from_db()
    assert result.percentage == Decimal("100.00")
    assert not ReviewCard.objects.filter(student=student, question=q2).exists()

    #    Now flip BOTH ans1 & ans2 -> False: Result drops to 0% (< pass_percentage 50%),
    #    Certificate is automatically revoked, ReviewCards created for q1 & q2!
    assert owner.patch(
        f"{RC_BASE}/student_answers/{ans1.pk}/",
        {"reason": "Grade audit correction on Q1", "fields": {"is_correct": False}},
        format="json",
    ).status_code == 200
    assert owner.patch(
        f"{RC_BASE}/student_answers/{ans2.pk}/",
        {"reason": "Grade audit correction on Q2", "fields": {"is_correct": False}},
        format="json",
    ).status_code == 200
    result.refresh_from_db()
    cert.refresh_from_db()
    assert result.percentage == Decimal("0.00") and result.is_passed is False
    assert cert.status == Certificate.Status.REVOKED
    assert result.certificate_withheld is True
    assert ReviewCard.objects.filter(student=student, question__in=[q1, q2]).count() == 2

    # 2) Void attempt -> reverses XP, invalidates leaderboard rankings cache, resets Homework,
    #    prunes ALL ReviewCards, and flags DRAFT RashCalibration cohort drift (1 -> 0 eligible)!
    void_res = owner.post(
        f"/api/v1/panel/attempts/{attempt.pk}/",
        {
            "action": "void",
            "reason": "Proctoring violation verified after audit",
            "confirmation": f"VOID {attempt.pk}",
            "password": PASSWORD,
        },
        format="json",
    )
    assert void_res.status_code == 200, void_res.data
    student.profile.refresh_from_db()
    hsub.refresh_from_db()
    draft_cal.refresh_from_db()
    assert student.profile.xp_points == 0
    assert student.profile.weekly_xp == 0
    assert hsub.status == HomeworkSubmission.Status.NOT_STARTED and hsub.test_attempt is None
    assert ReviewCard.objects.filter(student=student, question__in=[q1, q2]).count() == 0
    assert draft_cal.diagnostics.get("cohort_drifted") is True
    assert draft_cal.diagnostics.get("live_eligible_count") == 0

    # 3) Phase 2C idempotency preserved: re-running reconciliation makes 0 duplicate mutations
    idem = reconcile_academic_change(
        attempt_ids=[attempt.pk], test_ids=[test.pk], student_ids=[student.pk], actor=superadmin
    )
    assert idem["xp_events_reversed"] == 0
    assert idem["review_cards_removed"] == 0
    assert idem["review_cards_created"] == 0
    assert idem["calibration_drafts_flagged"] == 0

    # 4) Voided StudentAnswer is now eligible for permanent deletion with fresh review_token
    ans_plan = owner.get(f"{RC_BASE}/student_answers/{ans1.pk}/delete/").data
    assert ans_plan["eligible"] is True
    assert _rc_delete(owner, "student_answers", ans1.pk, review_token=ans_plan["review_token"]).status_code == 200
    assert not StudentAnswer.objects.filter(pk=ans1.pk).exists()

    # 5) Manual Result with provenance
    man = owner.post(
        f"{RC_BASE}/manual_results/",
        {
            "reason": "Recording verified external benchmark result",
            "fields": {
                "student_id": student.pk,
                "test_id": test.pk,
                "assessed_on": date.today().isoformat(),
                "source": "Official Regional Center",
                "score": "68.50",
                "max_score": "75.00",
                "criteria": "Theory | 40 | 45\nPractice | 28.50 | 30",
            },
        },
        format="json",
    )
    assert man.status_code == 201, man.data
    man_obj = ManualAssessmentResult.objects.get(pk=man.data["id"])
    assert man_obj.recorded_by_id == superadmin.pk


# ---------------------------------------------------------------------------
# 5. Non-Negotiable Safeguards & Security Matrix
#    (RBAC 403, Financial, Audit, Auth Secrets, Shared Files, Active Exams)
# ---------------------------------------------------------------------------
def test_non_negotiable_safeguards_rbac_financial_audit_secrets_shared_files_and_active_exams(
    superadmin, regular_admin, teacher, student, unrelated_student, tmp_path, settings
):
    owner = _client(superadmin)
    staff = _client(regular_admin)

    # 1) Non-superadmin RBAC 403 across student, teacher, regular staff
    for actor in (student, teacher):
        c = _client(actor)
        assert c.get(f"{RC_BASE}/").status_code == 403
        assert c.get("/api/v1/panel/users/").status_code == 403
        assert c.get("/api/v1/panel/media-cleanup/").status_code == 403
    # Regular non-superuser staff rejected on superuser-only endpoints
    assert staff.get(f"{RC_BASE}/rash_calibrations/").status_code == 403
    assert staff.get(f"{RC_BASE}/student_answers/").status_code == 403
    assert staff.post(
        "/api/v1/panel/media-cleanup/",
        {"reason": "Unauthorized cleanup attempt", "confirmation": "CLEANUP ORPHAN MEDIA", "password": PASSWORD},
        format="json",
    ).status_code == 403

    # 2) Auth secrets, audit tables, and financial tables are NEVER exposed in Resource Center
    for forbidden in (
        "administrativeauditevent",
        "audit",
        "payments",
        "payment_history",
        "subscriptions",
        "course_invoices",
        "telegram_auth_tokens",
        "outstanding_tokens",
        "sessions",
    ):
        assert owner.get(f"{RC_BASE}/{forbidden}/").status_code == 404

    # 3) Audit immutability enforced at model & queryset level
    audit_ev = AdministrativeAuditEvent.objects.create(
        actor_id=superadmin.pk, subject_id=student.pk, action="security.probe", reason="Immutable audit test"
    )
    with pytest.raises(ValueError):
        audit_ev.delete()
    with pytest.raises(ValueError):
        AdministrativeAuditEvent.objects.filter(pk=audit_ev.pk).delete()
    with pytest.raises(ValueError):
        AdministrativeAuditEvent.objects.filter(pk=audit_ev.pk).update(reason="tampered")

    # 4) Financial records (PaymentHistory, UserSubscription, CourseInvoice) block deletion even in cascade mode
    plan, _ = SubscriptionPlan.objects.update_or_create(
        plan_type="pro", defaults={"name": "PRO Plan", "is_active": False, "is_public": False, "price_monthly": 50}
    )
    UserSubscription.objects.create(user=student, plan=plan, expires_at=timezone.now() + timedelta(days=30))
    PaymentHistory.objects.create(user=student, plan=plan, amount=50, status="completed")
    plan_rev = owner.get(f"{RC_BASE}/plans/{plan.pk}/delete/").data
    assert plan_rev["eligible"] is False
    assert "financial" in plan_rev["retention"]
    assert _rc_delete(owner, "plans", plan.pk, dependency_mode="cascade").status_code == 409
    assert PaymentHistory.objects.filter(user=student, plan=plan).exists()

    # Tuition record also protects StudentGroup from deletion even in cascade mode
    fin_group = StudentGroup.objects.create(name="Tuition Group", teacher=teacher)
    StudentTuition.objects.create(student=student, group=fin_group, monthly_fee=400000, due_date=date(2026, 11, 10))
    fin_plan = owner.get(f"{RC_BASE}/groups/{fin_group.pk}/delete/?dependency_mode=cascade&remove_assignments=1").data
    assert fin_plan["eligible"] is False
    assert "financial" in fin_plan["retention"]
    assert _rc_delete(
        owner, "groups", fin_group.pk, dependency_mode="cascade", remove_assignments=True
    ).status_code == 409

    # 5) Active in-progress exam strictly blocks deletion across attempt, test, answer, and essay bridge
    course = Course.objects.create(title="Live Exam Course", slug="p3a-live-course", teacher=teacher)
    live_test = Test.objects.create(title="Live Exam", course=course, created_by=teacher, status="draft")
    live_q = Question.objects.create(test=live_test, text="Live Q", position=1)
    live_attempt = TestAttempt.objects.create(test=live_test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    live_ans = StudentAnswer.objects.create(attempt=live_attempt, question=live_q, text_answer="in progress")
    etopic = EssayTopic.objects.create(title="Live Bridge Essay", description="desc", created_by=teacher)
    live_essay = EssaySubmission.objects.create(student=student, topic=etopic, essay_text="live text")
    ExamWrittenBridge.objects.create(attempt=live_attempt, question=live_q, answer=live_ans, essay_submission=live_essay)

    assert owner.get(f"{RC_BASE}/attempts/{live_attempt.pk}/delete/?exam_records=1").data["eligible"] is False
    assert owner.get(f"{RC_BASE}/tests/{live_test.pk}/delete/?exam_records=1").data["eligible"] is False
    assert owner.get(f"{RC_BASE}/student_answers/{live_ans.pk}/delete/").data["eligible"] is False
    assert owner.get(f"{RC_BASE}/essay_submissions/{live_essay.pk}/delete/").data["eligible"] is False

    # Missing reason / confirmation / wrong password rejected on destructive action
    cache.clear()
    assert owner.post(
        f"{RC_BASE}/attempts/{live_attempt.pk}/actions/terminate_attempt/",
        {"reason": "short", "confirmation": f"TERMINATE ATTEMPT {live_attempt.pk}", "password": PASSWORD},
        format="json",
    ).status_code == 400
    assert owner.post(
        f"{RC_BASE}/attempts/{live_attempt.pk}/actions/terminate_attempt/",
        {"reason": "Valid termination reason", "confirmation": "WRONG PHRASE", "password": PASSWORD},
        format="json",
    ).status_code == 400
    assert owner.post(
        f"{RC_BASE}/attempts/{live_attempt.pk}/actions/terminate_attempt/",
        {"reason": "Valid termination reason", "confirmation": f"TERMINATE ATTEMPT {live_attempt.pk}", "password": "wrong"},
        format="json",
    ).status_code == 403

    # Explicit termination unblocks subsequent reviewed cascade deletion
    cache.clear()
    term = owner.post(
        f"{RC_BASE}/attempts/{live_attempt.pk}/actions/terminate_attempt/",
        {
            "reason": "Superadmin terminating stalled active exam",
            "confirmation": f"TERMINATE ATTEMPT {live_attempt.pk}",
            "password": PASSWORD,
        },
        format="json",
    )
    assert term.status_code == 200
    fresh_plan = owner.get(f"{RC_BASE}/tests/{live_test.pk}/delete/?exam_records=1").data
    assert fresh_plan["eligible"] is True
    assert _rc_delete(
        owner, "tests", live_test.pk, exam_records=True, review_token=fresh_plan["review_token"]
    ).status_code == 200
    assert not Test.objects.filter(pk=live_test.pk).exists()
    assert User.objects.filter(pk__in=[student.pk, unrelated_student.pk]).count() == 2

    # 6) Shared files still referenced by another active resource are strictly preserved by media-cleanup
    settings.MEDIA_ROOT = str(tmp_path)
    img_dir = tmp_path / "exams" / "images" / "clipboard" / f"t{teacher.pk}"
    img_dir.mkdir(parents=True, exist_ok=True)
    shared_file = img_dir / "shared_diagram.png"
    orphan_file = img_dir / "orphan_diagram.png"
    shared_file.write_bytes(b"\x89PNG\r\n\x1a\nshared")
    orphan_file.write_bytes(b"\x89PNG\r\n\x1a\norphan")
    old_ts = time.time() - (60 * 60 * 24 * 14)
    os.utime(shared_file, (old_ts, old_ts))
    os.utime(orphan_file, (old_ts, old_ts))

    active_test = Test.objects.create(title="Shared Media Test", course=course, created_by=teacher, status="published")
    shared_rel = shared_file.relative_to(tmp_path).as_posix()
    Question.objects.create(
        test=active_test, text="See diagram", position=1, config={"image_path": shared_rel}
    )

    scan_preview = owner.get("/api/v1/panel/media-cleanup/").data
    assert scan_preview["dry_run"] is True
    assert scan_preview["review_token"]
    assert scan_preview["impact_digest"]
    assert shared_rel not in scan_preview["samples"]["eligible"]
    assert shared_rel in scan_preview["samples"]["uncertain"]

    # Stale media cleanup review_token rejected (409)
    cache.clear()
    stale_clean = owner.post(
        "/api/v1/panel/media-cleanup/",
        {
            "reason": "Testing stale media cleanup token rejection",
            "confirmation": "CLEANUP ORPHAN MEDIA",
            "password": PASSWORD,
            "review_token": "stale-media-token",
        },
        format="json",
    )
    assert stale_clean.status_code == 409
    assert orphan_file.exists() and shared_file.exists()

    # Valid preview token deletes ONLY the orphan file and keeps the shared file intact
    cache.clear()
    ok_clean = owner.post(
        "/api/v1/panel/media-cleanup/",
        {
            "reason": "Purging confirmed orphan clipboard image safely",
            "confirmation": "CLEANUP ORPHAN MEDIA",
            "password": PASSWORD,
            "review_token": scan_preview["review_token"],
        },
        format="json",
    )
    assert ok_clean.status_code == 200, ok_clean.data
    assert not orphan_file.exists()
    assert shared_file.exists()

    # 7) ConversionJob active guard & cancel -> delete
    job = ConversionJob.objects.create(
        owner=teacher, request_key=uuid.uuid4(), subject="law", mode="auto", status=ConversionJob.Status.RUNNING, total_sources=1
    )
    ConversionSource.objects.create(job=job, position=0, filename="law.txt", content=b"1. Q?", size=5)
    assert owner.get(f"{RC_BASE}/conversion_jobs/{job.pk}/delete/").data["eligible"] is False
    cache.clear()
    assert owner.post(
        f"{RC_BASE}/conversion_jobs/{job.pk}/actions/cancel_conversion/",
        {"reason": "Cancelling stalled conversion job", "confirmation": f"CANCEL CONVERSION {job.pk}", "password": PASSWORD},
        format="json",
    ).status_code == 200
    job_plan = owner.get(f"{RC_BASE}/conversion_jobs/{job.pk}/delete/").data
    assert job_plan["eligible"] is True
    assert _rc_delete(owner, "conversion_jobs", job.pk, review_token=job_plan["review_token"]).status_code == 200
    assert not ConversionJob.objects.filter(pk=job.pk).exists()
