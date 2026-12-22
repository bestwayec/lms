"""Pre-deploy audit regression tests covering RBAC/IDOR, RASH calibration practice
exclusion, 5-subject parity, English track sync, receipt fraud fail-closed, and
Pillow CVE-2026-137940 defense-in-depth."""

from __future__ import annotations

import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import Profile, User
from apps.core.validators import MAX_IMAGE_PIXELS, validate_safe_image_bytes
from apps.courses.models import Course, GroupEnrollment, StudentGroup
from apps.essays.ocr import OCRValidationError, validate_image_bytes
from apps.payments.receipt_scanner import scan_receipt_image
from apps.payments.services import validate_and_hash_receipt_image
from apps.results.models import Result
from apps.tests.models import (
    Choice,
    Question,
    RashExamPackage,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rash_calibration import build_eligible_cohort
from apps.tests.views_placement import _build_daily_plan


def _png_bytes(size: tuple[int, int] = (16, 16)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, (255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _tiff_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("I", (4, 4), -2147483648).save(buf, format="TIFF")
    return buf.getvalue()


@pytest.mark.django_db
class TestPreDeployAuditRegressions:
    def test_pillow_max_pixels_and_tiff_rejected_across_validators(self):
        assert Image.MAX_IMAGE_PIXELS is not None
        assert Image.MAX_IMAGE_PIXELS <= MAX_IMAGE_PIXELS

        tiff = _tiff_bytes()
        with pytest.raises(ValueError):
            validate_safe_image_bytes(tiff)
        with pytest.raises(OCRValidationError):
            validate_image_bytes(tiff)
        with pytest.raises(ValueError):
            validate_and_hash_receipt_image(tiff)

        assert validate_safe_image_bytes(_png_bytes()) == "PNG"

    def test_avatar_rejects_tiff_and_corrupt_files(self):
        student = User.objects.create_user(
            email="avatar_guard@example.test", password="Password123!", role="student"
        )
        client = APIClient()
        client.force_authenticate(user=student)

        bad_tiff = SimpleUploadedFile("craft.png", _tiff_bytes(), content_type="image/png")
        resp = client.patch("/api/auth/me/", {"avatar": bad_tiff}, format="multipart")
        assert resp.status_code == 400

        good_png = SimpleUploadedFile("good.png", _png_bytes(), content_type="image/png")
        resp_ok = client.patch("/api/auth/me/", {"avatar": good_png}, format="multipart")
        assert resp_ok.status_code == 200

    def test_receipt_scanner_fails_closed_and_view_rejects_invalid_uploads(self):
        # Unreadable bytes must never fabricate a valid 400,000 UZS payment.
        res = scan_receipt_image(b"not-an-image")
        assert res["is_valid"] is False
        assert res["amount"] == 0.0

        teacher = User.objects.create_user(
            email="receipt_teacher@example.test", password="Password123!", role="teacher"
        )
        student = User.objects.create_user(
            email="receipt_student@example.test", password="Password123!", role="student"
        )
        group = StudentGroup.objects.create(name="G1", teacher=teacher, subject="chemistry")
        enrollment = GroupEnrollment.objects.create(
            group=group, student=student, monthly_fee=Decimal("400000")
        )
        before_due = enrollment.next_payment_due

        client = APIClient()
        client.force_authenticate(user=student)
        fake = SimpleUploadedFile("fake.jpg", b"corrupt-bytes", content_type="image/jpeg")
        resp = client.post(
            "/api/v1/payments/scan-receipt/",
            {"receipt": fake, "group_id": group.id},
            format="multipart",
        )
        assert resp.status_code == 400
        enrollment.refresh_from_db()
        assert enrollment.next_payment_due == before_due

        tiff_upload = SimpleUploadedFile("fake.png", _tiff_bytes(), content_type="image/png")
        resp_tiff = client.post(
            "/api/v1/payments/scan-receipt/",
            {"receipt": tiff_upload, "group_id": group.id},
            format="multipart",
        )
        assert resp_tiff.status_code == 400

    def test_student_cannot_leak_answer_keys_mid_exam_and_center_admin_branch_none_idor(self):
        teacher = User.objects.create_user(
            email="exam_teacher@example.test", password="Password123!", role="teacher"
        )
        student = User.objects.create_user(
            email="exam_student@example.test", password="Password123!", role="student"
        )
        center_admin = User.objects.create_user(
            email="branchless_ca@example.test", password="Password123!", role="center_admin"
        )
        course = Course.objects.create(teacher=teacher, title="Chem", slug="chem-audit-1", subject="chemistry")
        test = Test.objects.create(
            course=course,
            created_by=teacher,
            title="Strict Chem Exam",
            subject="chemistry",
            status=Test.Status.PUBLISHED,
            is_strict_mode=True,
            show_results_immediately=True,
        )
        q = Question.objects.create(test=test, position=1, text="H2O?", points=1)
        Choice.objects.create(question=q, text="Water", is_correct=True, position=1)
        Choice.objects.create(question=q, text="Salt", is_correct=False, position=2)

        attempt = TestAttempt.objects.create(
            test=test,
            student=student,
            status=TestAttempt.Status.IN_PROGRESS,
            mode=TestAttempt.Mode.STRICT,
        )

        # Student must NOT be able to read correct answers while IN_PROGRESS.
        s_client = APIClient()
        s_client.force_authenticate(user=student)
        assert s_client.get(f"/api/v1/tests/attempts/{attempt.id}/details/").status_code == 403

        # Center admin with branch_id=None must NOT inspect or override unrelated branchless student.
        ca_client = APIClient()
        ca_client.force_authenticate(user=center_admin)
        assert ca_client.get(f"/api/v1/teacher/attempts/{attempt.id}/details/").status_code == 403

        # Once completed with show_results_immediately=False, strict student still cannot leak keys.
        attempt.status = TestAttempt.Status.COMPLETED
        attempt.completed_at = timezone.now()
        attempt.save(update_fields=["status", "completed_at"])
        test.show_results_immediately = False
        test.save(update_fields=["show_results_immediately"])
        assert s_client.get(f"/api/v1/tests/attempts/{attempt.id}/details/").status_code == 403

        # Branchless center_admin must NOT override score of completed attempt either.
        assert (
            ca_client.patch(
                f"/api/v1/teacher/attempts/{attempt.id}/update-score/",
                {"score": 100},
                format="json",
            ).status_code
            == 403
        )

        # When show_results_immediately=True on a completed attempt, student CAN inspect.
        test.show_results_immediately = True
        test.save(update_fields=["show_results_immediately"])
        assert s_client.get(f"/api/v1/tests/attempts/{attempt.id}/details/").status_code == 200

    def test_mock_leaderboard_requires_owner_or_admin(self):
        teacher = User.objects.create_user(
            email="mock_owner@example.test", password="Password123!", role="teacher"
        )
        stranger = User.objects.create_user(
            email="mock_stranger@example.test", password="Password123!", role="student"
        )
        course = Course.objects.create(teacher=teacher, title="Law", slug="law-audit-1", subject="law")
        test = Test.objects.create(
            course=course,
            created_by=teacher,
            title="Private Law Mock",
            subject="law",
            mock_code="#MOCK-777",
            status=Test.Status.PUBLISHED,
        )

        s_client = APIClient()
        s_client.force_authenticate(user=stranger)
        assert s_client.get(f"/api/tests/mock/{test.id}/leaderboard/").status_code == 403

        t_client = APIClient()
        t_client.force_authenticate(user=teacher)
        assert t_client.get(f"/api/tests/mock/{test.id}/leaderboard/").status_code == 200

    def test_rash_calibration_cohort_strictly_excludes_practice_mode(self):
        teacher = User.objects.create_user(
            email="rash_t@example.test", password="Password123!", role="teacher"
        )
        s1 = User.objects.create_user(email="rash_s1@example.test", password="Password123!", role="student")
        s2 = User.objects.create_user(email="rash_s2@example.test", password="Password123!", role="student")
        course = Course.objects.create(teacher=teacher, title="Bio", slug="bio-rash-cal", subject="biology")
        test = Test.objects.create(
            course=course,
            created_by=teacher,
            title="Biology RASH Full",
            subject="biology",
            status=Test.Status.PUBLISHED,
            exam_type=Test.ExamType.NATIONAL_CERT,
        )
        q1 = Question.objects.create(test=test, position=1, text="Cell?", config={"rash_label": "1"})
        q2 = Question.objects.create(test=test, position=2, text="DNA?", config={"rash_label": "2"})
        pkg = RashExamPackage.objects.create(
            test=test,
            subject="biology",
            mode=RashExamPackage.Mode.FULL,
            source_origin=RashExamPackage.SourceOrigin.STUDIO_PACKAGE,
            manifest_digest="a" * 64,
        )

        # s1 takes practice mode FIRST, then strict mode SECOND.
        a_prac = TestAttempt.objects.create(
            test=test,
            student=s1,
            mode=TestAttempt.Mode.PRACTICE,
            status=TestAttempt.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        Result.objects.create(
            student=s1, test=test, course=course, attempt=a_prac, score=2, max_score=2, percentage=100,
            correct_answers=2, wrong_answers=0, total_questions=2, is_passed=True,
        )
        StudentAnswer.objects.create(attempt=a_prac, question=q1, is_correct=True)
        StudentAnswer.objects.create(attempt=a_prac, question=q2, is_correct=True)

        a_strict_1 = TestAttempt.objects.create(
            test=test,
            student=s1,
            mode=TestAttempt.Mode.STRICT,
            status=TestAttempt.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        Result.objects.create(
            student=s1, test=test, course=course, attempt=a_strict_1, score=1, max_score=2, percentage=50,
            correct_answers=1, wrong_answers=1, total_questions=2, is_passed=False,
        )
        StudentAnswer.objects.create(attempt=a_strict_1, question=q1, is_correct=True)
        StudentAnswer.objects.create(attempt=a_strict_1, question=q2, is_correct=False)

        a_strict_2 = TestAttempt.objects.create(
            test=test,
            student=s2,
            mode=TestAttempt.Mode.STRICT,
            status=TestAttempt.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        Result.objects.create(
            student=s2, test=test, course=course, attempt=a_strict_2, score=1, max_score=2, percentage=50,
            correct_answers=1, wrong_answers=1, total_questions=2, is_passed=False,
        )
        StudentAnswer.objects.create(attempt=a_strict_2, question=q1, is_correct=False)
        StudentAnswer.objects.create(attempt=a_strict_2, question=q2, is_correct=True)

        rows, stats = build_eligible_cohort(pkg.id)
        assert stats["practice_mode"] == 1
        assert stats["duplicate_retake"] == 0
        assert stats["eligible"] == 2
        assert len(rows) == 2

    def test_five_subject_group_parity_and_no_uzbek_plan_leak(self):
        teacher = User.objects.create_user(
            email="multi_t@example.test", password="Password123!", role="teacher"
        )
        admin = User.objects.create_superuser(
            email="multi_admin@example.test", password="Password123!", role="admin"
        )
        t_client = APIClient()
        t_client.force_authenticate(user=teacher)
        for subj in ("chemistry", "biology", "law"):
            resp = t_client.post(
                "/api/v1/school/groups/",
                {"name": f"Group {subj}", "subject": subj},
                format="json",
            )
            assert resp.status_code == 201
            assert resp.data["subject"] == subj

            plan = _build_daily_plan("national_certificate", 3, "A+", 4, subject=subj)
            assert plan["subject"] == subj
            joined = " ".join(plan["focus_areas"] + [a["title"] for a in plan["recommended_actions"]])
            assert "Ona tili" not in joined
            assert "BMB 12 mezonli" not in joined

        a_client = APIClient()
        a_client.force_authenticate(user=admin)
        resp_panel = a_client.post(
            "/api/v1/panel/groups/",
            {"name": "Panel Chem", "subject": "chemistry", "teacher_id": teacher.id},
            format="json",
        )
        assert resp_panel.status_code == 201
        assert resp_panel.data["subject"] == "chemistry"
        assert "Ona tili" not in resp_panel.data["subject_display"]

    def test_english_track_and_exam_target_stay_in_sync(self):
        student = User.objects.create_user(
            email="eng_sync@example.test", password="Password123!", role="student"
        )
        Profile.objects.get_or_create(user=student)
        client = APIClient()
        client.force_authenticate(user=student)

        # Switch to English with multilevel -> english_track must sync to cefr_multilevel
        r1 = client.post(
            "/api/v1/profile/switch-subject/",
            {"subject": "english", "exam_target": "multilevel"},
            format="json",
        )
        assert r1.status_code == 200
        assert r1.data["exam_target"] == "multilevel"
        assert r1.data["english_track"] == Profile.EnglishTrack.CEFR_MULTILEVEL

        # Switch away to chemistry and back to english -> multilevel + track preserved
        assert (
            client.post("/api/v1/profile/switch-subject/", {"subject": "chemistry"}, format="json").status_code
            == 200
        )
        r_back = client.post("/api/v1/profile/switch-subject/", {"subject": "english"}, format="json")
        assert r_back.status_code == 200
        assert r_back.data["exam_target"] == "multilevel"
        assert r_back.data["english_track"] == Profile.EnglishTrack.CEFR_MULTILEVEL

        # Updating english_track via profile PATCH -> exam_target syncs to ielts
        r_patch = client.patch(
            "/api/auth/me/",
            {"english_track": Profile.EnglishTrack.IELTS_GENERAL},
            format="json",
        )
        assert r_patch.status_code == 200
        student.profile.refresh_from_db()
        assert student.profile.english_track == Profile.EnglishTrack.IELTS_GENERAL
        assert student.profile.exam_target == "ielts"
