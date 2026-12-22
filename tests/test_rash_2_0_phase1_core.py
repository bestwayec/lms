"""Phase 1 Workstream 2 tests: Universal Rasch Core 2.0 math, scoring states, scaling & guards."""

from __future__ import annotations

from decimal import Decimal
import math
import random
from types import SimpleNamespace

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.results.models import Result
from apps.tests.models import (
    Choice,
    ExamScoringProfile,
    Question,
    RashCalibration,
    RashExamPackage,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rasch_core import (
    MODEL_RASCH_1PL,
    MODEL_RASCH_PCM_1PL,
    SCORING_STATE_CALIBRATED_GRANDEC_MOCK,
    SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED,
    SCORING_STATE_OFFICIAL_EQUIVALENT,
    SCORING_STATE_RAW,
    SCORING_STATE_UNCALIBRATED_RASCH,
    SCORING_STATES,
    SCORING_TIER_CALIBRATED_MOCK,
    SCORING_TIER_CALIBRATED_PCM,
    SCORING_TIER_DYNAMIC_PRACTICE,
    SCORING_TIER_OFFICIAL_EQUIVALENT,
    SCORING_TIER_RAW,
    SCORING_TIER_UNCALIBRATED_RASCH,
    compute_item_diagnostics,
    estimate_1pl_ability,
    estimate_1pl_jmle,
    estimate_pcm_ability,
    is_connected_bipartite,
    pcm_person_fit_and_se,
    person_fit_and_se,
    rasch_1pl_prob,
    resolve_scoring_state,
    transform_ability_to_scale,
)
from apps.tests.rasch_engine import MODE_OFFICIAL, MODE_PRACTICE, MODE_UNCALIBRATED, RaschEngine
from apps.tests.rash_policy import resolve_scoring_policy, scoring_policy_snapshot
from apps.tests.rash_results import assessment_payload, scale_mock_result, update_rash_result
from apps.tests.services import SubmitAttemptService


# ---------------------------------------------------------------------------
# Clean-room independent Python reference 1PL & PCM implementations
# ---------------------------------------------------------------------------


def _ref_prob(theta: float, b: float) -> float:
    exponent = b - theta
    if exponent >= 0:
        z = math.exp(-exponent)
        return z / (1.0 + z)
    return 1.0 / (1.0 + math.exp(exponent))


def _ref_estimate_1pl(responses: dict[str, bool | None], diffs: dict[str, float]) -> float:
    items = [(k, v, diffs[k]) for k, v in responses.items() if v is not None]
    n = len(items)
    r = sum(1 for _, v, _ in items if v is True)
    target = n * (r + 0.5) / (n + 1.0)
    lo, hi = -40.0, 40.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        s = sum(_ref_prob(mid, b) for _, _, b in items)
        if s < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _ref_fit_se(theta: float, responses: dict[str, bool | None], diffs: dict[str, float]) -> tuple[float, float, float]:
    info_sum = 0.0
    resid_sum = 0.0
    outfit_sum = 0.0
    n = 0
    for k, v in responses.items():
        if v is None:
            continue
        p = _ref_prob(theta, diffs[k])
        var = max(p * (1.0 - p), 1e-12)
        y = 1.0 if v else 0.0
        err2 = (y - p) ** 2
        info_sum += var
        resid_sum += err2
        outfit_sum += err2 / var
        n += 1
    return 1.0 / math.sqrt(info_sum), resid_sum / info_sum, outfit_sum / n


def _ref_pcm_probs(theta: float, deltas: list[float]) -> list[float]:
    logs = [0.0]
    acc = 0.0
    for d in deltas:
        acc += theta - d
        logs.append(acc)
    m = max(logs)
    exps = [math.exp(v - m) for v in logs]
    tot = sum(exps)
    return [e / tot for e in exps]


def _ref_estimate_pcm(step_responses: dict[str, tuple[int, int]], step_diffs: dict[str, list[float]]) -> float:
    total_max = sum(m for _, m in step_responses.values())
    total_earned = sum(e for e, _ in step_responses.values())
    target = total_max * (total_earned + 0.5) / (total_max + 1.0)
    lo, hi = -40.0, 40.0
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        exp_score = 0.0
        for label in step_responses:
            probs = _ref_pcm_probs(mid, step_diffs[label])
            exp_score += sum(k * pk for k, pk in enumerate(probs))
        if exp_score < target:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _ref_pcm_fit_se(theta: float, step_responses: dict[str, tuple[int, int]], step_diffs: dict[str, list[float]]) -> tuple[float, float, float]:
    var_sum = 0.0
    resid_sum = 0.0
    outfit_sum = 0.0
    n = 0
    for label, (earned, _max_steps) in step_responses.items():
        probs = _ref_pcm_probs(theta, step_diffs[label])
        exp_val = sum(k * pk for k, pk in enumerate(probs))
        var_i = max(sum((k - exp_val) ** 2 * pk for k, pk in enumerate(probs)), 1e-12)
        err2 = (earned - exp_val) ** 2
        var_sum += var_i
        resid_sum += err2
        outfit_sum += err2 / var_i
        n += 1
    return 1.0 / math.sqrt(var_sum), resid_sum / var_sum, outfit_sum / n


# ---------------------------------------------------------------------------
# 1PL & PCM Reference Math + Missing-Cell JMLE Tests
# ---------------------------------------------------------------------------


def test_1pl_reference_math_extremes_and_fit():
    diffs = {f"Q{i}": -1.5 + 0.3 * i for i in range(10)}
    for theta in (-18.0, -3.5, 0.0, 2.75, 19.0):
        for b in (-12.0, -1.0, 0.0, 1.5, 14.0):
            assert math.isclose(rasch_1pl_prob(theta, b), _ref_prob(theta, b), rel_tol=1e-12, abs_tol=1e-12)

    thetas: list[float] = []
    labels = list(diffs.keys())
    for raw in range(len(labels) + 1):
        resp = {lb: (idx < raw) for idx, lb in enumerate(labels)}
        est = estimate_1pl_ability(resp, diffs)
        assert est is not None and math.isfinite(est)
        ref = _ref_estimate_1pl(resp, diffs)
        assert math.isclose(est, ref, rel_tol=1e-8, abs_tol=1e-8)
        thetas.append(est)

        fit = person_fit_and_se(est, resp, diffs)
        ref_se, ref_infit, ref_outfit = _ref_fit_se(est, resp, diffs)
        assert math.isclose(fit["se"], ref_se, abs_tol=1e-4)
        assert math.isclose(fit["infit"], ref_infit, abs_tol=1e-4)
        assert math.isclose(fit["outfit"], ref_outfit, abs_tol=1e-4)

    # Strict monotonicity across 0%..100% including extreme scores
    assert all(thetas[i] < thetas[i + 1] for i in range(len(thetas) - 1))


def test_pcm_reference_math_and_fit():
    step_diffs = {
        "Q1": [-0.9, 0.6],
        "Q2": [-0.3, 1.1],
        "Q3": [-1.2, 0.1, 1.4],
    }
    responses = {"Q1": (1, 2), "Q2": (2, 2), "Q3": (0, 3)}
    theta = estimate_pcm_ability(responses, step_diffs)
    assert theta is not None and math.isfinite(theta)
    ref_theta = _ref_estimate_pcm(responses, step_diffs)
    assert math.isclose(theta, ref_theta, rel_tol=1e-8, abs_tol=1e-8)

    fit = pcm_person_fit_and_se(theta, responses, step_diffs)
    ref_se, ref_infit, ref_outfit = _ref_pcm_fit_se(theta, responses, step_diffs)
    assert math.isclose(fit["se"], ref_se, abs_tol=1e-4)
    assert math.isclose(fit["infit"], ref_infit, abs_tol=1e-4)
    assert math.isclose(fit["outfit"], ref_outfit, abs_tol=1e-4)


def test_jmle_convergence_recovery_and_missing_cells():
    labels = [f"Q{i:02d}" for i in range(1, 13)]
    true_b = [-1.6 + 0.28 * i for i in range(len(labels))]
    true_b_centered = [b - sum(true_b) / len(true_b) for b in true_b]

    rng = random.Random(202612)
    rows: list[dict[str, bool | None]] = []
    for p in range(160):
        theta_p = -2.2 + 4.4 * (p / 159.0)
        row: dict[str, bool | None] = {}
        for lb, b_j in zip(labels, true_b_centered):
            # Sprinkle deterministic missing cells (~10%) to test incomplete design matrix support
            if (p + int(lb[1:])) % 11 == 0:
                row[lb] = None
            else:
                row[lb] = rng.random() < _ref_prob(theta_p, b_j)
        rows.append(row)

    assert is_connected_bipartite(rows, labels) is True
    est = estimate_1pl_jmle(rows, labels, subject="chemistry")
    diag = est["diagnostics"]
    assert diag["converged"] is True
    assert diag["max_delta"] < 1e-5
    assert diag["connected"] is True
    assert est["eligible_count"] == 160

    est_b = [float(est["difficulties"][lb]) for lb in labels]
    # Mean-centered mean must be ~0 (within 4-decimal rounding tolerance)
    assert abs(sum(est_b) / len(est_b)) < 1e-4
    # Correlation between estimated and true generating parameters should be strongly positive
    mean_true = sum(true_b_centered) / len(true_b_centered)
    mean_est = sum(est_b) / len(est_b)
    cov = sum((t - mean_true) * (e - mean_est) for t, e in zip(true_b_centered, est_b))
    sd_t = math.sqrt(sum((t - mean_true) ** 2 for t in true_b_centered))
    sd_e = math.sqrt(sum((e - mean_est) ** 2 for e in est_b))
    corr = cov / (sd_t * sd_e)
    assert corr > 0.90

    # Verify per-item missing-cell observed count excludes None
    q01_obs = sum(1 for r in rows if r["Q01"] is not None)
    assert diag["items"]["Q01"]["observed"] == q01_obs


def test_bipartite_disconnected_components_detected():
    labels = ["Q1", "Q2", "Q3", "Q4"]
    disconnected_rows = [
        {"Q1": True, "Q2": False, "Q3": None, "Q4": None},
        {"Q1": False, "Q2": True, "Q3": None, "Q4": None},
        {"Q1": None, "Q2": None, "Q3": True, "Q4": False},
        {"Q1": None, "Q2": None, "Q3": False, "Q4": True},
    ]
    assert is_connected_bipartite(disconnected_rows, labels) is False
    # Add one bridging examinee across Q2 and Q3 -> becomes connected
    bridged_rows = [*disconnected_rows, {"Q1": None, "Q2": True, "Q3": False, "Q4": None}]
    assert is_connected_bipartite(bridged_rows, labels) is True
    diag = compute_item_diagnostics(bridged_rows, {"Q1": "0", "Q2": "0", "Q3": "0", "Q4": "0"})
    assert diag["connected"] is True


# ---------------------------------------------------------------------------
# 5-State Scoring Taxonomy, Scale Policy & Result Serializers
# ---------------------------------------------------------------------------


def test_five_scoring_states_resolution():
    assert set(SCORING_STATES) == {
        SCORING_STATE_RAW,
        SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED,
        SCORING_STATE_UNCALIBRATED_RASCH,
        SCORING_STATE_CALIBRATED_GRANDEC_MOCK,
        SCORING_STATE_OFFICIAL_EQUIVALENT,
    }
    assert resolve_scoring_state() == SCORING_STATE_RAW
    assert resolve_scoring_state(scoring_tier=SCORING_TIER_RAW, rasch_mode="practice") == SCORING_STATE_RAW
    assert resolve_scoring_state(scoring_tier=SCORING_TIER_DYNAMIC_PRACTICE) == SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED
    assert resolve_scoring_state(rasch_mode="practice", has_rasch_score=True) == SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED
    assert resolve_scoring_state(scoring_tier=SCORING_TIER_UNCALIBRATED_RASCH) == SCORING_STATE_UNCALIBRATED_RASCH
    assert resolve_scoring_state(scoring_tier=SCORING_TIER_CALIBRATED_MOCK) == SCORING_STATE_CALIBRATED_GRANDEC_MOCK
    assert resolve_scoring_state(scoring_tier=SCORING_TIER_CALIBRATED_PCM) == SCORING_STATE_CALIBRATED_GRANDEC_MOCK
    # Official requires both tier and explicit authorization flag
    assert resolve_scoring_state(scoring_tier=SCORING_TIER_OFFICIAL_EQUIVALENT, official_national_equivalence=False) == SCORING_STATE_RAW
    assert resolve_scoring_state(scoring_tier=SCORING_TIER_OFFICIAL_EQUIVALENT, official_national_equivalence=True) == SCORING_STATE_OFFICIAL_EQUIVALENT


def test_configurable_scale_transformation_and_rounding_reproducibility():
    custom_policy = resolve_scoring_policy(
        snapshot={
            "scale_mean": "500",
            "scale_sd": "100",
            "scale_min": "200",
            "scale_max": "800",
            "rounding": "ROUND_HALF_EVEN",
            "decimal_places": 1,
            "levels": [["650", "A+"], ["550", "A"], ["450", "B"]],
        }
    )
    assert custom_policy["scale_mean"] == Decimal("500")
    assert custom_policy["scale_sd"] == Decimal("100")

    cal = SimpleNamespace(
        model_type=MODEL_RASCH_1PL,
        mean=Decimal("0"),
        standard_deviation=Decimal("1"),
        difficulties={"Q1": "-1.0", "Q2": "0.0", "Q3": "1.0", "Q4": "2.0"},
    )
    res = scale_mock_result(
        {"Q1": True, "Q2": True, "Q3": False, "Q4": False},
        cal,
        [],
        policy=custom_policy,
        requires_essay=False,
        include_psychometrics=True,
    )
    assert Decimal("200") <= res["objective_standardized"] <= Decimal("800")
    assert res["level"] == "B"
    assert res["theta"] is not None and res["person_se"] is not None

    with pytest.raises(ValueError):
        resolve_scoring_policy(snapshot={"scale_sd": "0"})
    with pytest.raises(ValueError):
        resolve_scoring_policy(snapshot={"scale_min": "100", "scale_max": "50"})
    with pytest.raises(ValueError):
        transform_ability_to_scale(10.0, 0, 1, scale_mean=50, scale_sd=10, scale_min=0, scale_max=100)


# ---------------------------------------------------------------------------
# DB Integration: Legacy Guard, Managed Practice Tier & Result API Fields
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_no_unsafe_official_promotion_at_high_sample(db):
    teacher = User.objects.create_user(email="t-uns@example.test", password="pw", role="teacher")
    course = Course.objects.create(title="C", slug="c-uns", teacher=teacher)
    profile = ExamScoringProfile.objects.create(
        name="Claimed Official", version="1.0", is_verified=True, weights={}, certificate_min_percentage=60,
    )
    test = Test.objects.create(
        title="Uzbek Legacy High Sample",
        course=course,
        subject="uzbek",
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
        scoring_profile=profile,
        status=Test.Status.PUBLISHED,
    )
    q1 = Question.objects.create(test=test, position=1, text="Q1", points=1, total_attempts=100, correct_attempts=50)
    q2 = Question.objects.create(test=test, position=2, text="Q2", points=1, total_attempts=100, correct_attempts=50)
    Choice.objects.create(question=q1, text="A", is_correct=True)
    Choice.objects.create(question=q2, text="B", is_correct=False)

    student = User.objects.create_user(email="s-uns@example.test", password="pw", role="student")
    att = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.COMPLETED)
    a1 = StudentAnswer.objects.create(attempt=att, question=q1, is_correct=True)
    a2 = StudentAnswer.objects.create(attempt=att, question=q2, is_correct=False)
    outcome = RaschEngine.evaluate_attempt_rasch(att, [q1, q2], {q1.pk: a1, q2.pk: a2})
    assert outcome.mode != MODE_OFFICIAL
    assert outcome.mode == MODE_UNCALIBRATED

    # Without is_verified profile, still only PRACTICE (never OFFICIAL regardless of total_attempts >= 30)
    test.scoring_profile = None
    test.save(update_fields=["scoring_profile"])
    att2 = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.COMPLETED)
    outcome2 = RaschEngine.evaluate_attempt_rasch(att2, [q1, q2], {q1.pk: a1, q2.pk: a2})
    assert outcome2.mode == MODE_PRACTICE
    assert outcome2.mode != MODE_OFFICIAL


@pytest.mark.django_db
def test_managed_practice_tier_and_result_api_scoring_states(db):
    teacher = User.objects.create_user(email="t-pkg@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email="s-pkg@example.test", password="pw", role="student")
    course = Course.objects.create(title="C", slug="c-pkg", teacher=teacher)
    test = Test.objects.create(
        title="Chemistry Practice RASH",
        course=course,
        subject="chemistry",
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=Test.AssessmentCategory.NATIONAL_CERT,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
        status=Test.Status.PUBLISHED,
    )
    q1 = Question.objects.create(test=test, position=1, text="H2O?", points=1, config={"rash_label": "Q1"})
    Choice.objects.create(question=q1, text="Water", is_correct=True)
    q2 = Question.objects.create(test=test, position=2, text="NaCl?", points=1, config={"rash_label": "Q2"})
    Choice.objects.create(question=q2, text="Salt", is_correct=True)

    pkg = RashExamPackage.objects.create(
        identifier="chem-prac-core",
        test=test,
        subject="chemistry",
        profile_key="ms_chemistry",
        mode=RashExamPackage.Mode.PRACTICE,
        source_origin=RashExamPackage.SourceOrigin.STUDIO_PACKAGE,
        revision="1.0",
        source_digest="a" * 64,
        manifest_digest="b" * 64,
        attribution="Test",
        review_confirmed=True,
        distribution_confirmed=True,
        classroom_distribution_confirmed=True,
        published_at=test.created_at,
        scoring_policy={"scale_mean": "50", "scale_sd": "10", "scale_min": "0", "scale_max": "100"},
    )
    snap = scoring_policy_snapshot(pkg)
    assert snap["scale_mean"] == "50" and snap["scale_sd"] == "10"

    att = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    SubmitAttemptService.execute(att.pk, student)
    res = Result.objects.get(attempt=att)
    rev = res.rash_revisions.first()
    assert rev is not None
    assert rev.scoring_tier == SCORING_TIER_RAW
    assert rev.official_national_equivalence is False
    payload = assessment_payload(rev)
    assert payload["scoring_state"] == SCORING_STATE_RAW
    assert payload["official_national_equivalence"] is False

    # Result list and detail APIs expose canonical scoring_state and official_national_equivalence
    client = APIClient()
    client.force_authenticate(user=student)
    list_resp = client.get("/api/results/my-results/")
    assert list_resp.status_code == status.HTTP_200_OK
    row = next(r for r in list_resp.data["results"] if r["id"] == res.pk)
    assert row["scoring_state"] == SCORING_STATE_RAW
    assert row["official_national_equivalence"] is False

    detail_resp = client.get(f"/api/results/{res.pk}/detail/")
    assert detail_resp.status_code == status.HTTP_200_OK
    assert detail_resp.data["scoring_state"] == SCORING_STATE_RAW
    assert detail_resp.data["official_national_equivalence"] is False

    # Full mock uncalibrated -> SCORING_STATE_UNCALIBRATED_RASCH, then calibrated -> CALIBRATED_GRANDEC_MOCK
    pkg.mode = RashExamPackage.Mode.FULL
    pkg.save(update_fields=["mode"])
    rev2 = update_rash_result(att.pk)
    assert rev2.scoring_tier == SCORING_TIER_UNCALIBRATED_RASCH
    assert assessment_payload(rev2)["scoring_state"] == SCORING_STATE_UNCALIBRATED_RASCH

    cal = RashCalibration.objects.create(
        package=pkg,
        subject="chemistry",
        version="v1",
        status=RashCalibration.Status.APPROVED,
        approved_at=att.started_at,
        model_type=MODEL_RASCH_1PL,
        dataset_digest="c" * 64,
        reference="Test approved chem calibration",
        mean=Decimal("0"),
        standard_deviation=Decimal("1"),
        difficulties={"Q1": "-0.5", "Q2": "0.5"},
        diagnostics={},
        eligible_count=100,
        synthetic=False,
    )
    rev3 = update_rash_result(att.pk, calibration_override=cal)
    assert rev3.scoring_tier == SCORING_TIER_CALIBRATED_MOCK
    assert rev3.official_national_equivalence is False
    assert assessment_payload(rev3)["scoring_state"] == SCORING_STATE_CALIBRATED_GRANDEC_MOCK

    # Legacy RecalculateRaschView must refuse managed RASH packages (409)
    t_client = APIClient()
    t_client.force_authenticate(user=teacher)
    r_pkg = t_client.post(f"/api/tests/{test.pk}/recalculate-rasch/")
    assert r_pkg.status_code == status.HTTP_409_CONFLICT
    assert r_pkg.data["code"] == "use_rash_calibration_governance"


@pytest.mark.django_db
def test_recalculate_rasch_view_english_guard_and_void_exclusions(db):
    teacher = User.objects.create_user(email="t-eng@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email="s-eng@example.test", password="pw", role="student")
    course = Course.objects.create(title="E", slug="c-eng", teacher=teacher)
    eng_test = Test.objects.create(
        title="IELTS Academic Reading",
        course=course,
        subject="uzbek",  # historical mislabel!
        exam_type=Test.ExamType.IELTS_ACADEMIC,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
    )
    Question.objects.create(test=eng_test, position=1, text="Reading Q1")

    t_client = APIClient()
    t_client.force_authenticate(user=teacher)
    resp = t_client.post(f"/api/tests/{eng_test.pk}/recalculate-rasch/")
    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data["code"] == "english_excluded"
    with pytest.raises(ValueError):
        RaschEngine.recalculate_test_rasch(eng_test.pk)

    # Non-English legacy test: preview, voided, revision, and voided Result must be excluded from stats
    legacy_test = Test.objects.create(
        title="Biology Practice Legacy",
        course=course,
        subject="biology",
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
    )
    q1 = Question.objects.create(test=legacy_test, position=1, text="Cell?")
    valid_att = TestAttempt.objects.create(test=legacy_test, student=student, status=TestAttempt.Status.COMPLETED)
    StudentAnswer.objects.create(attempt=valid_att, question=q1, is_correct=True)

    # Excluded cohorts: voided attempt, revision practice, voided result
    voided_att = TestAttempt.objects.create(
        test=legacy_test, student=student, status=TestAttempt.Status.COMPLETED, voided_at=valid_att.started_at,
    )
    StudentAnswer.objects.create(attempt=voided_att, question=q1, is_correct=False)
    rev_att = TestAttempt.objects.create(
        test=legacy_test, student=student, status=TestAttempt.Status.COMPLETED, access_source="revision",
    )
    StudentAnswer.objects.create(attempt=rev_att, question=q1, is_correct=False)
    voided_res_att = TestAttempt.objects.create(test=legacy_test, student=student, status=TestAttempt.Status.COMPLETED)
    StudentAnswer.objects.create(attempt=voided_res_att, question=q1, is_correct=False)
    Result.all_objects.create(
        attempt=voided_res_att,
        student=student,
        test=legacy_test,
        course=course,
        total_questions=1,
        correct_answers=0,
        wrong_answers=1,
        score=Decimal("0"),
        max_score=Decimal("1"),
        percentage=Decimal("0"),
        is_passed=False,
        grading_status="voided",
    )

    rep = RaschEngine.recalculate_test_rasch(legacy_test.pk)
    assert rep["scoring_state"] == SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED
    assert rep["official_national_equivalence"] is False
    q1.refresh_from_db()
    assert q1.total_attempts == 1
    assert q1.correct_attempts == 1
