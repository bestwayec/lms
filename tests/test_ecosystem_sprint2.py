"""Sprint 2 verification suite: Time Control, Zero-Eval AST Grader, 1PL+PCM Rasch & Regrade."""

from __future__ import annotations

import math
import random
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import Course, StudentGroup
from apps.exam_ecosystem.grading_ast import (
    canonicalize_chemistry_text,
    canonicalize_uzbek_text,
    numeric_answers_match,
    safe_eval_math,
    score_item_pcm,
)
from apps.exam_ecosystem.models import UnifiedExamResult
from apps.exam_ecosystem.rasch_pcm import (
    _pcm_category_probs,
    calibrate_pcm_jmle,
    combine_test_and_essay_tscore,
    compute_dtm_scores,
    estimate_theta_wle,
)
from apps.exam_ecosystem.tasks import auto_finish_expired_attempts
from apps.exam_ecosystem.time_control import compute_attempt_deadline, validate_duration_minutes
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt


def _client(user=None, lang="uz"):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    c.credentials(HTTP_ACCEPT_LANGUAGE=lang)
    return c


def _pearson(xs, ys):
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = sum((x - mx) ** 2 for x in xs)
    dy = sum((y - my) ** 2 for y in ys)
    return num / math.sqrt(dx * dy)


@pytest.fixture
def s2_setup(db):
    superadmin = User.objects.create_superuser(
        email="s2_super@grandec.test",
        password="StrongPassword123!",
        first_name="Super",
        last_name="Admin",
        role=User.Role.ADMIN,
    )
    owner_teacher = User.objects.create_user(
        email="s2_owner@grandec.test",
        password="StrongPassword123!",
        first_name="Owner",
        last_name="Teacher",
        role=User.Role.TEACHER,
    )
    other_teacher = User.objects.create_user(
        email="s2_other@grandec.test",
        password="StrongPassword123!",
        first_name="Other",
        last_name="Teacher",
        role=User.Role.TEACHER,
    )
    student1 = User.objects.create_user(
        email="s2_st1@grandec.test",
        password="StrongPassword123!",
        first_name="Student",
        last_name="One",
        role=User.Role.STUDENT,
    )
    student2 = User.objects.create_user(
        email="s2_st2@grandec.test",
        password="StrongPassword123!",
        first_name="Student",
        last_name="Two",
        role=User.Role.STUDENT,
    )
    course = Course.objects.create(
        title="Sprint 2 Course",
        slug="sprint-2-course",
        description="Test course",
        teacher=owner_teacher,
        status=Course.Status.PUBLISHED,
    )
    group = StudentGroup.objects.create(name="S2 Group", teacher=owner_teacher, subject="uzbek")
    group.students.add(student1, student2)

    test = Test.objects.create(
        title="Sprint 2 Timed Exam",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        time_limit_minutes=120,
    )
    q1 = Question.objects.create(
        test=test,
        text="Q1?",
        question_type=Question.QuestionType.SINGLE_CHOICE,
        points=Decimal("1.00"),
        position=1,
    )
    c1a = Choice.objects.create(question=q1, text="A", is_correct=True, position=0)
    c1b = Choice.objects.create(question=q1, text="B", is_correct=False, position=1)

    return {
        "superadmin": superadmin,
        "owner_teacher": owner_teacher,
        "other_teacher": other_teacher,
        "student1": student1,
        "student2": student2,
        "group": group,
        "test": test,
        "q1": q1,
        "c1a": c1a,
        "c1b": c1b,
    }


def test_flexible_duration_validation_and_live_time_control_rbac(s2_setup):
    assert validate_duration_minutes(120) == (120, False)
    assert validate_duration_minutes(45) == (45, False)
    assert validate_duration_minutes(5) == (5, False)
    assert validate_duration_minutes(360) == (360, False)
    assert validate_duration_minutes(None, is_untimed=True) == (None, True)
    with pytest.raises(ValueError):
        validate_duration_minutes(4)
    with pytest.raises(ValueError):
        validate_duration_minutes(361)

    now = timezone.now()
    assert compute_attempt_deadline(now, None, is_untimed=True) is None

    test = s2_setup["test"]
    st1 = s2_setup["student1"]
    st2 = s2_setup["student2"]
    att1 = TestAttempt.objects.create(
        test=test,
        student=st1,
        status=TestAttempt.Status.IN_PROGRESS,
        deadline_at=now + timedelta(minutes=60),
        classroom_group=s2_setup["group"],
    )
    att2 = TestAttempt.objects.create(
        test=test,
        student=st2,
        status=TestAttempt.Status.IN_PROGRESS,
        deadline_at=now + timedelta(minutes=60),
        classroom_group=s2_setup["group"],
    )

    # Non-owner teacher gets 403
    denied = _client(s2_setup["other_teacher"]).post(
        f"/api/v1/ecosystem/attempts/{att1.pk}/time-control/",
        {"action": "pause"},
        format="json",
    )
    assert denied.status_code == 403

    # Owner teacher pauses att1 -> answer mutation returns 409 ATTEMPT_PAUSED
    paused = _client(s2_setup["owner_teacher"]).post(
        f"/api/v1/ecosystem/attempts/{att1.pk}/time-control/",
        {"action": "pause"},
        format="json",
    )
    assert paused.status_code == 200
    assert paused.data["is_paused"] is True

    save_blocked = _client(st1, lang="en").post(
        f"/api/tests/attempts/{att1.pk}/save-answer/",
        {"question_id": s2_setup["q1"].pk, "choice_ids": [s2_setup["c1a"].pk]},
        format="json",
    )
    assert save_blocked.status_code == 409
    assert save_blocked.data["code"] == "ATTEMPT_PAUSED"

    # Resume shifts deadline forward cleanly
    resumed = _client(s2_setup["owner_teacher"]).post(
        f"/api/v1/ecosystem/attempts/{att1.pk}/time-control/",
        {"action": "resume"},
        format="json",
    )
    assert resumed.status_code == 200
    assert resumed.data["is_paused"] is False

    # Superadmin has FULL control: add_minutes + bulk control
    orig_dl = att1.deadline_at
    ext = _client(s2_setup["superadmin"]).post(
        f"/api/v1/ecosystem/exams/{test.pk}/bulk-time-control/",
        {"action": "add_minutes", "minutes": 10},
        format="json",
    )
    assert ext.status_code == 200
    assert ext.data["affected_count"] == 2
    att1.refresh_from_db()
    assert att1.deadline_at >= orig_dl + timedelta(minutes=10)
    assert att1.extra_seconds == 600

    # Expired past grace (+15s) rejects mutation with 409 ATTEMPT_EXPIRED
    att2.deadline_at = timezone.now() - timedelta(seconds=30)
    att2.save(update_fields=["deadline_at"])
    expired_save = _client(st2).post(
        f"/api/tests/attempts/{att2.pk}/save-answer/",
        {"question_id": s2_setup["q1"].pk, "choice_ids": [s2_setup["c1a"].pk]},
        format="json",
    )
    assert expired_save.status_code == 409
    assert expired_save.data["code"] == "ATTEMPT_EXPIRED"

    # auto_finish_expired_attempts finishes expired att2 (TIMEOUT), leaves active att1 untouched
    summary = auto_finish_expired_attempts(batch_size=50)
    assert summary["finished"] >= 1
    att1.refresh_from_db()
    att2.refresh_from_db()
    assert att1.status == TestAttempt.Status.IN_PROGRESS
    assert att2.status in (TestAttempt.Status.TIMEOUT, TestAttempt.Status.COMPLETED)

    # Idempotent force_finish twice creates only 1 UnifiedExamResult
    f1 = _client(s2_setup["superadmin"]).post(
        f"/api/v1/ecosystem/attempts/{att1.pk}/time-control/",
        {"action": "force_finish"},
        format="json",
    )
    f2 = _client(s2_setup["superadmin"]).post(
        f"/api/v1/ecosystem/attempts/{att1.pk}/time-control/",
        {"action": "force_finish"},
        format="json",
    )
    assert f1.status_code == 200
    assert f2.status_code == 200
    assert UnifiedExamResult.objects.filter(source_key=f"attempt:{att1.pk}").count() == 1
    assert AdministrativeAuditEvent.objects.filter(action="bulk_time_add_minutes").exists()


def test_zero_eval_ast_uzbek_chemistry_and_pcm_partial_credit():
    # Safe math equivalences
    assert numeric_answers_match("1/2", "0,5") is True
    assert numeric_answers_match("sqrt(2)/2", "1/sqrt(2)") is True
    assert numeric_answers_match("-3/4", "-0.75") is True
    assert numeric_answers_match("2 × 3", "12 ÷ 2") is True

    # Malicious / DoS expressions rejected safely
    assert safe_eval_math("__import__('os').system('id')") is None
    assert safe_eval_math("open('/etc/passwd').read()") is None
    assert safe_eval_math("9**9**9") is None
    assert safe_eval_math("10**50") is None

    # All 7 Uzbek apostrophe variants canonicalize identically
    variants = [
        "O\u02bbzbekiston",
        "O\u02bczbekiston",
        "O\u2018zbekiston",
        "O\u2019zbekiston",
        "O'zbekiston",
        "O`zbekiston",
        "o\u2032zbekiston",
    ]
    canon = {canonicalize_uzbek_text(v) for v in variants}
    assert len(canon) == 1

    # Chemistry subscripts/superscripts & units
    assert canonicalize_chemistry_text("H₂SO₄") == canonicalize_chemistry_text("H2SO4")
    assert canonicalize_chemistry_text("Fe³⁺") == canonicalize_chemistry_text("Fe3+")

    # 33-35 matching partial credit (0..3)
    m_key = {"33": "A", "34": "C", "35": "F"}
    assert score_item_pcm({"33": "B", "34": "D", "35": "E"}, m_key, item_type="matching")[0] == 0
    assert score_item_pcm({"33": "A", "34": "D", "35": "E"}, m_key, item_type="matching")[0] == 1
    assert score_item_pcm({"33": "A", "34": "C", "35": "E"}, m_key, item_type="matching")[0] == 2
    assert score_item_pcm({"33": "A", "34": "C", "35": "F"}, m_key, item_type="matching")[0] == 3

    # 36a-45b dual open partial credit (0..2)
    d_key = {"a": "1/2", "b": "O'zbekiston"}
    assert score_item_pcm({"a": "9", "b": "x"}, d_key, item_type="dual_open", subject="matematika")[0] == 0
    assert score_item_pcm({"a": "0,5", "b": "x"}, d_key, item_type="dual_open", subject="matematika")[0] == 1
    assert score_item_pcm({"a": "0,5", "b": "o‘zbekiston"}, d_key, item_type="dual_open", subject="matematika")[0] == 2


def test_unified_1pl_pcm_rasch_wle_3tier_dtm_and_essay_combined():
    # 45-item matrix structure: 32x1 + 3x3 + 10x2 = 61 raw points
    max_scores = [1] * 32 + [3] * 3 + [2] * 10
    assert sum(max_scores) == 61
    thresholds = [[0.0] * m for m in max_scores]

    # Boundary monotonicity & finiteness for Warm (1989) WLE
    prev_th = -999.0
    for r in (0, 1, 15, 30, 45, 60, 61):
        th, se = estimate_theta_wle(float(r), thresholds)
        assert math.isfinite(th) and math.isfinite(se)
        assert th > prev_th
        prev_th = th

    # Strong N=15 class (~74% mean accuracy) stays fairly graded under reference-anchored T-score
    rng = random.Random(42)
    strong_matrix = []
    for _ in range(15):
        row = []
        for m in max_scores:
            probs = _pcm_category_probs(1.05, [0.0] * m)
            u = rng.random()
            cum = 0.0
            picked = m
            for k, p in enumerate(probs):
                cum += p
                if u <= cum:
                    picked = k
                    break
            row.append(picked)
        strong_matrix.append(row)

    res_15 = calibrate_pcm_jmle(strong_matrix, max_scores, reference_mu=0.0, reference_sigma=1.0)
    assert res_15["calibration_mode"] == "anchored_preliminary"
    mean_t15 = sum(p["t_score_75"] for p in res_15["persons"]) / 15.0
    assert mean_t15 >= 50.0, f"Strong N=15 cohort unfairly penalized: mean T={mean_t15}"

    # N=60 full 1PL+PCM JMLE recovers true item difficulties (r > 0.92)
    true_b = [round(-2.0 + 4.0 * i / 44.0, 3) for i in range(45)]
    true_thresholds = [[b] * m for b, m in zip(true_b, max_scores)]
    cohort_60 = []
    for _ in range(60):
        th = rng.gauss(0.0, 1.1)
        row = []
        for m, th_i in zip(max_scores, true_thresholds):
            probs = _pcm_category_probs(th, th_i)
            u = rng.random()
            cum = 0.0
            picked = m
            for k, p in enumerate(probs):
                cum += p
                if u <= cum:
                    picked = k
                    break
            row.append(picked)
        cohort_60.append(row)

    res_60 = calibrate_pcm_jmle(cohort_60, max_scores)
    assert res_60["calibration_mode"] == "full_pcm_jmle"
    est_b = [d["difficulty_b"] for d in res_60["item_diagnostics"]]
    corr = _pearson(true_b, est_b)
    assert corr > 0.92, f"Expected JMLE recovery r > 0.92, got {corr:.3f}"

    # DTM conversion: T * max / 65 capped at max
    dtm_a = compute_dtm_scores(65.0)
    assert dtm_a == {"93": 93.0, "63": 63.0, "11": 11.0}
    dtm_c = compute_dtm_scores(50.0)
    assert math.isclose(dtm_c["93"], 50.0 * 93.0 / 65.0, abs_tol=0.02)

    # ona_tili Test + Essay combined score + retryable failure guard
    comb = combine_test_and_essay_tscore(60.0, 20.0)
    assert comb["mode"] == "combined_test_and_essay"
    assert math.isclose(comb["t_essay"], 20.0 / 24.0 * 75.0, abs_tol=0.02)
    assert math.isclose(comb["combined_t_score"], (60.0 + comb["t_essay"]) / 2.0, abs_tol=0.02)
    failed = combine_test_and_essay_tscore(60.0, None, essay_status="GRADING_FAILED_RETRYABLE")
    assert failed["combined_t_score"] is None
    assert failed["status"] == "GRADING_FAILED_RETRYABLE"


def test_broken_key_detector_and_one_click_regrade(db):
    admin = User.objects.create_superuser(
        email="rk_admin@grandec.test",
        password="StrongPassword123!",
        first_name="RK",
        last_name="Admin",
        role=User.Role.ADMIN,
    )
    course = Course.objects.create(
        title="Regrade Course",
        slug="regrade-course",
        description="Broken key test",
        teacher=admin,
        status=Course.Status.PUBLISHED,
    )
    test = Test.objects.create(
        title="Regrade Exam",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
    )
    # Create 18 questions, invert key on item #17
    questions = []
    choices_a = []
    choices_b = []
    for pos in range(1, 19):
        q = Question.objects.create(
            test=test,
            text=f"Q{pos}",
            question_type=Question.QuestionType.SINGLE_CHOICE,
            points=Decimal("1.00"),
            position=pos,
        )
        # Item 17 intentionally inverted: B marked correct instead of A
        ca = Choice.objects.create(question=q, text="A", is_correct=(pos != 17), position=0)
        cb = Choice.objects.create(question=q, text="B", is_correct=(pos == 17), position=1)
        questions.append(q)
        choices_a.append(ca)
        choices_b.append(cb)

    # 20 students: high performers pick A everywhere (including #17!), low performers pick B
    for idx in range(20):
        st = User.objects.create_user(
            email=f"rk_st{idx}@grandec.test",
            password="StrongPassword123!",
            first_name=f"S{idx}",
            last_name="Test",
            role=User.Role.STUDENT,
        )
        att = TestAttempt.objects.create(
            test=test,
            student=st,
            status=TestAttempt.Status.COMPLETED,
            completed_at=timezone.now(),
        )
        strong = idx >= 10
        for q_idx, q in enumerate(questions):
            ans = StudentAnswer.objects.create(attempt=att, question=q, is_correct=strong)
            if strong:
                # Strong student picks A on every question (including #17 where B is wrongly marked)
                ans.selected_choices.add(choices_a[q_idx])
            else:
                ans.selected_choices.add(choices_b[q_idx])

    # First regrade detects broken key on item #17
    r1 = _client(admin).post(f"/api/v1/ecosystem/exams/{test.pk}/regrade/", {}, format="json")
    assert r1.status_code == 200
    item17 = next(d for d in r1.data["item_diagnostics"] if d["label"] == "17")
    assert item17["r_pb"] < 0.0
    assert item17["outfit_mnsq"] > 1.5
    assert item17["broken_key_suspected"] is True

    # Fix key on item #17 to A -> broken key flag clears & audit logged
    r2 = _client(admin).post(
        f"/api/v1/ecosystem/exams/{test.pk}/regrade/",
        {"key_updates": [{"question_id": questions[16].pk, "correct_answer": "A"}]},
        format="json",
    )
    assert r2.status_code == 200
    item17_fixed = next(d for d in r2.data["item_diagnostics"] if d["label"] == "17")
    assert item17_fixed["broken_key_suspected"] is False
    assert AdministrativeAuditEvent.objects.filter(action="exam_regrade", subject_id=test.pk).count() >= 2
