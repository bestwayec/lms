"""Workstream B verification: Superadmin 6.0, derived-state reconciliation, and certificate governance."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import math
import os
import time
import uuid

import pytest
from django.contrib.auth.hashers import check_password
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import EducationalXPEvent, User
from apps.accounts.services.admin_accounts import reassign_teacher_resources, retained_records
from apps.certificates.services.anti_fraud import AntiFraudService
from apps.courses.group_service import add_student_to_group
from apps.courses.models import Course, Homework, HomeworkSubmission, StudentGroup
from apps.results.models import Certificate, ManualAssessmentResult, Result
from apps.tests.models import (
    Choice,
    ConversionJob,
    Question,
    RashCalibration,
    RashExamPackage,
    RashExternalEssayScore,
    RashResultRevision,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.reconciliation import reconcile_academic_change
from apps.tests.rash_results import update_rash_result
from apps.tests.services import SaveAnswerService, StartAttemptService, SubmitAttemptService
from apps.weekly_reports.models import WeeklyGroupReport
from apps.weekly_reports.services import previous_week_bounds

pytestmark = pytest.mark.django_db
PASSWORD = "Fixture-password-1"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture
def superadmin():
    return User.objects.create_superuser(email="b-superadmin@example.test", password=PASSWORD)


@pytest.fixture
def teacher():
    return User.objects.create_user(email="b-teacher@example.test", role="teacher", password=PASSWORD)


@pytest.fixture
def student():
    return User.objects.create_user(email="b-student@example.test", role="student", password=PASSWORD)


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _build_graded_attempt(teacher, student, *, subject="chemistry"):
    course = Course.objects.create(title="Chemistry 101", slug=f"chem-{subject}-{Test.objects.count()}", teacher=teacher)
    test = Test.objects.create(
        title="Chemistry Practice 1",
        course=course,
        status="published",
        created_by=teacher,
        subject=subject,
        pass_percentage=50,
    )
    q1 = Question.objects.create(test=test, text="H2O formula?", question_type="single", position=1)
    c1 = Choice.objects.create(question=q1, text="Water", is_correct=True, position=0)
    Choice.objects.create(question=q1, text="Peroxide", is_correct=False, position=1)

    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    StudentAnswer.objects.create(attempt=attempt, question=q1).selected_choices.add(c1)
    SubmitAttemptService.execute(attempt.pk, student)
    attempt.refresh_from_db()
    result = Result.objects.get(attempt=attempt)
    return course, test, q1, attempt, result


def test_completed_mock_uses_calibration_available_at_attempt_start(superadmin, teacher, student):
    course = Course.objects.create(title="Chemistry", slug="frozen-calibration", teacher=teacher)
    test = Test.objects.create(title="Chemistry mock", course=course, status="published", subject="chemistry")
    package = RashExamPackage.objects.create(
        identifier="frozen-calibration", test=test, subject=test.subject, mode="full", revision="v1",
        distribution_confirmed=True, review_confirmed=True, published_at=timezone.now(),
        scoring_policy={"policy_version": "v1-policy"},
    )
    for number in (1, 2):
        Question.objects.create(test=test, text=f"Question {number}", position=number)
    started = timezone.now()
    first = RashCalibration.objects.create(
        package=package, subject=test.subject, version="initial", status=RashCalibration.Status.SUPERSEDED,
        mean=0, standard_deviation=1, difficulties={"Q1": 0, "Q2": 0}, diagnostics={}, eligible_count=100,
        approved_at=started - timedelta(minutes=10), approved_by=superadmin, superseded_at=started + timedelta(minutes=10),
    )
    replacement = RashCalibration.objects.create(
        package=package, subject=test.subject, version="replacement", status=RashCalibration.Status.APPROVED,
        mean=0, standard_deviation=1, difficulties={"Q1": 1, "Q2": 1}, diagnostics={}, eligible_count=100,
        approved_at=first.superseded_at, approved_by=superadmin,
    )
    attempt = StartAttemptService.execute(test.pk, student)
    assert attempt.media_state["rash_scoring_policy"]["policy_version"] == "v1-policy"
    TestAttempt.objects.filter(pk=attempt.pk).update(started_at=started)
    RashExamPackage.objects.filter(pk=package.pk).update(scoring_policy={"policy_version": "v2-policy"})
    SubmitAttemptService.execute(attempt.pk, student)
    revision = Result.objects.get(attempt=attempt).rash_revisions.first()
    assert revision.state == RashResultRevision.State.FINAL
    assert revision.calibration_id == first.pk
    assert revision.policy_version == "v1-policy"
    assert update_rash_result(attempt.pk).pk == revision.pk
    regraded = update_rash_result(attempt.pk, calibration_override=replacement)
    assert regraded.calibration_id == replacement.pk
    assert regraded.policy_version == "v1-policy"
    assert regraded.number > revision.number
    assert not regraded.official_national_equivalence


@pytest.mark.parametrize("subject", ["uzbek", "chemistry", "biology", "law"])
def test_pcm_mock_grades_native_partial_credit_and_preserves_categories(superadmin, teacher, student, subject):
    from apps.tests.exam_analytics import student_review
    from apps.tests.rash_calibration import approve_calibration

    course = Course.objects.create(title="PCM fixture", slug="pcm-fixture", teacher=teacher)
    test = Test.objects.create(
        title=f"{subject} PCM fixture", course=course, status="published", subject=subject,
        exam_type=Test.ExamType.NATIONAL_CERT, access_type=Test.AccessType.PUBLIC, audience_mode=Test.AudienceMode.PUBLIC_FREE,
    )
    package = RashExamPackage.objects.create(
        identifier="pcm-fixture", test=test, subject=subject, mode="full", revision="v1", manifest_digest="a" * 64,
        source_origin=RashExamPackage.SourceOrigin.STUDIO_PACKAGE, distribution_confirmed=True, review_confirmed=True,
        classroom_distribution_confirmed=True,
    )
    dual = Question.objects.create(
        test=test, text="Give both responses", question_type=Question.QuestionType.DUAL_OPEN_CALC,
        position=1, points=4, correct_text="12|42",
    )
    binary = Question.objects.create(test=test, text="Second question", position=2, points=2)
    Choice.objects.create(question=binary, text="Correct", is_correct=True, position=1)
    owner = _client(superadmin)
    url = f"/api/v1/panel/rash/packages/{package.pk}/calibrations/"
    assert owner.patch(url, {"scoring_policy": {"model_type": "rasch_pcm_1pl"}}, format="json").status_code == 200
    data = {
        "version": "pcm-fixture", "reference": "Isolated test for external calibration import", "synthetic": False,
        "manifest_sha256": package.manifest_digest, "mean": 0, "standard_deviation": 1, "model_type": "rasch_pcm_1pl",
        "difficulties": {"Q1": [0, 0], "Q2": [0]},
        "observations": [{"alias": str(index) * 64, "items": {"Q1": index, "Q2": index % 2}} for index in range(3)],
    }
    assert owner.post(f"{url}import/", {**data, "difficulties": {"Q1": 0, "Q2": 0}}, format="json").status_code == 400
    created = owner.post(f"{url}import/", data, format="json")
    assert created.status_code == 201, created.data
    calibration = approve_calibration(created.data["id"], superadmin, "Reviewed synthetic test fixture in isolated database")
    package.published_at = timezone.now()
    package.save(update_fields=["published_at"])
    group = StudentGroup.objects.create(name="PCM classroom", teacher=teacher, subject=subject)
    group.students.add(student)
    Homework.objects.create(group=group, test=test, title="PCM assignment", created_by=teacher,
                            due_date=timezone.now() + timedelta(days=1))
    attempt = StartAttemptService.execute(test.pk, student)
    assert attempt.media_state["rash_scoring_policy"]["model_type"] == "rasch_pcm_1pl"
    SaveAnswerService.execute(attempt.pk, dual.pk, student=student, text_answer="12|43")
    if subject == "uzbek":
        RashExternalEssayScore.objects.create(attempt=attempt, status="approved", verified_score=20, reviewer=teacher)
    SubmitAttemptService.execute(attempt.pk, student)
    attempt.refresh_from_db()
    assert attempt.rash_objective_categories == {"Q1": [1, 2], "Q2": [0, 1]}
    result = Result.objects.get(attempt=attempt)
    revision = result.rash_revisions.get()
    assert result.score == Decimal("2") and result.max_score == Decimal("6")
    assert revision.state == RashResultRevision.State.FINAL
    assert revision.calibration_id == calibration.pk
    assert revision.scoring_tier == "calibrated_grandec_pcm_mock"
    assert revision.objective_steps == [1, 3] and not revision.official_national_equivalence
    x = math.exp(float(revision.theta))
    assert (x + 2 * x * x) / (1 + x + x * x) + x / (1 + x) == pytest.approx(1.125, abs=0.0001)
    assert revision.person_se > 0
    assert update_rash_result(attempt.pk).pk == revision.pk
    review = student_review(test, attempt)
    assert review["questions"][0]["state"] == "partial_multipart"
    assert review["counts"]["partial_multipart"] == 1
    assert Decimal(review["questions"][0]["awarded_points"]) == 2
    assert Decimal(review["questions"][0]["maximum_points"]) == 4


@pytest.mark.parametrize("subject", ["chemistry", "biology", "law"])
def test_reviewed_subject_studio_draft_can_be_published_and_assigned(superadmin, teacher, student, subject):
    from apps.tests.ai_converter import convert_document_to_test_data

    converted = convert_document_to_test_data(
        b"1. First question?\nA) One\nB) Two\nANSWER: A\n2. Second question?\nA) One\nB) Two\nANSWER: B",
        "synthetic.txt", "text/plain", subject, mode="quick",
    )
    teacher_api = _client(teacher)
    studio = "/api/v1/teacher/studio/tests/"
    draft = {"title": f"{subject} mock", "subject": subject, "assessment_category": "full_mock",
             "time_limit_minutes": 20, "blocks": converted["blocks"]}
    created = teacher_api.post(studio, draft, format="json")
    assert created.status_code == 201, created.data
    test_id = created.data["test"]["id"]
    publish_url = f"{studio}{test_id}/publish/"
    register_url = "/api/v1/panel/rash/packages/register/"
    owner = _client(superadmin)
    assert teacher_api.post(register_url, {"test_id": test_id}, format="json").status_code == 403
    registered = owner.post(register_url, {"test_id": test_id}, format="json")
    assert registered.status_code == 201
    assert teacher_api.post(publish_url).data["issues"][0]["code"] == "rash_studio_review_required"
    approval = {"test_id": test_id, "confirm_review": True, "confirm_distribution": True}
    assert owner.post(register_url, approval, format="json").status_code == 200
    draft["blocks"][0]["questions"][0]["text"] = "Editorial correction."
    assert teacher_api.put(f"{studio}{test_id}/", draft, format="json").status_code == 200
    assert teacher_api.post(publish_url).data["issues"][0]["code"] == "rash_studio_review_required"
    assert owner.post(register_url, approval, format="json").status_code == 200
    published = teacher_api.post(publish_url)
    assert published.status_code == 200, published.data
    assert RashExamPackage.objects.get(test_id=test_id).is_released

    group = StudentGroup.objects.create(name=f"{subject} classroom", teacher=teacher, subject=subject)
    group.students.add(student)
    assignment = teacher_api.post(f"{studio}{test_id}/assign/", {
        "group_id": group.pk, "due_at": (timezone.now() + timedelta(days=1)).isoformat(),
    }, format="json")
    assert assignment.status_code == 201, assignment.data
    learner = _client(student)
    started = learner.post(f"/api/v1/school/student/homeworks/{assignment.data['assignment']['id']}/start/")
    assert started.status_code == 200, started.data
    attempt_id = started.data["attempt_id"]
    question = Question.objects.filter(test_id=test_id).order_by("position").first()
    answer = learner.post(f"/api/tests/attempts/{attempt_id}/save-answer/", {
        "question_id": question.pk, "choice_ids": [question.choices.get(is_correct=True).pk],
    }, format="json")
    assert answer.status_code == 200
    assert learner.post(f"/api/tests/attempts/{attempt_id}/submit/").status_code == 200
    revision = Result.objects.get(attempt_id=attempt_id).rash_revisions.first()
    assert revision.state == RashResultRevision.State.PENDING_CALIBRATION
    assert revision.objective_raw == 1
    assert not revision.official_national_equivalence
    assert teacher_api.get(f"{studio}{test_id}/report/", {"group": group.pk}).status_code == 200


def _issue_rash_cert(superadmin, student, course, test, result, number: str) -> Certificate:
    pkg, _ = RashExamPackage.objects.get_or_create(
        test=test,
        defaults={
            "identifier": f"pkg-{test.subject}-{test.pk}",
            "subject": test.subject,
            "mode": RashExamPackage.Mode.FULL,
            "revision": "v1",
            "source_digest": "a" * 64,
            "manifest_digest": "b" * 64,
            "attribution": "GRANDEC Synthetic Verification",
        },
    )
    cal = RashCalibration.objects.create(
        package=pkg,
        subject=test.subject,
        version="v1-cal",
        status=RashCalibration.Status.APPROVED,
        model_type="rasch_1pl",
        dataset_digest="c" * 64,
        reference="Synthetic cert governance test calibration",
        mean=Decimal("0.0000"),
        standard_deviation=Decimal("1.0000"),
        difficulties={"1": 0.0},
        diagnostics={},
        eligible_count=100,
        synthetic=False,
        approved_at=timezone.now(),
        approved_by=superadmin,
    )
    rev = RashResultRevision.objects.create(
        result=result,
        calibration=cal,
        number=1,
        policy_version="rash-2.0",
        state=RashResultRevision.State.FINAL,
        scoring_tier="calibrated_mock",
        objective_raw=1,
        score=Decimal("65.00"),
        level="A",
    )
    cert, _ = Certificate.objects.update_or_create(
        result=result,
        defaults={
            "student": student,
            "test": test,
            "course": course,
            "status": Certificate.Status.GENERATED,
            "rash_revision": rev,
        },
    )
    cert.certificate_number = number
    cert.rash_revision = rev
    cert.status = Certificate.Status.GENERATED
    cert.revoked_at = None
    cert.revoked_by = None
    cert.revocation_reason = ""
    cert.save()
    cert.fraud_checksum = AntiFraudService.generate_checksum(cert)
    cert.save(update_fields=["fraud_checksum"])
    return cert


def test_void_reconciles_xp_questions_homework_cert_and_weekly_report(superadmin, teacher, student):
    course, test, q1, attempt, result = _build_graded_attempt(teacher, student)
    group = StudentGroup.objects.create(name="Chem Cohort", teacher=teacher)
    add_student_to_group(group, student)
    hw = Homework.objects.create(
        title="HW1",
        group=group,
        test=test,
        created_by=teacher,
        due_date=timezone.now() + timedelta(days=3),
    )
    sub = HomeworkSubmission.objects.create(
        homework=hw,
        student=student,
        status=HomeworkSubmission.Status.GRADED,
        test_attempt=attempt,
        result=result,
        is_completed=True,
        completed_at=timezone.now(),
        score=Decimal("100.00"),
        max_score=Decimal("100.00"),
        attempts_count=1,
    )
    EducationalXPEvent.objects.create(
        user=student,
        event_type="test_completed",
        reference_id=f"attempt_{attempt.pk}",
        xp_amount=25,
    )
    student.profile.xp_points = 25
    student.profile.weekly_xp = 25
    student.profile.save(update_fields=["xp_points", "weekly_xp"])

    cert = _issue_rash_cert(superadmin, student, course, test, result, "GRA-CHEM-2026-0001")

    period_start, period_end = previous_week_bounds()
    report = WeeklyGroupReport.objects.create(
        group=group,
        period_start=period_start,
        period_end=period_end,
        version=1,
        is_current=True,
        summary={"tests": 1},
    )

    # Void attempt via API to trigger reconciliation end-to-end
    res = _client(superadmin).post(
        f"/api/v1/panel/attempts/{attempt.pk}/",
        {
            "action": "void",
            "reason": "Invalid proctoring session verified by supervisor",
            "confirmation": f"VOID {attempt.pk}",
            "password": PASSWORD,
        },
        format="json",
    )
    assert res.status_code == 200

    # Also verify direct idempotent re-run produces clean zeroed counts
    idem = reconcile_academic_change(attempt_ids=[attempt.pk], test_ids=[test.pk], student_ids=[student.pk], actor=superadmin)
    assert idem["xp_events_reversed"] == 0

    student.profile.refresh_from_db()
    assert student.profile.xp_points == 0
    assert student.profile.weekly_xp == 0
    assert not EducationalXPEvent.objects.filter(
        user=student, event_type="test_completed", reference_id=f"attempt_{attempt.pk}"
    ).exists()

    q1.refresh_from_db()
    assert q1.total_attempts == 0
    assert q1.correct_attempts == 0

    sub.refresh_from_db()
    assert sub.status == HomeworkSubmission.Status.NOT_STARTED
    assert sub.test_attempt is None

    result.refresh_from_db()
    cert.refresh_from_db()
    assert result.certificate_withheld is True
    assert cert.status == Certificate.Status.REVOKED

    report.refresh_from_db()
    assert report.is_stale is True
    assert report.stale_reason != ""

    # Public certificate verification rejects voided/withheld certificates
    verify = APIClient().post(f"/api/certificates/verify/{cert.certificate_number}/")
    assert verify.status_code in (400, 422) or verify.data.get("valid") is False

    # Rebuilding stale reports clears is_stale cleanly with a new version
    rebuild = _client(superadmin).post(
        "/api/v1/school/weekly-reports/rebuild-stale/",
        {"reason": "Reconcile stale group report after attempt void"},
        format="json",
    )
    assert rebuild.status_code == 200
    assert rebuild.data["rebuilt_group_reports"] >= 1
    assert not WeeklyGroupReport.objects.filter(
        group=group, period_start=period_start, is_current=True, is_stale=True
    ).exists()


def test_certificate_revoke_and_reinstate_lifecycle(superadmin, teacher, student):
    course, test, _, attempt, result = _build_graded_attempt(teacher, student, subject="biology")
    cert = _issue_rash_cert(superadmin, student, course, test, result, "GRA-BIO-2026-0007")

    api = _client(superadmin)
    rev = api.post(
        f"/api/v1/panel/rash/certificates/{cert.certificate_number}/revoke/",
        {"reason": "Temporary key audit freeze on biology section"},
        format="json",
    )
    assert rev.status_code == 200
    cert.refresh_from_db()
    result.refresh_from_db()
    assert cert.status == Certificate.Status.REVOKED
    assert result.certificate_withheld is True

    verify_revoked = APIClient().post(f"/api/certificates/verify/{cert.certificate_number}/")
    assert verify_revoked.status_code != 200 or verify_revoked.data.get("valid") is False

    rei = api.post(
        f"/api/v1/panel/rash/certificates/{cert.certificate_number}/reinstate/",
        {"reason": "Audit completed and biology answer key confirmed"},
        format="json",
    )
    assert rei.status_code == 200
    cert.refresh_from_db()
    result.refresh_from_db()
    assert cert.status == Certificate.Status.GENERATED
    assert cert.revoked_at is None
    assert result.certificate_withheld is False

    verify_ok = APIClient().post(f"/api/certificates/verify/{cert.certificate_number}/")
    assert verify_ok.status_code == 200
    assert verify_ok.data["valid"] is True


def test_calibration_register_reject_approve_and_supersede(superadmin, teacher):
    course = Course.objects.create(title="Law 101", slug="law-reg-course", teacher=teacher)
    test = Test.objects.create(
        title="Law Rasch Exam",
        course=course,
        status="published",
        created_by=teacher,
        subject="law",
        pass_percentage=60,
    )
    q1 = Question.objects.create(test=test, text="Constitution article 1?", question_type="single", position=1)
    Choice.objects.create(question=q1, text="Article 1", is_correct=True, position=0)
    q2 = Question.objects.create(test=test, text="Constitution article 2?", question_type="single", position=2)
    Choice.objects.create(question=q2, text="Article 2", is_correct=True, position=0)

    api = _client(superadmin)
    reg = api.post(
        "/api/v1/panel/rash/packages/register/",
        {"test_id": test.pk, "mode": "practice", "profile_key": "law_rash_practice"},
        format="json",
    )
    assert reg.status_code in (200, 201)
    pkg = RashExamPackage.objects.get(pk=reg.data["package_id"])
    assert pkg.subject == "law"

    cal1 = RashCalibration.objects.create(
        package=pkg,
        subject="law",
        version="v1-draft",
        status=RashCalibration.Status.DRAFT,
        model_type="rasch_1pl",
        dataset_digest="a" * 64,
        reference="Initial law draft",
        mean=Decimal("0.0000"),
        standard_deviation=Decimal("1.0000"),
        difficulties={"1": 0.1, "2": -0.1},
        diagnostics={},
        eligible_count=120,
    )
    rej = api.post(
        f"/api/v1/panel/rash/calibrations/{cal1.pk}/reject/",
        {"reason": "Insufficient sample spread across easy items"},
        format="json",
    )
    assert rej.status_code == 200
    cal1.refresh_from_db()
    assert cal1.status == RashCalibration.Status.REJECTED

    cal2 = RashCalibration.objects.create(
        package=pkg,
        subject="law",
        version="v2-approved",
        status=RashCalibration.Status.APPROVED,
        model_type="rasch_1pl",
        dataset_digest="b" * 64,
        reference="Validated law cohort",
        mean=Decimal("0.0500"),
        standard_deviation=Decimal("1.0500"),
        difficulties={"1": 0.15, "2": -0.15},
        diagnostics={},
        eligible_count=200,
        approved_at=timezone.now(),
        approved_by=superadmin,
    )
    sup = api.post(
        f"/api/v1/panel/rash/calibrations/{cal2.pk}/supersede/",
        {"reason": "Superseded by v3 expanded autumn cohort model"},
        format="json",
    )
    assert sup.status_code == 200
    cal2.refresh_from_db()
    assert cal2.status == RashCalibration.Status.SUPERSEDED
    assert cal2.superseded_at is not None


def test_manual_results_visibility_retained_records_and_reconcile(superadmin, student):
    ManualAssessmentResult.objects.create(
        student=student,
        assessment_label="Mock CEFR External Benchmark",
        assessed_on=date.today(),
        source="Partner Center",
        score=Decimal("58.00"),
        max_score=Decimal("75.00"),
        recorded_by=superadmin,
    )
    records = retained_records(student)
    assert records.get("manual_results", 0) >= 1

    my_results = _client(student).get("/api/results/my-results/")
    assert my_results.status_code == 200
    assert len(my_results.data["manual_results"]) == 1
    assert my_results.data["manual_results"][0]["assessment_label"] == "Mock CEFR External Benchmark"

    rec = _client(superadmin).post(
        "/api/v1/panel/analytics/reconcile/",
        {"student_ids": [student.pk], "reason": "Full student reconciliation verification run"},
        format="json",
    )
    assert rec.status_code == 200


def test_resource_bulk_action_media_cleanup_and_retire_service_account(superadmin, teacher, tmp_path, settings):
    settings.MEDIA_ROOT = str(tmp_path)
    cert_dir = tmp_path / "certificates"
    cert_dir.mkdir(parents=True, exist_ok=True)
    orphan = cert_dir / "orphan_test.txt"
    orphan.write_text("stale unused file", encoding="utf-8")
    old_ts = time.time() - (60 * 60 * 24 * 14)
    os.utime(orphan, (old_ts, old_ts))

    g1 = StudentGroup.objects.create(name="Bulk Group 1", teacher=teacher)
    g2 = StudentGroup.objects.create(name="Bulk Group 2", teacher=teacher)

    api = _client(superadmin)
    arc = api.post(
        "/api/v1/panel/resources/groups/bulk-action/",
        {"ids": [g1.pk, g2.pk], "action": "archive", "reason": "Archiving completed semester groups"},
        format="json",
    )
    assert arc.status_code == 200
    assert arc.data["count"] == 2
    g1.refresh_from_db()
    assert g1.is_active is False

    rst = api.post(
        "/api/v1/panel/resources/groups/bulk-action/",
        {"ids": [g1.pk, g2.pk], "action": "restore", "reason": "Restoring groups for supplementary review"},
        format="json",
    )
    assert rst.status_code == 200
    g1.refresh_from_db()
    assert g1.is_active is True

    scan = api.get("/api/v1/panel/media-cleanup/")
    assert scan.status_code == 200
    assert scan.data["dry_run"] is True
    assert scan.data["eligible"] >= 1

    clean = api.post(
        "/api/v1/panel/media-cleanup/",
        {
            "reason": "Purge confirmed 14-day old unreferenced media",
            "confirmation": "CLEANUP ORPHAN MEDIA",
            "password": PASSWORD,
        },
        format="json",
    )
    assert clean.status_code == 200
    assert clean.data["deleted"] >= 1
    assert not orphan.exists()

    # Retire service account with optional replacement service identity
    svc_acc = User.objects.create_user(
        email="svc-worker@example.test",
        role="teacher",
        password=PASSWORD,
        is_bot=True,
    )
    retire = api.post(
        f"/api/v1/panel/users/{svc_acc.pk}/retire-service-account/",
        {
            "replacement_email": "svc-worker-v2@example.test",
            "reason": "Rotating legacy ingestion service account cleanly",
            "confirmation": f"RETIRE SERVICE {svc_acc.pk}",
            "password": PASSWORD,
        },
        format="json",
    )
    assert retire.status_code == 200
    assert retire.data["replacement_created"] is True
    svc_acc.refresh_from_db()
    assert svc_acc.is_active is False
    assert check_password(PASSWORD, svc_acc.password) is False
    assert User.objects.filter(email="svc-worker-v2@example.test", is_bot=True, is_active=True).exists()

    # Reassign teacher resources transfers Test (created_by) & ConversionJob (owner)
    successor = User.objects.create_user(email="b-successor@example.test", role="teacher", password=PASSWORD)
    c_reassign = Course.objects.create(title="Reassign Course", slug="reassign-c", teacher=teacher)
    owned_test = Test.objects.create(title="Teacher Draft", course=c_reassign, status="draft", created_by=teacher, subject="uzbek")
    job = ConversionJob.objects.create(
        owner=teacher,
        request_key=uuid.uuid4(),
        input_digest="d" * 64,
        subject="uzbek",
        mode="auto",
        total_sources=1,
    )
    reassign_teacher_resources(teacher, successor, superadmin, reason="Teacher transfer verification")
    job.refresh_from_db()
    owned_test.refresh_from_db()
    assert job.owner_id == successor.pk
    assert owned_test.created_by_id == successor.pk

