"""
apps/tests/rasch_engine.py

Legacy Experimental Dynamic Weighted Practice Scoring Engine (``EXPERIMENTAL_DYNAMIC_WEIGHTED``).

NOTE: This module implements heuristic online difficulty-weighted practice scoring,
NOT full 1PL JMLE Rasch estimation or official UZBMB/Milliy Sertifikat equivalence.
Genuine 1PL Rasch / PCM mathematics live in ``apps/tests/rasch_core.py``, and
governed calibration/scoring live in ``rash_calibration.py`` and ``rash_results.py``.

Calculates:
1. Laplace-smoothed correct probability:
   P_i = (C_i + 0.5) / (N + 1)
   where C_i = correct attempts, N = total attempts.
   Guarantees 0 < P_i < 1 without division by zero.

2. Item Difficulty Logit (beta_i):
   beta_i = ln((1 - P_i) / P_i)
   Positive when hard (few students correct), negative when easy (most students correct).

3. Dynamic Weight (W_i):
   W_i = clamp(B * exp(k * beta_i), min_weight, max_weight)
   where B = baseline points (default 2.0), k = sensitivity coefficient (default 0.40).

4. Practice Scoring:
   - raw_score: Count of correctly answered questions (e.g. 12 / 15).
   - rasch_score: Sum of W_i for all correctly answered questions.
   - max_rasch_score: Sum of W_i for all questions in the test.
   - rasch_percentage: (rasch_score / max_rasch_score) * 100.
   - rasch_grade: Legacy internal practice band label (NOT official BMB equivalence).
   - rasch_explanation: Feedback explaining which questions earned higher dynamic weights.
"""

from __future__ import annotations

import logging
import math
from decimal import Decimal
from typing import Any, Sequence

from django.db import transaction
from django.db.models import Count, Q

logger = logging.getLogger(__name__)


class RaschEngine:
    """Legacy Experimental Dynamic Weighted Practice Scoring Engine."""

    DEFAULT_BASELINE: float = 2.0
    DEFAULT_K: float = 0.40
    MIN_WEIGHT: float = 0.5
    MAX_WEIGHT: float = 10.0

    #: Minimum number of completed (non-preview) attempts required before
    #: full Rasch calibration is trusted. Below this, prior/default weighted
    #: scoring is used and labeled "Dastlabki hisob".
    RASCH_CALIBRATION_THRESHOLD: int = 25

    #: Label used when scoring falls back to prior/default weights.
    PRELIMINARY_LABEL: str = "Dastlabki hisob"

    @classmethod
    def calculate_probability(cls, correct_attempts: int, total_attempts: int) -> float:
        """
        Calculate probability with Laplace smoothing:
        P_i = (C_i + 0.5) / (N + 1)
        """
        c = max(0, int(correct_attempts))
        n = max(0, int(total_attempts))
        # Ensure c <= n for sanity if manual counters diverge
        c = min(c, n) if n > 0 else c
        return (c + 0.5) / (n + 1.0)

    @classmethod
    def calculate_logit(cls, p_i: float) -> float:
        """
        Calculate difficulty logit:
        beta_i = ln((1 - P_i) / P_i)
        """
        # Clamp p_i to prevent numerical extreme bounds
        p = max(1e-6, min(1.0 - 1e-6, float(p_i)))
        odds_ratio = (1.0 - p) / p
        return math.log(odds_ratio)

    @classmethod
    def calculate_dynamic_weight(
        cls,
        beta_i: float,
        baseline: float = DEFAULT_BASELINE,
        k: float = DEFAULT_K,
        min_weight: float = MIN_WEIGHT,
        max_weight: float = MAX_WEIGHT,
    ) -> float:
        """
        Calculate dynamic weight:
        W_i = clamp(B * exp(k * beta_i), min_weight, max_weight)
        """
        b = float(baseline) if baseline > 0 else cls.DEFAULT_BASELINE
        raw_weight = b * math.exp(float(k) * float(beta_i))
        clamped = max(float(min_weight), min(float(max_weight), raw_weight))
        return round(clamped, 2)

    @classmethod
    def count_completed_attempts(cls, test_id: int) -> int:
        """Total completed (non-preview) attempts for a test."""
        from apps.tests.models import TestAttempt

        return TestAttempt.objects.filter(
            test_id=test_id,
            is_preview=False,
            status__in=[
                TestAttempt.Status.COMPLETED,
                TestAttempt.Status.TIMEOUT,
            ],
        ).count()

    @classmethod
    def is_calibrated(cls, test_id: int) -> bool:
        """True when the test has enough completed attempts for full Rasch calibration."""
        return cls.count_completed_attempts(test_id) >= cls.RASCH_CALIBRATION_THRESHOLD

    @classmethod
    def _prior_weight(cls, q: Any) -> float:
        """Static/prior weight for a question (used below calibration threshold)."""
        return float(q.points) if q.points and q.points > 0 else cls.DEFAULT_BASELINE

    @classmethod
    def _calibrated_weight(cls, q: Any, logit_i: float) -> float:
        """Dynamic Rasch weight for a question (used at/above calibration threshold)."""
        baseline = float(q.points) if q.points and q.points > 0 else cls.DEFAULT_BASELINE
        return cls.calculate_dynamic_weight(logit_i, baseline=baseline)

    @classmethod
    def weight_for_question(cls, q: Any, *, use_prior: bool, logit_i: float = 0.0) -> float:
        """Return the weight to use for a question based on calibration mode."""
        if use_prior:
            return cls._prior_weight(q)
        return cls._calibrated_weight(q, logit_i)

    @classmethod
    def grade_from_percentage(cls, percentage: float | Decimal) -> str:
        """
        Map legacy dynamic-weighted practice percentage to an internal GRANDEC practice band:
        86%+ -> A+
        75%-85.99% -> A
        68%-74.99% -> B+
        60%-67.99% -> B
        53%-59.99% -> C+
        46%-52.99% -> C
        <46% -> Fail
        """
        pct = float(percentage)
        if pct >= 86.0:
            return "A+"
        if pct >= 75.0:
            return "A"
        if pct >= 68.0:
            return "B+"
        if pct >= 60.0:
            return "B"
        if pct >= 53.0:
            return "C+"
        if pct >= 46.0:
            return "C"
        return "Fail"

    @classmethod
    def generate_explanation(
        cls,
        correct_questions_with_weights: list[tuple[int, float, float]],
        total_questions: int,
        student_rasch_score: float,
        preliminary: bool = False,
    ) -> str:
        """
        Generate pedagogical explanation string:
        correct_questions_with_weights: list of (position, weight, logit)
        """
        # When below the calibration threshold, label clearly as preliminary.
        if preliminary:
            return (
                f"{cls.PRELIMINARY_LABEL}: ushbu test uchun hali yetarlicha "
                f"urinish (min {cls.RASCH_CALIBRATION_THRESHOLD} ta) jamlanmagan, "
                f"shuning uchun statik ball (har bir savolning noto‘g‘ri/to‘g‘ri balli) "
                f"foydalanilgan. Rasch kalibratsiya so‘ng yangilanadi."
            )

        # Filter questions that were significantly difficult (beta > 0 and weight >= 2.5)
        hard_correct = [
            (pos, w, logit)
            for pos, w, logit in correct_questions_with_weights
            if logit > 0.0 and w >= 2.5
        ]
        hard_correct.sort(key=lambda x: x[1], reverse=True)

        if hard_correct:
            top_hard = hard_correct[:3]
            details = [f"{pos}-savol ({round(w, 1)} ball)" for pos, w, _ in top_hard]
            if len(details) == 1:
                items_str = details[0]
            elif len(details) == 2:
                items_str = f"{details[0]} va {details[1]}"
            else:
                items_str = f"{details[0]}, {details[1]} va {details[2]}"

            return (
                f"Siz to'g'ri topgan {items_str} boshqa o'quvchilar uchun eng qiyin "
                f"bo'lgani sababli, ularga yuqori dinamik ball berildi."
            )

        return (
            "Savollar qiyinlik darajasi barcha o'quvchilarning umumiy natijalari asosida "
            "uzluksiz tahlil qilinib, shaxsiy dinamik ballingiz hisoblandi."
        )

    @classmethod
    @transaction.atomic
    def update_test_question_stats(cls, test_id: int) -> dict[str, Any]:
        """
        Recount and update dynamic weighted practice Question parameters for a given
        non-English Test based on completed, non-preview, non-voided StudentAnswers.
        """
        from apps.results.models import Result
        from apps.tests.models import Question, StudentAnswer, Test, TestAttempt
        from apps.tests.rash_architecture import is_english_assessment

        test = Test.objects.only("id", "subject", "exam_type").filter(pk=test_id).first()
        if test is None:
            return {"questions_updated": 0}
        if is_english_assessment(test):
            return {"questions_updated": 0, "skipped": True, "reason": "english_excluded"}

        questions = list(
            Question.objects.filter(test_id=test_id).order_by("position", "id")
        )
        if not questions:
            return {"questions_updated": 0}

        q_ids = [q.id for q in questions]
        voided_attempt_ids = set(
            Result.all_objects.filter(
                test_id=test_id,
                grading_status="voided",
                attempt_id__isnull=False,
            ).values_list("attempt_id", flat=True)
        )

        # Aggregate attempts per question from completed valid attempts
        ans_qs = StudentAnswer.objects.filter(
            question_id__in=q_ids,
            attempt__is_preview=False,
            attempt__voided_at__isnull=True,
            attempt__status__in=[
                TestAttempt.Status.COMPLETED,
                TestAttempt.Status.TIMEOUT,
            ],
        ).exclude(attempt__access_source="revision")
        if voided_attempt_ids:
            ans_qs = ans_qs.exclude(attempt_id__in=voided_attempt_ids)

        agg_rows = (
            ans_qs.values("question_id")
            .annotate(
                total=Count("id"),
                correct=Count("id", filter=Q(is_correct=True)),
            )
        )
        stats_by_qid = {r["question_id"]: (r["total"], r["correct"]) for r in agg_rows}
        is_cal = cls.is_calibrated(test_id)
        use_prior = not is_cal

        for q in questions:
            total_n, correct_c = stats_by_qid.get(q.id, (0, 0))
            p_i = cls.calculate_probability(correct_c, total_n)
            logit_i = cls.calculate_logit(p_i)

            # Below the calibration threshold use prior/static weights so
            # noisy Rasch logits (from too few attempts) don't distort scores.
            weight_i = (
                cls._prior_weight(q)
                if use_prior
                else cls._calibrated_weight(q, logit_i)
            )

            q.total_attempts = total_n
            q.correct_attempts = correct_c
            q.difficulty_logit = round(logit_i, 4)
            q.current_rasch_weight = weight_i

        Question.objects.bulk_update(
            questions,
            [
                "total_attempts",
                "correct_attempts",
                "difficulty_logit",
                "current_rasch_weight",
            ],
        )

        return {
            "questions_updated": len(questions),
            "questions": [
                {
                    "id": q.id,
                    "position": q.position,
                    "total_attempts": q.total_attempts,
                    "correct_attempts": q.correct_attempts,
                    "difficulty_logit": q.difficulty_logit,
                    "current_rasch_weight": q.current_rasch_weight,
                }
                for q in questions
            ],
            "calibration_mode": "preliminary" if not is_cal else "calibrated",
            "rasch_calibrated": is_cal,
        }

    @classmethod
    @transaction.atomic
    def recalculate_test_rasch(cls, test_id: int) -> dict[str, Any]:
        """
        Experimental dynamic weight update for a non-English legacy practice test:
        1. Recalculates question logits & dynamic weights from eligible responses.
        2. Preserves historical attempt results (immutable snapshots).
        """
        from apps.tests.models import Test
        from apps.tests.rasch_core import (
            SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED,
            SCORING_TIER_DYNAMIC_PRACTICE,
        )
        from apps.tests.rash_architecture import is_english_assessment

        test = Test.objects.get(id=test_id)
        if is_english_assessment(test):
            raise ValueError("English assessments are excluded from Rasch estimation.")
        stats_result = cls.update_test_question_stats(test_id)

        # Questions have been updated with new item difficulty parameters for future attempts.
        # Historical attempts retain their locked score snapshots to prevent retroactively
        # changing historical grades when other students submit.
        return {
            "status": "success",
            "test_id": test_id,
            "test_title": test.title,
            "questions_updated": stats_result["questions_updated"],
            # Historical attempts are immutable snapshots: never re-scored.
            "attempts_updated": 0,
            "calibration_mode": stats_result.get("calibration_mode"),
            "rasch_calibrated": stats_result.get("rasch_calibrated"),
            "scoring_state": SCORING_STATE_EXPERIMENTAL_DYNAMIC_WEIGHTED,
            "scoring_tier": SCORING_TIER_DYNAMIC_PRACTICE,
            "official_national_equivalence": False,
            "questions": stats_result.get("questions", []),
        }

    @classmethod
    @transaction.atomic(savepoint=False)
    def evaluate_attempt_rasch(
        cls,
        attempt: Any,
        all_questions: Sequence[Any],
        answers_by_qid: dict[int, Any],
    ) -> "RaschOutcome":
        """
        Evaluate Rasch metrics for an attempt currently being graded.

        Returns a :class:`RaschOutcome`; it still unpacks as the historical
        4-tuple ``(rasch_score, max_rasch_score, rasch_grade, rasch_explanation)``.
        ``rasch_grade`` is always a short code ("A+" … "Fail", or "" when no
        grade may be given) that fits the varchar(10) columns; whether it is an
        official or a practice result lives in ``mode`` (never in the code).

        Submission already owns the transaction. Counter failures must roll
        back the whole grade, so this method does not need a nested savepoint.
        Standalone callers still get an atomic transaction and the row locks.
        """
        from apps.tests.rash_architecture import is_english_assessment
        from apps.tests.models import Question
        from apps.tests.rash_policy import package_for

        test = getattr(attempt, "test", None)
        if test is not None and is_english_assessment(test) and not getattr(test, "enable_rash", False):
            return RaschOutcome(
                score=Decimal("0"),
                max_score=Decimal("0"),
                grade="",
                explanation="",
                mode="",
            )

        package = package_for(test)
        if package and package.is_released:
            return RaschOutcome(
                score=Decimal("0"), max_score=Decimal("0"), grade="",
                explanation="Kalibratsiya kutilmoqda. Xom to‘g‘ri javoblar alohida ko‘rsatiladi.", mode=MODE_UNCALIBRATED,
            )

        # Legacy practice uses the committed counters before this submission.
        questions_to_update: list[Any] = []
        correct_questions: list[tuple[int, float, float]] = []
        earned_rasch = 0.0
        max_rasch = 0.0
        update_counters = not (getattr(attempt, "is_preview", False) or getattr(attempt, "voided_at", None)
                               or getattr(attempt, "access_source", "") == "revision")
        if update_counters:
            # Lock in the same order for every attempt. A no-key lock is compatible with answer foreign keys.
            locked = {q.pk: q for q in Question.objects.select_for_update(no_key=True)
                      .filter(pk__in=[item.pk for item in all_questions]).order_by("pk")}
            all_questions = [locked[item.pk] for item in all_questions]

        for q in all_questions:
            student_ans = answers_by_qid.get(q.id)
            is_correct = bool(student_ans and student_ans.is_correct)

            frozen_total = q.total_attempts or 0
            frozen_correct = q.correct_attempts or 0
            p_i = cls.calculate_probability(frozen_correct, frozen_total)
            logit_i = float(q.difficulty_logit) if q.total_attempts else cls.calculate_logit(p_i)
            baseline = float(q.points) if q.points and q.points > 0 else cls.DEFAULT_BASELINE
            weight_i = (
                float(q.current_rasch_weight)
                if q.total_attempts and q.current_rasch_weight
                else cls.calculate_dynamic_weight(logit_i, baseline=baseline)
            )

            max_rasch += weight_i
            if is_correct:
                earned_rasch += weight_i
                correct_questions.append((q.position, weight_i, logit_i))

            if update_counters:
                new_total = frozen_total + 1
                new_correct = frozen_correct + (1 if is_correct else 0)
                new_p = cls.calculate_probability(new_correct, new_total)
                new_logit = cls.calculate_logit(new_p)
                new_weight = cls.calculate_dynamic_weight(new_logit, baseline=baseline)
                q.total_attempts = new_total
                q.correct_attempts = new_correct
                q.difficulty_logit = round(new_logit, 4)
                q.current_rasch_weight = new_weight
                questions_to_update.append(q)

        # Step 2: Persist counter updates for FUTURE attempts only.
        if questions_to_update:
            Question.objects.bulk_update(
                questions_to_update,
                [
                    "total_attempts",
                    "correct_attempts",
                    "difficulty_logit",
                    "current_rasch_weight",
                ],
            )

        earned_rasch = round(earned_rasch, 2)
        max_rasch = round(max_rasch, 2)
        pct = (
            round((earned_rasch / max_rasch) * 100.0, 2)
            if max_rasch > 0
            else 0.0
        )

        profile = getattr(test, "scoring_profile", None)
        is_verified = bool(profile and getattr(profile, "is_verified", False))

        # NEVER mark dynamic weighted practice as "official" just because profile.is_verified
        # or total_sample >= 30. Official Rasch grades require an approved 1PL RashCalibration.
        if is_verified:
            grade = ""
            mode = MODE_UNCALIBRATED
            exp_prefix = "Kalibratsiya talab qilinadi (tasdiqlangan 1PL kalibratsiya ma'lumotlari biriktirilmagan). "
        else:
            # Dynamic Weighted Practice mode (Practice only, clearly labeled via mode)
            grade = cls.grade_from_percentage(pct)
            mode = MODE_PRACTICE
            exp_prefix = (
                "Dinamik vaznli mashq bali (taxminiy/tajribaviy). "
                "Ushbu ball mashq maqsadida dinamik qiyinlik bo'yicha hisoblangan bo'lib, "
                "rasmiy davlat imtihoni (BMB) sertifikat bali hisoblanmaydi. "
            )

        # Infer calibration threshold from the already-loaded question attempt
        # counters so submission avoids an extra SELECT COUNT(*) query.
        max_q_attempts = max(
            (int(getattr(q, "total_attempts", 0) or 0) for q in all_questions),
            default=0,
        )
        is_preliminary = max_q_attempts < cls.RASCH_CALIBRATION_THRESHOLD

        explanation = exp_prefix + cls.generate_explanation(
            correct_questions, len(all_questions), earned_rasch,
            preliminary=is_preliminary,
        )

        return RaschOutcome(
            score=Decimal(str(earned_rasch)),
            max_score=Decimal(str(max_rasch)),
            grade=grade,
            explanation=explanation,
            mode=mode,
        )


# ---------------------------------------------------------------------------
# Grade code / mode / label (kept apart; the DB columns hold codes only)
# ---------------------------------------------------------------------------
MODE_OFFICIAL = "official"
MODE_PRACTICE = "practice"
MODE_UNCALIBRATED = "uncalibrated"
RASCH_MODES = (MODE_OFFICIAL, MODE_PRACTICE, MODE_UNCALIBRATED)

_LABELS = {
    MODE_PRACTICE: "{grade} (Mashq)",
    MODE_UNCALIBRATED: "Kalibratsiya talab qilinadi",
}


def rasch_grade_label(grade: str, mode: str) -> str:
    """Human-readable label; historical rows (mode "") show their stored grade as-is."""
    if mode == MODE_UNCALIBRATED:
        return _LABELS[MODE_UNCALIBRATED]
    if not grade:
        return ""
    if mode == MODE_PRACTICE:
        return _LABELS[MODE_PRACTICE].format(grade=grade)
    return grade


class RaschOutcome(tuple):
    """(score, max_score, grade, explanation) with ``mode`` and ``label`` attached."""

    def __new__(cls, *, score, max_score, grade: str, explanation: str, mode: str):
        obj = super().__new__(cls, (score, max_score, grade, explanation))
        obj.mode = mode
        return obj

    score = property(lambda self: self[0])
    max_score = property(lambda self: self[1])
    grade = property(lambda self: self[2])
    explanation = property(lambda self: self[3])

    @property
    def label(self) -> str:
        return rasch_grade_label(self.grade, self.mode)
