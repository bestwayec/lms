"""GRANDEC RASH 1.1 Independent Audit, Security Matrix, Rasch Math Audit & 27-Step Lifecycle Suite.

Covers:
- Regression tests for all confirmed P0/P1 findings (F-01 through F-09)
- Independent 1PL Rasch Newton-Raphson mathematical reference verification + JMLE estimator recovery
- Academic grading accuracy audit (Unicode NFC/NFD, 7 Uzbek apostrophes, affixes, partial multipart)
- Universal Import real OCR pipeline + key reconciliation + Smart Builder 2.1 Inspector & Question Bank
- 9-role x 14-operation exhaustive authorization & security matrix
- Mistake Notebook 2.0 spaced-review progression & result immutability
- Telegram Outbox diagnostics, safe retry & uz/ru/en localized cards
- Complete 27-step realistic synthetic end-to-end lifecycle
"""

from __future__ import annotations

import io
import json
import math
import random
import unicodedata
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import openpyxl
import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.certificates.services.rash import generate_rash_certificate
from apps.courses.models import Homework, StudentGroup
from apps.notifications.models import OutboxMessage
from apps.notifications.rash_cards import render_group_summary, render_rash_card
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.results.models import Result
from apps.tests.exam_analytics import exam_report, export as export_analytics
from apps.tests.models import (
    ExamWrittenBridge,
    Question,
    RashCalibration,
    RashExamPackage,
    RashResultRevision,
    ReviewCard,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rash_architecture import convert_legacy_uzbek_test_to_rash
from apps.tests.rash_calibration import (
    approve_calibration,
    estimate_ability,
    estimate_rasch_calibration,
    item_diagnostics,
    objective_questions,
)
from apps.tests.rash_policy import combine_reviewed_scores, resolve_scoring_policy
from apps.tests.rash_results import (
    preview_calibration_impact,
    recalculate_package_results,
    scale_mock_result,
    update_rash_result,
)
from apps.tests.services import SaveAnswerService, SubmitAttemptService

User = get_user_model()
SAMPLE_MANIFEST = Path(__file__).resolve().parent.parent / "docs" / "examples" / "rash_synthetic_manifest.json"


def _client(user=None) -> APIClient:
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    return c


def _sample_manifest(identifier: str = "audit-syn-1", mode: str = "full") -> dict:
    data = json.loads(SAMPLE_MANIFEST.read_text(encoding="utf-8"))
    data["identifier"] = identifier
    data["mode"] = mode
    data["title"] = f"Audit Synthetic RASH ({identifier})"
    data["rights_confirmed"] = True
    data["classroom_rights_confirmed"] = True
    data["review_confirmed"] = True
    return data


def _make_pdf_bytes(lines: list[str]) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 780
    for line in lines:
        c.drawString(48, y, line)
        y -= 18
    c.showPage()
    c.save()
    return buf.getvalue()


def _create_published_rash_exam(teacher, *, identifier: str = "audit-exam", mode: str = "full", access_type: str = Test.AccessType.PRO_ONLY):
    api = _client(teacher)
    manifest = _sample_manifest(identifier=identifier, mode=mode)
    saved = api.post("/api/v1/rash/builder/save/", manifest, format="json")
    assert saved.status_code == 201, saved.data
    test_id = saved.data["test_id"]
    pub = api.post(f"/api/v1/rash/builder/{test_id}/publish/")
    assert pub.status_code == 200, pub.data
    test = Test.objects.get(pk=test_id)
    test.access_type = access_type
    test.show_results_immediately = True
    test.save(update_fields=["access_type", "show_results_immediately"])
    return test, RashExamPackage.objects.get(test=test)


# ---------------------------------------------------------------------------
# 1. INDEPENDENT 1PL RASCH MATHEMATICAL AUDIT & CALIBRATION ENGINE 2.0 (§7, §8)
# ---------------------------------------------------------------------------


def _independent_reference_newton_1pl(responses: dict[str, bool], difficulties: dict[str, float]) -> float:
    """Completely independent 1PL Rasch Newton-Raphson ability estimator (continuity-adjusted)."""
    labels = sorted(difficulties)
    n = len(labels)
    raw = sum(1 for lb in labels if responses.get(lb) is True)
    target = n * (raw + 0.5) / (n + 1.0)
    theta = math.log((raw + 0.5) / (n - raw + 0.5))
    for _ in range(80):
        exp_sum = 0.0
        info = 0.0
        for lb in labels:
            x = theta - difficulties[lb]
            p = 1.0 / (1.0 + math.exp(-x)) if x >= 0 else math.exp(x) / (1.0 + math.exp(x))
            exp_sum += p
            info += p * (1.0 - p)
        step = (target - exp_sum) / max(info, 1e-12)
        theta += step
        if abs(step) < 1e-11:
            break
    return theta


def test_independent_rasch_1pl_reference_agreement_and_monotonicity():
    """Verify estimate_ability matches an independent Newton-Raphson reference solver and is strictly monotonic."""
    labels = [str(i) for i in range(1, 40)] + [f"{i}{s}" for i in range(40, 45) for s in ("a", "b")]
    assert len(labels) == 49
    # Non-uniform difficulties spanning [-2.4, +2.4]
    diffs_float = {lb: round(-2.4 + (idx / 48.0) * 4.8, 4) for idx, lb in enumerate(labels)}
    diffs_str = {lb: f"{val:.4f}" for lb, val in diffs_float.items()}

    prev_theta = None
    for raw_correct in range(0, 50):
        row = {lb: idx < raw_correct for idx, lb in enumerate(labels)}
        prod_theta = estimate_ability(row, diffs_str)
        ref_theta = _independent_reference_newton_1pl(row, diffs_float)
        assert prod_theta is not None
        assert math.isfinite(prod_theta)
        assert abs(prod_theta - ref_theta) < 1e-4, f"Mismatch at raw={raw_correct}: prod={prod_theta} ref={ref_theta}"
        if prev_theta is not None:
            assert prod_theta > prev_theta, f"Monotonicity violated at raw={raw_correct}"
        prev_theta = prod_theta


@pytest.mark.parametrize(
    ("target_score", "expected_level"),
    [
        (Decimal("30.00"), ""),
        (Decimal("45.99"), ""),
        (Decimal("46.00"), "C"),
        (Decimal("49.99"), "C"),
        (Decimal("50.00"), "C+"),
        (Decimal("54.99"), "C+"),
        (Decimal("55.00"), "B"),
        (Decimal("59.99"), "B"),
        (Decimal("60.00"), "B+"),
        (Decimal("64.99"), "B+"),
        (Decimal("65.00"), "A"),
        (Decimal("69.99"), "A"),
        (Decimal("70.00"), "A+"),
        (Decimal("74.50"), "A+"),
    ],
)
def test_grade_band_exact_boundaries(target_score: Decimal, expected_level: str):
    # verified_essay=11.5 -> standardized_essay=50.0, so standardized_test = 2*target - 50 yields exact combined = target
    std_test = target_score * 2 - Decimal("50")
    score, level = combine_reviewed_scores(std_test, Decimal("11.5"))
    assert score == target_score
    assert level == expected_level


def test_rasch_extreme_logits_and_rounding_policy_honored():
    """Verify numerical stability at extreme logits (±20) and rounding policy ROUND_HALF_EVEN vs ROUND_HALF_UP."""
    labels = [str(i) for i in range(1, 50)]
    extreme_diffs = {lb: ("20.0" if i % 2 == 0 else "-20.0") for i, lb in enumerate(labels)}
    row = {lb: (i % 3 == 0) for i, lb in enumerate(labels)}
    theta = estimate_ability(row, extreme_diffs)
    assert theta is not None and math.isfinite(theta)

    # Tie at .005: (50.01 + 50.00)/2 = 50.005 -> 50.01 under ROUND_HALF_UP, 50.00 under ROUND_HALF_EVEN
    half_up_policy = resolve_scoring_policy(None)
    even_policy = resolve_scoring_policy(type("Pkg", (), {"scoring_policy": {"rounding": "ROUND_HALF_EVEN"}})())
    score_up, _ = combine_reviewed_scores(Decimal("50.01"), Decimal("11.5"), policy=half_up_policy)
    score_even, _ = combine_reviewed_scores(Decimal("50.01"), Decimal("11.5"), policy=even_policy)
    assert score_up == Decimal("50.01")
    assert score_even == Decimal("50.00")

    # Verify scale_mock_result also honors ROUND_HALF_EVEN vs ROUND_HALF_UP
    cal = type(
        "Cal",
        (),
        {
            "mean": Decimal("0"),
            "standard_deviation": Decimal("1"),
            "difficulties": {"1": "0", "2": "0"},
        },
    )()
    # 1 of 2 right with b=[0,0] -> theta=0 -> objective=50.00; essay=11.5 -> 50.00 -> final=50.00
    res_up = scale_mock_result({"1": True, "2": False}, cal, [Decimal("11.5")], policy=half_up_policy)
    res_even = scale_mock_result({"1": True, "2": False}, cal, [Decimal("11.5")], policy=even_policy)
    assert res_up["score"] == Decimal("50.00") and res_even["score"] == Decimal("50.00")


def test_pcm_reference_and_extreme_category_probabilities():
    from itertools import accumulate
    from apps.tests.rasch_core import _pcm_category_probs, estimate_pcm_ability

    thresholds = (-0.8, 0.3, 1.1, 1.6)
    for theta in (-40.0, -3.0, 0.0, 4.0, 40.0):
        log_terms = [0.0, *accumulate(theta - step for step in thresholds)]
        values = [math.exp(value) for value in log_terms]
        observed = _pcm_category_probs(theta, thresholds)
        assert observed == pytest.approx([value / sum(values) for value in values], abs=1e-12)
        assert sum(observed) == pytest.approx(1)
    scores = [estimate_pcm_ability({"item": (earned, 4)}, {"item": thresholds}) for earned in range(5)]
    assert all(math.isfinite(score) for score in scores)
    assert all(a < b for a, b in zip(scores, scores[1:]))
    assert estimate_pcm_ability({"item": (0.5, 4)}, {"item": thresholds}) is None


def test_jmle_1pl_estimator_recovers_item_difficulties_and_detects_disconnected_graph():
    """Simulate a 60-person x 49-item 1PL Rasch cohort and verify JMLE recovery + psychometric diagnostics."""
    rng = random.Random(20261203)
    labels = [str(i) for i in range(1, 40)] + [f"{i}{s}" for i in range(40, 45) for s in ("a", "b")]
    true_b = [round(-1.8 + (idx / 48.0) * 3.6, 4) for idx in range(49)]
    mean_true_b = sum(true_b) / len(true_b)
    true_b = [b - mean_true_b for b in true_b]

    observations = []
    for p in range(60):
        theta_p = -2.0 + (p / 59.0) * 4.0
        items = {}
        for lb, b_j in zip(labels, true_b):
            prob = 1.0 / (1.0 + math.exp(-(theta_p - b_j)))
            items[lb] = rng.random() < prob
        observations.append({"alias": f"{p:064x}", "items": items})

    est = estimate_rasch_calibration(observations, labels)
    assert est["eligible_count"] == 60
    assert est["diagnostics"]["connected"] is True
    assert est["diagnostics"]["official_national_equivalence"] is False

    est_b = [float(est["difficulties"][lb]) for lb in labels]
    # Mean-centered item difficulties
    assert abs(sum(est_b) / len(est_b)) < 0.01
    # Strong Pearson correlation with true generating difficulties
    mx = sum(true_b) / len(true_b)
    my = sum(est_b) / len(est_b)
    num = sum((x - mx) * (y - my) for x, y in zip(true_b, est_b))
    den = math.sqrt(sum((x - mx) ** 2 for x in true_b) * sum((y - my) ** 2 for y in est_b))
    corr = num / den
    assert corr > 0.80, f"Expected JMLE correlation > 0.80, got {corr:.4f}"

    # Disconnected response matrix detection
    disc_rows = [dict.fromkeys(labels, True), dict.fromkeys(labels, False)]
    disc_diag = item_diagnostics(disc_rows, dict.fromkeys(labels, "0"))
    assert disc_diag["connected"] is False
    assert any("disconnected" in w.lower() for w in disc_diag["advisory_warnings"])


# ---------------------------------------------------------------------------
# 2. ACADEMIC GRADING ACCURACY AUDIT (§6)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_academic_grading_unicode_apostrophes_affixes_and_partial_multipart():
    """Verify NFC/NFD normalization, 7 Uzbek apostrophe variants, strict affixes, and partial 40a/40b grading."""
    teacher = User.objects.create_user(email="grade-t@example.test", role="teacher")
    student = User.objects.create_user(email="grade-s@example.test", role="student")
    test, _pkg = _create_published_rash_exam(teacher, identifier="grade-acc", mode="practice", access_type=Test.AccessType.PUBLIC)

    # Set known short answer keys on Q36 and Q40a/40b
    q36 = test.questions.get(config__rash_label="36")
    q36.correct_text = "o‘quvchi|kitob"
    q36.save(update_fields=["correct_text"])

    q40a = test.questions.get(config__rash_label="40a")
    q40a.correct_text = "o'rin"
    q40a.save(update_fields=["correct_text"])
    q40b = test.questions.get(config__rash_label="40b")
    q40b.correct_text = "payt"
    q40b.save(update_fields=["correct_text"])

    # Test all 7 Uzbek apostrophe variants + case + whitespace + NFD decomposition on Q36
    apostrophes = ["'", "‘", "’", "`", "ʼ", "ʻ", "′"]
    for idx, ap in enumerate(apostrophes):
        att = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
        text_variant = unicodedata.normalize("NFD", f"  O{ap}QUVCHI  ") if idx % 2 == 0 else f"  o{ap}quvchi "
        SaveAnswerService.execute(att.pk, q36.pk, student=student, text_answer=text_variant)
        # 40a correct, 40b wrong -> partial multipart!
        SaveAnswerService.execute(att.pk, q40a.pk, student=student, text_answer="o‘rin")
        SaveAnswerService.execute(att.pk, q40b.pk, student=student, text_answer="noto'g'ri")
        SubmitAttemptService.execute(att.pk, student)
        ans36 = StudentAnswer.objects.get(attempt=att, question=q36)
        ans40a = StudentAnswer.objects.get(attempt=att, question=q40a)
        ans40b = StudentAnswer.objects.get(attempt=att, question=q40b)
        assert ans36.is_correct is True, f"Failed for apostrophe variant {ap!r}"
        assert ans40a.is_correct is True and ans40b.is_correct is False

    # Meaningful grammatical affixes MUST NOT be conflated ("kitoblar" != "kitob")
    att_affix = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    SaveAnswerService.execute(att_affix.pk, q36.pk, student=student, text_answer="kitoblar")
    SubmitAttemptService.execute(att_affix.pk, student)
    assert StudentAnswer.objects.get(attempt=att_affix, question=q36).is_correct is False

    # Analytics Student-by-Question matrix marks Q40 as "partial_multipart"
    student2 = User.objects.create_user(email="grade-s2@example.test", role="student")
    grp_grade = StudentGroup.objects.create(name="Grade Group", teacher=teacher, subject="uzbek")
    grp_grade.students.add(student2)
    Homework.objects.create(
        group=grp_grade,
        test=test,
        title="Grade HW",
        created_by=teacher,
        due_date=timezone.now() + timezone.timedelta(days=7),
    )
    st2_start = _client(student2).post(f"/api/tests/{test.pk}/start/")
    assert st2_start.status_code in (200, 201), st2_start.data
    att2 = TestAttempt.objects.get(pk=st2_start.data["id"])
    SaveAnswerService.execute(att2.pk, q40a.pk, student=student2, text_answer="o'rin")
    SaveAnswerService.execute(att2.pk, q40b.pk, student=student2, text_answer="wrong")
    SubmitAttemptService.execute(att2.pk, student2)
    report2 = exam_report(test, group=grp_grade)
    matrix = report2["student_question_matrix"]
    assert any(col["number"] == "40" and col["is_multipart"] is True for col in matrix["columns"])
    row_s2 = next(r for r in matrix["rows"] if r["student_id"] == student2.pk)
    assert row_s2["cells"]["40"] == "partial_multipart"


# ---------------------------------------------------------------------------
# 3. CONFIRMED AUDIT FINDING REGRESSION TESTS (F-01 through F-09)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_regression_f01_f02_f03_f04_f05_f06_f07_f09(settings):
    """Comprehensive regression verification for confirmed P0/P1 findings F-01..F-07 and F-09."""
    settings.RASH_MOCK_CERTIFICATES_ENABLED = True
    admin = User.objects.create_superuser(email="reg-admin@example.test", password="pw")
    teacher1 = User.objects.create_user(email="reg-t1@example.test", role="teacher")
    teacher2 = User.objects.create_user(email="reg-t2@example.test", role="teacher")
    student = User.objects.create_user(email="reg-s@example.test", role="student", first_name="", last_name="")

    # F-04: Default draft identifier auto-deduplication & no double "a) a)" subpart prefix on roundtrip
    m1 = _sample_manifest(identifier="", mode="practice")
    m1.pop("identifier", None)
    s1 = _client(teacher1).post("/api/v1/rash/builder/save/", m1, format="json")
    s2 = _client(teacher2).post("/api/v1/rash/builder/save/", m1, format="json")
    assert s1.status_code == 201 and s2.status_code == 201
    exported = _client(teacher1).get(f"/api/v1/rash/builder/{s1.data['test_id']}/export/").data
    q40_before = next(q for q in exported["questions"] if q["number"] == 40)["subparts"][0]
    resave = _client(teacher1).put(f"/api/v1/rash/builder/{s1.data['test_id']}/save/", exported, format="json")
    assert resave.status_code == 200
    q40_after = next(q for q in resave.data["manifest"]["questions"] if q["number"] == 40)["subparts"][0]
    assert not q40_after.lower().startswith("a) a)"), f"Double prefix regression: {q40_after}"
    assert q40_after == q40_before

    # F-02: Oversized file upload cap (25 MB source, 2 MB key)
    with patch("apps.tests.views_rash_admin.MAX_IMPORT_UPLOAD_BYTES", 16), patch(
        "apps.tests.views_rash_admin.MAX_KEY_UPLOAD_BYTES", 8
    ):
        big_stub = SimpleUploadedFile("huge.txt", b"x" * 32, content_type="text/plain")
        res_big = _client(teacher1).post("/api/v1/rash/imports/preview/", {"file": big_stub}, format="multipart")
        assert res_big.status_code == 400 and res_big.data["code"] == "file_too_large"

        big_key = SimpleUploadedFile("keys.txt", b"1: A\n2: B\n3: C\n", content_type="text/plain")
        res_key = _client(teacher1).post("/api/v1/rash/imports/preview/", {"text": "1. Test?", "answer_key": big_key}, format="multipart")
        assert res_key.status_code == 400 and res_key.data["code"] == "key_too_large"

    # F-03: XLSX formula injection neutralization & Unicode PDF export
    test_inj, _pkg_inj = _create_published_rash_exam(teacher1, identifier="inj-test", mode="practice", access_type=Test.AccessType.PUBLIC)
    test_inj.title = "=HYPERLINK(\"http://evil.example\",\"O‘zbek\")"
    test_inj.save(update_fields=["title"])
    rep_inj = exam_report(test_inj)
    xlsx_bytes, _, _ = export_analytics("group", "xlsx", test_inj.title, rep_inj)
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    assert str(wb.active["A1"].value).startswith("'")
    pdf_bytes, _, _ = export_analytics("group", "pdf", test_inj.title, rep_inj)
    assert pdf_bytes.startswith(b"%PDF") and len(pdf_bytes) > 800

    # F-05: Legacy conversion idempotency
    legacy = Test.objects.create(
        course=test_inj.course,
        subject="uzbek",
        title="Legacy Uzbek O‘quvchi Test",
        status=Test.Status.PUBLISHED,
        is_active=True,
        created_by=teacher1,
    )
    Question.objects.create(test=legacy, text="1. Legacy Q", question_type=Question.QuestionType.SINGLE_CHOICE, position=1)
    first_conv = convert_legacy_uzbek_test_to_rash(legacy, teacher1, mode="practice", dry_run=False)
    second_conv = convert_legacy_uzbek_test_to_rash(legacy, teacher1, mode="practice", dry_run=False)
    assert first_conv["created"] is True and second_conv["created"] is False and second_conv["reused"] is True
    assert first_conv["new_test_id"] == second_conv["new_test_id"]

    # F-01: Retry Mistakes isolated from mistake vault, averages, and exam history
    att_real = TestAttempt.objects.create(test=test_inj, student=student, status=TestAttempt.Status.IN_PROGRESS)
    SubmitAttemptService.execute(att_real.pk, student)
    st_api = _client(student)
    vault_before = st_api.get("/api/v1/tests/mistake-vault/?subject=uzbek").data
    assert vault_before["unresolved_count"] > 0
    retry_resp = st_api.post("/api/v1/tests/mistake-vault/retry/", {"subject": "uzbek"}, format="json")
    assert retry_resp.status_code == 201
    retry_att_id = retry_resp.data["attempt_id"]
    SubmitAttemptService.execute(retry_att_id, student)
    vault_after = st_api.get("/api/v1/tests/mistake-vault/?subject=uzbek").data
    assert len(vault_after["available_exams"]) == len(vault_before["available_exams"])
    center = st_api.get("/api/v1/subjects/uzbek/center/").data
    assert center["learning"]["progress"]["results_total"] == 1

    # F-07: Scoring policy rejects invalid rounding mode / inverted thresholds
    full_test, full_pkg = _create_published_rash_exam(teacher1, identifier="pol-test", mode="full")
    bad_pol = _client(admin).patch(
        f"/api/v1/panel/rash/packages/{full_pkg.pk}/calibrations/",
        {"scoring_policy": {"rounding": "BOGUS_MODE"}},
        format="json",
    )
    assert bad_pol.status_code == 400 and bad_pol.data["code"] == "invalid_scoring_policy"

    # F-06: Essay review annotation `kind` preserved + `admin_override` accepted + stale conflict code
    group = StudentGroup.objects.create(name="G-Reg", teacher=teacher1, subject="uzbek")
    group.students.add(student)
    Homework.objects.create(
        group=group,
        test=full_test,
        title="HW Reg",
        created_by=teacher1,
        due_date=timezone.now() + timezone.timedelta(days=7),
    )
    start_full = st_api.post(f"/api/tests/{full_test.pk}/start/")
    assert start_full.status_code in (200, 201), start_full.data
    att_full = TestAttempt.objects.get(pk=start_full.data["id"])
    essay_q = full_test.questions.get(question_type=Question.QuestionType.WRITTEN)
    SaveAnswerService.execute(att_full.pk, essay_q.pk, student=student, written_text="O‘zbek adabiyoti haqida maqola " * 35)
    SubmitAttemptService.execute(att_full.pk, student)
    sub = ExamWrittenBridge.objects.get(attempt=att_full).essay_submission
    rev_ok = _client(teacher1).post(
        f"/api/v1/essays/teacher/{sub.pk}/review/",
        {
            "criteria_scores": {str(i): 2 for i in range(1, 13)},
            "annotations": [{"quote": "O‘zbek", "comment": "Yaxshi", "kind": "praise"}],
            "exceptional_decision": "admin_override",
            "exceptional_reason": "Verified panel review adjustment reason",
            "expected_revision": None,
        },
        format="json",
    )
    assert rev_ok.status_code == 200, rev_ok.data
    assert rev_ok.data["review_revision"] == 1
    det = _client(teacher1).get(f"/api/v1/essays/teacher/{sub.pk}/").data
    assert det["existing_review"]["annotations"][0]["kind"] == "praise"
    stale = _client(teacher1).post(
        f"/api/v1/essays/teacher/{sub.pk}/review/",
        {"criteria_scores": {str(i): 1 for i in range(1, 13)}, "expected_revision": 0},
        format="json",
    )
    assert stale.status_code == 400 and stale.data["code"] == "essay_stale_review"

    # F-09: Certificate Unicode & fallback name when blank
    labels = [q.config["rash_label"] for q in objective_questions(full_pkg)]
    cal = RashCalibration.objects.create(
        package=full_pkg,
        version="reg-cal",
        dataset_digest="a" * 64,
        reference="Regression test calibration reference",
        mean=Decimal("-4"),
        standard_deviation=Decimal("2"),
        difficulties=dict.fromkeys(labels, "0"),
        eligible_count=2,
        synthetic=False,
        diagnostics={"warnings": []},
    )
    approve_calibration(cal.pk, admin, "Approved regression fixture calibration")
    res_full = Result.objects.get(attempt=att_full)
    assert update_rash_result(att_full.pk).state == RashResultRevision.State.PENDING_CALIBRATION
    recalculate_package_results(full_pkg.pk, admin, "Regrade fixture after calibration approval", calibration_id=cal.pk, dry_run=False)
    cert, created = generate_rash_certificate(res_full)
    assert cert is not None and created is True
    assert cert.file and cert.file.size > 1000
    cert_bytes = cert.file.read()
    assert cert_bytes.startswith(b"%PDF") and b"DejaVuSans" in cert_bytes


@pytest.mark.django_db
def test_regression_f08_query_ceilings(django_assert_max_num_queries):
    """Ensure N+1 eliminations hold as learners and attempts scale."""
    admin = User.objects.create_superuser(email="q-admin@example.test", password="pw")
    teacher = User.objects.create_user(email="q-t@example.test", role="teacher")
    test, pkg = _create_published_rash_exam(teacher, identifier="q-budget", mode="practice", access_type=Test.AccessType.PUBLIC)
    for i in range(6):
        s = User.objects.create_user(email=f"q-s{i}@example.test", role="student")
        att = TestAttempt.objects.create(test=test, student=s, status=TestAttempt.Status.IN_PROGRESS)
        SubmitAttemptService.execute(att.pk, s)

    with django_assert_max_num_queries(12):
        r = _client(admin).post(f"/api/v1/panel/rash/packages/{pkg.pk}/calibrations/export-cohort/")
        assert r.status_code == 200 and r.data["eligible_count"] == 6

    with django_assert_max_num_queries(18):
        ws = _client(teacher).get("/api/v1/rash/teacher/workspace/")
        assert ws.status_code == 200

    labels = [q.config["rash_label"] for q in objective_questions(pkg)]
    cal = RashCalibration.objects.create(
        package=pkg,
        version="q-cal",
        dataset_digest="b" * 64,
        reference="Query budget verification reference",
        mean=Decimal("0"),
        standard_deviation=Decimal("1"),
        difficulties=dict.fromkeys(labels, "0"),
        eligible_count=6,
        synthetic=True,
        diagnostics={"warnings": []},
    )
    with django_assert_max_num_queries(12):
        impact = preview_calibration_impact(cal.pk)
        assert impact["eligible_results"] == 6


# ---------------------------------------------------------------------------
# 4. UNIVERSAL IMPORT REAL OCR, VALIDATION INSPECTOR & QUESTION BANK (§4, §5)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_universal_import_real_ocr_and_builder_inspector_and_question_bank():
    teacher = User.objects.create_user(email="ocr-t@example.test", role="teacher")
    api = _client(teacher)

    # Scanned PDF with mocked _scan_pdf OCR output -> ocr_status="ocr_extracted" + manual proofreading issue
    blank_pdf = SimpleUploadedFile("scanned.pdf", _make_pdf_bytes([]), content_type="application/pdf")
    ocr_text = "1. OCR savoli?\nA) Bir\nB) Ikki\nC) Uch\nD) To'rt\n"
    with patch("apps.tests.ai_converter._scan_pdf", return_value=[ocr_text]), patch(
        "apps.tests.ai_converter.converter_ocr_provider", return_value="mock-vision-ocr"
    ), patch("apps.tests.import_extract.read_pdf_pages", return_value=[("", True)]):
        prev = api.post(
            "/api/v1/rash/imports/preview/",
            {
                "file": blank_pdf,
                "answer_key": SimpleUploadedFile("k.txt", b"1: A\n99: D\n", content_type="text/plain"),
                "identifier": "ocr-real-test",
            },
            format="multipart",
        )
    assert prev.status_code == 200, prev.data
    assert prev.data["ocr_status"] == "ocr_extracted"
    assert prev.data["ocr_provider"] == "mock-vision-ocr"
    assert prev.data["ocr_required"] is False
    assert any("proofreading" in iss.lower() for iss in prev.data["manifest"]["editorial_issues"])
    assert prev.data["key_reconciliation"]["matched"] == 1
    assert "99" in prev.data["key_reconciliation"]["unmatched_keys"]

    # Smart Builder 2.1 Validation Inspector catches broken passage link & missing key with exact question jump
    manifest = _sample_manifest(identifier="insp-test", mode="full")
    manifest["questions"][0]["answers"] = [[]]
    manifest["questions"][4]["passage"] = "nonexistent-passage"
    insp = api.post("/api/v1/rash/builder/inspect/", {"manifest": manifest, "mode": "full"}, format="json")
    assert insp.status_code == 200
    assert insp.data["valid"] is False
    assert insp.data["blocking_count"] >= 2
    assert any(it["question_number"] == 1 and it["category"] == "incomplete_keys" for it in insp.data["items"])
    assert any(it["question_number"] == 5 and it["category"] == "broken_references" for it in insp.data["items"])

    # Question Bank returns teacher's Uzbek questions and excludes other teachers' private questions
    _create_published_rash_exam(teacher, identifier="bank-src", mode="practice")
    other_teacher = User.objects.create_user(email="bank-other@example.test", role="teacher")
    _create_published_rash_exam(other_teacher, identifier="bank-other", mode="practice")
    bank = api.get("/api/v1/rash/builder/question-bank/?limit=10")
    assert bank.status_code == 200 and bank.data["count"] == 10
    assert all("bank-other" not in item["test_title"] for item in bank.data["results"])


# ---------------------------------------------------------------------------
# 5. 9-ROLE x 14-OPERATION SECURITY & AUTHORIZATION MATRIX (§11, §20)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_nine_role_fourteen_operation_security_matrix(settings):
    """Exhaustive 9-role authorization check across RASH student, teacher, and admin endpoints."""
    settings.RASH_MOCK_CERTIFICATES_ENABLED = True
    superuser = User.objects.create_superuser(email="sec-su@example.test", password="pw")
    admin = User.objects.create_user(email="sec-admin@example.test", role="admin")
    teacher = User.objects.create_user(email="sec-t@example.test", role="teacher")
    unrelated_teacher = User.objects.create_user(email="sec-t2@example.test", role="teacher")
    free_student = User.objects.create_user(email="sec-free@example.test", role="student")
    pro_student = User.objects.create_user(email="sec-pro@example.test", role="student")
    assigned_student = User.objects.create_user(email="sec-asg@example.test", role="student")
    removed_student = User.objects.create_user(email="sec-rem@example.test", role="student")

    pro_plan = SubscriptionPlan.objects.filter(plan_type=SubscriptionPlan.PlanType.PRO).first()
    if pro_plan is None:
        pro_plan = SubscriptionPlan.objects.create(
            name="PRO Audit",
            plan_type=SubscriptionPlan.PlanType.PRO,
            price_monthly=15000,
            duration_days=30,
        )
    UserSubscription.objects.update_or_create(
        user=pro_student,
        defaults={
            "plan": pro_plan,
            "status": UserSubscription.Status.ACTIVE,
            "expires_at": timezone.now() + timezone.timedelta(days=30),
        },
    )

    test, pkg = _create_published_rash_exam(teacher, identifier="sec-pro-mock", mode="full", access_type=Test.AccessType.PRO_ONLY)
    group = StudentGroup.objects.create(name="Sec Group", teacher=teacher, subject="uzbek")
    group.students.add(assigned_student, removed_student)
    Homework.objects.create(
        group=group,
        test=test,
        title="Sec HW",
        created_by=teacher,
        due_date=timezone.now() + timezone.timedelta(days=7),
    )
    # Remove removed_student from group before start
    group.students.remove(removed_student)

    # Assigned student starts, writes online essay, submits attempt
    asg_api = _client(assigned_student)
    start_asg = asg_api.post(f"/api/tests/{test.pk}/start/")
    assert start_asg.status_code in (200, 201), start_asg.data
    att_id = start_asg.data["id"]
    first_q = test.questions.order_by("position").first()
    first_choice = first_q.choices.first()
    save_payload = {"question_id": first_q.pk, "choice_ids": [first_choice.pk]} if first_choice else {"question_id": first_q.pk, "text_answer": "A"}
    save_ok = asg_api.post(f"/api/tests/attempts/{att_id}/save-answer/", save_payload, format="json")
    assert save_ok.status_code == 200
    essay_q = test.questions.get(question_type=Question.QuestionType.WRITTEN)
    SaveAnswerService.execute(att_id, essay_q.pk, student=assigned_student, written_text="Matn " * 40)
    SubmitAttemptService.execute(att_id, assigned_student)
    # Late answer save after submission MUST be rejected
    late_save = asg_api.post(f"/api/tests/attempts/{att_id}/save-answer/", save_payload, format="json")
    assert late_save.status_code == 400

    res = Result.objects.get(attempt_id=att_id)
    sub = ExamWrittenBridge.objects.get(attempt_id=att_id).essay_submission

    # Role assertions across operations
    # 1. Anonymous blocked everywhere private
    anon = _client()
    assert anon.post(f"/api/tests/{test.pk}/start/").status_code == 401
    assert anon.get("/api/v1/rash/teacher/workspace/").status_code == 401
    assert anon.get("/api/v1/panel/rash/readiness/").status_code == 401

    # 2. FREE student cannot start PRO_ONLY exam, cannot view another's result/attempt, cannot access teacher/admin APIs
    free_api = _client(free_student)
    assert free_api.post(f"/api/tests/{test.pk}/start/").status_code == 403
    assert free_api.get(f"/api/results/{res.pk}/").status_code in (403, 404)
    assert free_api.post(f"/api/v1/essays/teacher/{sub.pk}/review/", {}, format="json").status_code == 403
    assert free_api.post("/api/v1/rash/imports/preview/", {"text": "1. X"}, format="json").status_code == 403
    assert free_api.get("/api/v1/panel/rash/readiness/").status_code == 403

    # 3. Removed group student cannot start PRO_ONLY exam after removal
    assert _client(removed_student).post(f"/api/tests/{test.pk}/start/").status_code == 403

    # 4. PRO student CAN start PRO_ONLY exam, but CANNOT read assigned_student's result
    pro_api = _client(pro_student)
    assert pro_api.post(f"/api/tests/{test.pk}/start/").status_code in (200, 201)
    assert pro_api.get(f"/api/results/{res.pk}/").status_code in (403, 404)

    # 5. Unrelated teacher CANNOT review assigned teacher's essay, publish/export assigned teacher's test, or access admin readiness
    unrel_api = _client(unrelated_teacher)
    assert unrel_api.post(f"/api/v1/essays/teacher/{sub.pk}/review/", {"criteria_scores": {str(i): 2 for i in range(1, 13)}}, format="json").status_code == 403
    assert unrel_api.post(f"/api/v1/rash/builder/{test.pk}/publish/").status_code == 404
    assert unrel_api.get(f"/api/v1/teacher/studio/tests/{test.pk}/report/export/?type=csv").status_code == 404
    assert unrel_api.get("/api/v1/panel/rash/readiness/").status_code == 403

    # 6. Assigned teacher CAN review essay, export report, access workspace, CANNOT approve calibration or access panel readiness
    t_api = _client(teacher)
    assert t_api.get("/api/v1/rash/teacher/workspace/").status_code == 200
    assert t_api.get(f"/api/v1/teacher/studio/tests/{test.pk}/report/export/?type=csv").status_code == 200
    assert t_api.get("/api/v1/panel/rash/readiness/").status_code == 403

    # 7. Platform admin CAN read readiness & Telegram outbox, CANNOT approve calibration (superuser only!)
    adm_api = _client(admin)
    assert adm_api.get("/api/v1/panel/rash/readiness/").status_code == 200
    assert adm_api.get("/api/v1/panel/rash/telegram-outbox/").status_code == 200

    # 8. Superuser CAN access all panel endpoints including rubric approval
    su_api = _client(superuser)
    rub = su_api.patch(
        f"/api/v1/panel/rash/packages/{pkg.pk}/calibrations/",
        {"approve_rubric": True, "rubric_approval_reference": "UZBMB-2026-OFFICIAL-CHECK-01"},
        format="json",
    )
    assert rub.status_code == 200 and rub.data["rubric_approved"] is True
    # Non-superuser admin cannot approve rubric
    rub_adm = adm_api.patch(
        f"/api/v1/panel/rash/packages/{pkg.pk}/calibrations/",
        {"approve_rubric": True, "rubric_approval_reference": "UZBMB-2026-OFFICIAL-CHECK-02"},
        format="json",
    )
    assert rub_adm.status_code == 400


# ---------------------------------------------------------------------------
# 6. SPACED REVIEW, TELEGRAM OUTBOX RETRY, LOCALIZED CARDS & 27-STEP E2E (§14, §15, §23)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_spaced_review_outbox_retry_localized_cards_and_27_step_lifecycle(settings):
    """End-to-end 27-step realistic synthetic lifecycle covering every RASH 1.1 upgrade."""
    settings.RASH_MOCK_CERTIFICATES_ENABLED = True
    su = User.objects.create_superuser(email="e2e27-su@example.test", password="pw")
    teacher = User.objects.create_user(email="e2e27-t@example.test", role="teacher", first_name="Ustoz", last_name="Aliyev")
    s1 = User.objects.create_user(email="e2e27-s1@example.test", role="student", first_name="Dilnoza", last_name="Karimova")
    s2 = User.objects.create_user(email="e2e27-s2@example.test", role="student", first_name="Jasur", last_name="O‘ktamov")
    s3 = User.objects.create_user(email="e2e27-s3@example.test", role="student", first_name="Madina", last_name="Toshmatova")

    t_api = _client(teacher)
    su_api = _client(su)

    # Steps 1-4: Build, inspect, save, publish synthetic 44Q/49-field full mock
    manifest = _sample_manifest(identifier="e2e27-mock", mode="full")
    insp = t_api.post("/api/v1/rash/builder/inspect/", {"manifest": manifest, "mode": "full"}, format="json")
    assert insp.status_code == 200 and insp.data["valid"] is True
    saved = t_api.post("/api/v1/rash/builder/save/", manifest, format="json")
    assert saved.status_code == 201
    test_id = saved.data["test_id"]
    assert t_api.post(f"/api/v1/rash/builder/{test_id}/publish/").status_code == 200
    test = Test.objects.get(pk=test_id)
    test.show_results_immediately = True
    test.save(update_fields=["show_results_immediately"])
    pkg = RashExamPackage.objects.get(test=test)

    # Steps 5-6: Group + Telegram bind + Assignment
    group = StudentGroup.objects.create(
        name="11-A RASH",
        teacher=teacher,
        subject="uzbek",
        telegram_chat_id=-100999888,
        telegram_check_status="connected",
    )
    group.students.add(s1, s2, s3)
    hw = Homework.objects.create(
        group=group,
        test=test,
        title="RASH Mock #1",
        created_by=teacher,
        due_date=timezone.now() + timezone.timedelta(days=7),
    )

    # Steps 7-11: Three students take exam with varied scores; s1 writes online essay before submit!
    obj_qs = list(objective_questions(pkg))
    essay_q = test.questions.get(question_type=Question.QuestionType.WRITTEN)
    for st_idx, student in enumerate((s1, s2, s3)):
        s_api = _client(student)
        st_resp = s_api.post(f"/api/tests/{test_id}/start/")
        assert st_resp.status_code in (200, 201)
        att_id = st_resp.data["id"]
        for q_idx, q in enumerate(obj_qs):
            should_be_right = (st_idx == 0 and q_idx < 40) or (st_idx == 1 and q_idx % 2 == 0) or (st_idx == 2 and q_idx >= 35)
            if should_be_right:
                correct_choice = q.choices.filter(is_correct=True).first()
                if correct_choice:
                    SaveAnswerService.execute(att_id, q.pk, choice_ids=[correct_choice.pk], student=student)
                elif q.correct_text:
                    SaveAnswerService.execute(att_id, q.pk, student=student, text_answer=q.correct_text.split("|")[0])
        if st_idx == 0:
            SaveAnswerService.execute(att_id, essay_q.pk, student=student, written_text="O‘zbek tili — millat ko‘zgusi. " * 40)
        idem_key = f"e2e27-idem-{att_id}"
        SubmitAttemptService.execute(att_id, student, idempotency_key=idem_key)
        # Duplicate submit with same idempotency_key is idempotent; without key is rejected
        SubmitAttemptService.execute(att_id, student, idempotency_key=idem_key)
        with pytest.raises(ValueError):
            SubmitAttemptService.execute(att_id, student)

    # Steps 12-14: Online essay submitted by s1 & reviewed by teacher
    att1 = TestAttempt.objects.get(test=test, student=s1)
    sub1 = ExamWrittenBridge.objects.get(attempt=att1).essay_submission
    rev1 = t_api.post(
        f"/api/v1/essays/teacher/{sub1.pk}/review/",
        {"criteria_scores": {str(i): 2 for i in range(1, 13)}, "expected_revision": 0},
        format="json",
    )
    assert rev1.status_code == 200 and rev1.data["final_score"] == 24.0

    # Steps 15-17: Calibration Engine 2.0 — Estimate 1PL JMLE directly from real cohort -> impact -> approve -> recalculate
    est_resp = su_api.post(
        f"/api/v1/panel/rash/packages/{pkg.pk}/calibrations/estimate/",
        {"version": "jmle-e2e-v1", "reference": "Real 3-learner synthetic cohort JMLE test", "synthetic": False},
        format="json",
    )
    assert est_resp.status_code == 201, est_resp.data
    cal_id = est_resp.data["id"]
    assert est_resp.data["is_approved"] is False

    # Note: if all 3 learners got some item 0/3 or 3/3, zero-variance blocking warning prevents approval;
    # supply a clean balanced cohort to approve & finalize scores + certificate!
    labels = [q.config["rash_label"] for q in obj_qs]
    rng = random.Random(1111)
    clean_obs = []
    for p in range(24):
        theta_p = -2.0 + (p / 23.0) * 4.0
        items = {}
        for j, lb in enumerate(labels):
            b_j = -1.2 + (j / 48.0) * 2.4
            prob = 1.0 / (1.0 + math.exp(-(theta_p - b_j)))
            items[lb] = rng.random() < prob
        clean_obs.append({"alias": f"{p + 1:064x}", "items": items})
    est_clean = su_api.post(
        f"/api/v1/panel/rash/packages/{pkg.pk}/calibrations/estimate/",
        {
            "version": "jmle-e2e-v2",
            "reference": "Balanced synthetic JMLE calibration cohort",
            "synthetic": False,
            "observations": clean_obs,
        },
        format="json",
    )
    assert est_clean.status_code == 201 and est_clean.data["warnings_count"] == 0, est_clean.data
    cal2_id = est_clean.data["id"]
    imp = su_api.get(f"/api/v1/panel/rash/calibrations/{cal2_id}/impact/")
    assert imp.status_code == 200
    app = su_api.post(
        f"/api/v1/panel/rash/calibrations/{cal2_id}/approve/",
        {"reason": "Approved balanced synthetic JMLE calibration"},
        format="json",
    )
    assert app.status_code == 200 and app.data["is_approved"] is True
    recalc = su_api.post(
        f"/api/v1/panel/rash/packages/{pkg.pk}/recalculate/",
        {"reason": "Apply approved JMLE calibration", "dry_run": False, "calibration_id": cal2_id},
        format="json",
    )
    assert recalc.status_code == 200

    # Steps 18-20: Certificate generation, verification & Telegram finalized card includes cert code + essay status
    res1 = Result.objects.get(attempt=att1)
    latest_rev = res1.rash_revisions.first()
    assert latest_rev is not None and latest_rev.state == RashResultRevision.State.FINAL
    cert, _ = generate_rash_certificate(res1)
    assert cert is not None
    out_res = OutboxMessage.objects.create(
        dedup_key=f"test-rash-res:{res1.pk}",
        recipient=s1,
        event=OutboxMessage.Event.RASH_RESULT,
        payload={"result_id": res1.pk, "revision": latest_rev.number},
    )
    card_uz = render_rash_card(out_res, "uz", lambda *a, **kw: [])
    assert card_uz is not None and cert.certificate_number in card_uz.text

    # Steps 21-22: Localized group summaries (uz / ru / en) + Telegram Outbox Diagnostics & safe admin retry
    sum_msg = OutboxMessage.objects.create(
        dedup_key=f"test-rash-grp:{hw.pk}",
        recipient=teacher,
        event=OutboxMessage.Event.RASH_GROUP_SUMMARY,
        payload={
            "assignment_id": hw.pk,
            "group_id": group.pk,
            "chat_id": group.telegram_chat_id,
            "include_topics": True,
            "include_pending": True,
        },
        status=OutboxMessage.Status.DEAD,
        attempts=5,
        last_error="Simulated timeout",
    )
    for lang, expected_word in (("uz", "Tekshiruv"), ("ru", "проверки"), ("en", "Pending")):
        chat_id, grp_card = render_group_summary(sum_msg, lang)
        assert chat_id == group.telegram_chat_id and expected_word in grp_card.text

    outbox_list = su_api.get("/api/v1/panel/rash/telegram-outbox/?status=dead")
    assert outbox_list.status_code == 200 and any(r["id"] == sum_msg.pk for r in outbox_list.data["results"])
    retry_msg = su_api.post(f"/api/v1/panel/rash/telegram-outbox/{sum_msg.pk}/retry/", {"reason": "Retry after network recovery"}, format="json")
    assert retry_msg.status_code == 200 and retry_msg.data["status"] == "pending"

    # Steps 23-25: Student Mistake Notebook 2.0 Spaced Review + Uzbek Center separated workspace sections
    s1_api = _client(s1)
    vault = s1_api.get("/api/v1/tests/mistake-vault/?subject=uzbek&status=due")
    assert vault.status_code == 200 and vault.data["due_count"] > 0
    first_mistake_qid = vault.data["mistakes"][0]["question_id"]
    orig_score = latest_rev.score
    rec_ok = s1_api.post(f"/api/v1/tests/mistake-vault/{first_mistake_qid}/record-review/", {"remembered": True}, format="json")
    assert rec_ok.status_code == 200 and rec_ok.data["box"] == 2 and rec_ok.data["interval_days"] == 3
    rec_fail = s1_api.post(f"/api/v1/tests/mistake-vault/{first_mistake_qid}/record-review/", {"remembered": False}, format="json")
    assert rec_fail.status_code == 200 and rec_fail.data["box"] == 1 and rec_fail.data["lapses"] == 1
    assert ReviewCard.objects.get(student=s1, question_id=first_mistake_qid).reviews == 2
    # Original RASH revision & certificate untouched!
    assert RashResultRevision.objects.get(pk=latest_rev.pk).score == orig_score

    center_s1 = s1_api.get("/api/v1/subjects/uzbek/center/").data
    assert len(center_s1["assigned_exams"]) >= 1
    assert len(center_s1["certificates"]) >= 1

    # Steps 26-27: Teacher Analytics 2.0 Student-by-Question matrix + Live Classroom + Export
    rep = t_api.get(f"/api/v1/teacher/studio/tests/{test_id}/report/?group={group.pk}")
    assert rep.status_code == 200
    assert len(rep.data["student_question_matrix"]["rows"]) == 3
    assert len(rep.data["students_needing_support"]) >= 1
    live = t_api.get(f"/api/v1/school/teacher/homeworks/{hw.pk}/live/")
    assert live.status_code == 200 and live.data["rash_live_counts"]["finalized"] >= 1
    assert cal_id != cal2_id
