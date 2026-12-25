"""Unified 1PL + Masters (1982) Partial Credit Model (PCM) Rasch Engine.

Pure-Python implementation (zero heavy native deps) supporting:
  - Binary Y-1 (m=1) and polytomous items (m=2 dual open, m=3 matching).
  - Score-grouped vectorized JMLE with Wright-Douglas (L-1)/L correction.
  - Warm (1989) Weighted Likelihood Estimation (WLE) — finite & strictly monotonic at 0% and 100%.
  - 3-tier calibration protocol:
      * N < 30  -> anchored_preliminary (reference-anchored T-score)
      * 30..49  -> pilot_shrinkage
      * N >= 50 -> full_pcm_jmle
  - DTM conversion: T * max / 65 (A/A+ = 100% -> 93 / 63 / 11).
  - ona_tili Test + Essay combined score: (T_test + T_essay) / 2.
  - Automatic Broken-Key Detector (Infit/Outfit MNSQ + rest-of-test r_pb).
  - One-click exam regrade with AdministrativeAuditEvent logging.
"""

from __future__ import annotations

import math
from typing import Any, Sequence

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent

from .i18n import eco_msg, resolve_lang

GRADE_CUTOFFS: tuple[tuple[float, str], ...] = (
    (70.0, "A+"),
    (65.0, "A"),
    (60.0, "B+"),
    (55.0, "B"),
    (50.0, "C+"),
    (46.0, "C"),
)


def _pcm_category_probs(theta: float, thresholds: Sequence[float]) -> list[float]:
    """Compute Masters (1982) PCM probabilities P(X=k | theta) for k=0..m."""
    m = len(thresholds)
    log_num = [0.0] * (m + 1)
    cum = 0.0
    for k in range(1, m + 1):
        cum += theta - thresholds[k - 1]
        log_num[k] = cum
    mx = max(log_num)
    exps = [math.exp(max(-60.0, min(60.0, v - mx))) for v in log_num]
    total = sum(exps) or 1.0
    return [v / total for v in exps]


def _pcm_moments(theta: float, thresholds: Sequence[float]) -> tuple[float, float, float]:
    """Return (expected_score, variance, third_central_moment) for one PCM item."""
    probs = _pcm_category_probs(theta, thresholds)
    mean = sum(k * p for k, p in enumerate(probs))
    var = 0.0
    m3 = 0.0
    for k, p in enumerate(probs):
        d = k - mean
        d2 = d * d
        var += p * d2
        m3 += p * d2 * d
    return mean, max(var, 1e-12), m3


def _total_moments(theta: float, all_thresholds: Sequence[Sequence[float]]) -> tuple[float, float, float]:
    """Return (E(theta), I(theta), J(theta)) across all items.

    For exponential-family PCM, I(theta) = sum(Var_i) and J(theta) = sum(M3_i).
    """
    exp_s = 0.0
    info = 0.0
    j_term = 0.0
    for th in all_thresholds:
        e, v, m3 = _pcm_moments(theta, th)
        exp_s += e
        info += v
        j_term += m3
    return exp_s, max(info, 1e-10), j_term


def estimate_theta_wle(
    raw_score: float,
    item_thresholds: Sequence[Sequence[float]],
    *,
    max_iter: int = 35,
    tol: float = 1e-5,
) -> tuple[float, float]:
    """Warm (1989) WLE solver: (r - E(theta)) + J(theta) / (2 * I(theta)) = 0.

    Returns ``(theta, se)`` — guaranteed finite and strictly monotonic for
    every score including ``0`` and ``max_score``.
    """
    theta = 0.0
    eps = 1e-3
    for _ in range(max_iter):
        e_t, i_t, j_t = _total_moments(theta, item_thresholds)
        g = (raw_score - e_t) + j_t / (2.0 * i_t)
        if abs(g) < tol:
            break
        # Numerical derivative of g(theta) for stable Newton step
        e_p, i_p, j_p = _total_moments(theta + eps, item_thresholds)
        g_p = (raw_score - e_p) + j_p / (2.0 * i_p)
        dg = (g_p - g) / eps
        if abs(dg) < 1e-8:
            step = max(-0.5, min(0.5, g / i_t))
        else:
            step = max(-1.5, min(1.5, -g / dg))
        theta = max(-6.0, min(6.0, theta + step))
        if abs(step) < tol:
            break

    _, final_info, _ = _total_moments(theta, item_thresholds)
    se = 1.0 / math.sqrt(max(final_info, 1e-8))
    return round(theta, 6), round(min(4.0, se), 6)


def _initial_thresholds(
    matrix: Sequence[Sequence[int]],
    max_scores: Sequence[int],
) -> list[list[float]]:
    """Initialize step thresholds from observed category frequencies with smoothing."""
    n_persons = max(1, len(matrix))
    n_items = len(max_scores)
    out: list[list[float]] = []
    for i in range(n_items):
        m = int(max_scores[i])
        counts = [0.5] * (m + 1)  # Laplace smoothing prevents infinities
        for row in matrix:
            val = max(0, min(m, int(row[i])))
            counts[val] += 1.0
        steps: list[float] = []
        for h in range(1, m + 1):
            ratio = counts[h - 1] / max(counts[h], 1e-6)
            steps.append(max(-3.5, min(3.5, math.log(max(ratio, 1e-4)))))
        out.append(steps)
    # Center mean threshold across all items at 0.0
    all_vals = [v for item in out for v in item]
    mean_v = sum(all_vals) / max(1, len(all_vals))
    if n_persons > 0:
        out = [[v - mean_v for v in item] for item in out]
    return out


def compute_t_score_and_grade(
    theta: float,
    mu: float = 0.0,
    sigma: float = 1.0,
) -> tuple[float, str]:
    """Map theta onto 0..75 scale and assign official National Certificate grade."""
    safe_sigma = max(float(sigma or 1.0), 1e-4)
    t_raw = 50.0 + 10.0 * (float(theta) - float(mu)) / safe_sigma
    t_score = round(max(0.0, min(75.0, t_raw)), 2)
    for cutoff, label in GRADE_CUTOFFS:
        if t_score >= cutoff:
            return t_score, label
    return t_score, "NO_CERT"


def compute_dtm_scores(
    t_score_75: float | None,
    max_scores: tuple[float, ...] = (93.0, 63.0, 11.0),
) -> dict[str, float]:
    """Official DTM conversion: T * max / 65 (capped at max so A and A+ = 100%)."""
    if t_score_75 is None:
        return {str(int(m)): 0.0 for m in max_scores}
    t = max(0.0, float(t_score_75))
    return {
        str(int(m)): round(min(m, t * m / 65.0), 2)
        for m in max_scores
    }


def combine_test_and_essay_tscore(
    t_test: float | None,
    essay_score_24: float | None,
    *,
    essay_status: str = "graded",
) -> dict[str, Any]:
    """Combine ona_tili test T-score and 24-pt essay score onto 0..75 scale."""
    if essay_status == "GRADING_FAILED_RETRYABLE":
        return {
            "t_test": t_test,
            "t_essay": None,
            "combined_t_score": None,
            "grade_label": "",
            "status": "GRADING_FAILED_RETRYABLE",
            "mode": "grading_failed_retryable",
        }
    if essay_score_24 is None:
        _, g = compute_t_score_and_grade(0.0, 0.0, 1.0)
        if t_test is not None:
            for cutoff, lbl in GRADE_CUTOFFS:
                if t_test >= cutoff:
                    g = lbl
                    break
            else:
                g = "NO_CERT"
        return {
            "t_test": t_test,
            "t_essay": None,
            "combined_t_score": round(t_test, 2) if t_test is not None else None,
            "grade_label": g if t_test is not None else "",
            "status": "GRADED",
            "mode": "test_only_no_essay",
        }

    t_essay = round(max(0.0, min(75.0, (float(essay_score_24) / 24.0) * 75.0)), 2)
    combined = round((float(t_test or 0.0) + t_essay) / 2.0, 2)
    grade = "NO_CERT"
    for cutoff, lbl in GRADE_CUTOFFS:
        if combined >= cutoff:
            grade = lbl
            break
    return {
        "t_test": round(float(t_test or 0.0), 2),
        "t_essay": t_essay,
        "combined_t_score": combined,
        "grade_label": grade,
        "status": "GRADED",
        "mode": "combined_test_and_essay",
    }


def _pearson(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n < 3:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = sum((x - mx) ** 2 for x in xs)
    dy = sum((y - my) ** 2 for y in ys)
    denom = math.sqrt(dx * dy)
    return (num / denom) if denom > 1e-12 else 0.0


def compute_item_diagnostics(
    matrix: Sequence[Sequence[int]],
    max_scores: Sequence[int],
    item_thresholds: Sequence[Sequence[float]],
    thetas: Sequence[float],
    *,
    item_labels: Sequence[str] | None = None,
    lang: str = "uz",
) -> list[dict[str, Any]]:
    """Compute Infit MNSQ, Outfit MNSQ, rest-of-test r_pb, and broken-key flag per item."""
    n_persons = len(matrix)
    n_items = len(max_scores)
    totals = [sum(row) for row in matrix]
    diagnostics: list[dict[str, Any]] = []

    for i in range(n_items):
        th = item_thresholds[i]
        m = int(max_scores[i])
        sum_w = 0.0
        sum_wz2 = 0.0
        sum_z2 = 0.0
        item_scores: list[float] = []
        rest_scores: list[float] = []

        for n in range(n_persons):
            x = float(matrix[n][i])
            item_scores.append(x)
            rest_scores.append(float(totals[n] - x))
            e, var, _ = _pcm_moments(thetas[n], th)
            if var > 1e-8:
                z2 = ((x - e) ** 2) / var
                sum_w += var
                sum_wz2 += var * z2
                sum_z2 += z2

        infit = round(sum_wz2 / max(sum_w, 1e-8), 3) if n_persons > 0 else 1.0
        outfit = round(sum_z2 / max(n_persons, 1), 3) if n_persons > 0 else 1.0
        r_pb = round(_pearson(item_scores, rest_scores), 3)
        broken = bool((outfit > 1.5 and r_pb < 0.0) or infit > 2.0)

        mean_b = round(sum(th) / max(1, len(th)), 3)
        label = item_labels[i] if item_labels and i < len(item_labels) else str(i + 1)
        diagnostics.append(
            {
                "item_index": i,
                "label": label,
                "max_score": m,
                "difficulty_b": mean_b,
                "thresholds": [round(v, 3) for v in th],
                "infit_mnsq": infit,
                "outfit_mnsq": outfit,
                "r_pb": r_pb,
                "broken_key_suspected": broken,
                "diagnostic_reason": eco_msg("BROKEN_KEY_REASON", lang) if broken else "",
            }
        )
    return diagnostics


def build_why_this_grade(
    *,
    raw_pct: float,
    accuracy_pct: float,
    t_score: float,
    grade: str,
    calibration_mode: str,
    hard_items_solved: int = 0,
    easy_misses: int = 0,
    lang: str = "uz",
) -> dict[str, Any]:
    safe_lang = resolve_lang(explicit=lang)
    next_grade = ""
    pts_to_next = 0.0
    for cutoff, lbl in reversed(GRADE_CUTOFFS):
        if t_score < cutoff:
            next_grade = lbl
            pts_to_next = round(cutoff - t_score, 2)
            break

    notices = {
        "anchored_preliminary": {
            "uz": "Dastlabki baho (N < 30): etalon parametrlar asosida hisoblandi.",
            "ru": "Предварительная оценка (N < 30): рассчитано по эталонным параметрам.",
            "en": "Preliminary score (N < 30): computed using reference-anchored parameters.",
        },
        "pilot_shrinkage": {
            "uz": "Pilot kalibratsiya (30 ≤ N < 50): natija etalon bilan muvozanatlashtirildi.",
            "ru": "Пилотная калибровка (30 ≤ N < 50): параметры сглажены к эталону.",
            "en": "Pilot calibration (30 ≤ N < 50): blended with reference parameters.",
        },
        "full_pcm_jmle": {
            "uz": "To'liq 1PL+PCM JMLE kalibratsiyasi (N ≥ 50).",
            "ru": "Полная калибровка 1PL+PCM JMLE (N ≥ 50).",
            "en": "Full 1PL+PCM JMLE calibration (N ≥ 50).",
        },
    }
    notice = notices.get(calibration_mode, notices["anchored_preliminary"])[safe_lang]

    return {
        "grade": grade,
        "t_score_75": round(t_score, 2),
        "raw_pct": round(raw_pct, 1),
        "accuracy_pct": round(accuracy_pct, 1),
        "hard_items_solved": int(hard_items_solved),
        "easy_misses": int(easy_misses),
        "next_grade": next_grade,
        "points_to_next_grade": pts_to_next,
        "calibration_notice": notice,
        "dtm_scores": compute_dtm_scores(t_score),
    }


def calibrate_pcm_jmle(
    matrix: Sequence[Sequence[int]],
    max_scores: Sequence[int],
    *,
    prior_thresholds: Sequence[Sequence[float]] | None = None,
    reference_mu: float = 0.0,
    reference_sigma: float = 1.0,
    low_effort_mask: Sequence[bool] | None = None,
    item_labels: Sequence[str] | None = None,
    max_iter: int = 25,
    lang: str = "uz",
) -> dict[str, Any]:
    """Run 3-tier unified 1PL + PCM JMLE calibration with Warm WLE & item fit diagnostics."""
    n_persons = len(matrix)
    n_items = len(max_scores)
    if n_persons == 0 or n_items == 0:
        return {
            "calibration_mode": "anchored_preliminary",
            "n_total": n_persons,
            "n_calibration": 0,
            "mu": reference_mu,
            "sigma": reference_sigma,
            "item_thresholds": [],
            "persons": [],
            "item_diagnostics": [],
            "broken_key_items": [],
        }

    # Filter low-effort attempts out of item calibration ONLY (still scored fairly!)
    cal_indices = [
        i for i in range(n_persons)
        if not (low_effort_mask and i < len(low_effort_mask) and low_effort_mask[i])
    ]
    n_cal = len(cal_indices)
    cal_matrix = [matrix[i] for i in cal_indices] if cal_indices else list(matrix)

    if n_cal < 30:
        mode = "anchored_preliminary"
    elif n_cal < 50:
        mode = "pilot_shrinkage"
    else:
        mode = "full_pcm_jmle"

    if prior_thresholds and len(prior_thresholds) == n_items:
        thresholds = [list(t) for t in prior_thresholds]
    else:
        thresholds = _initial_thresholds(cal_matrix, max_scores)

    # Run score-grouped JMLE only when N >= 30
    if mode in ("pilot_shrinkage", "full_pcm_jmle"):
        # Group calibration examinees by sufficient raw score r for fast updates
        score_counts: dict[int, int] = {}
        for row in cal_matrix:
            r = sum(int(v) for v in row)
            score_counts[r] = score_counts.get(r, 0) + 1

        # Precompute item observed threshold tail counts: O_ih = count(X_ni >= h)
        obs_ge: list[list[float]] = []
        for i in range(n_items):
            m = int(max_scores[i])
            ge = [0.0] * m
            for row in cal_matrix:
                x = int(row[i])
                for h in range(1, m + 1):
                    if x >= h:
                        ge[h - 1] += 1.0
            obs_ge.append(ge)

        theta_by_score: dict[int, float] = {r: 0.0 for r in score_counts}
        for _ in range(max_iter):
            # 1) Person step (score-grouped WLE)
            for r in score_counts:
                th_r, _ = estimate_theta_wle(float(r), thresholds, max_iter=15, tol=1e-4)
                theta_by_score[r] = th_r

            # 2) Item threshold step (Newton step on expected vs observed cumulative counts)
            max_delta = 0.0
            for i in range(n_items):
                m = int(max_scores[i])
                for h in range(m):
                    exp_ge = 0.0
                    info_h = 0.0
                    for r, cnt in score_counts.items():
                        probs = _pcm_category_probs(theta_by_score[r], thresholds[i])
                        p_ge = sum(probs[h + 1:])
                        exp_ge += cnt * p_ge
                        info_h += cnt * p_ge * (1.0 - p_ge)
                    # Add tiny Laplace prior to avoid extreme step explosion
                    grad = obs_ge[i][h] - exp_ge - 0.1 * thresholds[i][h]
                    hess = max(info_h + 0.1, 0.5)
                    delta = max(-0.6, min(0.6, -grad / hess))
                    thresholds[i][h] = max(-5.0, min(5.0, thresholds[i][h] + delta))
                    max_delta = max(max_delta, abs(delta))

            # Center mean threshold at 0.0 for identifiability
            all_t = [v for row in thresholds for v in row]
            center = sum(all_t) / max(1, len(all_t))
            thresholds = [[v - center for v in row] for row in thresholds]
            if max_delta < 0.01:
                break

        # Wright-Douglas (L-1)/L bias correction
        if n_items > 1:
            wd = (n_items - 1.0) / float(n_items)
            thresholds = [[v * wd for v in row] for row in thresholds]

        if mode == "pilot_shrinkage":
            # Shrink threshold estimates mildly toward prior/zero for 30..49 cohorts
            shrink = 0.75
            thresholds = [[v * shrink for v in row] for row in thresholds]

    # Score EVERY examinee (including low-effort ones) with Warm WLE
    total_max = sum(int(m) for m in max_scores)
    raw_thetas: list[float] = []
    raw_ses: list[float] = []
    raw_scores: list[int] = []
    for row in matrix:
        r = sum(int(v) for v in row)
        th, se = estimate_theta_wle(float(r), thresholds)
        raw_scores.append(r)
        raw_thetas.append(th)
        raw_ses.append(se)

    # Determine (mu, sigma) by tier:
    # - anchored_preliminary uses (reference_mu, reference_sigma) so a strong small class is NOT penalized!
    # - pilot_shrinkage blends sample stats toward reference
    # - full_pcm_jmle anchors mean = reference_mu and sd = reference_sigma unless cohort spread differs moderately
    if mode == "anchored_preliminary":
        mu = float(reference_mu)
        sigma = max(float(reference_sigma), 0.5)
    else:
        cal_thetas = [raw_thetas[i] for i in cal_indices] if cal_indices else raw_thetas
        s_mu = sum(cal_thetas) / max(1, len(cal_thetas))
        s_var = sum((t - s_mu) ** 2 for t in cal_thetas) / max(1, len(cal_thetas))
        s_sd = max(math.sqrt(s_var), 0.5)
        if mode == "pilot_shrinkage":
            mu = 0.5 * s_mu + 0.5 * float(reference_mu)
            sigma = 0.5 * s_sd + 0.5 * float(reference_sigma)
        else:
            mu = s_mu
            sigma = s_sd

    item_diagnostics = compute_item_diagnostics(
        matrix, max_scores, thresholds, raw_thetas, item_labels=item_labels, lang=lang
    )
    item_means = [d["difficulty_b"] for d in item_diagnostics]
    broken_items = [d for d in item_diagnostics if d["broken_key_suspected"]]

    persons: list[dict[str, Any]] = []
    for idx in range(n_persons):
        r = raw_scores[idx]
        pct = round((r / total_max) * 100.0, 2) if total_max > 0 else 0.0
        t_score, grade = compute_t_score_and_grade(raw_thetas[idx], mu=mu, sigma=sigma)
        hard_solved = sum(
            1 for i in range(n_items) if matrix[idx][i] >= max_scores[i] and item_means[i] >= 0.5
        )
        easy_misses = sum(
            1 for i in range(n_items) if matrix[idx][i] == 0 and item_means[i] <= -0.5
        )
        persons.append(
            {
                "index": idx,
                "raw_score": r,
                "max_score": total_max,
                "score_pct": pct,
                "theta": raw_thetas[idx],
                "se": raw_ses[idx],
                "t_score_75": t_score,
                "grade_label": grade,
                "dtm_scores": compute_dtm_scores(t_score),
                "why_this_grade": build_why_this_grade(
                    raw_pct=pct,
                    accuracy_pct=pct,
                    t_score=t_score,
                    grade=grade,
                    calibration_mode=mode,
                    hard_items_solved=hard_solved,
                    easy_misses=easy_misses,
                    lang=lang,
                ),
            }
        )

    return {
        "calibration_mode": mode,
        "n_total": n_persons,
        "n_calibration": n_cal,
        "mu": round(mu, 4),
        "sigma": round(sigma, 4),
        "item_thresholds": [[round(v, 4) for v in row] for row in thresholds],
        "persons": persons,
        "item_diagnostics": item_diagnostics,
        "broken_key_items": broken_items,
    }


def regrade_exam(
    test: Any,
    *,
    actor: Any,
    group_id: int | None = None,
    key_updates: list[dict[str, Any]] | None = None,
    lang: str = "uz",
) -> dict[str, Any]:
    """Update optional answer keys, deterministically re-score attempts with AST grader,
    re-run 1PL+PCM calibration, update UnifiedExamResult & Result, and log audit event."""
    from apps.results.models import Result
    from apps.tests.models import Choice, Question, StudentAnswer, TestAttempt

    from .grading_ast import single_answer_matches
    from .models import UnifiedExamResult
    from .services import sync_attempt_to_unified_result

    updated_keys: list[dict[str, Any]] = []
    with transaction.atomic():
        if key_updates:
            for ku in key_updates:
                qid = ku.get("question_id")
                new_key = ku.get("correct_answer")
                if not qid or new_key is None:
                    continue
                q = Question.objects.filter(pk=int(qid), test=test).first()
                if q is None:
                    continue
                choices = list(q.choices.order_by("position", "id"))
                if choices and str(new_key).strip().isdigit():
                    target_id = int(str(new_key).strip())
                    for ch in choices:
                        should_be = ch.pk == target_id
                        if ch.is_correct != should_be:
                            ch.is_correct = should_be
                            ch.save(update_fields=["is_correct"])
                elif choices and str(new_key).strip().upper() in ("A", "B", "C", "D", "E"):
                    pos_target = ["A", "B", "C", "D", "E"].index(str(new_key).strip().upper())
                    for idx_c, ch in enumerate(choices):
                        should_be = idx_c == pos_target
                        if ch.is_correct != should_be:
                            ch.is_correct = should_be
                            ch.save(update_fields=["is_correct"])
                else:
                    q.correct_text = str(new_key)
                    q.save(update_fields=["correct_text"])
                updated_keys.append({"question_id": q.pk, "correct_answer": str(new_key)})

        questions = list(test.questions.prefetch_related("choices").order_by("position", "id"))
        correct_choices_by_qid: dict[int, set[int]] = {
            q.pk: {c.pk for c in q.choices.all() if c.is_correct} for q in questions
        }
        max_scores = [max(1, int(round(float(q.points or 1)))) for q in questions]
        item_labels = [str(q.position or (i + 1)) for i, q in enumerate(questions)]

        att_qs = (
            TestAttempt.objects.filter(
                test=test,
                status__in=(
                    TestAttempt.Status.COMPLETED,
                    TestAttempt.Status.TIMEOUT,
                    TestAttempt.Status.PENDING_GRADING,
                ),
                voided_at__isnull=True,
                is_preview=False,
            )
            .select_related("student")
            .prefetch_related("answers", "answers__selected_choices")
            .order_by("id")
        )
        if group_id is not None:
            att_qs = att_qs.filter(classroom_group_id=group_id)
        attempts = list(att_qs)

        matrix: list[list[int]] = []
        subject = str(getattr(test, "subject", "ona_tili") or "ona_tili")
        from apps.tests.scoring import parse_matching_matrix

        from .grading_ast import score_item_pcm

        for att in attempts:
            ans_map: dict[int, StudentAnswer] = {a.question_id: a for a in att.answers.all()}
            row_scores: list[int] = []
            for idx_q, q in enumerate(questions):
                ans = ans_map.get(q.pk)
                m = max_scores[idx_q]
                earned = 0
                if ans is not None:
                    expected_ids = correct_choices_by_qid.get(q.pk, set())
                    qtype_low = str(getattr(q, "question_type", "") or "").lower()
                    if expected_ids and ans.selected_choices.all():
                        picked = {c.pk for c in ans.selected_choices.all()}
                        earned = m if picked == expected_ids else 0
                    elif qtype_low == "matching_matrix" and q.correct_text:
                        earned, _, _ = score_item_pcm(
                            parse_matching_matrix(ans.text_answer or ""),
                            parse_matching_matrix(q.correct_text),
                            item_type="matching",
                            subject=subject,
                            max_points=m,
                        )
                    elif qtype_low == "dual_open_calc" and q.correct_text and "|" in q.correct_text:
                        ka, kb = q.correct_text.split("|", 1)
                        sa, sb = (ans.text_answer or "").split("|", 1) if "|" in (ans.text_answer or "") else (ans.text_answer or "", "")
                        earned, _, _ = score_item_pcm(
                            {"a": sa.strip(), "b": sb.strip()},
                            {
                                "a": [x.strip() for x in ka.split(";") if x.strip()],
                                "b": [x.strip() for x in kb.split(";") if x.strip()],
                            },
                            item_type="dual_open",
                            subject=subject,
                            max_points=m,
                        )
                    elif q.correct_text:
                        accepted = [x.strip() for x in q.correct_text.split(";") if x.strip()]
                        earned = m if single_answer_matches(ans.text_answer, accepted or [q.correct_text], subject=subject) else 0
                    elif ans.is_correct:
                        earned = m
                    new_flag = earned >= m
                    if ans.is_correct != new_flag:
                        ans.is_correct = new_flag
                        ans.save(update_fields=["is_correct"])
                row_scores.append(earned)
            matrix.append(row_scores)

        cal = calibrate_pcm_jmle(
            matrix,
            max_scores,
            item_labels=item_labels,
            lang=lang,
        )
        for idx_d, diag in enumerate(cal["item_diagnostics"]):
            if idx_d < len(questions):
                diag["question_id"] = questions[idx_d].pk
        for diag in cal["broken_key_items"]:
            idx_d = diag.get("item_index")
            if isinstance(idx_d, int) and 0 <= idx_d < len(questions):
                diag["question_id"] = questions[idx_d].pk

        # Persist updated metrics onto Result and UnifiedExamResult
        for i, att in enumerate(attempts):
            p = cal["persons"][i]
            res = Result.all_objects.filter(attempt_id=att.pk).first()
            if res is not None:
                res.score = p["raw_score"]
                res.max_score = p["max_score"]
                res.percentage = p["score_pct"]
                res.rasch_score = p["t_score_75"]
                res.rasch_grade = p["grade_label"]
                res.rasch_mode = "practice" if cal["calibration_mode"] != "full_pcm_jmle" else "official"
                res.save(update_fields=["score", "max_score", "percentage", "rasch_score", "rasch_grade", "rasch_mode"])
            att.score = p["raw_score"]
            att.percentage = p["score_pct"]
            att.rasch_score = p["t_score_75"]
            att.rasch_grade = p["grade_label"]
            att.save(update_fields=["score", "percentage", "rasch_score", "rasch_grade"])

            uni = sync_attempt_to_unified_result(att.pk)
            if uni is not None:
                uni.rasch_theta = p["theta"]
                uni.rasch_se = p["se"]
                uni.t_score_75 = p["t_score_75"]
                uni.grade_label = p["grade_label"]
                uni.calibration_mode = cal["calibration_mode"]
                uni.explanation_json = p["why_this_grade"]
                uni.updated_at = timezone.now()
                uni.save(
                    update_fields=[
                        "rasch_theta",
                        "rasch_se",
                        "t_score_75",
                        "grade_label",
                        "calibration_mode",
                        "explanation_json",
                        "updated_at",
                    ]
                )

        # Ensure broken choice lookups unused warning stays zero
        _ = Choice
        _ = UnifiedExamResult

        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=test.pk,
            action="exam_regrade",
            reason=f"Regraded {len(attempts)} attempts ({len(updated_keys)} keys updated)",
            details={
                "test_id": test.pk,
                "group_id": group_id,
                "updated_keys": updated_keys,
                "regraded_count": len(attempts),
                "calibration_mode": cal["calibration_mode"],
                "broken_key_count": len(cal["broken_key_items"]),
            },
        )

    return {
        "test_id": test.pk,
        "group_id": group_id,
        "regraded_count": len(attempts),
        "updated_keys": updated_keys,
        "calibration_mode": cal["calibration_mode"],
        "item_diagnostics": cal["item_diagnostics"],
        "broken_key_items": cal["broken_key_items"],
        "leaderboard": cal["persons"],
    }


def get_exam_diagnostics(
    test: Any,
    *,
    group_id: int | None = None,
    lang: str = "uz",
) -> dict[str, Any]:
    """Read-only Infit/Outfit/r_pb diagnostics + current answer keys for inline Superadmin editing."""
    from apps.tests.models import StudentAnswer, TestAttempt

    from .grading_ast import single_answer_matches

    questions = list(test.questions.prefetch_related("choices").order_by("position", "id"))
    letters = ("A", "B", "C", "D", "E")
    correct_choices_by_qid: dict[int, set[int]] = {}
    question_meta: list[dict[str, Any]] = []
    max_scores: list[int] = []
    item_labels: list[str] = []

    for idx_q, q in enumerate(questions):
        choices = sorted(q.choices.all(), key=lambda c: (getattr(c, "position", 0) or 0, c.pk))
        correct_ids = {c.pk for c in choices if c.is_correct}
        correct_choices_by_qid[q.pk] = correct_ids
        max_scores.append(max(1, int(round(float(q.points or 1)))))
        lbl = str(q.position or (idx_q + 1))
        item_labels.append(lbl)

        current_key = ""
        if choices:
            for c_idx, ch in enumerate(choices):
                if ch.is_correct:
                    current_key = letters[c_idx] if c_idx < len(letters) else str(ch.pk)
                    break
        else:
            current_key = str(getattr(q, "correct_text", "") or "")

        question_meta.append(
            {
                "question_id": q.pk,
                "position": q.position or (idx_q + 1),
                "label": lbl,
                "question_type": q.question_type,
                "text": str(q.text or "")[:180],
                "current_correct_answer": current_key,
                "has_choices": bool(choices),
                "choices": [
                    {
                        "id": ch.pk,
                        "letter": letters[c_idx] if c_idx < len(letters) else str(c_idx + 1),
                        "text": str(ch.text or "")[:120],
                        "is_correct": bool(ch.is_correct),
                    }
                    for c_idx, ch in enumerate(choices)
                ],
            }
        )

    att_qs = (
        TestAttempt.objects.filter(
            test=test,
            status__in=(
                TestAttempt.Status.COMPLETED,
                TestAttempt.Status.TIMEOUT,
                TestAttempt.Status.PENDING_GRADING,
            ),
            voided_at__isnull=True,
            is_preview=False,
        )
        .prefetch_related("answers", "answers__selected_choices")
        .order_by("id")
    )
    if group_id is not None:
        att_qs = att_qs.filter(classroom_group_id=group_id)
    attempts = list(att_qs)

    subject = str(getattr(test, "subject", "ona_tili") or "ona_tili")
    from apps.tests.scoring import parse_matching_matrix

    from .grading_ast import score_item_pcm

    matrix: list[list[int]] = []
    for att in attempts:
        ans_map: dict[int, StudentAnswer] = {a.question_id: a for a in att.answers.all()}
        row_scores: list[int] = []
        for idx_q, q in enumerate(questions):
            ans = ans_map.get(q.pk)
            m = max_scores[idx_q]
            earned = 0
            if ans is not None:
                expected_ids = correct_choices_by_qid.get(q.pk, set())
                picked = {c.pk for c in ans.selected_choices.all()}
                qtype_low = str(getattr(q, "question_type", "") or "").lower()
                if expected_ids and picked:
                    earned = m if picked == expected_ids else 0
                elif qtype_low == "matching_matrix" and q.correct_text:
                    earned, _, _ = score_item_pcm(
                        parse_matching_matrix(ans.text_answer or ""),
                        parse_matching_matrix(q.correct_text),
                        item_type="matching",
                        subject=subject,
                        max_points=m,
                    )
                elif qtype_low == "dual_open_calc" and q.correct_text and "|" in q.correct_text:
                    ka, kb = q.correct_text.split("|", 1)
                    sa, sb = (ans.text_answer or "").split("|", 1) if "|" in (ans.text_answer or "") else (ans.text_answer or "", "")
                    earned, _, _ = score_item_pcm(
                        {"a": sa.strip(), "b": sb.strip()},
                        {
                            "a": [x.strip() for x in ka.split(";") if x.strip()],
                            "b": [x.strip() for x in kb.split(";") if x.strip()],
                        },
                        item_type="dual_open",
                        subject=subject,
                        max_points=m,
                    )
                elif q.correct_text:
                    accepted = [x.strip() for x in q.correct_text.split(";") if x.strip()]
                    earned = m if single_answer_matches(ans.text_answer, accepted or [q.correct_text], subject=subject) else 0
                elif ans.is_correct:
                    earned = m
            row_scores.append(earned)
        matrix.append(row_scores)

    if matrix and questions:
        cal = calibrate_pcm_jmle(matrix, max_scores, item_labels=item_labels, lang=lang)
        diag_list = cal["item_diagnostics"]
        broken_list = cal["broken_key_items"]
        cal_mode = cal["calibration_mode"]
    else:
        diag_list = [
            {
                "item_index": idx_q,
                "label": meta["label"],
                "max_score": max_scores[idx_q],
                "difficulty_b": 0.0,
                "thresholds": [0.0],
                "infit_mnsq": 1.0,
                "outfit_mnsq": 1.0,
                "r_pb": 0.0,
                "broken_key_suspected": False,
                "diagnostic_reason": "",
            }
            for idx_q, meta in enumerate(question_meta)
        ]
        broken_list = []
        cal_mode = "anchored_preliminary"

    merged_items: list[dict[str, Any]] = []
    for idx_q, meta in enumerate(question_meta):
        diag = diag_list[idx_q] if idx_q < len(diag_list) else {}
        merged_items.append({**meta, **diag, "question_id": meta["question_id"]})

    for b in broken_list:
        idx_d = b.get("item_index")
        if isinstance(idx_d, int) and 0 <= idx_d < len(question_meta):
            b["question_id"] = question_meta[idx_d]["question_id"]

    return {
        "test_id": test.pk,
        "title": test.title,
        "subject": subject,
        "attempts_count": len(attempts),
        "calibration_mode": cal_mode,
        "item_diagnostics": merged_items,
        "broken_key_items": broken_list,
    }

