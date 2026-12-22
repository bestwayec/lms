"""Phase 1 Workstream 3 tests: All-subject Rasch architecture, domain grading, UX headers & English exclusion."""

from __future__ import annotations

from decimal import Decimal
import hashlib
import pytest
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.notifications.models import OutboxMessage
from apps.notifications.rash_cards import render_rash_card
from apps.notifications.services.telegram_service import TelegramService
from apps.results.models import Result
from apps.results.serializers import ResultDetailSerializer
from apps.results.services.pdf_service import generate_certificate_pdf
from apps.tests.exam_profiles import get_profile, profile_for_test
from apps.tests.models import (
    Choice,
    GapBlank,
    GapResponse,
    Question,
    RashExamPackage,
    RashResultRevision,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rash_architecture import (
    UzbekRashModeError,
    audit_historical_english_subject_ambiguities,
    convert_legacy_uzbek_test_to_rash,
    enforce_uzbek_attempt_mode,
    is_english_assessment,
    resolve_subject_rasch_profile,
    resolve_uzbek_rash_mode,
)
from apps.tests.rash_subjects import (
    check_subject_short_answer,
    normalize_biology_answer,
    normalize_chemistry_answer,
    normalize_law_answer,
    requires_written_essay,
    spec_for_subject,
    subject_certificate_subtitle,
    subject_telegram_header,
)
from apps.tests.services import SubmitAttemptService


def _client(user=None) -> APIClient:
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    return c


# ---------------------------------------------------------------------------
# Unit Tests: Chemistry, Biology, Law, Uzbek Subject Specs & Normalizers
# ---------------------------------------------------------------------------


def test_subject_specs_uzbek_preserved_and_non_uzbek_no_essay():
    uz_spec = spec_for_subject("uzbek")
    assert uz_spec is not None and uz_spec.expected_objective_fields == 49
    assert requires_written_essay("uzbek", "full") is True
    assert requires_written_essay("uzbek", "practice") is False

    for subj in ("chemistry", "biology", "law"):
        spec = spec_for_subject(subj)
        assert spec is not None
        assert spec.requires_essay is False
        assert spec.official_certificate_claimed is False
        assert requires_written_essay(subj, "full") is False
        assert requires_written_essay(subj, "practice") is False


def test_chemistry_domain_normalizer_formulas_ions_and_tolerance():
    assert normalize_chemistry_answer("2H2 + O2 -> 2H2O") == normalize_chemistry_answer("2H2+O2->2H2O")
    assert normalize_chemistry_answer("2H₂ + O₂ → 2H₂O") == normalize_chemistry_answer("2H2+O2->2H2O")
    assert normalize_chemistry_answer("Fe 3+") == normalize_chemistry_answer("Fe^{3+}") == "fe3+"
    assert normalize_chemistry_answer("SO4 2-") == normalize_chemistry_answer("SO₄²⁻") == "so42-"
    assert normalize_chemistry_answer("N₂ + 3H₂ ⇌ 2NH₃") == "n2+3h2<->2nh3"

    assert check_subject_short_answer("Fe 3+", ["Fe^{3+}"], subject="chemistry") is True
    assert check_subject_short_answer("2H₂ + O₂ -> 2H₂O", ["2H2+O2->2H2O"], subject="chemistry") is True
    assert check_subject_short_answer("1,2508", ["1.25"], subject="chemistry", numeric_tolerance=0.001) is True
    assert check_subject_short_answer("1.30", ["1.25"], subject="chemistry", numeric_tolerance=0.001) is False


def test_biology_domain_normalizer_decimal_comma_and_genetics():
    assert normalize_biology_answer("2,5") == "2.5"
    assert normalize_biology_answer("Aa × Aa") == normalize_biology_answer("aa x aa") == "aa x aa"
    assert normalize_biology_answer("3 : 1") == "3:1"
    assert check_subject_short_answer("2,5", ["2.5"], subject="biology") is True
    assert check_subject_short_answer("Aa × Aa", ["Aa x Aa"], subject="biology") is True
    assert check_subject_short_answer("3 : 1", ["3:1"], subject="biology") is True


def test_law_domain_normalizer_and_non_official_metadata():
    assert normalize_law_answer("15-modda") == normalize_law_answer("15 modda") == "15-modda"
    assert check_subject_short_answer("15 modda", ["15-modda"], subject="law") is True
    assert get_profile("ms_law") is not None
    law_prof = resolve_subject_rasch_profile("law", assessment_category="national_cert", rash_mode="practice")
    assert law_prof["rasch_eligible"] is True
    assert law_prof["requires_essay"] is False
    assert law_prof["official_national_equivalence"] is False


# ---------------------------------------------------------------------------
# DB Integration: Revisioned Chemistry/Biology/Law Grading & ResultDetails
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_chemistry_revisioned_text_gap_and_dual_open_grading(db):
    teacher = User.objects.create_user(email="chem-t@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email="chem-s@example.test", password="pw", role="student")
    course = Course.objects.create(title="Chem", slug="chem-p1", teacher=teacher)
    test = Test.objects.create(
        title="Chemistry National Cert RASH Full Mock",
        course=course,
        subject="chemistry",
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
        status=Test.Status.PUBLISHED,
    )
    # Q1: revisioned TEXT_MATCH testing formula + ion equivalence
    q1 = Question.objects.create(
        test=test,
        position=1,
        text="Reaction + ion",
        question_type=Question.QuestionType.TEXT_MATCH,
        correct_text="2H2+O2->2H2O",
        points=2,
        config={"rash_label": "Q1", "rash_revision": True},
    )
    # Q2: GAP_FILL using Chemistry tolerance
    q2 = Question.objects.create(
        test=test,
        position=2,
        text="Molar mass ___ and pH ___",
        question_type=Question.QuestionType.GAP_FILL,
        points=2,
        config={"rash_label": "Q2", "numeric_tolerance": 0.01},
    )
    GapBlank.objects.create(question=q2, position=0, answer_text="H2SO4")
    GapBlank.objects.create(question=q2, position=1, answer_text="2.35")
    # Q3: DUAL_OPEN_CALC (partial credit in ResultDetailSerializer)
    q3 = Question.objects.create(
        test=test,
        position=3,
        text="Part A & Part B",
        question_type=Question.QuestionType.DUAL_OPEN_CALC,
        correct_text="Fe3+|12.5",
        points=2,
        config={"rash_label": "Q3", "numeric_tolerance": 0.05},
    )

    RashExamPackage.objects.create(
        identifier="chem-full-test",
        test=test,
        subject="chemistry",
        profile_key="ms_chemistry",
        mode=RashExamPackage.Mode.FULL,
        source_origin=RashExamPackage.SourceOrigin.STUDIO_PACKAGE,
        revision="1.0",
        source_digest="d" * 64,
        manifest_digest="e" * 64,
        attribution="GRANDEC",
        review_confirmed=True,
        distribution_confirmed=True,
        classroom_distribution_confirmed=True,
        published_at=timezone.now(),
    )

    att = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    StudentAnswer.objects.create(attempt=att, question=q1, text_answer="2H₂ + O₂ → 2H₂O")
    a2 = StudentAnswer.objects.create(attempt=att, question=q2, text_answer="")
    GapResponse.objects.create(answer=a2, blank_position=0, response_text="H_{2}SO_{4}")
    GapResponse.objects.create(answer=a2, blank_position=1, response_text="2,355")
    # Q3: Part A correct via ion normalizer ('Fe 3+'), Part B wrong
    StudentAnswer.objects.create(attempt=att, question=q3, text_answer="Fe 3+|99")

    SubmitAttemptService.execute(att.pk, student)
    res = Result.objects.get(attempt=att)
    rev = res.rash_revisions.first()
    assert rev is not None
    # Chemistry never requires an Uzbek essay even in Full Mock mode
    assert rev.state == RashResultRevision.State.PENDING_CALIBRATION
    assert rev.essay_raw is None
    assert StudentAnswer.objects.get(attempt=att, question=q1).is_correct is True
    assert StudentAnswer.objects.get(attempt=att, question=q2).is_correct is True
    assert StudentAnswer.objects.get(attempt=att, question=q3).is_correct is False
    assert att.result.grading_status == "graded"

    # Detail serializer reflects Chemistry partial credit (q3 earned 1.0 of 2.0 -> partial)
    detail = ResultDetailSerializer(res).data["question_details"]
    q3_detail = next(item for item in detail if item["question_id"] == q3.pk)
    assert q3_detail["earned_points"] == 1.0
    assert q3_detail["status"] == "partial"


@pytest.mark.django_db
def test_biology_and_law_assessment_flows(db):
    teacher = User.objects.create_user(email="bio-t@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email="bio-s@example.test", password="pw", role="student")
    bio_course = Course.objects.create(title="Bio", slug="bio-p1", teacher=teacher)
    bio_test = Test.objects.create(
        title="Biology Practice",
        course=bio_course,
        subject="biology",
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=Test.AssessmentCategory.NATIONAL_CERT,
        status=Test.Status.PUBLISHED,
    )
    bq1 = Question.objects.create(
        test=bio_test,
        position=1,
        text="Genetics ratio",
        question_type=Question.QuestionType.TEXT_MATCH,
        correct_text="Aa x Aa",
        points=1,
        config={"rash_label": "Q1", "rash_revision": True},
    )
    bq2 = Question.objects.create(
        test=bio_test,
        position=2,
        text="Calc parts",
        question_type=Question.QuestionType.DUAL_OPEN_CALC,
        correct_text="2.5|3:1",
        points=2,
        config={"rash_label": "Q2"},
    )
    att_b = TestAttempt.objects.create(test=bio_test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    StudentAnswer.objects.create(attempt=att_b, question=bq1, text_answer="Aa × Aa")
    StudentAnswer.objects.create(attempt=att_b, question=bq2, text_answer="2,5|3 : 1")
    SubmitAttemptService.execute(att_b.pk, student)
    assert StudentAnswer.objects.get(attempt=att_b, question=bq1).is_correct is True
    assert StudentAnswer.objects.get(attempt=att_b, question=bq2).is_correct is True

    # Law test with LEGAL_CASE_STUDY + short citation
    law_test = Test.objects.create(
        title="Law Practice Case",
        course=bio_course,
        subject="law",
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=Test.AssessmentCategory.NATIONAL_CERT,
        status=Test.Status.PUBLISHED,
    )
    lq1 = Question.objects.create(
        test=law_test,
        position=1,
        text="Case study scenario",
        question_type=Question.QuestionType.LEGAL_CASE_STUDY,
        points=1,
        config={"rash_label": "Q1"},
    )
    lc1 = Choice.objects.create(question=lq1, text="Article 15 applies", is_correct=True)
    lq2 = Question.objects.create(
        test=law_test,
        position=2,
        text="Cite article",
        question_type=Question.QuestionType.SHORT_ANSWER,
        correct_text="15-modda",
        points=1,
        config={"rash_label": "Q2"},
    )
    att_l = TestAttempt.objects.create(test=law_test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    al1 = StudentAnswer.objects.create(attempt=att_l, question=lq1)
    al1.selected_choices.add(lc1)
    StudentAnswer.objects.create(attempt=att_l, question=lq2, text_answer="15 modda")
    SubmitAttemptService.execute(att_l.pk, student)
    assert Result.objects.get(attempt=att_l).correct_answers == 2


# ---------------------------------------------------------------------------
# Certificates, Telegram Rendering & Multi-Subject Teacher Workspace (No Uzbek Leak)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_certificates_and_telegram_render_subject_accurate_headers(monkeypatch):
    # Subject-specific certificate subtitles never leak Uzbek Language title onto Chemistry/Biology/Law
    assert "KIMYO" in subject_certificate_subtitle("chemistry")
    assert "O‘ZBEK" not in subject_certificate_subtitle("chemistry")
    assert "BIOLOGIYA" in subject_certificate_subtitle("biology")
    assert "HUQUQSHUNOSLIK" in subject_certificate_subtitle("law")

    pdf_bytes = generate_certificate_pdf(
        certificate_number="GRA-CHEM-0001",
        student_full_name="Test Student",
        course_title="Chemistry Course",
        test_title="Kimyo Mock",
        percentage=72.5,
        issued_at=timezone.now(),
        verify_url="https://example.test/verify/GRA-CHEM-0001/",
        rash_level="A",
        subject="chemistry",
    )
    assert pdf_bytes.startswith(b"%PDF")

    sent_texts: list[str] = []

    def _fake_send(cls, **kwargs):
        sent_texts.append(kwargs["text"])
        return {"success": True, "message_id": 1, "error": None}

    monkeypatch.setattr(TelegramService, "_send_message", classmethod(_fake_send))

    teacher = User.objects.create_user(email="tg-t@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email="tg-s@example.test", password="pw", role="student")
    course = Course.objects.create(title="Bio", slug="bio-tg", teacher=teacher)
    chem_test = Test.objects.create(title="Chem Quiz", course=course, subject="chemistry")
    chem_att = TestAttempt.objects.create(test=chem_test, student=student)
    TelegramService.send_test_result(
        chat_id=12345,
        student_name="Ali",
        test_title="Chem Quiz",
        percentage=80.0,
        is_passed=True,
        score="8",
        max_score="10",
        attempt=chem_att,
    )
    assert sent_texts[-1].startswith(subject_telegram_header("chemistry"))
    assert "Ona Tili" not in sent_texts[-1]

    # Even if historical IELTS test has subject="uzbek", Telegram header renders English!
    hist_ielts = Test.objects.create(
        title="Historical IELTS", course=course, subject="uzbek", exam_type=Test.ExamType.IELTS_ACADEMIC,
    )
    ielts_att = TestAttempt.objects.create(test=hist_ielts, student=student)
    TelegramService.send_test_result(
        chat_id=12345,
        student_name="Ali",
        test_title="Historical IELTS",
        percentage=75.0,
        is_passed=True,
        score="7.5",
        max_score="9",
        attempt=ielts_att,
    )
    assert sent_texts[-1].startswith(subject_telegram_header("english"))
    assert "Ona Tili" not in sent_texts[-1]

    # RASH card for non-Uzbek package does not render Uzbek essay lines
    Question.objects.create(test=chem_test, position=1, text="Q1", config={"rash_label": "Q1"})
    Question.objects.create(test=chem_test, position=2, text="Q2", config={"rash_label": "Q2"})
    pkg = RashExamPackage.objects.create(
        identifier="chem-tg-card",
        test=chem_test,
        subject="chemistry",
        profile_key="ms_chemistry",
        mode=RashExamPackage.Mode.FULL,
        revision="1.0",
        source_digest="1" * 64,
        manifest_digest="2" * 64,
        attribution="GRANDEC",
        review_confirmed=True,
        distribution_confirmed=True,
        published_at=timezone.now(),
    )
    assert pkg.subject == "chemistry"
    res = Result.objects.create(
        attempt=chem_att,
        student=student,
        test=chem_test,
        course=course,
        total_questions=2,
        correct_answers=2,
        wrong_answers=0,
        score=Decimal("2"),
        max_score=Decimal("2"),
        percentage=Decimal("100"),
        is_passed=True,
        scoring_version="rash:1.0",
    )
    rev = RashResultRevision.objects.create(
        result=res,
        number=1,
        policy_version="grandec-rash-t-mock-v1",
        state=RashResultRevision.State.PENDING_CALIBRATION,
        scoring_tier="uncalibrated_rasch",
        objective_raw=2,
    )
    msg = OutboxMessage.objects.create(
        dedup_key=f"chem-card:{rev.pk}",
        recipient=student,
        event=OutboxMessage.Event.RASH_RESULT,
        payload={"result_id": res.pk, "revision": 1},
    )
    card = render_rash_card(msg, "uz", lambda p: [[p]])
    assert card is not None and "Insho" not in card.text


@pytest.mark.django_db
def test_attestation_and_multi_subject_workspace_filter():
    admin = User.objects.create_superuser(email="att-adm@example.test", password="pw")
    teacher = User.objects.create_user(email="att-t@example.test", password="pw", role="teacher")
    course = Course.objects.create(title="Att", slug="att-c", teacher=teacher)
    att_test = Test.objects.create(
        title="Chemistry Attestation",
        course=course,
        created_by=teacher,
        subject="chemistry",
        exam_type=Test.ExamType.GENERAL,
        assessment_category=Test.AssessmentCategory.ATTESTATION,
        status=Test.Status.PUBLISHED,
    )
    Question.objects.create(test=att_test, position=1, text="Q1")
    Question.objects.create(test=att_test, position=2, text="Q2")

    # Independent Attestation profile requires explicit practice request
    prof_off = resolve_subject_rasch_profile("chemistry", assessment_category="attestation")
    assert prof_off["rasch_eligible"] is False and prof_off["profile_key"] == "attestation_general"
    prof_on = resolve_subject_rasch_profile("chemistry", assessment_category="attestation", rash_mode="practice")
    assert prof_on["rasch_eligible"] is True

    # Registering Attestation package rejects full mode and defaults to practice + attestation_general
    adm = _client(admin)
    bad = adm.post("/api/v1/panel/rash/packages/register/", {"test_id": att_test.pk, "mode": "full"}, format="json")
    assert bad.status_code == 400 and bad.data["code"] == "attestation_practice_only"

    good = adm.post("/api/v1/panel/rash/packages/register/", {"test_id": att_test.pk}, format="json")
    assert good.status_code == 201
    assert good.data["mode"] == "practice"
    assert good.data["profile_key"] == "attestation_general"

    # Teacher workspace supports ?subject=chemistry filter
    ws_chem = _client(teacher).get("/api/v1/rash/teacher/workspace/", {"subject": "chemistry"})
    assert ws_chem.status_code == 200
    assert any(row["id"] == att_test.pk for row in ws_chem.data["my_exams"])


# ---------------------------------------------------------------------------
# Strict English Exclusion & Historical Mislabeled Uzbek Audit
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_strict_english_exclusion_and_historical_ambiguity_audit():
    english_cases = [
        ("english", Test.ExamType.IELTS_ACADEMIC),
        ("english", Test.ExamType.IELTS_GENERAL),
        ("english", Test.ExamType.CEFR_MULTILEVEL),
        ("english_reading", Test.ExamType.GENERAL),
        ("english_listening", Test.ExamType.GENERAL),
        ("english_writing", Test.ExamType.GENERAL),
        ("english_speaking", Test.ExamType.GENERAL),
        ("uzbek", Test.ExamType.IELTS_ACADEMIC),
        ("uzbek", Test.ExamType.IELTS_GENERAL),
        ("uzbek", Test.ExamType.CEFR_MULTILEVEL),
    ]
    for subj, ex_type in english_cases:
        assert is_english_assessment(subj, exam_type=ex_type) is True
        with pytest.raises(UzbekRashModeError) as exc:
            resolve_subject_rasch_profile(subj, exam_type=ex_type, rash_mode="practice")
        assert exc.value.code == "english_excluded_from_rasch"

    # Preserved contract for subject="uzbek" with IELTS exam_type in resolve_uzbek_rash_mode
    with pytest.raises(UzbekRashModeError) as uz_err:
        resolve_uzbek_rash_mode("uzbek", exam_type=Test.ExamType.IELTS_ACADEMIC)
    assert uz_err.value.code == "uzbek_rash_mode_only"

    # Forced rash_mode on explicit English subject raises english_excluded_from_rasch
    with pytest.raises(UzbekRashModeError) as en_err:
        resolve_uzbek_rash_mode("english", exam_type=Test.ExamType.CEFR_MULTILEVEL, rash_mode="practice")
    assert en_err.value.code == "english_excluded_from_rasch"

    admin = User.objects.create_superuser(email="eng-adm@example.test", password="pw")
    teacher = User.objects.create_user(email="eng-t@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email="eng-s@example.test", password="pw", role="student")
    course = Course.objects.create(title="English IELTS", slug="eng-ielts", teacher=teacher)

    hist_ielts = Test.objects.create(
        title="Legacy Mislabeled IELTS Academic",
        course=course,
        created_by=teacher,
        subject="uzbek",
        exam_type=Test.ExamType.IELTS_ACADEMIC,
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
        status=Test.Status.PUBLISHED,
    )
    q1 = Question.objects.create(test=hist_ielts, position=1, text="Reading Q1", points=1)
    c1 = Choice.objects.create(question=q1, text="True", is_correct=True)
    Question.objects.create(test=hist_ielts, position=2, text="Listening Q2", points=1)

    # profile_for_test never resolves historical mislabeled IELTS to ms_uzbek
    assert profile_for_test(hist_ielts) is None

    # convert_legacy_uzbek_test_to_rash blocks conversion as english_excluded_from_rasch
    with pytest.raises(UzbekRashModeError) as conv_err:
        convert_legacy_uzbek_test_to_rash(hist_ielts, admin, dry_run=False)
    assert conv_err.value.code == "english_excluded_from_rasch"

    # Package registration endpoint blocks English tests
    reg = _client(admin).post("/api/v1/panel/rash/packages/register/", {"test_id": hist_ielts.pk}, format="json")
    assert reg.status_code == 400 and reg.data["code"] == "english_excluded"

    # enforce_uzbek_attempt_mode rejects even if a RashExamPackage were ever attached in DB
    bad_pkg = RashExamPackage.objects.create(
        identifier="bad-eng-pkg",
        test=hist_ielts,
        subject="uzbek",
        mode=RashExamPackage.Mode.PRACTICE,
        revision="1.0",
        source_digest="x" * 64,
        manifest_digest=hashlib.sha256(b"x").hexdigest(),
        review_confirmed=True,
        distribution_confirmed=True,
        published_at=timezone.now(),
    )
    with pytest.raises(UzbekRashModeError) as enf_err:
        enforce_uzbek_attempt_mode(hist_ielts)
    assert enf_err.value.code == "english_excluded_from_rasch"

    # Read-only historical audit flags both the mislabeled Test and linked package without mutating them
    audit = audit_historical_english_subject_ambiguities()
    assert audit["mislabeled_uzbek_english_tests_count"] >= 1
    assert any(r["id"] == hist_ielts.pk for r in audit["mislabeled_uzbek_english_tests"])
    assert any(r["id"] == bad_pkg.pk for r in audit["english_linked_rash_packages"])
    hist_ielts.refresh_from_db()
    assert hist_ielts.subject == "uzbek"  # read-only audit never mutates historical rows
    bad_pkg.delete()

    # Submitting an English IELTS attempt leaves Rasch fields empty / untouched
    att = TestAttempt.objects.create(test=hist_ielts, student=student, status=TestAttempt.Status.IN_PROGRESS)
    a1 = StudentAnswer.objects.create(attempt=att, question=q1)
    a1.selected_choices.add(c1)
    SubmitAttemptService.execute(att.pk, student)
    res = Result.objects.get(attempt=att)
    assert res.rasch_score == Decimal("0.00")
    assert res.max_rasch_score == Decimal("0.00")
    assert res.rasch_mode == ""
    assert not res.rash_revisions.exists()
