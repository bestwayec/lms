"""Stage 2 tests: Superadmin full control, hard delete, purge flag, billing, results & filters."""

from __future__ import annotations

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import Course, StudentGroup
from apps.organizations.models import CenterBranch, LearningCenter
from apps.payments.models import (
    EntitlementAuditLog,
    PaymentHistory,
    PaymentReceipt,
    PromoVoucher,
    SubscriptionPlan,
    TeacherSponsorship,
    UserSubscription,
)
from apps.results.models import Certificate, Result
from apps.tests.models import Test, TestAttempt


@pytest.fixture
def superadmin(db):
    return User.objects.create_superuser(
        email="super_s2@grandec.test",
        password="SuperPassword123!",
        first_name="Super",
        last_name="Admin",
        role=User.Role.ADMIN,
    )


@pytest.fixture
def student(db):
    return User.objects.create_user(
        email="student_s2@grandec.test",
        password="StudentPassword123!",
        first_name="Ali",
        last_name="Valiyev",
        role=User.Role.STUDENT,
        is_active=True,
    )


@pytest.fixture
def teacher(db):
    return User.objects.create_user(
        email="teacher_s2@grandec.test",
        password="TeacherPassword123!",
        first_name="Bobur",
        last_name="Karimov",
        role=User.Role.TEACHER,
        is_active=True,
        can_create_test=True,
    )


@pytest.fixture
def pro_plan(db):
    plan, _ = SubscriptionPlan.objects.get_or_create(
        plan_type=SubscriptionPlan.PlanType.PRO,
        defaults={
            "name": "PRO",
            "price_monthly": 49000,
            "duration_days": 30,
            "is_active": True,
            "is_public": True,
        },
    )
    return plan


def _auth(user):
    c = APIClient()
    c.force_authenticate(user=user)
    return c


@pytest.mark.django_db
class TestStage2UserCrudAndHardDelete:
    def test_create_edit_reset_password_and_bulk_delete(self, superadmin, pro_plan):
        client = _auth(superadmin)
        # Create user with plan + no_expiry
        r = client.post(
            "/api/v1/panel/users/",
            {
                "email": "created_s2@grandec.test",
                "password": "InitPassword123!",
                "first_name": "Dilnoza",
                "last_name": "Olimova",
                "role": "student",
                "plan_type": "pro",
                "no_expiry": True,
                "reason": "Stage 2 manual user creation",
            },
            format="json",
        )
        assert r.status_code == 201, r.content
        uid = r.data["id"]
        sub = UserSubscription.objects.get(user_id=uid)
        assert sub.expires_at is None

        # Edit profile & email & phone
        r_edit = client.patch(
            f"/api/v1/panel/users/{uid}/",
            {"first_name": "DilnozaX", "phone": "+998901234567", "role": "teacher"},
            format="json",
        )
        assert r_edit.status_code == 200, r_edit.content
        assert r_edit.data["role"] == "teacher"

        # Reset password
        r_pw = client.post(
            f"/api/v1/panel/users/{uid}/reset-password/",
            {"password": "NewPassword456!", "reason": "Admin password reset"},
            format="json",
        )
        assert r_pw.status_code == 200
        created = User.objects.get(pk=uid)
        assert created.check_password("NewPassword456!")

        # Bulk delete protects self
        r_del = client.post(
            "/api/v1/panel/users/bulk-delete/",
            {"ids": [superadmin.pk, uid], "purge_finance_and_audit": False, "reason": "Cleanup test users"},
            format="json",
        )
        assert r_del.status_code == 200
        assert uid in r_del.data["deleted_ids"]
        assert superadmin.pk not in r_del.data["deleted_ids"]
        assert not User.objects.filter(pk=uid).exists()
        assert User.objects.filter(pk=superadmin.pk).exists()

    def test_purge_finance_and_audit_flag(self, superadmin, student, pro_plan):
        UserSubscription.objects.create(
            user=student,
            plan=pro_plan,
            status=UserSubscription.Status.ACTIVE,
            started_at=timezone.now(),
            expires_at=timezone.now() + timezone.timedelta(days=30),
        )
        PaymentHistory.objects.create(
            user=student,
            plan=pro_plan,
            amount=49000,
            currency="UZS",
            payment_method="card",
            payment_id="PAY-S2-1",
            status=PaymentHistory.PaymentStatus.COMPLETED,
        )
        PaymentReceipt.objects.create(
            user=student,
            plan="pro",
            amount=49000,
            reference_code="REF-S2-1",
        )
        EntitlementAuditLog.objects.create(
            actor=superadmin,
            student=student,
            action=EntitlementAuditLog.Action.ACTIVATE_SUBSCRIPTION,
        )
        AdministrativeAuditEvent.objects.create(
            actor_id=superadmin.pk,
            subject_id=student.pk,
            action="account.note",
            reason="Test note",
        )

        client = _auth(superadmin)
        # Non-superuser must get 403
        other_admin = User.objects.create_user(
            email="staff_s2@grandec.test",
            password="StaffPassword123!",
            role=User.Role.ADMIN,
            is_staff=True,
        )
        r_forbid = _auth(other_admin).get(
            f"/api/v1/panel/users/{student.pk}/permanent-delete/?purge_finance_and_audit=1"
        )
        assert r_forbid.status_code == 403

        # Preview + execute with purge_finance_and_audit=True
        prev = client.get(
            f"/api/v1/panel/users/{student.pk}/permanent-delete/?purge_finance_and_audit=1"
        )
        assert prev.status_code == 200
        assert prev.data["eligible"] is True
        token = prev.data["review_token"]

        resp = client.post(
            f"/api/v1/panel/users/{student.pk}/permanent-delete/",
            {
                "reason": "Purge finance and audit rows for user",
                "confirmation": f"DELETE ACCOUNT {student.pk}",
                "password": "SuperPassword123!",
                "review_token": token,
                "purge_finance_and_audit": True,
            },
            format="json",
        )
        assert resp.status_code == 204, resp.content
        assert not User.objects.filter(pk=student.pk).exists()
        assert not UserSubscription.objects.filter(user_id=student.pk).exists()
        assert not PaymentHistory.objects.filter(user_id=student.pk).exists()
        assert not PaymentReceipt.objects.filter(user_id=student.pk).exists()
        assert not EntitlementAuditLog.objects.filter(student_id=student.pk).exists()
        assert not AdministrativeAuditEvent.objects.filter(subject_id=student.pk).exists()


@pytest.mark.django_db
class TestStage2SubscriptionsReceiptsVouchers:
    def test_subscription_grant_extend_revoke_delete(self, superadmin, student, pro_plan):
        client = _auth(superadmin)
        r = client.post(
            "/api/v1/panel/subscriptions/",
            {"user_id": student.pk, "plan_type": "pro", "days": 45, "reason": "Manual grant"},
            format="json",
        )
        assert r.status_code == 201, r.content
        sub_id = r.data["id"]

        # Reject bool as days
        r_bad = client.post(
            "/api/v1/panel/subscriptions/",
            {"user_id": student.pk, "plan_type": "pro", "days": True},
            format="json",
        )
        assert r_bad.status_code == 400

        # Extend
        r_ext = client.patch(
            f"/api/v1/panel/subscriptions/{sub_id}/",
            {"extend_days": 15, "reason": "Bonus extension"},
            format="json",
        )
        assert r_ext.status_code == 200

        # Revoke
        r_rev = client.patch(
            f"/api/v1/panel/subscriptions/{sub_id}/",
            {"action": "revoke", "reason": "Manual revoke"},
            format="json",
        )
        assert r_rev.status_code == 200
        assert r_rev.data["status"] == UserSubscription.Status.REVOKED

        # Hard delete
        r_del = client.delete(f"/api/v1/panel/subscriptions/{sub_id}/")
        assert r_del.status_code == 204
        assert not UserSubscription.objects.filter(pk=sub_id).exists()

    def test_receipt_sponsorship_voucher_hard_delete(self, superadmin, student, teacher, pro_plan):
        client = _auth(superadmin)
        rec = PaymentReceipt.objects.create(
            user=student, plan="pro", amount=49000, reference_code="REF-DEL-1", receipt_image="receipts/missing.png"
        )
        # Safe delete even when file doesn't exist on disk
        assert client.delete(f"/api/v1/panel/receipts/{rec.pk}/").status_code == 204
        assert not PaymentReceipt.objects.filter(pk=rec.pk).exists()

        grp = StudentGroup.objects.create(name="Sponsor Group", teacher=teacher, status=StudentGroup.Status.ACTIVE)
        sp = TeacherSponsorship.objects.create(student=student, group=grp, approved_by=teacher, is_active=True)
        assert client.delete(f"/api/v1/panel/sponsorships/{sp.pk}/").status_code == 204
        assert not TeacherSponsorship.objects.filter(pk=sp.pk).exists()

        v = PromoVoucher.objects.create(
            code_hash="hash_stage2_unique", code_suffix="S2OK", plan=pro_plan, duration_days=30, created_by=superadmin
        )
        assert client.delete(f"/api/v1/panel/vouchers/{v.pk}/").status_code == 204
        assert not PromoVoucher.objects.filter(pk=v.pk).exists()


@pytest.mark.django_db
class TestStage2ResultsAndMonitoringFixes:
    def test_results_list_void_reopen_and_delete_all_for_student(self, superadmin, student, teacher):
        course = Course.objects.create(title="Stage 2 Course", teacher=teacher, status=Course.Status.PUBLISHED)
        test = Test.objects.create(title="Stage 2 Test", course=course, created_by=teacher, status=Test.Status.PUBLISHED)
        attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.COMPLETED)
        result = Result.all_objects.create(
            attempt=attempt,
            student=student,
            test=test,
            course=course,
            total_questions=10,
            correct_answers=8,
            wrong_answers=2,
            unanswered=0,
            score=8,
            max_score=10,
            percentage=80,
            is_passed=True,
            rasch_grade="A",
        )
        Certificate.objects.create(
            result=result,
            student=student,
            test=test,
            course=course,
            certificate_number="CERT-S2-001",
        )

        client = _auth(superadmin)
        # List includes result
        r_list = client.get("/api/v1/panel/results/?rasch_grade=A")
        assert r_list.status_code == 200
        assert r_list.data["total"] == 1

        # Void & verify still visible in Result.all_objects
        r_void = client.post(f"/api/v1/panel/results/{result.pk}/void/", {"action": "void", "reason": "Manual void"}, format="json")
        assert r_void.status_code == 200
        assert r_void.data["is_voided"] is True

        # Reopen
        r_reopen = client.post(f"/api/v1/panel/results/{result.pk}/void/", {"action": "reopen"}, format="json")
        assert r_reopen.status_code == 200
        assert r_reopen.data["is_voided"] is False

        # Delete all for student cascades certificate & attempt
        r_del_all = client.post(
            "/api/v1/panel/results/bulk-delete/",
            {"student_id": student.pk, "reason": "Clear all student attempts"},
            format="json",
        )
        assert r_del_all.status_code == 200
        assert r_del_all.data["deleted_results"] == 1
        assert r_del_all.data["deleted_attempts"] == 1
        assert not Result.all_objects.filter(student=student).exists()
        assert not TestAttempt.objects.filter(student=student).exists()
        assert not Certificate.objects.filter(certificate_number="CERT-S2-001").exists()

    def test_archived_group_and_blocked_teacher_excluded(self, superadmin, teacher):
        center = LearningCenter.objects.create(name="Stage 2 Center", owner=superadmin)
        branch = CenterBranch.objects.create(name="Main", center=center, max_teachers_limit=1, is_active=True)
        teacher.learning_center = center
        teacher.branch = branch
        teacher.save(update_fields=["learning_center", "branch"])

        blocked_teacher = User.objects.create_user(
            email="blocked_t@grandec.test",
            password="Password123!",
            role=User.Role.TEACHER,
            is_active=False,
            learning_center=center,
            branch=branch,
        )
        StudentGroup.objects.create(name="Active Grp", teacher=teacher, status=StudentGroup.Status.ACTIVE)
        StudentGroup.objects.create(name="Archived Grp", teacher=teacher, status=StudentGroup.Status.ARCHIVED)

        client = _auth(superadmin)
        r_groups = client.get("/api/v1/panel/groups/")
        assert r_groups.status_code == 200
        names = [g["name"] for g in r_groups.data["results"]]
        assert "Active Grp" in names
        assert "Archived Grp" not in names

        r_ent = client.get(f"/api/v1/enterprise/dashboard/?center_id={center.pk}")
        assert r_ent.status_code == 200
        teacher_ids = [t["id"] for t in r_ent.data["teachers"]]
        assert teacher.pk in teacher_ids
        assert blocked_teacher.pk not in teacher_ids

    def test_rbac_blocks_student_and_anonymous(self, student):
        anon = APIClient()
        assert anon.get("/api/v1/panel/results/").status_code == 401
        assert anon.get("/api/v1/panel/subscriptions/").status_code == 401

        sc = _auth(student)
        assert sc.get("/api/v1/panel/results/").status_code == 403
        assert sc.get("/api/v1/panel/subscriptions/").status_code == 403
        assert sc.post("/api/v1/panel/users/bulk-delete/", {"ids": [student.pk]}, format="json").status_code == 403
        assert sc.post("/api/v1/panel/results/bulk-delete/", {"student_id": student.pk}, format="json").status_code == 403
        assert sc.post(f"/api/v1/panel/users/{student.pk}/reset-password/", {"password": "NewPassword123!"}, format="json").status_code == 403

    def test_superuser_delete_throttle_exempt_6_calls(self, superadmin, pro_plan):
        client = _auth(superadmin)
        for i in range(6):
            v = PromoVoucher.objects.create(
                code_hash=f"hash_thr_{i}", code_suffix=f"TH{i}", plan=pro_plan, duration_days=30, created_by=superadmin
            )
            r = client.delete(f"/api/v1/panel/vouchers/{v.pk}/")
            assert r.status_code == 204, f"Throttled on delete #{i + 1}: {r.status_code}"
