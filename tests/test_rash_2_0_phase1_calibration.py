"""Phase 1 Workstream 4 tests: Calibration Governance 2.0, snapshot immutability, equating & regrading."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import hashlib
import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.certificates.services.rash import generate_rash_certificate, rash_certificate_status
from apps.courses.models import Course
from apps.results.models import Certificate, RashCertificateHistory, Result
from apps.tests.models import (
    Choice,
    ExamPart,
    ExamSection,
    Question,
    RashCalibration,
    RashExamPackage,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rasch_core import MODEL_RASCH_1PL, MODEL_RASCH_PCM_1PL
from apps.tests.rash_calibration import (
    approve_calibration,
    build_eligible_cohort,
    detect_partial_credit_items,
    parse_calibration_parameters,
    supersede_calibration,
    validate_cross_form_equating,
)
from apps.tests.services import SubmitAttemptService


def _client(user=None) -> APIClient:
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    return c


def _make_chem_package(teacher, *, identifier: str = "chem-gov", mode: str = "full", partial_credit: bool = False):
    course = Course.objects.create(title=f"Chem {identifier}", slug=f"c-{identifier}", teacher=teacher)
    test = Test.objects.create(
        title=f"Chemistry {identifier}",
        course=course,
        created_by=teacher,
        subject="chemistry",
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=Test.AssessmentCategory.FULL_MOCK if mode == "full" else Test.AssessmentCategory.NATIONAL_CERT,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
        status=Test.Status.PUBLISHED,
    )
    q1 = Question.objects.create(
        test=test, position=1, text="Q1", points=1, config={"rash_label": "Q1"},
    )
    Choice.objects.create(question=q1, text="A", is_correct=True)
    Choice.objects.create(question=q1, text="B", is_correct=False)

    q2_type = Question.QuestionType.DUAL_OPEN_CALC if partial_credit else Question.QuestionType.SINGLE_CHOICE
    q2 = Question.objects.create(
        test=test,
        position=2,
        text="Q2",
        question_type=q2_type,
        correct_text="2.5|4.0" if partial_credit else "",
        points=2 if partial_credit else 1,
        config={"rash_label": "Q2"},
    )
    if not partial_credit:
        Choice.objects.create(question=q2, text="C", is_correct=True)
        Choice.objects.create(question=q2, text="D", is_correct=False)

    q3 = Question.objects.create(
        test=test, position=3, text="Q3", points=1, config={"rash_label": "Q3"},
    )
    Choice.objects.create(question=q3, text="E", is_correct=True)
    Choice.objects.create(question=q3, text="F", is_correct=False)

    pkg = RashExamPackage.objects.create(
        identifier=identifier,
        test=test,
        subject="chemistry",
        profile_key="ms_chemistry",
        mode=mode,
        source_origin=RashExamPackage.SourceOrigin.STUDIO_PACKAGE,
        revision="1.0",
        source_digest=hashlib.sha256(f"src:{identifier}".encode()).hexdigest(),
        manifest_digest=hashlib.sha256(f"man:{identifier}".encode()).hexdigest(),
        attribution="GRANDEC",
        review_confirmed=True,
        distribution_confirmed=True,
        classroom_distribution_confirmed=True,
        published_at=timezone.now(),
    )
    return test, pkg, [q1, q2, q3]


# ---------------------------------------------------------------------------
# Cohort Exclusions & Partial-Credit Separation
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_cohort_exclusions_and_unreleased_item_handling():
    teacher = User.objects.create_user(email="coh-t@example.test", password="pw", role="teacher")
    test, pkg, (q1, q2, q3) = _make_chem_package(teacher, identifier="cohort-ex")
    sec = ExamSection.objects.create(test=test, name="Main", code="MAIN", order=1)
    part = ExamPart.objects.create(section=sec, number="1", order=1)

    # Flagged unreleased item Q3 must be excluded from calibration cohort items
    q3.needs_review = True
    q3.save(update_fields=["needs_review"])

    now = timezone.now()
    # 1. Valid learner + retake -> only earliest attempt by started_at kept
    s_valid = User.objects.create_user(email="coh-valid@example.test", password="pw", role="student")
    att_early = TestAttempt.objects.create(
        test=test, student=s_valid, status=TestAttempt.Status.COMPLETED, completed_at=now - timedelta(hours=2),
    )
    TestAttempt.objects.filter(pk=att_early.pk).update(started_at=now - timedelta(hours=3))
    StudentAnswer.objects.create(attempt=att_early, question=q1, is_correct=True)
    StudentAnswer.objects.create(attempt=att_early, question=q2, is_correct=False)
    Result.objects.create(
        attempt=att_early, student=s_valid, test=test, course=test.course,
        total_questions=2, correct_answers=1, wrong_answers=1, score=Decimal("1"), max_score=Decimal("2"),
        percentage=Decimal("50"), is_passed=False,
    )
    att_retake = TestAttempt.objects.create(
        test=test, student=s_valid, status=TestAttempt.Status.COMPLETED, completed_at=now - timedelta(hours=1),
    )
    TestAttempt.objects.filter(pk=att_retake.pk).update(started_at=now - timedelta(hours=2))
    StudentAnswer.objects.create(attempt=att_retake, question=q1, is_correct=False)
    StudentAnswer.objects.create(attempt=att_retake, question=q2, is_correct=False)
    Result.objects.create(
        attempt=att_retake, student=s_valid, test=test, course=test.course,
        total_questions=2, correct_answers=0, wrong_answers=2, score=Decimal("0"), max_score=Decimal("2"),
        percentage=Decimal("0"), is_passed=False,
    )

    # 2. Excluded preview attempt
    s_prev = User.objects.create_user(email="coh-prev@example.test", password="pw", role="student")
    TestAttempt.objects.create(test=test, student=s_prev, is_preview=True, status=TestAttempt.Status.COMPLETED)

    # 3. Excluded voided attempt
    s_void = User.objects.create_user(email="coh-void@example.test", password="pw", role="student")
    TestAttempt.objects.create(test=test, student=s_void, status=TestAttempt.Status.COMPLETED, voided_at=now)

    # 4. Excluded revision practice attempt
    s_rev = User.objects.create_user(email="coh-rev@example.test", password="pw", role="student")
    TestAttempt.objects.create(test=test, student=s_rev, status=TestAttempt.Status.COMPLETED, access_source="revision")

    # 5. Excluded trial-part attempt
    s_trial = User.objects.create_user(email="coh-trial@example.test", password="pw", role="student")
    TestAttempt.objects.create(test=test, student=s_trial, status=TestAttempt.Status.COMPLETED, trial_part=part)

    # 6. Excluded voided result (caught via Result.all_objects despite CountedResultManager)
    s_void_res = User.objects.create_user(email="coh-vr@example.test", password="pw", role="student")
    att_vr = TestAttempt.objects.create(test=test, student=s_void_res, status=TestAttempt.Status.COMPLETED, completed_at=now)
    Result.all_objects.create(
        attempt=att_vr, student=s_void_res, test=test, course=test.course,
        total_questions=2, correct_answers=1, wrong_answers=1, score=Decimal("1"), max_score=Decimal("2"),
        percentage=Decimal("50"), is_passed=False, grading_status="voided",
    )

    # 7. Excluded pending_grading attempt
    s_pend = User.objects.create_user(email="coh-pend@example.test", password="pw", role="student")
    att_pend = TestAttempt.objects.create(test=test, student=s_pend, status=TestAttempt.Status.PENDING_GRADING)
    Result.objects.create(
        attempt=att_pend, student=s_pend, test=test, course=test.course,
        total_questions=2, correct_answers=1, wrong_answers=1, score=Decimal("1"), max_score=Decimal("2"),
        percentage=Decimal("50"), is_passed=False, grading_status="pending_grading",
    )

    # 8. Excluded ungraded item (is_correct=None)
    s_ungr = User.objects.create_user(email="coh-ungr@example.test", password="pw", role="student")
    att_ungr = TestAttempt.objects.create(test=test, student=s_ungr, status=TestAttempt.Status.COMPLETED, completed_at=now)
    StudentAnswer.objects.create(attempt=att_ungr, question=q1, is_correct=None)
    Result.objects.create(
        attempt=att_ungr, student=s_ungr, test=test, course=test.course,
        total_questions=2, correct_answers=0, wrong_answers=0, score=Decimal("0"), max_score=Decimal("2"),
        percentage=Decimal("0"), is_passed=False,
    )

    rows, stats = build_eligible_cohort(pkg.pk)
    assert stats["eligible"] == 1
    assert stats["preview"] == 1
    assert stats["voided"] == 1
    assert stats["revision_practice"] == 1
    assert stats["trial_part"] == 1
    assert stats["voided_result"] == 1
    assert stats["pending_grading"] == 1
    assert stats["ungraded_item"] == 1
    assert stats["duplicate_retake"] == 1
    assert stats["unreleased_items"] == 1
    # Kept earliest attempt outcomes (Q1=True, Q2=False), and excluded flagged Q3
    assert set(rows[0]["items"].keys()) == {"Q1", "Q2"}
    assert rows[0]["items"] == {"Q1": True, "Q2": False}


@pytest.mark.django_db
def test_partial_credit_separation_blocks_binary_1pl_import_and_estimation():
    admin = User.objects.create_superuser(email="pc-adm@example.test", password="pw")
    teacher = User.objects.create_user(email="pc-t@example.test", password="pw", role="teacher")
    _test, pkg, qs = _make_chem_package(teacher, identifier="pc-sep", partial_credit=True)

    pc_items = detect_partial_credit_items(pkg)
    assert pc_items == ["Q2"]

    # Binary 1PL import blocked (cannot silently collapse DUAL_OPEN_CALC into binary 1PL)
    with pytest.raises(ValueError, match="rasch_pcm_1pl"):
        parse_calibration_parameters(
            {
                "subject": "chemistry",
                "model_type": MODEL_RASCH_1PL,
                "difficulties": {"Q1": "0", "Q2": "0", "Q3": "0"},
                "observations": [
                    {"alias": "a" * 64, "items": {"Q1": True, "Q2": True, "Q3": False}},
                    {"alias": "b" * 64, "items": {"Q1": False, "Q2": False, "Q3": True}},
                ],
            },
            pkg,
        )

    # HTTP 1PL JMLE estimation endpoint rejects partial-credit package
    est = _client(admin).post(
        f"/api/v1/panel/rash/packages/{pkg.pk}/calibrations/estimate/",
        {"version": "pc-try", "reference": "Attempt 1PL estimation on partial credit"},
        format="json",
    )
    assert est.status_code == 400 and est.data["code"] == "partial_credit_requires_pcm"

    # Switching an unpublished/unattempted package to explicit PCM allows step-threshold calibration
    pkg.published_at = None
    pkg.scoring_policy = {"model_type": MODEL_RASCH_PCM_1PL}
    pkg.save(update_fields=["published_at", "scoring_policy"])
    parsed = parse_calibration_parameters(
        {
            "subject": "chemistry",
            "model_type": MODEL_RASCH_PCM_1PL,
            "difficulties": {"Q1": ["0.0"], "Q2": ["-0.5", "0.5"], "Q3": ["0.2"]},
            "observations": [
                {"alias": "a" * 64, "items": {"Q1": 1, "Q2": 2, "Q3": 1}},
                {"alias": "b" * 64, "items": {"Q1": 0, "Q2": 1, "Q3": 0}},
                {"alias": "c" * 64, "items": {"Q1": 1, "Q2": 0, "Q3": 0}},
            ],
        },
        pkg,
    )
    assert parsed["model_type"] == MODEL_RASCH_PCM_1PL


# ---------------------------------------------------------------------------
# Cross-Subject Isolation, Cross-Form Anchor Equating & Snapshot Immutability
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_cross_subject_rejection_and_cross_form_equating():
    admin = User.objects.create_superuser(email="eq-adm@example.test", password="pw")
    teacher = User.objects.create_user(email="eq-t@example.test", password="pw", role="teacher")
    _t1, pkg1, _ = _make_chem_package(teacher, identifier="chem-form-a")
    t2, pkg2, _ = _make_chem_package(teacher, identifier="chem-form-b")

    # Cross-subject import rejected
    with pytest.raises(ValueError, match="subject"):
        parse_calibration_parameters(
            {
                "subject": "biology",
                "model_type": MODEL_RASCH_1PL,
                "difficulties": {"Q1": "0", "Q2": "0", "Q3": "0"},
                "observations": [
                    {"alias": "a" * 64, "items": {"Q1": True, "Q2": False, "Q3": True}},
                    {"alias": "b" * 64, "items": {"Q1": False, "Q2": True, "Q3": False}},
                ],
            },
            pkg1,
        )

    src_cal = RashCalibration.objects.create(
        package=pkg1,
        subject="chemistry",
        version="chem-src-v1",
        status=RashCalibration.Status.APPROVED,
        approved_at=timezone.now(),
        approved_by=admin,
        model_type=MODEL_RASCH_1PL,
        dataset_digest="1" * 64,
        reference="Source Chem Form A calibration",
        mean=Decimal("0"),
        standard_deviation=Decimal("1"),
        difficulties={"Q1": "-0.8", "Q2": "0.0", "Q3": "0.8"},
        diagnostics={"warnings": []},
        eligible_count=120,
        synthetic=False,
    )

    # Valid same-subject anchor equating with constant shift +0.5 -> drift 0.0
    eq = validate_cross_form_equating(
        pkg2,
        src_cal,
        {"Q1": "-0.3", "Q2": "0.5", "Q3": "1.3"},
        {"Q1": "Q1", "Q2": "Q2", "Q3": "Q3"},
        evidence="Common-item anchor linking Form B -> Form A",
    )
    assert Decimal(eq["linking_constant"]) == Decimal("0.5000")
    assert Decimal(eq["max_drift"]) == Decimal("0.0000")
    assert Decimal(eq["equated_difficulties"]["Q1"]) == Decimal("-0.8000")

    # Rejects excessive anchor drift, too few anchors, synthetic source, and cross-subject pooling
    with pytest.raises(ValueError, match="drift"):
        validate_cross_form_equating(
            pkg2,
            src_cal,
            {"Q1": "-0.3", "Q2": "2.5", "Q3": "1.3"},
            {"Q1": "Q1", "Q2": "Q2", "Q3": "Q3"},
            evidence="Excessive drift check evidence",
        )
    with pytest.raises(ValueError, match="anchor"):
        validate_cross_form_equating(
            pkg2,
            src_cal,
            {"Q1": "-0.3", "Q2": "0.5", "Q3": "1.3"},
            {"Q1": "Q1", "Q2": "Q2"},
            evidence="Too few anchors check",
        )

    # Cross-subject equating blocked
    t2.subject = "biology"
    t2.save(update_fields=["subject"])
    pkg2.subject = "biology"
    pkg2.save(update_fields=["subject"])
    with pytest.raises(ValueError, match="unrelated subjects"):
        validate_cross_form_equating(
            pkg2,
            src_cal,
            {"Q1": "-0.3", "Q2": "0.5", "Q3": "1.3"},
            {"Q1": "Q1", "Q2": "Q2", "Q3": "Q3"},
            evidence="Cross subject equating attempt",
        )


@pytest.mark.django_db
def test_approved_snapshot_immutability_and_submission_isolation():
    admin = User.objects.create_superuser(email="imm-adm@example.test", password="pw")
    teacher = User.objects.create_user(email="imm-t@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email="imm-s@example.test", password="pw", role="student")
    test, pkg, qs = _make_chem_package(teacher, identifier="imm-pkg")

    cal1 = RashCalibration.objects.create(
        package=pkg,
        subject="chemistry",
        version="v1-frozen",
        model_type=MODEL_RASCH_1PL,
        dataset_digest="2" * 64,
        reference="First approved snapshot",
        mean=Decimal("0"),
        standard_deviation=Decimal("1"),
        difficulties={"Q1": "-0.5", "Q2": "0.0", "Q3": "0.5"},
        diagnostics={"warnings": []},
        eligible_count=80,
        synthetic=False,
    )
    cal1 = approve_calibration(cal1.pk, admin, "Approve frozen v1 calibration snapshot")

    # Student takes attempt while v1 is active
    att = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    for q, idx in zip(qs, (0, 0, 1)):
        ch = q.choices.order_by("pk")[idx]
        ans = StudentAnswer.objects.create(attempt=att, question=q)
        ans.selected_choices.add(ch)
    SubmitAttemptService.execute(att.pk, student)

    # Submission NEVER mutates approved calibration parameters
    cal1.refresh_from_db()
    assert cal1.difficulties == {"Q1": "-0.5", "Q2": "0.0", "Q3": "0.5"}
    res = Result.objects.get(attempt=att)
    assert res.rash_revisions.first().calibration_id == cal1.pk

    # DB-level immutability: mutating approved snapshot fields raises ValueError
    cal1.difficulties = {"Q1": "9.9", "Q2": "0.0", "Q3": "0.5"}
    with pytest.raises(ValueError, match="immutable"):
        cal1.save()
    cal1.refresh_from_db()
    cal1.mean = Decimal("1.5")
    with pytest.raises(ValueError, match="immutable"):
        cal1.save()
    cal1.refresh_from_db()

    # Lifecycle supersede IS allowed without mutating historical result revision
    supersede_calibration(cal1.pk, admin, "Supersede with newer calibration version")
    cal1.refresh_from_db()
    assert cal1.status == RashCalibration.Status.SUPERSEDED
    assert res.rash_revisions.first().calibration_id == cal1.pk


# ---------------------------------------------------------------------------
# Regrading Governance, Stale Impact Preview, Cert History & Historical Detail API
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_regrading_mandatory_impact_preview_audit_certs_and_historical_detail():
    admin = User.objects.create_superuser(email="reg-adm@example.test", password="pw")
    teacher = User.objects.create_user(email="reg-t@example.test", password="pw", role="teacher")
    s1 = User.objects.create_user(email="reg-s1@example.test", password="pw", role="student")
    s2 = User.objects.create_user(email="reg-s2@example.test", password="pw", role="student")
    test, pkg, qs = _make_chem_package(teacher, identifier="reg-gov")

    t_past = timezone.now() - timedelta(hours=2)
    cal_v1 = RashCalibration.objects.create(
        package=pkg,
        subject="chemistry",
        version="v1",
        status=RashCalibration.Status.APPROVED,
        approved_at=t_past,
        approved_by=admin,
        model_type=MODEL_RASCH_1PL,
        dataset_digest="3" * 64,
        reference="Initial approved calibration v1",
        mean=Decimal("-2"),
        standard_deviation=Decimal("1"),
        difficulties={"Q1": "-0.5", "Q2": "0.0", "Q3": "0.5"},
        diagnostics={"warnings": []},
        eligible_count=50,
        synthetic=False,
    )

    att1 = TestAttempt.objects.create(test=test, student=s1, status=TestAttempt.Status.IN_PROGRESS)
    TestAttempt.objects.filter(pk=att1.pk).update(started_at=t_past + timedelta(minutes=5))
    for q in qs:
        ans = StudentAnswer.objects.create(attempt=att1, question=q)
        ans.selected_choices.add(q.choices.get(is_correct=True))
    SubmitAttemptService.execute(att1.pk, s1)
    res1 = Result.objects.get(attempt=att1)
    rev1 = res1.rash_revisions.first()
    assert rev1.state == "final"

    # Default mock certificate restriction stays active
    assert rash_certificate_status(res1) == "rules_unverified"
    with override_settings(RASH_MOCK_CERTIFICATES_ENABLED=True):
        cert, created = generate_rash_certificate(res1)
        assert created is True
        first_cert_no = cert.certificate_number

    # Approve a shifted v2 calibration
    cal_v2 = RashCalibration.objects.create(
        package=pkg,
        subject="chemistry",
        version="v2",
        model_type=MODEL_RASCH_1PL,
        dataset_digest="4" * 64,
        reference="Updated approved calibration v2",
        mean=Decimal("2"),
        standard_deviation=Decimal("1"),
        difficulties={"Q1": "-0.5", "Q2": "0.0", "Q3": "0.5"},
        diagnostics={"warnings": []},
        eligible_count=100,
        synthetic=False,
    )
    cal_v2 = approve_calibration(cal_v2.pk, admin, "Approve updated calibration v2 for regrade")

    api = _client(admin)

    # 1. Non-dry-run recalculate WITHOUT impact preview is blocked (409 impact_preview_required)
    no_prev = api.post(
        f"/api/v1/panel/rash/packages/{pkg.pk}/recalculate/",
        {"calibration_id": cal_v2.pk, "dry_run": False, "reason": "Apply v2 without preview"},
        format="json",
    )
    assert no_prev.status_code == status.HTTP_409_CONFLICT
    assert no_prev.data["code"] == "impact_preview_required"

    # 2. Run impact preview -> logs audit event and computes deterministic impact_digest
    imp1 = api.get(f"/api/v1/panel/rash/calibrations/{cal_v2.pk}/impact/")
    assert imp1.status_code == 200 and imp1.data["impact_digest"]
    digest1 = imp1.data["impact_digest"]

    # 3. Completing another eligible attempt makes the previous preview stale -> 409 stale_impact_preview
    att2 = TestAttempt.objects.create(test=test, student=s2, status=TestAttempt.Status.IN_PROGRESS)
    StudentAnswer.objects.create(attempt=att2, question=qs[0]).selected_choices.add(qs[0].choices.get(is_correct=True))
    SubmitAttemptService.execute(att2.pk, s2)

    stale = api.post(
        f"/api/v1/panel/rash/packages/{pkg.pk}/recalculate/",
        {"calibration_id": cal_v2.pk, "dry_run": False, "impact_digest": digest1, "reason": "Apply stale v2 preview"},
        format="json",
    )
    assert stale.status_code == status.HTTP_409_CONFLICT
    assert stale.data["code"] == "stale_impact_preview"

    # 4. Refresh impact preview -> non-dry-run recalculate succeeds, logs diffs, supersedes old cert history
    imp2 = api.get(f"/api/v1/panel/rash/calibrations/{cal_v2.pk}/impact/")
    assert imp2.status_code == 200
    recalc = api.post(
        f"/api/v1/panel/rash/packages/{pkg.pk}/recalculate/",
        {
            "calibration_id": cal_v2.pk,
            "dry_run": False,
            "impact_digest": imp2.data["impact_digest"],
            "reason": "Apply calibrated v2 across chemistry cohort",
        },
        format="json",
    )
    assert recalc.status_code == 200
    assert recalc.data["recalculated"] == 1
    assert recalc.data["changed_results_count"] == 1
    assert recalc.data["changed_results"][0]["result_id"] == res1.pk
    assert recalc.data["notifications_enqueued"] == 1
    assert recalc.data["certificates_superseded"] == 1
    assert RashCertificateHistory.objects.filter(certificate_number=first_cert_no).exists()
    res1.refresh_from_db()
    assert res1.certificate_withheld is False
    assert Result.objects.get(attempt=att2).rash_revisions.count() == 1

    # 5. Audit event preserves provenance & diffs
    audit_ev = AdministrativeAuditEvent.objects.filter(
        subject_id=pkg.pk, action="rash.results_recalculated"
    ).order_by("-pk").first()
    assert audit_ev is not None
    assert audit_ev.details["impact_digest"] == imp2.data["impact_digest"]
    assert audit_ev.details["changed_results_count"] >= 1

    # 6. Historical calibration inspection endpoint + list annotation work cleanly
    detail_v1 = api.get(f"/api/v1/panel/rash/calibrations/{cal_v1.pk}/")
    assert detail_v1.status_code == 200
    assert detail_v1.data["status"] == RashCalibration.Status.SUPERSEDED
    assert detail_v1.data["difficulties"] == {"Q1": "-0.5", "Q2": "0.0", "Q3": "0.5"}
    assert detail_v1.data["package_identifier"] == pkg.identifier
    assert len(detail_v1.data["audit_events"]) >= 1

    detail_v2 = api.get(f"/api/v1/panel/rash/calibrations/{cal_v2.pk}/")
    assert detail_v2.status_code == 200
    assert detail_v2.data["result_revisions_count"] >= 2
