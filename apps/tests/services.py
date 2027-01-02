"""
Tests services — core business logic for test-taking lifecycle.

OPTIMIZATIONS (Phase 7):
    1. Proper logging throughout (logger.error, logger.warning, logger.info).
    2. Double-submit protection: SubmitAttemptService uses select_for_update()
       to prevent race conditions from concurrent submit requests.
    3. Timeout check uses DB-level comparison to avoid clock skew.
    4. All queries use select_related/prefetch_related where possible.
    5. Consistent error messages with structured logging.

Single Responsibility: each method handles ONE business operation.

Lifecycle:
    1. StartAttemptService   — create attempt, enforce max_attempts
    2. SaveAnswerService     — auto-save individual answers (M2M choices)
    3. SubmitAttemptService  — grade answers, compute score, create Result
    4. TimerService          — timeout enforcement (called by Celery beat or submit)
"""

from __future__ import annotations

import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.utils import timezone
import sys
from apps.tests import score_converter

sys.modules["apps.tests.services.score_converter"] = score_converter

from apps.results.models import Result
from apps.tests.models import (
    AttemptSectionProgress,
    Choice,
    ExamWrittenBridge,
    GapBlank,
    GapResponse,
    MatchingOption,
    MatchingPrompt,
    MatchingResponse,
    Question,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.scoring import (
    aggregate as _aggregate_scores,
)
from apps.tests.scoring import (
    grade_gap_fill as _grade_gap_fill,
)
from apps.tests.scoring import (
    answers_match as _answers_match,
    evaluate_text_answer as _evaluate_text_answer,
    grade_matching as _grade_matching,
    written_earned as _written_earned,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes for structured return values
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AttemptResult:
    """Immutable data object returned after attempt submission."""

    attempt_id: int
    total_questions: int
    correct_answers: int
    wrong_answers: int
    unanswered: int
    score: Decimal
    max_score: Decimal
    percentage: Decimal
    is_passed: bool
    time_taken_seconds: int
    # Milliy Sertifikat extension (defaults keep legacy callers working).
    grading_status: str = "graded"
    objective_score: Decimal = Decimal("0")
    writing_score: Decimal = Decimal("0")
    pending_written_count: int = 0
    certificate_status: str = ""
    rasch_score: Decimal = Decimal("0")
    max_rasch_score: Decimal = Decimal("0")
    rasch_grade: str = ""
    rasch_mode: str = ""
    rasch_explanation: str = ""


@dataclass(frozen=True)
class QuestionResult:
    """Per-question grading result."""

    question_id: int
    is_correct: bool
    earned_points: Decimal
    max_points: Decimal
    correct_choice_ids: list[int]
    selected_choice_ids: list[int]


class TestPinRequiredError(ValueError):
    """PIN-kod talab qilinganda tashlanadigan xatolik."""
    pass


class TestInvalidPinError(ValueError):
    """Noto'g'ri PIN-kod kiritilganda tashlanadigan xatolik."""
    pass


class TestPinLockedError(ValueError):
    """Too many wrong PIN guesses: the caller must wait before trying again."""

    retry_after = 0


#: A 4-digit PIN has only 10 000 values, so guessing must be rate-limited per account.
PIN_MAX_FAILURES_PER_TEST = 5
PIN_MAX_FAILURES_PER_USER = 20
PIN_LOCK_SECONDS = 15 * 60


def _pin_counter_keys(student_id: int, test_id: int) -> tuple[str, str]:
    return f"testpin:fail:{student_id}:{test_id}", f"testpin:fail:user:{student_id}"


def _pin_is_locked(student_id: int, test_id: int) -> bool:
    from django.core.cache import cache

    per_test, per_user = _pin_counter_keys(student_id, test_id)
    return (
        int(cache.get(per_test, 0) or 0) >= PIN_MAX_FAILURES_PER_TEST
        or int(cache.get(per_user, 0) or 0) >= PIN_MAX_FAILURES_PER_USER
    )


def _pin_register_failure(student_id: int, test_id: int) -> None:
    """Count a wrong guess. The cache is not transactional, so the count survives the rollback."""
    from django.core.cache import cache

    for key in _pin_counter_keys(student_id, test_id):
        cache.add(key, 0, PIN_LOCK_SECONDS)
        try:
            cache.incr(key)
        except ValueError:  # expired between add() and incr()
            cache.set(key, 1, PIN_LOCK_SECONDS)


def _pin_clear(student_id: int, test_id: int) -> None:
    from django.core.cache import cache

    cache.delete(_pin_counter_keys(student_id, test_id)[0])


class TestAccessDeniedError(ValueError):
    """Foydalanuvchiga testga kirish huquqi berilmaganida tashlanadigan xatolik."""

    def __init__(self, message: str = "", *, reason_code: str = "ACCESS_DENIED") -> None:
        super().__init__(message)
        self.reason_code = reason_code


class UnsupportedQuestionTypeError(ValueError):
    """The channel cannot render every question in this test."""


class StaleRevisionError(ValueError):
    """Raised when a client submits an answer with a lower revision than stored."""

    def __init__(self, message: str, *, server_revision: int = 0) -> None:
        super().__init__(message)
        self.code = "STALE_REVISION"
        self.server_revision = server_revision


class SessionLockConflictError(ValueError):
    """Raised when a stale tab/device attempts to write after session takeover."""

    def __init__(self, message: str, *, server_revision: int = 0) -> None:
        super().__init__(message)
        self.code = "SESSION_TAKEN_OVER"
        self.server_revision = server_revision


class AttemptExpiredError(ValueError):
    """Raised when server-authoritative timer or scheduled exam deadline has elapsed."""

    def __init__(
        self,
        message: str = "Vaqt tugadi! Test avtomatik yakunlandi.",
        *,
        deadline_reason: str = "timer_expired",
        attempt_status: str = "timeout",
    ) -> None:
        super().__init__(message)
        self.deadline_reason = deadline_reason or "timer_expired"
        self.code = (
            "DEADLINE_EXCEEDED"
            if self.deadline_reason == "scheduled_deadline_passed"
            else "ATTEMPT_EXPIRED"
        )
        self.attempt_status = attempt_status


class AttemptClosedError(ValueError):
    """Raised when mutating or re-submitting an attempt that is no longer IN_PROGRESS."""

    def __init__(
        self,
        message: str = "Bu attempt allaqachon yakunlangan. Javob o'zgartirib bo'lmaydi.",
        *,
        attempt_status: str = "",
    ) -> None:
        super().__init__(message)
        self.code = "ATTEMPT_CLOSED"
        self.attempt_status = attempt_status


class SectionExpiredError(ValueError):
    """Raised when a timed exam section has expired on the server."""

    def __init__(
        self,
        message: str = "Bo'lim vaqti tugadi! Bu bo'limga javob yozib bo'lmaydi.",
    ) -> None:
        super().__init__(message)
        self.code = "SECTION_EXPIRED"


def award_attempt_completion_xp(
    user: Any,
    attempt_id: int,
    result: Any,
) -> dict[str, Any] | None:
    """Idempotently award test-completion XP and streak info (at most once per attempt)."""
    try:
        from apps.accounts.gamification import award_educational_xp, get_user_streak_info
        from apps.accounts.models import EducationalXPEvent
        from apps.tests.xp_rules import award_test_xp

        attempt_row = TestAttempt.objects.filter(pk=attempt_id).first()
        if (
            attempt_row is None
            or attempt_row.is_preview
            or getattr(attempt_row, "trial_part_id", None)
            or getattr(attempt_row, "voided_at", None) is not None
            or attempt_row.status
            not in (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT)
            or getattr(result, "grading_status", "graded") != "graded"
        ):
            return None

        ref_id = f"attempt_{attempt_id}"
        if EducationalXPEvent.objects.filter(
            user=user,
            event_type="test_completed",
            reference_id=ref_id,
        ).exists():
            streak_result = get_user_streak_info(user)
            streak_result["already_awarded"] = True
            streak_result["xp_earned"] = 0
            return streak_result

        xp = award_test_xp(user, result, attempt_row)
        if xp <= 0:
            return None

        _event, is_new = award_educational_xp(
            user,
            event_type="test_completed",
            reference_id=ref_id,
            xp_amount=xp,
            metadata={
                "test_id": attempt_row.test_id,
                "score": str(getattr(result, "score", 0)),
            },
        )
        streak_result = get_user_streak_info(user)
        streak_result["already_awarded"] = not is_new
        streak_result["xp_earned"] = xp if is_new else 0
        return streak_result
    except Exception as exc:
        logger.warning("Attempt XP award notice for attempt=%s: %s", attempt_id, exc)
        return None


class TakeoverSessionService:
    """Atomically transfers active attempt ownership to a fresh session token."""

    @staticmethod
    def execute(
        attempt_id: int,
        student: Any,
        *,
        channel: str = "",
    ) -> dict[str, Any]:
        payload, expired_reason = TakeoverSessionService._execute_atomic(
            attempt_id=attempt_id,
            student=student,
            channel=channel,
        )
        if expired_reason:
            raise AttemptExpiredError(
                "Vaqt tugadi! Test avtomatik yakunlandi.",
                deadline_reason=expired_reason,
                attempt_status=TestAttempt.Status.TIMEOUT,
            )
        return payload

    @staticmethod
    @transaction.atomic
    def _execute_atomic(
        attempt_id: int,
        student: Any,
        *,
        channel: str = "",
    ) -> tuple[dict[str, Any], str]:
        try:
            attempt = (
                TestAttempt.objects.select_related("test")
                .select_for_update(of=("self",))
                .get(id=attempt_id, student=student)
            )
        except TestAttempt.DoesNotExist:
            raise ValueError("Attempt topilmadi.")

        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            raise AttemptClosedError(
                "Yakunlangan urinish sessiyasini almashtirib bo'lmaydi.",
                attempt_status=attempt.status,
            )

        if attempt.is_time_expired:
            reason = attempt.expiry_reason or "timer_expired"
            SubmitAttemptService._timeout_attempt(attempt)
            return {}, reason

        now = timezone.now()
        new_token = uuid.uuid4().hex
        state = dict(attempt.media_state or {})
        clean_channel = str(channel or "").strip().lower()[:32]
        if clean_channel:
            state["active_channel"] = clean_channel
        state["takeover_count"] = int(state.get("takeover_count") or 0) + 1
        state["last_takeover_at"] = now.isoformat()
        state["last_heartbeat_at"] = now.isoformat()

        attempt.session_token = new_token
        attempt.media_state = state
        attempt.save(update_fields=["session_token", "media_state"])

        confirmed_qids = list(
            StudentAnswer.objects.filter(attempt=attempt)
            .order_by("question_id")
            .values_list("question_id", flat=True)
        )
        deadline = attempt.deadline
        return (
            {
                "attempt_id": attempt.id,
                "status": attempt.status,
                "session_token": new_token,
                "previous_token_invalidated": True,
                "last_revision": int(attempt.last_revision or 0),
                "confirmed_question_ids": confirmed_qids,
                "confirmed_answers_count": len(confirmed_qids),
                "channel": state.get("active_channel", ""),
                "takeover_count": state["takeover_count"],
                "remaining_seconds": attempt.remaining_seconds,
                "deadline": deadline.isoformat() if deadline else None,
                "server_time": now.isoformat(),
            },
            "",
        )


class AttemptHeartbeatService:
    """Server-authoritative heartbeat for clock sync, deadline expiry, and session lease check."""

    @staticmethod
    @transaction.atomic
    def execute(
        attempt_id: int,
        student: Any,
        *,
        session_token: str | None = None,
        channel: str = "",
    ) -> dict[str, Any]:
        try:
            attempt = (
                TestAttempt.objects.select_related("test")
                .select_for_update(of=("self",))
                .get(id=attempt_id, student=student)
            )
        except TestAttempt.DoesNotExist:
            raise ValueError("Attempt topilmadi.")

        now = timezone.now()
        clean_token = (session_token or "").strip()
        if (
            attempt.status == TestAttempt.Status.IN_PROGRESS
            and clean_token
            and attempt.session_token
            and clean_token != attempt.session_token
        ):
            raise SessionLockConflictError(
                "Boshqa oyna yoki qurilma ushbu urinish sessiyasini boshqaruvga oldi.",
                server_revision=int(attempt.last_revision or 0),
            )

        deadline_reason = ""
        time_expired = False
        if attempt.status == TestAttempt.Status.IN_PROGRESS:
            if attempt.is_time_expired:
                deadline_reason = attempt.expiry_reason or "timer_expired"
                time_expired = True
                SubmitAttemptService._timeout_attempt(attempt)
                attempt.refresh_from_db()
            else:
                state = dict(attempt.media_state or {})
                state["last_heartbeat_at"] = now.isoformat()
                clean_channel = str(channel or "").strip().lower()[:32]
                if clean_channel:
                    state["active_channel"] = clean_channel
                attempt.media_state = state
                attempt.save(update_fields=["media_state"])
        elif attempt.status == TestAttempt.Status.TIMEOUT:
            time_expired = True
            deadline_reason = attempt.expiry_reason or "timer_expired"

        confirmed_qids = list(
            StudentAnswer.objects.filter(attempt=attempt)
            .order_by("question_id")
            .values_list("question_id", flat=True)
        )
        deadline = attempt.deadline
        return {
            "attempt_id": attempt.id,
            "status": attempt.status,
            "session_valid": True,
            "last_revision": int(attempt.last_revision or 0),
            "remaining_seconds": (
                0 if attempt.status != TestAttempt.Status.IN_PROGRESS else attempt.remaining_seconds
            ),
            "deadline": deadline.isoformat() if deadline else None,
            "time_expired": time_expired,
            "deadline_exceeded": deadline_reason == "scheduled_deadline_passed",
            "deadline_reason": deadline_reason,
            "confirmed_question_ids": confirmed_qids,
            "confirmed_answers_count": len(confirmed_qids),
            "server_time": now.isoformat(),
        }



# ---------------------------------------------------------------------------
# 1. StartAttemptService
# ---------------------------------------------------------------------------
class StartAttemptService:
    """
    Testni boshlash — yangi TestAttempt yaratish.

    Business rules:
        - Test faol (is_active) bo'lishi kerak.
        - Student roli bo'lishi kerak.
        - Agar max_attempts > 0 bo'lsa, necha marta urinishganini tekshirish.
        - Agar allaqachon IN_PROGRESS attempt bo'lsa, yangisini yaratmaslik.
        - shuffle_questions=True bo'lsa, savollar tartibini aralashtirish.
    """

    @staticmethod
    @transaction.atomic
    def execute(
        test_id: int,
        student: Any,
        mode: str = "strict",
        pin: str = "",
        trial: bool = False,
        *,
        supported_question_types: tuple[str, ...] | None = None,
    ) -> TestAttempt:
        """Yangi attempt yaratish.

        ``trial=True`` opens only the free trial part (apps.tests.trial):
        once per test, as a preview, bypassing the PRO-only lock.
        """
        from django.contrib.auth import get_user_model

        from apps.accounts.access import is_platform_admin

        # Serialize same-student starts before reading attempts or allowance.
        student = get_user_model().objects.select_for_update().get(pk=student.pk)

        # -- Test mavjudligini tekshirish ---------------------------------
        try:
            test = Test.objects.select_related("rash_package").get(id=test_id, is_active=True)
        except Test.DoesNotExist:
            logger.warning(
                "Start attempt failed: test=%d not found or inactive", test_id
            )
            raise ValueError("Test topilmadi yoki faol emas.")

        from apps.tests.rash_architecture import UzbekRashModeError, enforce_uzbek_attempt_mode, is_english_assessment

        try:
            enforce_uzbek_attempt_mode(test)
        except UzbekRashModeError as exc:
            raise TestAccessDeniedError(str(exc)) from exc

        is_admin = (
            is_platform_admin(student)
            or getattr(student, "is_superuser", False)
            or getattr(student, "role", "") in ["admin", "center_admin"]
        )
        is_teacher = getattr(student, "role", "") == "teacher"
        is_admin_or_teacher = is_admin or is_teacher

        # -- Role tekshirish -----------------------------------------------
        if not is_admin_or_teacher and getattr(student, "role", "") != "student":
            logger.warning(
                "Start attempt denied: user=%d role=%s (not student)",
                student.id,
                getattr(student, "role", "unknown"),
            )
            raise ValueError("Faqat o'quvchilar test topshira oladi.")

        # -- PIN tekshirish (ixtiyoriy 4 xonali PIN yoki access_type == 'PIN') --------
        access_pin = getattr(test, "access_pin", None)
        has_pin = bool(access_pin and str(access_pin).strip())
        access_type = getattr(test, "access_type", None) or Test.AccessType.PUBLIC

        if has_pin or access_type == "PIN":
            provided_pin = str(pin or "").strip()
            if not provided_pin:
                raise TestPinRequiredError("Ushbu test uchun PIN-kod talab etiladi.")
            if not is_admin_or_teacher:
                if _pin_is_locked(student.id, test.id):
                    err = TestPinLockedError(
                        "PIN-kod ko'p marta noto'g'ri kiritildi. Birozdan so'ng qayta urinib ko'ring."
                    )
                    err.retry_after = PIN_LOCK_SECONDS
                    raise err
            if has_pin and not hmac.compare_digest(
                provided_pin.encode("utf-8"), str(access_pin).strip().encode("utf-8")
            ):
                if not is_admin_or_teacher:
                    _pin_register_failure(student.id, test.id)
                raise TestInvalidPinError("Kiritilgan PIN-kod noto'g'ri.")
            if has_pin and not is_admin_or_teacher:
                _pin_clear(student.id, test.id)

        trial_part = None
        if trial:
            if test.exam_type == Test.ExamType.NATIONAL_CERT and hasattr(test, "rash_package"):
                raise TestAccessDeniedError("Bu imtihonda sinov qismi mavjud emas.")
            from apps.tests.trial import trial_part_for, trial_used

            trial_part = trial_part_for(test)
            if trial_part is None:
                raise TestAccessDeniedError("Bu testda bepul sinov qismi yo'q.")
            if trial_used(student, test):
                raise TestAccessDeniedError("Bu test bo'yicha bepul sinovdan foydalangansiz.")

        # -- Resume first: an existing in-progress attempt is returned as-is.
        #    Resuming never consumes quota and is never blocked by it (the
        #    attempt was authorised when it started; a refresh must not paywall it).
        active_attempt = TestAttempt.objects.select_for_update().filter(
            test=test,
            student=student,
            status=TestAttempt.Status.IN_PROGRESS,
        ).first()

        if active_attempt and bool(active_attempt.trial_part_id) != bool(trial_part):
            raise ValueError(
                "Sizda bu test bo'yicha davom etayotgan boshqa urinish bor. "
                "Avval uni yakunlang."
            )
        if active_attempt:
            if active_attempt.is_time_expired:
                SubmitAttemptService.execute(attempt_id=active_attempt.pk, student=student)
                active_attempt.refresh_from_db()
                return active_attempt
            StartAttemptService._check_question_types(test, supported_question_types)
            if not active_attempt.session_token:
                active_attempt.session_token = uuid.uuid4().hex
                active_attempt.save(update_fields=["session_token"])
            logger.info(
                "Returning active in-progress attempt=%d for student=%d",
                active_attempt.id,
                student.id,
            )
            return active_attempt

        # -- Umumrespublika Jonli Mock vaqt oynasi nazorati -----------------
        from apps.tests.national_mock import (
            assert_test_not_locked_by_national_mock,
            start_national_mock_attempt,
        )

        live_mock_event = assert_test_not_locked_by_national_mock(student, test)
        if live_mock_event is not None:
            mock_payload = start_national_mock_attempt(user=student, event_id=live_mock_event.pk)
            return TestAttempt.objects.get(pk=mock_payload["attempt_id"])

        # -- Ruxsat turi va kirish huquqini tekshirish (Unified Access Policy 6.0) --
        from apps.tests.access_policy import resolve_test_access
        decision = resolve_test_access(student, test, action="start")
        if not decision.allowed:
            trial_eligible_denials = {"DENIED_QUOTA_EXCEEDED", "DENIED_SUBSCRIPTION_REQUIRED"}
            if not trial_part or decision.reason_code not in trial_eligible_denials:
                if decision.reason_code == "DENIED_QUOTA_EXCEEDED":
                    from apps.payments.entitlements import QuotaDenied

                    raise QuotaDenied("limit_exceeded", decision.reason, remaining=decision.quota)
                raise TestAccessDeniedError(decision.reason, reason_code=decision.reason_code)

        StartAttemptService._check_question_types(test, supported_question_types)

        # -- Max attempts tekshirish ---------------------------------------
        if test.max_attempts > 0 and not is_admin_or_teacher and not trial_part:
            completed_count = TestAttempt.objects.filter(
                test=test,
                student=student,
                status__in=[
                    TestAttempt.Status.COMPLETED,
                    TestAttempt.Status.TIMEOUT,
                ],
            ).count()

            if completed_count >= test.max_attempts:
                logger.warning(
                    "Max attempts exceeded: test=%d, student=%d, count=%d/%d",
                    test.id,
                    student.id,
                    completed_count,
                    test.max_attempts,
                )
                raise ValueError(
                    f"Test uchun maksimal urinishlar soni ({test.max_attempts}) "
                    f"tugadi. Siz {completed_count} marta topshirdingiz."
                )

        # -- Tijoriy test kvotasi: classroom assignments never consume it; the
        #    reservation happens last (inside this transaction) so a refused
        #    start never costs a unit, and the key is deterministic per new
        #    attempt so a double click cannot charge twice.
        if decision.consumes_quota and not trial and not is_admin_or_teacher:
            from apps.payments.entitlements import enforce_test_quota

            started_before = TestAttempt.objects.filter(test=test, student=student).count()
            enforce_test_quota(
                student,
                idempotency_key=f"start-{test.id}-{student.id}-{started_before + 1}",
                source=decision.access_source,
            )

        # -- Attempt yaratish ----------------------------------------------
        # DB conditional-unique is the authority against concurrent starts;
        # translate IntegrityError into the friendly active-attempt error.
        from django.db import IntegrityError

        from apps.tests.rash_policy import package_for, scoring_policy_snapshot

        package = package_for(test)
        media_state = {}
        if package and not is_english_assessment(test):
            media_state["rash_scoring_policy"] = scoring_policy_snapshot(package)
        try:
            from apps.exam_ecosystem.time_control import compute_attempt_deadline

            selected_mode = mode if mode in ["strict", "practice"] else "strict"
            now_ts = timezone.now()
            att_untimed = not bool(test.has_time_limit)
            att_deadline = compute_attempt_deadline(
                now_ts,
                test.time_limit_minutes if test.has_time_limit else None,
                available_until=test.available_until,
                is_untimed=att_untimed,
            )
            attempt = TestAttempt.objects.create(
                test=test,
                student=student,
                status=TestAttempt.Status.IN_PROGRESS,
                mode=selected_mode,
                study_mode=selected_mode,
                session_token=uuid.uuid4().hex,
                shuffle_seed=secrets.randbelow(2_147_483_646) + 1,
                media_state=media_state,
                content_version=getattr(test, "content_version", 1) or 1,
                deadline_at=att_deadline,
                is_untimed=att_untimed,
                # Teachers/admins only preview: kept out of stats and ratings;
                # a free trial of one part is never a real result either.
                is_preview=is_admin_or_teacher or trial_part is not None,
                trial_part=trial_part,
                access_source=decision.access_source,
                is_classroom_entitlement=decision.is_classroom_entitlement,
                classroom_group=decision.group,
                classroom_assignment=decision.assignment,
            )
        except IntegrityError:
            active = TestAttempt.objects.filter(
                test=test,
                student=student,
                status=TestAttempt.Status.IN_PROGRESS,
            ).first()
            if active and not getattr(active, "is_expired", False):
                logger.info(
                    "Returning concurrent in-progress attempt=%d for student=%d",
                    active.id,
                    student.id,
                )
                return active
            raise ValueError(
                "Sizda allaqachon davom etayotgan attempt bor. "
                "Avval uni tugating yoki timeout bo'lishini kuting."
            )

        # -- Bo'lim taymerlari (faqat mustaqil vaqtli bo'limlar uchun) -------
        try:
            timed_sections = test.sections.filter(duration_minutes__gt=0)
            if trial_part is None and timed_sections.exists():
                AttemptSectionProgress.objects.bulk_create(
                    [
                        AttemptSectionProgress(attempt=attempt, section=section)
                        for section in timed_sections
                    ],
                    ignore_conflicts=True,
                )
        except Exception as exc:
            logger.warning("Could not initialize section timers: %s", exc)

        logger.info(
            "Attempt started: id=%d, test=%d, student=%d",
            attempt.id,
            test.id,
            student.id,
        )
        return attempt

    @staticmethod
    def _check_question_types(test: Test, supported: tuple[str, ...] | None) -> None:
        if supported is not None and test.questions.exclude(question_type__in=supported).exists():
            raise UnsupportedQuestionTypeError(
                "Bu testda ushbu kanalda ishlamaydigan savollar bor. Brauzerda davom eting."
            )


def get_drill_question_ids(attempt: TestAttempt | None) -> list[int] | None:
    """Return ordered question IDs for a topic_drill attempt if stored in media_state."""
    if attempt is None:
        return None
    if (
        getattr(attempt, "study_mode", "") != "topic_drill"
        and getattr(attempt, "access_source", "") != "topic_drill"
    ):
        return None
    ms = getattr(attempt, "media_state", None)
    if not isinstance(ms, dict):
        return None
    raw_ids = ms.get("question_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        return None
    clean: list[int] = []
    for item in raw_ids:
        try:
            clean.append(int(item))
        except (TypeError, ValueError):
            continue
    return clean or None


def is_instant_practice_eligible(attempt: TestAttempt | None) -> bool:
    """Strict server-side gate for Instant Practice Feedback (Check Answer + Explanation).

    NEVER allowed on timed Milliy Sertifikat / BMB / IELTS / CEFR exams or Live PIN sessions.
    """
    if attempt is None:
        return False
    test = getattr(attempt, "test", None)
    if test is None:
        return False

    # Block Live PIN sessions unconditionally (all key variants)
    if getattr(attempt, "access_source", "") in ("pin_live", "live_pin"):
        return False
    ms = getattr(attempt, "media_state", None)
    if isinstance(ms, dict) and (
        ms.get("live_pin_session_id")
        or ms.get("live_session_id")
        or ms.get("pin_code")
        or ms.get("source_mode") in ("pin_live", "live_pin")
    ):
        return False
    from apps.exam_ecosystem.models import LivePinParticipant

    if attempt.pk and LivePinParticipant.objects.filter(attempt_id=attempt.pk).exists():
        return False

    # Adaptive topic drills are always untimed practice
    if (
        getattr(attempt, "study_mode", "") == "topic_drill"
        or getattr(attempt, "access_source", "") == "topic_drill"
    ):
        return True

    # Block strict anti-cheat, STRICT exam mode, or timed formal exams unconditionally
    if getattr(attempt, "mode", "") == TestAttempt.Mode.STRICT:
        return False
    if getattr(test, "is_strict_mode", False) or getattr(test, "strict_anti_cheat", False):
        return False
    if getattr(test, "exam_type", "") in (
        Test.ExamType.NATIONAL_CERT,
        Test.ExamType.CEFR_MULTILEVEL,
        Test.ExamType.IELTS_ACADEMIC,
        Test.ExamType.IELTS_GENERAL,
    ):
        return False

    # Dedicated topic_practice / topic_test packs allow instant practice when untimed or practice mode
    is_topic_pack = (
        getattr(test, "exam_type", "") == Test.ExamType.TOPIC_PRACTICE
        or getattr(test, "assessment_category", "") == Test.AssessmentCategory.TOPIC_TEST
    )
    if is_topic_pack:
        if getattr(test, "time_limit_minutes", 0) and not getattr(attempt, "is_untimed", False):
            return getattr(attempt, "mode", "") == TestAttempt.Mode.PRACTICE
        return True

    return False


# ---------------------------------------------------------------------------
# 2. SaveAnswerService
# ---------------------------------------------------------------------------


class SaveAnswerService:
    """
    Javobni auto-save qilish (har bir javob yozilganda).

    Business rules:
        - Attempt IN_PROGRESS holatda bo'lishi kerak (yakunlangan yoki
          PENDING_GRADING attemptga yozish taqiqlanadi).
        - Vaqt tugamagan bo'lishi kerak (test + bo'lim vaqti).
        - Savol shu testga tegishli bo'lishi kerak.
        - Single choice: bitta variant tanlash shart.
        - Multiple choice: kamida bitta variant tanlash kerak.
        - GAP_FILL: faqat belgilangan bo'shliq pozitsiyalari saqlanadi.
        - MATCHING: prompt/option ID lar shu savolga tegishli bo'lishi shart.
        - WRITTEN: matn qoralamasi saqlanadi, baholanmaydi.
        - Oldingi javob bo'lsa, yangilash (upsert — duplicate row yo'q).
    """

    _CLEARED = object()
    _SECTION_EXPIRED = object()
    _EXPIRED_TIMER = object()
    _EXPIRED_SCHEDULED = object()

    @staticmethod
    def build_confirmation_payload(
        answer: StudentAnswer | None,
        *,
        attempt: TestAttempt | None = None,
        question_id: int | None = None,
    ) -> dict[str, Any]:
        """Build explicit server-confirmed acknowledgement for offline/online clients."""
        now_iso = timezone.now().isoformat()
        att = attempt or (getattr(answer, "attempt", None) if answer is not None else None)
        qid = (
            getattr(answer, "question_id", None)
            if answer is not None
            else question_id
        )
        saved_choices = (
            list(answer.selected_choices.values_list("id", flat=True))
            if answer is not None and hasattr(answer, "selected_choices")
            else []
        )
        saved_gaps = (
            sorted(answer.gap_responses.values_list("blank_position", flat=True))
            if answer is not None and hasattr(answer, "gap_responses")
            else []
        )
        matching_prompt_ids = (
            sorted(answer.matching_responses.values_list("prompt_id", flat=True))
            if answer is not None and hasattr(answer, "matching_responses")
            else []
        )
        confirmed_blank_keys = [f"{qid}:{pos}" for pos in saved_gaps] if qid is not None else []
        confirmed_keys: list[str] = []
        if qid is not None:
            confirmed_keys.append(f"q:{qid}")
            confirmed_keys.extend(f"q:{qid}:blank:{pos}" for pos in saved_gaps)
            confirmed_keys.extend(f"q:{qid}:match:{pid}" for pid in matching_prompt_ids)
        deadline = att.deadline if att is not None else None
        return {
            "confirmed": True,
            "acknowledged_at": now_iso,
            "server_time": now_iso,
            "question_id": qid,
            "saved_choices": saved_choices,
            "saved_gap_positions": saved_gaps,
            "confirmed_blank_keys": confirmed_blank_keys,
            "confirmed_matching_prompt_ids": matching_prompt_ids,
            "saved_matching_count": len(matching_prompt_ids),
            "text_answer_saved": bool(getattr(answer, "text_answer", "") if answer is not None else False),
            "written_word_count": (getattr(answer, "written_word_count", 0) or 0) if answer is not None else 0,
            "confirmed_keys": confirmed_keys,
            "revision": (getattr(answer, "revision", 0) or 0) if answer is not None else 0,
            "attempt_last_revision": int(att.last_revision or 0) if att is not None else 0,
            "remaining_seconds": att.remaining_seconds if att is not None else None,
            "deadline": deadline.isoformat() if deadline else None,
        }

    @staticmethod
    def execute(
        attempt_id: int,
        question_id: int,
        choice_ids: list[int] | None = None,
        student: Any = None,
        text_answer: str = "",
        allow_clear: bool = False,
        gap_answers: dict | None = None,
        matching: dict | None = None,
        written_text: str | None = None,
        revision: int | None = None,
        session_token: str | None = None,
        annotations: dict | None = None,
        expected_revision: int | None = None,
        time_spent_ms: int | None = None,
        answer_changes: int | None = None,
    ) -> StudentAnswer | None:
        """Save an answer and report timeout only after finalization commits."""
        answer = SaveAnswerService._execute_atomic(
            attempt_id=attempt_id,
            question_id=question_id,
            choice_ids=list(choice_ids or []),
            student=student,
            text_answer=text_answer,
            allow_clear=allow_clear,
            gap_answers=gap_answers,
            matching=matching,
            written_text=written_text,
            revision=revision,
            session_token=session_token,
            annotations=annotations,
            expected_revision=expected_revision,
            time_spent_ms=time_spent_ms,
            answer_changes=answer_changes,
        )
        if answer is SaveAnswerService._CLEARED:
            return None
        if answer is SaveAnswerService._SECTION_EXPIRED:
            raise SectionExpiredError("Bo'lim vaqti tugadi! Bu bo'limga javob yozib bo'lmaydi.")
        if answer is SaveAnswerService._EXPIRED_SCHEDULED:
            raise AttemptExpiredError(
                "Vaqt tugadi! Imtihonning belgilangan muddati tugadi va test avtomatik yakunlandi.",
                deadline_reason="scheduled_deadline_passed",
                attempt_status=TestAttempt.Status.TIMEOUT,
            )
        if answer is SaveAnswerService._EXPIRED_TIMER or answer is None:
            raise AttemptExpiredError(
                "Vaqt tugadi! Test avtomatik yakunlandi.",
                deadline_reason="timer_expired",
                attempt_status=TestAttempt.Status.TIMEOUT,
            )
        return answer

    @staticmethod
    @transaction.atomic
    def _execute_atomic(
        attempt_id: int,
        question_id: int,
        choice_ids: list[int],
        student: Any,
        text_answer: str = "",
        allow_clear: bool = False,
        gap_answers: dict | None = None,
        matching: dict | None = None,
        written_text: str | None = None,
        revision: int | None = None,
        session_token: str | None = None,
        annotations: dict | None = None,
        expected_revision: int | None = None,
        time_spent_ms: int | None = None,
        answer_changes: int | None = None,
    ) -> StudentAnswer | object | None:
        """Javobni saqlash yoki yangilash."""
        # -- Attempt ni olish va tekshirish --------------------------------
        try:
            attempt = (
                TestAttempt.objects.select_related("test")
                .select_for_update(of=("self",))
                .get(
                    id=attempt_id,
                    student=student,
                )
            )
        except TestAttempt.DoesNotExist:
            logger.warning(
                "Save answer failed: attempt=%d not found for user=%d",
                attempt_id,
                student.id,
            )
            raise ValueError("Attempt topilmadi.")

        # -- Status tekshirish (state machine: faqat IN_PROGRESS yozadi) ---
        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            logger.warning(
                "Save answer blocked: attempt=%d status=%s",
                attempt.id,
                attempt.status,
            )
            raise AttemptClosedError(
                "Bu attempt allaqachon yakunlangan. Javob o'zgartirib bo'lmaydi.",
                attempt_status=attempt.status,
            )

        # -- Session lease check -------------------------------------------
        clean_token = (session_token or "").strip()
        if clean_token and attempt.session_token and clean_token != attempt.session_token:
            raise SessionLockConflictError(
                "Boshqa oyna yoki qurilma ushbu urinish sessiyasini boshqaruvga oldi.",
                server_revision=int(attempt.last_revision or 0),
            )

        # -- Timer / scheduled deadline tekshirish -------------------------
        if attempt.is_time_expired:
            # Timeout — avtomatik yakunlash
            reason = attempt.expiry_reason or "timer_expired"
            logger.info("Timeout during save-answer: attempt=%d reason=%s", attempt.id, reason)
            SubmitAttemptService._timeout_attempt(attempt)
            return (
                SaveAnswerService._EXPIRED_SCHEDULED
                if reason == "scheduled_deadline_passed"
                else SaveAnswerService._EXPIRED_TIMER
            )

        # -- Savol tekshirish ----------------------------------------------
        drill_qids = get_drill_question_ids(attempt)
        try:
            if drill_qids is not None and int(question_id) in drill_qids:
                question = Question.objects.select_related("section").get(id=question_id)
            else:
                question = Question.objects.select_related("section").get(
                    id=question_id,
                    test=attempt.test,
                )
        except Question.DoesNotExist:
            logger.warning(
                "Save answer failed: question=%d not in test=%d",
                question_id,
                attempt.test.id,
            )
            raise ValueError("Savol topilmadi yoki bu testga tegishli emas.")

        # -- Monotonic answer revision check -------------------------------
        existing_ans = StudentAnswer.objects.filter(
            attempt=attempt,
            question=question,
        ).only("id", "revision", "time_spent_ms", "change_count", "first_answer_snapshot", "text_answer").first()
        prev_snapshot = None
        if existing_ans is not None:
            prev_choice_ids = sorted(
                existing_ans.selected_choices.values_list("id", flat=True)
            )
            prev_snapshot = {
                "choice_ids": prev_choice_ids,
                "text_answer": (existing_ans.text_answer or "").strip(),
            }
        current_revision = int(existing_ans.revision or 0) if existing_ans else 0
        if expected_revision is not None and expected_revision != current_revision:
            raise StaleRevisionError(
                "Javob boshqa qurilmada yangilandi.",
                server_revision=current_revision,
            )
        if revision is not None and existing_ans is not None:
            if int(revision) < int(existing_ans.revision or 0):
                raise StaleRevisionError(
                    "Eski javob reviziyasi (stale write) rad etildi.",
                    server_revision=int(existing_ans.revision or 0),
                )

        answer = SaveAnswerService._persist_answer(
            attempt=attempt,
            question=question,
            choice_ids=choice_ids,
            text_answer=text_answer,
            allow_clear=allow_clear,
            gap_answers=gap_answers,
            matching=matching,
            written_text=written_text,
        )
        if answer in (SaveAnswerService._CLEARED, SaveAnswerService._SECTION_EXPIRED, None):
            return answer

        # Record monotonic revision, optional annotations & behavioral telemetry under the attempt lock
        from apps.tests.bmb_diagnostics import (
            build_answer_snapshot,
            sanitize_change_count,
            sanitize_time_spent_ms,
        )

        next_rev = int(revision) if revision is not None else max(int(existing_ans.revision or 0) if existing_ans else 0, int(attempt.last_revision or 0) + 1)
        ans_updates: list[str] = []
        if getattr(answer, "revision", 0) != next_rev:
            answer.revision = next_rev
            ans_updates.append("revision")
        if annotations is not None and isinstance(annotations, dict):
            answer.annotations = annotations
            ans_updates.append("annotations")

        incoming_snapshot = build_answer_snapshot(
            choice_ids=choice_ids,
            text_answer=text_answer,
            gap_answers=gap_answers,
            matching=matching,
        )
        if not answer.first_answer_snapshot and incoming_snapshot:
            answer.first_answer_snapshot = incoming_snapshot
            ans_updates.append("first_answer_snapshot")

        if time_spent_ms is not None:
            safe_ms = sanitize_time_spent_ms(time_spent_ms)
            if safe_ms > int(answer.time_spent_ms or 0):
                answer.time_spent_ms = safe_ms
                ans_updates.append("time_spent_ms")

        next_changes = int(answer.change_count or 0)
        if answer_changes is not None:
            next_changes = max(next_changes, sanitize_change_count(answer_changes))
        elif prev_snapshot is not None and incoming_snapshot:
            prev_same = (
                prev_snapshot.get("choice_ids") == incoming_snapshot.get("choice_ids")
                and prev_snapshot.get("text_answer") == incoming_snapshot.get("text_answer")
            )
            if not prev_same and (prev_snapshot.get("choice_ids") or prev_snapshot.get("text_answer")):
                next_changes = min(500, next_changes + 1)
        if next_changes != int(answer.change_count or 0):
            answer.change_count = next_changes
            ans_updates.append("change_count")

        if ans_updates:
            answer.save(update_fields=ans_updates)
        if next_rev > int(attempt.last_revision or 0):
            attempt.last_revision = next_rev
            attempt.save(update_fields=["last_revision"])
        return answer

    @staticmethod
    def _persist_answer(
        *,
        attempt: TestAttempt,
        question: Question,
        choice_ids: list[int],
        text_answer: str = "",
        allow_clear: bool = False,
        gap_answers: dict | None = None,
        matching: dict | None = None,
        written_text: str | None = None,
    ) -> StudentAnswer | object | None:

        from apps.tests.trial import question_in_trial

        if not question_in_trial(attempt, question):
            raise ValueError("Bepul sinovda faqat ochiq qism savollariga javob berish mumkin.")

        # -- Bo'lim vaqti (server authority) --------------------------------
        if question.section_id and question.section.duration_minutes:
            progress, _ = AttemptSectionProgress.objects.get_or_create(
                attempt=attempt,
                section_id=question.section_id,
            )
            if progress.is_expired:
                if not progress.completed_at:
                    progress.completed_at = timezone.now()
                    progress.save(update_fields=["completed_at"])
                logger.info(
                    "Section expired on save: attempt=%d section=%d",
                    attempt.id,
                    question.section_id,
                )
                return SaveAnswerService._SECTION_EXPIRED

        qtype = question.question_type
        has_content = (
            bool(choice_ids) or bool(text_answer.strip()) or gap_answers or matching
        )
        if written_text is not None and written_text.strip():
            has_content = True
        if (
            allow_clear
            and not has_content
            and not (written_text and written_text.strip())
        ):
            StudentAnswer.objects.filter(attempt=attempt, question=question).delete()
            return SaveAnswerService._CLEARED

        # -- GAP_FILL / INLINE_GAP_FILL ------------------------------------
        if qtype in (Question.QuestionType.GAP_FILL, Question.QuestionType.INLINE_GAP_FILL):
            if gap_answers:
                SaveAnswerService._save_gap_fill(attempt, question, gap_answers)
            student_answer, created = StudentAnswer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={"text_answer": text_answer.strip()},
            )
            if not created and student_answer.text_answer != text_answer.strip():
                student_answer.text_answer = text_answer.strip()
                student_answer.save(update_fields=["text_answer"])
            student_answer.selected_choices.clear()
            return student_answer

        # -- MATCHING (relational prompt-option pairs) ----------------------
        if (
            qtype in (Question.QuestionType.MATCHING, Question.QuestionType.LEGACY_MATCHING)
            and question.matching_prompts.exists()
        ):
            return SaveAnswerService._save_matching(attempt, question, matching or {})

        # -- WRITTEN (qoralama; baholash esse dvigateli orqali) --------------
        if qtype == Question.QuestionType.WRITTEN:
            return SaveAnswerService._save_written(
                attempt, question, written_text or ""
            )

        # -- DUAL_OPEN_CALC (ikki qismli ochiq masala: a|b) -----------------
        if qtype == Question.QuestionType.DUAL_OPEN_CALC:
            student_answer, created = StudentAnswer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={"text_answer": text_answer.strip()},
            )
            if not created and student_answer.text_answer != text_answer.strip():
                student_answer.text_answer = text_answer.strip()
                student_answer.save(update_fields=["text_answer"])
            student_answer.selected_choices.clear()
            return student_answer

        # -- MATCHING_MATRIX (33-35: 1, 2, 3 -> A-F) ------------------------
        if qtype == Question.QuestionType.MATCHING_MATRIX:
            if question.matching_prompts.exists() and matching:
                return SaveAnswerService._save_matching(attempt, question, matching or {})
            student_answer, created = StudentAnswer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={"text_answer": text_answer.strip()},
            )
            if not created and student_answer.text_answer != text_answer.strip():
                student_answer.text_answer = text_answer.strip()
                student_answer.save(update_fields=["text_answer"])
            student_answer.selected_choices.clear()
            return student_answer

        # -- Matnli javob savollari (TEXT_MATCH & SHORT_ANSWER) -------------
        if qtype in (Question.QuestionType.TEXT_MATCH, Question.QuestionType.SHORT_ANSWER):
            student_answer, created = StudentAnswer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={"text_answer": text_answer.strip()},
            )
            if not created and student_answer.text_answer != text_answer.strip():
                student_answer.text_answer = text_answer.strip()
                student_answer.save(update_fields=["text_answer"])
            student_answer.selected_choices.clear()
            return student_answer

        # -- Choice larni tekshirish ---------------------------------------
        valid_choices = Choice.objects.filter(
            question=question,
            id__in=choice_ids,
        )
        if valid_choices.count() != len(choice_ids):
            raise ValueError("Noto'g'ri variantlar tanlandi.")

        # -- Single choice & discrete choice question types ----------------
        if question.question_type in (
            Question.QuestionType.SINGLE_CHOICE,
            Question.QuestionType.MAP_LABELING,
            Question.QuestionType.HEADING_MATCHING,
            Question.QuestionType.TRUE_FALSE_NOT_GIVEN,
            Question.QuestionType.MATCHING,
            Question.QuestionType.LEGAL_CASE_STUDY,
        ):
            if len(choice_ids) != 1:
                raise ValueError(
                    "Bitta to'g'ri javobli savolda faqat bitta variant tanlash kerak."
                )

        # -- Multiple choice tekshirish -------------------------------------
        if question.question_type in (
            Question.QuestionType.MULTIPLE_CHOICE,
            Question.QuestionType.LEGACY_MULTIPLE,
        ):
            if len(choice_ids) < 1:
                raise ValueError(
                    "Ko'p to'g'ri javobli savolda kamida bitta variant tanlash kerak."
                )

        # -- Javobni saqlash (upsert) --------------------------------------
        student_answer, created = StudentAnswer.objects.update_or_create(
            attempt=attempt,
            question=question,
            defaults={"text_answer": ""},
        )
        if not created and student_answer.text_answer:
            student_answer.text_answer = ""
            student_answer.save(update_fields=["text_answer"])

        # M2M ni tozalab qayta o'rnatish
        student_answer.selected_choices.set(valid_choices)

        action = "created" if created else "updated"
        logger.debug(
            "Answer %s: attempt=%d, question=%d, choices=%s",
            action,
            attempt.id,
            question.id,
            choice_ids,
        )

        return student_answer

    # -- GAP_FILL / MATCHING / WRITTEN helpers ------------------------------

    @staticmethod
    def _save_gap_fill(attempt, question, gap_answers: dict) -> StudentAnswer:
        """Upsert per-blank responses. Unknown positions are ignored (extras)."""
        known = set(
            GapBlank.objects.filter(question=question).values_list(
                "position", flat=True
            )
        )
        student_answer, _ = StudentAnswer.objects.get_or_create(
            attempt=attempt,
            question=question,
        )
        for raw_pos, raw_text in (gap_answers or {}).items():
            try:
                pos = int(raw_pos)
            except (TypeError, ValueError):
                raise ValueError("Bo'shliq pozitsiyasi noto'g'ri.")
            if pos not in known:
                continue  # extra answers never persist, never grade
            GapResponse.objects.update_or_create(
                answer=student_answer,
                blank_position=pos,
                defaults={"response_text": str(raw_text or "")[:200]},
            )
        return student_answer

    @staticmethod
    def _save_matching(attempt, question, matching: dict) -> StudentAnswer:
        """Upsert per-prompt mappings. IDs are validated against the question.

        Raises ValueError on unknown prompt ids or foreign option ids —
        invalid mappings never persist.
        """
        prompt_ids = set(
            MatchingPrompt.objects.filter(question=question).values_list(
                "id", flat=True
            )
        )
        option_ids = set(
            MatchingOption.objects.filter(question=question).values_list(
                "id", flat=True
            )
        )
        student_answer, _ = StudentAnswer.objects.get_or_create(
            attempt=attempt,
            question=question,
        )
        for raw_pid, raw_oid in (matching or {}).items():
            try:
                pid = int(raw_pid)
            except (TypeError, ValueError):
                raise ValueError("Moslashtirish so'rovi noto'g'ri.")
            if pid not in prompt_ids:
                raise ValueError("Moslashtirish so'rovi topilmadi.")
            if raw_oid in (None, ""):
                option = None
            else:
                try:
                    oid = int(raw_oid)  # type: ignore[arg-type]
                except (TypeError, ValueError):
                    raise ValueError("Moslashtirish varianti noto'g'ri.")
                if oid not in option_ids:
                    raise ValueError("Moslashtirish varianti bu savolga tegishli emas.")
                option = MatchingOption(id=oid)
            prompt = MatchingPrompt(id=pid)
            MatchingResponse.objects.update_or_create(
                answer=student_answer,
                prompt=prompt,
                defaults={"selected_option": option},
            )
        return student_answer

    @staticmethod
    def _save_written(attempt, question, written_text: str) -> StudentAnswer:
        """Persist the written draft (autosave). Never grades — the essay
        bridge grades via the canonical engine at submit time."""
        from apps.essays.services import WordCounter

        text = str(written_text or "")
        student_answer, _ = StudentAnswer.objects.get_or_create(
            attempt=attempt,
            question=question,
        )
        student_answer.written_text = text
        student_answer.written_word_count = WordCounter.count(text)
        student_answer.save(update_fields=["written_text", "written_word_count"])
        return student_answer


# ---------------------------------------------------------------------------
# Sync certificate generation (fallback when Celery is not running)
# ---------------------------------------------------------------------------


def _generate_certificate_sync(
    result, *, is_milliy: bool | None = None, profile=None
) -> None:
    """
    Sertifikat generatsiya qilish — Celery'siz, to'g'ridan-to'g'ri (thin wrapper).

    Agar o'tgan bo'lsa → PDF yaratiladi va saqlanadi.
    Xatolik bo'lsa → log yoziladi, lekin test natijasi buzilmaydi.
    """
    if not result.is_passed:
        return

    try:
        from apps.certificates.services.generation import generate_certificate as _gen

        _gen(result, is_milliy=is_milliy, profile=profile)
        logger.info(
            "Certificate generated (sync): result=%s", getattr(result, "id", "?")
        )
    except Exception as e:
        logger.error("Sync certificate generation failed: %s", e, exc_info=True)


# ---------------------------------------------------------------------------
# 2b. ExamBridgeService — TestAttempt WRITTEN ↔ canonical EssaySubmission
# ---------------------------------------------------------------------------


class ExamBridgeService:
    """
    Idempotent bridge between exam written answers and the ONE canonical
    essay grading pipeline (apps.essays). No grading is duplicated here:
    the essay engine grades, exams only scale the effective score onto the
    question's points.
    """

    @staticmethod
    def ensure_bridge(answer: StudentAnswer) -> ExamWrittenBridge:
        """Get-or-create the bridge row for an answer (idempotent)."""
        from apps.essays.services import ESSAY_RUBRIC_VERSION

        bridge, created = ExamWrittenBridge.objects.get_or_create(
            attempt_id=answer.attempt_id,
            question_id=answer.question_id,
            defaults={"answer": answer, "rubric_version": ESSAY_RUBRIC_VERSION},
        )
        if created:
            logger.info(
                "Written bridge created: attempt=%d question=%d",
                answer.attempt_id,
                answer.question_id,
            )
        return bridge

    @staticmethod
    def submit_written(answer: StudentAnswer, student_id: int):
        """Create (once) + dispatch grading for a written answer.

        Returns the EssaySubmission, or None when there is no text to grade
        (unanswered). Never raises: AI dispatch failure leaves the exam in
        PENDING_GRADING and finalize retries.
        """
        from apps.essays.models import EssaySubmission
        from apps.essays.services import ESSAY_RUBRIC_VERSION, WordCounter

        text = (answer.written_text or "").strip()
        if not text:
            return None
        bridge = ExamBridgeService.ensure_bridge(answer)
        if bridge.essay_submission_id:
            submission = bridge.essay_submission
            if submission.status == EssaySubmission.Status.DRAFT:
                ExamBridgeService._dispatch(submission)
            return submission

        attempt = answer.attempt
        test = attempt.test
        exam_type = getattr(test, "exam_type", "")
        rash = getattr(test, "rash_package", None) if exam_type == Test.ExamType.NATIONAL_CERT else None
        if rash and rash.mode == rash.Mode.FULL:
            from apps.tests.rash_policy import RUBRIC_VERSION, assigned_essay_reviewer

            reviewer = assigned_essay_reviewer(attempt)
            submission = EssaySubmission.objects.create(
                student_id=student_id, topic=rash.essay_topic, essay_text=text, word_count=WordCounter.count(text),
                max_score=24, status=EssaySubmission.Status.PENDING_TEACHER,
                assigned_reviewer=reviewer, teacher_review_requested=True, teacher_review_reason="GRANDEC RASH",
                group_visibility=EssaySubmission.GroupVisibility.PRIVATE, source=EssaySubmission.Source.EXAM,
                cache_scope=EssaySubmission.CacheScope.HIGH_STAKES, submitted_at=timezone.now(),
                raw_result={"rash_rubric": RUBRIC_VERSION},
            )
            bridge.essay_submission = submission
            bridge.rubric_version = RUBRIC_VERSION
            bridge.save(update_fields=["essay_submission", "rubric_version"])
            return submission
        is_ielts = exam_type in (Test.ExamType.IELTS_ACADEMIC, Test.ExamType.IELTS_GENERAL)
        is_multilevel = exam_type == Test.ExamType.CEFR_MULTILEVEL

        if is_ielts or is_multilevel:
            cfg = answer.question.config or {}
            task_type = str(
                cfg.get("task_type")
                or ("multilevel_v2" if is_multilevel else "ielts_task2")
            )
            q_pts = int(getattr(answer.question, "points", 0) or 0)
            if is_multilevel:
                sub_max = q_pts if q_pts in (5, 6, 16) else 16
                rubric_tag = "uzbmb_multilevel_writing_2026_v2"
            else:
                sub_max = 9
                rubric_tag = "ielts_writing_v1"

            submission = EssaySubmission.objects.create(
                student_id=student_id,
                topic=None,
                essay_text=text,
                word_count=WordCounter.count(text),
                max_score=sub_max,
                raw_result={"subject": "english", "rubric_type": task_type, "exam_type": exam_type},
                status=EssaySubmission.Status.PENDING_TEACHER,
                teacher_review_requested=True,
                teacher_review_reason=f"Full Mock ({test.title})",
                source=EssaySubmission.Source.EXAM,
                cache_scope=EssaySubmission.CacheScope.HIGH_STAKES,
                submitted_at=timezone.now(),
            )
            bridge.essay_submission = submission
            bridge.rubric_version = rubric_tag
            bridge.save(update_fields=["essay_submission", "rubric_version"])
            return submission

        submission = EssaySubmission.objects.create(
            student_id=student_id,
            topic=None,
            essay_text=text,
            word_count=WordCounter.count(text),
            status=EssaySubmission.Status.DRAFT,
            # Written answers arriving from the Milliy exam engine, not the
            # student's website/bot essay flow.
            source=EssaySubmission.Source.EXAM,
            # Milliy Sertifikat written answers are high-stakes: they are
            # graded per student and never reuse another account's evaluation
            # (see apps/essays/services.build_grading_context).
            cache_scope=EssaySubmission.CacheScope.HIGH_STAKES,
        )
        bridge.essay_submission = submission
        bridge.rubric_version = ESSAY_RUBRIC_VERSION
        bridge.save(update_fields=["essay_submission", "rubric_version"])
        ExamBridgeService._dispatch(submission)
        return submission

    @staticmethod
    def _rubric_version() -> str:
        from apps.essays.services import ESSAY_RUBRIC_VERSION

        return ESSAY_RUBRIC_VERSION

    @staticmethod
    def _dispatch(submission) -> None:
        from apps.essays.services import start_grading

        try:
            result = start_grading(submission)
            if not result.get("success"):
                logger.warning(
                    "Written grading not started: submission=%d error=%s",
                    submission.id,
                    result.get("error"),
                )
        except Exception:
            logger.exception(
                "Written grading dispatch failed: submission=%d", submission.id
            )

    @staticmethod
    def written_points(question: Question, submission) -> Decimal | None:
        """Scale the canonical effective score onto question points.

        None = not graded yet (pending — never zero).
        """
        from apps.essays.services import (
            detect_submission_rubric,
            essay_has_grade_result,
        )

        if submission is None or not essay_has_grade_result(submission):
            return None
        _scale, rubric_max = detect_submission_rubric(submission)
        return _written_earned(
            question.points, submission.effective_score, rubric_max
        )


# ---------------------------------------------------------------------------
# 3. SubmitAttemptService
# ---------------------------------------------------------------------------


class SubmitAttemptService:
    """
    Testni yakunlash va natijani hisoblash.

    DOUBLE-SUBMIT PROTECTION:
        Uses select_for_update() to lock the attempt row, preventing
        race conditions when multiple submit requests arrive simultaneously.

    Business rules:
        - Attempt IN_PROGRESS bo'lishi kerak.
        - Barcha javoblar tekshiriladi (single + multiple).
        - Multiple choice: FAQAT barcha to'g'ri variantlar tanlangan
          bo'lsa 100% ball beriladi. Qisman tanlangan = 0 ball.
        - Natija Result modeliga denormalized saqlanadi.
        - Certificate avtomatik generatsiya qilinadi (agar o'tgan bo'lsa).
    """

    @staticmethod
    @transaction.atomic
    def execute(
        attempt_id: int,
        student: Any,
        idempotency_key: str | None = None,
        session_token: str | None = None,
    ) -> AttemptResult:
        """Testni yakunlash va natijani hisoblash.

        After grading, homework linked to this attempt records the official
        outcome in the same transaction (and queues its notification once).
        A failure there is logged and never affects the grade.
        """
        outcome = SubmitAttemptService._execute(
            attempt_id,
            student,
            idempotency_key=idempotency_key,
            session_token=session_token,
        )
        try:
            from apps.courses.homework_service import homework_pending_for_attempt, sync_homework_for_attempt

            if homework_pending_for_attempt(attempt_id):
                with transaction.atomic():
                    sync_homework_for_attempt(attempt_id)
        except Exception:
            logger.exception("Homework sync after submit failed: attempt=%s", attempt_id)
        # No wrong answers means this attempt adds no review-card work; skip the
        # sync queries entirely instead of rescanning released answers.
        if outcome.wrong_answers:
            SubmitAttemptService._sync_mistake_notebook(attempt_id, student)
        try:
            from apps.exam_ecosystem.services import sync_attempt_to_unified_result

            eco_ctx = getattr(outcome, "_eco_sync_ctx", None)
            if eco_ctx is not None:
                att_obj, res_obj, ans_list, q_map, is_new_res = eco_ctx
                sync_attempt_to_unified_result(
                    att_obj,
                    result=res_obj,
                    answers=ans_list,
                    questions_by_id=q_map,
                    is_new_attempt=is_new_res,
                )
            else:
                sync_attempt_to_unified_result(attempt_id)
        except Exception:
            logger.exception("UnifiedExamResult sync after submit failed: attempt=%s", attempt_id)
        return outcome

    @staticmethod
    def _sync_mistake_notebook(attempt_id: int, student: Any) -> None:
        """Turn this attempt's wrong answers into Mistake Notebook (Xatolar daftari) cards.

        Scoped to the attempt's own subject so a submit never rescans the whole
        history. Like the homework sync, a failure is logged and never affects
        the grade that was just computed.
        """
        try:
            from apps.tests import learning_service
            from apps.tests.rash_architecture import assessment_subject

            attempt = (
                TestAttempt.objects.filter(pk=attempt_id, student=student)
                .select_related("test")
                .first()
            )
            if attempt is None or attempt.is_preview or attempt.voided_at is not None:
                return
            learning_service.sync_review_cards(student, assessment_subject(attempt.test))
            from apps.tests.bmb_diagnostics import enroll_attempt_errors_to_notebook

            enroll_attempt_errors_to_notebook(attempt)
        except Exception:
            logger.exception("Mistake notebook sync after submit failed: attempt=%s", attempt_id)

    @staticmethod
    def _execute(
        attempt_id: int,
        student: Any,
        idempotency_key: str | None = None,
        session_token: str | None = None,
    ) -> AttemptResult:
        # -- Attempt ni olish (SELECT FOR UPDATE — double-submit lock) -----
        try:
            attempt = (
                TestAttempt.objects.select_related(
                    "test",
                    "test__course",
                    "test__rash_package",
                )
                .select_for_update(of=("self",))
                .get(id=attempt_id, student=student)
            )
        except TestAttempt.DoesNotExist:
            logger.warning(
                "Submit failed: attempt=%d not found for user=%d",
                attempt_id,
                student.id,
            )
            raise ValueError("Attempt topilmadi.")

        clean_idem = (idempotency_key or "").strip()
        if (
            clean_idem
            and attempt.status != TestAttempt.Status.IN_PROGRESS
            and isinstance(attempt.media_state, dict)
            and attempt.media_state.get("submit_idempotency_key") == clean_idem
        ):
            return SubmitAttemptService._build_result_from_attempt(attempt)

        # -- Status tekshirish (prevents double-submit) --------------------
        # State machine: IN_PROGRESS → COMPLETED/TIMEOUT/PENDING_GRADING;
        # PENDING_GRADING → COMPLETED (finalize, idempotent); terminal
        # holatlardan qaytish mumkin emas (GRADED → IN_PROGRESS yo'q).
        if attempt.status == TestAttempt.Status.PENDING_GRADING:
            logger.info(
                "Submit on pending attempt — finalizing: attempt=%d",
                attempt.id,
            )
            return SubmitAttemptService.finalize_pending_grading(
                attempt_id=attempt_id, student=student
            )
        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            logger.info(
                "Submit blocked (already done): attempt=%d status=%s",
                attempt.id,
                attempt.status,
            )
            raise AttemptClosedError(
                "Bu attempt allaqachon yakunlangan.",
                attempt_status=attempt.status,
            )

        # -- Session lease check (reject stale device submit after takeover) -
        clean_token = (session_token or "").strip()
        if clean_token and attempt.session_token and clean_token != attempt.session_token:
            raise SessionLockConflictError(
                "Boshqa oyna yoki qurilma ushbu urinish sessiyasini boshqaruvga oldi.",
                server_revision=int(attempt.last_revision or 0),
            )

        if clean_idem:
            state = dict(attempt.media_state or {})
            state["submit_idempotency_key"] = clean_idem
            attempt.media_state = state
            attempt.save(update_fields=["media_state"])

        # -- Vaqt tekshirish -----------------------------------------------
        if attempt.is_time_expired:
            logger.info("Timeout on submit: attempt=%d", attempt.id)
            return SubmitAttemptService._timeout_attempt(attempt, locked=True)

        return SubmitAttemptService._grade_attempt(attempt)

    @staticmethod
    @transaction.atomic
    def _timeout_attempt(attempt: TestAttempt, *, locked: bool = False) -> AttemptResult:
        """
        Timeout — avtomatik yakunlash (row-locked & strictly idempotent).

        Vaqt tugaganda ishlaydi: status TIMEOUT qilinadi,
        lekin javoblar hali hisoblanadi (qisman topshirilgan bo'lsa).
        """
        if not locked:
            attempt = (
                TestAttempt.objects.select_related(
                    "test",
                    "test__course",
                    "test__rash_package",
                )
                .select_for_update(of=("self",))
                .get(pk=attempt.pk)
            )

        if attempt.voided_at is not None or attempt.status == TestAttempt.Status.CANCELLED:
            if Result.all_objects.filter(attempt=attempt).exists():
                return SubmitAttemptService._build_result_from_attempt(attempt)
            raise AttemptClosedError(
                "Bekor qilingan urinishni yakunlab bo'lmaydi.",
                attempt_status=attempt.status,
            )

        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            existing = Result.all_objects.filter(attempt=attempt).first()
            if existing is not None:
                return SubmitAttemptService._build_result_from_attempt(attempt)

        TestAttempt.objects.filter(
            id=attempt.id,
            status=TestAttempt.Status.IN_PROGRESS,
        ).update(
            status=TestAttempt.Status.TIMEOUT,
            completed_at=timezone.now(),
        )
        attempt.refresh_from_db()
        logger.info("Attempt timed out: id=%d", attempt.id)

        return SubmitAttemptService._grade_attempt(attempt, is_timeout=True)

    @staticmethod
    def _grade_attempt(
        attempt: TestAttempt,
        is_timeout: bool = False,
    ) -> AttemptResult:
        """
        Javoblarni tekshirish va ball hisoblash.

        Grading algorithm (scoring semantics unchanged):
            1. Savolning to'g'ri Choice larini aniqlash.
            2. Student tanlagan Choice lar bilan solishtirish.
            3. Single choice: to'g'ri bo'lsa -> savol points, noto'g'ri -> 0.
            4. Multiple choice: BARCHA to'g'ri tanlangan bo'lsa -> savol points,
               aks holda -> 0 (qisman javob ball olmaydi).
            5. Foiz = (score / max_score) * 100.
            6. is_passed = (foiz >= pass_percentage).

        Performance: 1 query for questions+choices, 1 for answers, 1 for the
        M2M through table; scoring in Python; single bulk_update.
        """
        test = attempt.test
        now = timezone.now()

        # -- Vaqt hisoblash ------------------------------------------------
        time_taken = 0
        if attempt.started_at:
            delta = now - attempt.started_at
            time_taken = int(delta.total_seconds())

        # -- Barcha savollarni olish (prefetch: choices, gaps, matching) ----
        drill_qids = get_drill_question_ids(attempt)
        if drill_qids is not None:
            q_by_id = {
                q.pk: q
                for q in Question.objects.filter(id__in=drill_qids)
                .select_related("section", "reading_passage", "test")
                .prefetch_related(
                    "choices",
                    "gap_blanks",
                    "matching_prompts__correct_pair",
                    "matching_options",
                )
            }
            all_questions = [q_by_id[qid] for qid in drill_qids if qid in q_by_id]
        else:
            question_qs = test.questions.select_related("section", "reading_passage")
            if attempt.trial_part_id:
                # Free trial: only the opened part exists for this attempt.
                question_qs = question_qs.filter(group__part_id=attempt.trial_part_id)
            all_questions = list(
                question_qs.prefetch_related(
                    "choices",
                    "gap_blanks",
                    "matching_prompts__correct_pair",
                    "matching_options",
                ).order_by("position")
            )

        # -- Javoblarni bir marta olish (queries: answers, M2M, gap, match) --
        answers = list(
            attempt.answers.select_related("question").prefetch_related(
                "gap_responses",
                "matching_responses",
            )
        )
        answers_by_qid = {a.question_id: a for a in answers}
        selected_map: dict[int, set[int]] = {}
        gap_map: dict[int, dict[int, str]] = {}
        match_map: dict[int, dict[int, int | None]] = {}
        if answers:
            through = StudentAnswer.selected_choices.through
            rows = through.objects.filter(
                studentanswer_id__in=[a.id for a in answers]
            ).values_list("studentanswer_id", "choice_id")
            tmp: dict[int, set[int]] = {}
            for ans_id, choice_id in rows:
                tmp.setdefault(ans_id, set()).add(choice_id)
            for a in answers:
                selected_map[a.id] = tmp.get(a.id, set())
                gap_map[a.id] = {
                    gr.blank_position: gr.response_text for gr in a.gap_responses.all()
                }
                match_map[a.id] = {
                    mr.prompt_id: mr.selected_option_id
                    for mr in a.matching_responses.all()
                }

        # -- To'g'ri javoblar xaritasi (prefetch'dan, qo'shimcha query yo'q) -
        correct_map = {
            q.id: {c.id for c in q.choices.all() if c.is_correct} for q in all_questions
        }
        gaps_by_qid: dict[int, dict[int, list[str]]] = {}
        for q in all_questions:
            if q.question_type not in (
                Question.QuestionType.GAP_FILL,
                Question.QuestionType.INLINE_GAP_FILL,
            ):
                continue
            accepted: dict[int, list[str]] = {}
            for b in q.gap_blanks.all():
                accepted.setdefault(b.position, []).append(b.answer_text)
            gaps_by_qid[q.id] = accepted
        pairs_by_qid: dict[int, dict[int, int | None]] = {}
        for q in all_questions:
            if q.question_type not in (
                Question.QuestionType.MATCHING,
                Question.QuestionType.LEGACY_MATCHING,
            ):
                continue
            pairs_by_qid[q.id] = {
                p.id: (
                    p.correct_pair.correct_option_id
                    if hasattr(p, "correct_pair")
                    else None
                )
                for p in q.matching_prompts.all()
            }

        # -- Skoring profili (konfiguratsiya; rasmiy qiymatlar yo'q) ----------
        # Bog'langan profil bo'lsa — o'sha; bo'lmasa umumiy default
        # (UNVERIFIED — sertifikat bermaydi, faqat ball hisoblaydi).
        from apps.certificates.services.generation import resolve_profile

        profile = resolve_profile(test)

        from apps.tests.scoring import QuestionScore, parse_matching_matrix
        from apps.tests.rash_architecture import is_english_assessment
        from apps.tests.rash_calibration import pcm_item_steps, question_rash_label
        from apps.tests.rash_policy import package_for, resolve_scoring_policy
        from apps.tests.rasch_core import MODEL_RASCH_PCM_1PL

        english_assessment = is_english_assessment(test)
        subject_key = (test.subject or "uzbek").strip().lower()
        subject_eval = subject_key if (not english_assessment and subject_key in ("chemistry", "biology", "law")) else None

        def _parse_tol(q_cfg: dict) -> float | None:
            tol_raw = q_cfg.get("numeric_tolerance")
            try:
                return float(tol_raw) if tol_raw is not None and tol_raw != "" else None
            except (TypeError, ValueError):
                return None

        rash = None if english_assessment else package_for(test)
        if rash and not rash.is_released:
            rash = None
        pcm = bool(rash and resolve_scoring_policy(rash, snapshot=attempt.media_state.get("rash_scoring_policy"))["model_type"]
                   == MODEL_RASCH_PCM_1PL)
        category_scores = {}

        total_questions = len(all_questions)
        to_update: list[StudentAnswer] = []
        question_scores: list[QuestionScore] = []
        pending_written_answers: list[StudentAnswer] = []

        def _section_of(question) -> tuple[int | None, str]:
            if question.section_id:
                return question.section_id, question.section.code or ""
            return None, ""

        # -- Har bir savolni tekshirish (Python'da, query'siz) --------------
        for question in all_questions:
            qmax = Decimal(str(question.points))
            section_id, section_code = _section_of(question)
            cfg = question.config or {}
            case_sensitive = bool(cfg.get("case_sensitive", False))
            partial_credit = pcm or bool(cfg.get("partial_credit", False))

            # Speaking prompts inside Full Mocks resolve linked SpeakingSubmission records;
            # legacy standalone/non-English SPEAKING_PROMPT questions preserve 0 weight unless linked.
            if question.question_type == Question.QuestionType.SPEAKING_PROMPT:
                spk_meta = (
                    (attempt.media_state or {}).get("speaking_submissions") or {}
                    if isinstance(attempt.media_state, dict)
                    else {}
                )
                raw_entry = spk_meta.get(str(question.id))
                spk_sub_id = (
                    raw_entry.get("submission_id")
                    if isinstance(raw_entry, dict)
                    else (int(raw_entry) if str(raw_entry or "").isdigit() else None)
                )
                ans_row = answers_by_qid.get(question.id)
                if not spk_sub_id and ans_row and str(ans_row.text_answer or "").startswith("speaking_submission:"):
                    tail = str(ans_row.text_answer).split(":", 1)[1]
                    if tail.isdigit():
                        spk_sub_id = int(tail)

                if spk_sub_id:
                    from apps.speaking.models import SpeakingSubmission

                    spk_sub = SpeakingSubmission.objects.filter(pk=spk_sub_id).first()
                    is_ml = test.exam_type == Test.ExamType.CEFR_MULTILEVEL
                    has_final = (
                        spk_sub is not None
                        and spk_sub.status == SpeakingSubmission.Status.COMPLETED
                        and (spk_sub.teacher_score is not None or spk_sub.final_score is not None or spk_sub.overall_band is not None)
                    )
                    if has_final and spk_sub is not None:
                        if is_ml:
                            raw_total = (spk_sub.task_scores or {}).get("raw_total")
                            if raw_total is not None and qmax <= Decimal("21"):
                                earned_s = min(qmax, Decimal(str(raw_total)))
                            else:
                                s75 = spk_sub.final_score if spk_sub.final_score is not None else Decimal("0")
                                earned_s = min(qmax, (Decimal(str(s75)) / Decimal("75") * qmax).quantize(Decimal("0.1")))
                        else:
                            band_s = spk_sub.teacher_score if spk_sub.teacher_score is not None else (spk_sub.overall_band or spk_sub.final_score or Decimal("0"))
                            earned_s = min(qmax, (Decimal(str(band_s)) / Decimal("9") * qmax).quantize(Decimal("0.1")))
                        question_scores.append(
                            QuestionScore(
                                question_id=question.id,
                                earned=earned_s,
                                maximum=qmax,
                                is_correct=earned_s > 0,
                                answered=True,
                                section_code=section_code or "SPEAKING",
                                section_id=section_id,
                                kind="written",
                            )
                        )
                    else:
                        if ans_row:
                            pending_written_answers.append(ans_row)
                        question_scores.append(
                            QuestionScore(
                                question_id=question.id,
                                earned=Decimal("0"),
                                maximum=qmax,
                                is_correct=None,
                                answered=True,
                                section_code=section_code or "SPEAKING",
                                section_id=section_id,
                                kind="written",
                            )
                        )
                    continue

                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        maximum=Decimal("0"),
                        is_correct=False,
                        answered=False,
                        section_code=section_code,
                        section_id=section_id,
                        kind="written",
                    )
                )
                continue

            student_answer = answers_by_qid.get(question.id)
            if student_answer is None:
                # Javob berilmagan
                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=Decimal("0"),
                        maximum=qmax,
                        is_correct=False,
                        answered=False,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )
                continue

            qtype = question.question_type

            # -- GAP_FILL / INLINE_GAP_FILL ----------------------------------
            if qtype in (Question.QuestionType.GAP_FILL, Question.QuestionType.INLINE_GAP_FILL):
                accepted = gaps_by_qid.get(question.id, {})
                student_gap_responses = gap_map.get(student_answer.id, {})
                if accepted and (student_gap_responses or (pcm and len(accepted) > 1)):
                    gs = _grade_gap_fill(
                        accepted,
                        student_gap_responses,
                        question.points,
                        partial_credit=partial_credit,
                        case_sensitive=case_sensitive,
                        subject=subject_eval,
                        numeric_tolerance=_parse_tol(cfg),
                    )
                    is_correct, earned = gs.fully_correct, gs.earned
                    if pcm:
                        category_scores[question.id] = gs.blanks_correct
                else:
                    # Fallback to text_answer against question.correct_text or gap_blanks
                    raw_keys = [
                        k.strip()
                        for k in (question.correct_text or "").split("|")
                        if k.strip()
                    ]
                    for pos_keys in accepted.values():
                        raw_keys.extend(pos_keys)
                    if subject_eval:
                        from apps.tests.rash_subjects import check_subject_short_answer

                        is_correct = check_subject_short_answer(
                            student_answer.text_answer,
                            raw_keys,
                            subject=subject_eval,
                            case_sensitive=case_sensitive,
                            numeric_tolerance=_parse_tol(cfg),
                        )
                    else:
                        is_correct = _evaluate_text_answer(
                            student_answer.text_answer,
                            raw_keys,
                            word_limit_rule=cfg.get("word_limit_rule"),
                        )
                    earned = qmax if is_correct else Decimal("0")

                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=earned,
                        maximum=qmax,
                        is_correct=is_correct,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )
                if student_answer.is_correct != is_correct:
                    student_answer.is_correct = is_correct
                    to_update.append(student_answer)
                continue

            # -- MATCHING (Relational prompts ↔ options) ---------------------
            if (
                qtype in (Question.QuestionType.MATCHING, Question.QuestionType.LEGACY_MATCHING)
                and bool(pairs_by_qid.get(question.id))
            ):
                correct_pairs = {
                    pid: oid
                    for pid, oid in pairs_by_qid.get(question.id, {}).items()
                    if oid is not None
                }
                if not correct_pairs:
                    logger.warning("Matching without pairs: question=%d", question.id)
                    is_correct, earned = False, Decimal("0")
                else:
                    ms = _grade_matching(
                        correct_pairs,
                        match_map.get(student_answer.id, {}),
                        question.points,
                        partial_credit=partial_credit,
                    )
                    is_correct, earned = ms.fully_correct, ms.earned
                    if pcm:
                        category_scores[question.id] = ms.pairs_correct
                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=earned,
                        maximum=qmax,
                        is_correct=is_correct,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )
                if student_answer.is_correct != is_correct:
                    student_answer.is_correct = is_correct
                    to_update.append(student_answer)
                continue

            # -- DUAL_OPEN_CALC (ikki qismli ochiq masala: 36-45) -------------
            if qtype == Question.QuestionType.DUAL_OPEN_CALC:
                student_text = (student_answer.text_answer or "").strip()
                correct_text = (question.correct_text or "").strip()
                student_parts = [p.strip() for p in student_text.split("|", 1)]
                correct_parts = [p.strip() for p in correct_text.split("|", 1)]

                stud_a = student_parts[0] if len(student_parts) > 0 else ""
                stud_b = student_parts[1] if len(student_parts) > 1 else ""
                corr_a = correct_parts[0] if len(correct_parts) > 0 else ""
                corr_b = correct_parts[1] if len(correct_parts) > 1 else ""

                from apps.tests.bmb_normalizers import score_multipart_open_item

                def _eval_subpart(given: str, expected: str) -> bool:
                    if not given or not expected:
                        return False
                    opts = [opt.strip() for opt in expected.split(";") if opt.strip()]
                    if subject_eval:
                        from apps.tests.rash_subjects import check_subject_short_answer

                        return check_subject_short_answer(
                            given,
                            opts,
                            subject=subject_eval,
                            case_sensitive=case_sensitive,
                            numeric_tolerance=_parse_tol(cfg),
                        )
                    if any(
                        _answers_match(given, opt, case_sensitive=case_sensitive)
                        for opt in opts
                    ):
                        return True
                    if not case_sensitive:
                        mp = score_multipart_open_item(
                            {"p": given},
                            {"p": opts},
                            subject=getattr(test, "subject", None) or "ona_tili",
                            part_points=1.0,
                        )
                        return bool(mp["parts"].get("p"))
                    return False

                a_ok = _eval_subpart(stud_a, corr_a)
                b_ok = _eval_subpart(stud_b, corr_b)

                half_val = qmax / Decimal("2")
                earned = Decimal("0")
                if a_ok:
                    earned += half_val
                if b_ok:
                    earned += half_val
                is_correct = (a_ok and b_ok)
                if pcm:
                    category_scores[question.id] = int(a_ok) + int(b_ok)

                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=earned,
                        maximum=qmax,
                        is_correct=is_correct,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )
                if student_answer.is_correct != is_correct:
                    student_answer.is_correct = is_correct
                    to_update.append(student_answer)
                continue

            # -- MATCHING_MATRIX (33-35: 1, 2, 3 -> A-F) ------------------------
            if qtype == Question.QuestionType.MATCHING_MATRIX:
                student_text = (student_answer.text_answer or "").strip()
                correct_text = (question.correct_text or "").strip()

                stud_pairs = parse_matching_matrix(student_text)
                corr_pairs = parse_matching_matrix(correct_text)

                if not corr_pairs:
                    is_correct = _evaluate_text_answer(student_text, [correct_text]) if correct_text else False
                    earned = qmax if is_correct else Decimal("0")
                else:
                    from apps.tests.bmb_normalizers import score_matching_item

                    match_res = score_matching_item(stud_pairs, corr_pairs, max_points=float(qmax))
                    matched = int(match_res["correct"])
                    earned = Decimal(str(match_res["score"]))
                    is_correct = bool(match_res["is_full"])
                    if pcm:
                        category_scores[question.id] = matched

                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=earned,
                        maximum=qmax,
                        is_correct=is_correct,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )
                if student_answer.is_correct != is_correct:
                    student_answer.is_correct = is_correct
                    to_update.append(student_answer)
                continue

            # -- WRITTEN (esse ko'prigi; obyektiv ball yo'q) ------------------
            if qtype == Question.QuestionType.WRITTEN:
                if not (student_answer.written_text or "").strip():
                    question_scores.append(
                        QuestionScore(
                            question_id=question.id,
                            earned=Decimal("0"),
                            maximum=qmax,
                            is_correct=False,
                            answered=False,
                            section_code=section_code,
                            section_id=section_id,
                            kind="written",
                        )
                    )
                    continue
                submission = ExamBridgeService.submit_written(
                    student_answer, attempt.student_id
                )
                earned = (
                    ExamBridgeService.written_points(question, submission)
                    if submission is not None
                    else None
                )
                if earned is None:
                    pending_written_answers.append(student_answer)
                    question_scores.append(
                        QuestionScore(
                            question_id=question.id,
                            earned=Decimal("0"),
                            maximum=qmax,
                            is_correct=None,
                            section_code=section_code,
                            section_id=section_id,
                            kind="written",
                        )
                    )
                    if student_answer.is_correct is not None:
                        student_answer.is_correct = None
                        to_update.append(student_answer)
                else:
                    is_correct = earned >= qmax
                    question_scores.append(
                        QuestionScore(
                            question_id=question.id,
                            earned=earned,
                            maximum=qmax,
                            is_correct=is_correct,
                            section_code=section_code,
                            section_id=section_id,
                            kind="written",
                        )
                    )
                    if student_answer.is_correct != is_correct:
                        student_answer.is_correct = is_correct
                        to_update.append(student_answer)
                continue

            correct_choice_ids = correct_map.get(question.id, set())
            selected_choice_ids = selected_map.get(student_answer.id, set())

            # -- Grading logic (semantika o'zgarmagan) ----------------------
            if qtype in (Question.QuestionType.TEXT_MATCH, Question.QuestionType.SHORT_ANSWER):
                from apps.tests.bmb_diagnostics import (
                    evaluate_bmb_short_answer,
                    extract_accepted_text_variants,
                )

                q_cfg = question.config or {}
                raw_keys = extract_accepted_text_variants(question)
                if subject_eval:
                    from apps.tests.rash_subjects import check_subject_short_answer

                    is_correct = check_subject_short_answer(
                        student_answer.text_answer,
                        raw_keys,
                        subject=subject_eval,
                        case_sensitive=case_sensitive,
                        numeric_tolerance=_parse_tol(q_cfg),
                    )
                elif q_cfg.get("rash_revision"):
                    from apps.tests.rash_policy import normalize_short_answer

                    entered = normalize_short_answer(student_answer.text_answer or "")
                    is_correct = bool(entered and entered in {normalize_short_answer(key) for key in raw_keys})
                else:
                    is_correct = evaluate_bmb_short_answer(
                        student_answer.text_answer,
                        raw_keys,
                        case_sensitive=case_sensitive,
                        word_limit_rule=q_cfg.get("word_limit_rule"),
                    )
                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=qmax if is_correct else Decimal("0"),
                        maximum=qmax,
                        is_correct=is_correct,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )
            elif not selected_choice_ids:
                # Hech narsa tanlanmagan (matnli savollar yuqorida qaytdi)
                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=Decimal("0"),
                        maximum=qmax,
                        is_correct=False,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )
                if student_answer.is_correct is not False:
                    student_answer.is_correct = False
                    to_update.append(student_answer)
                continue
            elif qtype in (
                Question.QuestionType.SINGLE_CHOICE,
                Question.QuestionType.MAP_LABELING,
                Question.QuestionType.HEADING_MATCHING,
                Question.QuestionType.TRUE_FALSE_NOT_GIVEN,
                Question.QuestionType.MATCHING,
                Question.QuestionType.LEGAL_CASE_STUDY,
            ):
                is_correct = correct_choice_ids == selected_choice_ids
                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=qmax if is_correct else Decimal("0"),
                        maximum=qmax,
                        is_correct=is_correct,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )
            else:
                # Multiple choice: BARCHA to'g'ri tanlangan bo'lishi kerak
                is_correct = (
                    correct_choice_ids == selected_choice_ids
                    and len(selected_choice_ids) > 0
                )
                question_scores.append(
                    QuestionScore(
                        question_id=question.id,
                        earned=qmax if is_correct else Decimal("0"),
                        maximum=qmax,
                        is_correct=is_correct,
                        section_code=section_code,
                        section_id=section_id,
                    )
                )

            if student_answer.is_correct != is_correct:
                student_answer.is_correct = is_correct
                to_update.append(student_answer)

        # Evaluate first_choice_correct for cognitive right->wrong / wrong->right diagnostics
        from apps.tests.bmb_diagnostics import evaluate_snapshot_correct

        questions_by_id = {q.id: q for q in all_questions}
        to_update_map = {a.id: a for a in to_update}
        for ans in answers:
            q_obj = questions_by_id.get(ans.question_id)
            if q_obj is None:
                continue
            if ans.first_answer_snapshot:
                first_verdict = evaluate_snapshot_correct(
                    q_obj,
                    ans.first_answer_snapshot,
                    correct_choice_ids=correct_map.get(q_obj.id, set()),
                    gaps_by_pos=gaps_by_qid.get(q_obj.id),
                    correct_pairs=pairs_by_qid.get(q_obj.id),
                    subject_eval=subject_eval,
                )
            elif (ans.change_count or 0) == 0 and ans.is_correct is not None:
                first_verdict = bool(ans.is_correct)
            else:
                first_verdict = ans.first_choice_correct
            if first_verdict != ans.first_choice_correct:
                ans.first_choice_correct = first_verdict
                to_update_map[ans.id] = ans

        if to_update_map:
            StudentAnswer.objects.bulk_update(
                list(to_update_map.values()),
                ["is_correct", "first_choice_correct"],
            )

        # -- Kanonik agregatsiya (bitta manba: apps.tests.scoring) -----------
        agg = _aggregate_scores(question_scores, weights=profile.weights)
        section_names = {
            q.section_id: (q.section.name if q.section_id else "")
            for q in all_questions
            if q.section_id
        }
        for sec in agg.sections:
            if sec.section_id in section_names:
                sec.section_name = section_names[sec.section_id] or sec.section_code
        total_score = agg.total_earned
        max_score = agg.total_max
        correct_count = agg.correct_count
        wrong_count = agg.wrong_count
        unanswered_count = agg.unanswered_count

        # -- Foiz (vaznli; teng vaznda legacy formula bilan bir xil) ---------
        percentage = agg.weighted_percentage

        is_passed = percentage >= Decimal(str(test.pass_percentage))
        grading_status = "pending_grading" if agg.has_pending_writing else "graded"

        # -- Attempt ni yangilash -------------------------------------------
        if grading_status == "pending_grading":
            new_status = TestAttempt.Status.PENDING_GRADING
        else:
            new_status = (
                TestAttempt.Status.TIMEOUT
                if is_timeout
                else TestAttempt.Status.COMPLETED
            )
        from apps.tests.score_converter import raw_to_ielts_band, raw_to_cefr_multilevel

        # -- Rasch 1PL continuous evaluation (English excluded unless enable_rash toggled)
        from apps.tests.rasch_engine import RaschEngine
        if english_assessment and not getattr(test, "enable_rash", False):
            rasch_score, max_rasch_score, rasch_grade, rasch_explanation = Decimal("0.00"), Decimal("0.00"), "", ""
            rasch_mode = ""
        else:
            rasch_outcome = RaschEngine.evaluate_attempt_rasch(attempt, all_questions, answers_by_qid)
            rasch_score, max_rasch_score, rasch_grade, rasch_explanation = rasch_outcome
            rasch_mode = rasch_outcome.mode

        extra_fields: dict[str, Any] = {"objective_awards": {
            str(row.question_id): [str(row.earned), str(row.maximum)]
            for row in question_scores if row.kind == "objective"
        }}
        if rash:
            written_ids = {q.pk for q in all_questions if q.question_type in (
                Question.QuestionType.WRITTEN, Question.QuestionType.SPEAKING_PROMPT,
            )}
            objective = [row for row in question_scores if row.question_id not in written_ids]
            total_questions = len(objective)
            correct_count = sum(row.is_correct is True for row in objective)
            wrong_count = sum(row.answered and row.is_correct is False for row in objective)
            unanswered_count = sum(not row.answered for row in objective)
            total_score = sum((row.earned for row in objective), Decimal("0")) if pcm else Decimal(correct_count)
            max_score = sum((row.maximum for row in objective), Decimal("0")) if pcm else Decimal(total_questions)
            percentage = (total_score * 100 / max_score).quantize(Decimal("0.01")) if max_score else Decimal("0")
            if pcm and not attempt.rash_objective_categories:
                questions = {q.pk: q for q in all_questions}
                for row in objective:
                    question = questions[row.question_id]
                    steps = pcm_item_steps(
                        question, gap_count=len(gaps_by_qid.get(question.pk, {})),
                        pair_count=sum(value is not None for value in pairs_by_qid.get(question.pk, {}).values()),
                    )
                    attempt.rash_objective_categories[question_rash_label(question)] = [
                        category_scores.get(question.pk, steps if row.is_correct else 0), steps,
                    ]
                extra_fields["rash_objective_categories"] = attempt.rash_objective_categories
            band_val, cefr_val, is_passed = None, "", False
        elif attempt.trial_part_id:
            # One part is not a section: no 0–75 estimate, level or band.
            band_val, cefr_val = None, ""
            is_passed = False
        elif test.exam_type == Test.ExamType.CEFR_MULTILEVEL:
            # Multi-level has its own per-section 0–75 scale; no IELTS band.
            from apps.tests import cefr_multilevel

            names = {s.section_code.upper(): s.section_name for s in agg.sections if s.section_code}
            section_map = cefr_multilevel.score_sections(question_scores, names)
            summary = cefr_multilevel.summarize(section_map)
            overall = summary["overall"]
            band_val = None
            cefr_val = overall["level"] if overall else ""
            extra_fields["section_scores"] = cefr_multilevel.to_json(section_map)
            # Counts and raw score cover only the objective L/R items: the
            # 3 Writing tasks and 8 Speaking prompts are not "questions" and
            # their points must not be added to the raw L/R score.
            objective = [
                q for q in question_scores
                if (q.section_code or "").upper() in cefr_multilevel.OBJECTIVE_SECTIONS
            ]
            total_questions = len(objective)
            correct_count = sum(1 for q in objective if q.is_correct is True)
            wrong_count = sum(1 for q in objective if q.answered and q.is_correct is False)
            unanswered_count = sum(1 for q in objective if not q.answered)
            total_score = Decimal(correct_count)
            max_score = Decimal(total_questions)
            percentage = (
                (total_score / max_score * 100).quantize(Decimal("0.01"))
                if max_score
                else Decimal("0")
            )
            # "Passed" for Multi-level means at least B1 overall, not 60%.
            is_passed = summary["has_certificate"]
        elif test.exam_type in (Test.ExamType.IELTS_ACADEMIC, Test.ExamType.IELTS_GENERAL):
            from apps.tests.blueprints import score_ielts_sections
            from apps.tests import cefr_multilevel

            names = {s.section_code.upper(): s.section_name for s in agg.sections if s.section_code}
            ielts_summary = score_ielts_sections(
                question_scores,
                exam_type=test.exam_type,
                section_names=names,
            )
            band_val = ielts_summary["overall_band"]
            cefr_val = ielts_summary["cefr_level"]
            extra_fields["section_scores"] = cefr_multilevel.to_json(ielts_summary["sections"])
            if band_val is None:
                grading_status = "pending_grading"
                new_status = TestAttempt.Status.PENDING_GRADING
        elif english_assessment:
            band_val = raw_to_ielts_band(correct_count, total_questions=total_questions)
            cefr_val, _ = raw_to_cefr_multilevel(correct_count, max_score=total_questions)
        else:
            band_val, cefr_val = None, ""

        # -- Anti-Cheat Lite: post-submit speed-running anomaly & final trust score --
        from apps.tests.integrity import (
            MAX_INTEGRITY_EVENTS,
            compute_integrity_score,
            count_event_type,
            evaluate_speed_run_anomaly,
        )

        answered_total = max(0, total_questions - unanswered_count)
        existing_events = (
            list(attempt.integrity_events)
            if isinstance(attempt.integrity_events, list)
            else []
        )
        speed_run = evaluate_speed_run_anomaly(
            total_questions=total_questions,
            answered_count=answered_total,
            time_taken_seconds=time_taken,
        )
        if speed_run and not any(
            isinstance(ev, dict) and ev.get("type") == "speed_run_anomaly"
            for ev in existing_events
        ):
            if len(existing_events) < MAX_INTEGRITY_EVENTS:
                existing_events.append(
                    {
                        "type": "speed_run_anomaly",
                        "ts": now.isoformat(),
                        "answered": answered_total,
                        "time_sec": time_taken,
                    }
                )
        final_integrity_score = compute_integrity_score(
            tab_switch_count=int(getattr(attempt, "tab_switch_count", 0) or 0),
            copy_attempt_count=int(getattr(attempt, "copy_attempt_count", 0) or 0),
            fullscreen_exit_count=count_event_type(
                existing_events, frozenset({"fullscreen_exit"})
            ),
            speed_run_anomaly=speed_run,
        )
        extra_fields["integrity_score"] = final_integrity_score
        extra_fields["integrity_events"] = existing_events

        TestAttempt.objects.filter(id=attempt.id).update(
            **extra_fields,
            status=new_status,
            completed_at=now,
            score=total_score,
            percentage=percentage,
            is_passed=is_passed and grading_status == "graded",
            raw_score=correct_count,
            band_score=band_val,
            cefr_level=cefr_val,
            rasch_score=rasch_score,
            rasch_grade=rasch_grade,
            rasch_mode=rasch_mode,
        )

        # -- Auto-archive on completion -----------------------------------
        if getattr(test, "auto_archive_on_completion", False):
            try:
                should_archive = False
                if test.assigned_group:
                    group_students = test.assigned_group.students.all()
                    tot_students = group_students.count()
                    if tot_students > 0:
                        done_count = (
                            TestAttempt.objects.filter(
                                test=test,
                                student__in=group_students,
                                status__in=[
                                    TestAttempt.Status.COMPLETED,
                                    TestAttempt.Status.TIMEOUT,
                                ],
                            )
                            .values("student")
                            .distinct()
                            .count()
                        )
                        if done_count >= tot_students:
                            should_archive = True

                first_done = (
                    TestAttempt.objects.filter(
                        test=test,
                        status__in=[
                            TestAttempt.Status.COMPLETED,
                            TestAttempt.Status.TIMEOUT,
                        ],
                    )
                    .order_by("completed_at")
                    .first()
                )
                if first_done and first_done.completed_at:
                    if (now - first_done.completed_at).total_seconds() >= 86400:
                        should_archive = True

                if should_archive:
                    Test.objects.filter(id=test.id).update(is_active=False)
                    logger.info("Test #%s auto-archived upon group completion criteria", test.id)
            except Exception as auto_exc:
                logger.warning("Error evaluating auto-archive on test #%s: %s", test.id, auto_exc)

        # -- Result modeliga saqlash (denormalized, race-safe) --------------
        # finalize_pending_grading qayta chaqirilganda Result allaqachon
        # mavjud bo'ladi — uni yangilaymiz (qisman natijani saqlamaymiz).
        # get_or_create/update_or_create handle concurrency internally
        # (own savepoints) — never catch IntegrityError in this transaction.
        from apps.results.models import ResultSectionScore
        version = ("rash:" + rash.revision) if rash else f"{profile.name}:{profile.version}"

        result, _created = Result.objects.get_or_create(
            attempt=attempt,
            defaults={
                "student": attempt.student,
                "test": test,
                "course": test.course,
                "total_questions": total_questions,
                "correct_answers": correct_count,
                "wrong_answers": wrong_count,
                "unanswered": unanswered_count,
                "score": total_score,
                "max_score": max_score,
                "percentage": percentage,
                "is_passed": is_passed and grading_status == "graded",
                "time_taken_seconds": time_taken,
                "grading_status": grading_status,
                "objective_score": agg.objective_earned,
                "writing_score": agg.writing_earned,
                "scoring_profile": profile,
                "scoring_version": version,
                "rubric_version": ExamBridgeService._rubric_version(),
                "rasch_score": rasch_score,
                "max_rasch_score": max_rasch_score,
                "rasch_grade": rasch_grade,
                "rasch_mode": rasch_mode,
                "rasch_explanation": rasch_explanation,
            },
        )
        # Refresh path (finalize) or concurrent winner: overwrite with the
        # deterministic re-grade — same inputs always produce same outputs.
        if not _created:
            Result.objects.filter(pk=result.pk).update(
                total_questions=total_questions,
                correct_answers=correct_count,
                wrong_answers=wrong_count,
                unanswered=unanswered_count,
                score=total_score,
                max_score=max_score,
                percentage=percentage,
                is_passed=is_passed and grading_status == "graded",
                time_taken_seconds=time_taken,
                grading_status=grading_status,
                objective_score=agg.objective_earned,
                writing_score=agg.writing_earned,
                scoring_profile=profile,
                scoring_version=version,
                rubric_version=ExamBridgeService._rubric_version(),
                rasch_score=rasch_score,
                max_rasch_score=max_rasch_score,
                rasch_grade=rasch_grade,
                rasch_mode=rasch_mode,
                rasch_explanation=rasch_explanation,
            )
        # NOTE: no refresh_from_db() here — downstream code only needs
        # result.id, and callers/tests re-query for fresh values. Saves 1 query.
        if _created and agg.sections:
            ResultSectionScore.objects.bulk_create(
                [
                    ResultSectionScore(
                        result=result,
                        section_code=sec.section_code,
                        section_id=sec.section_id,
                        section_name=sec.section_name,
                        earned=sec.earned,
                        maximum=sec.maximum,
                        weight=sec.weight,
                    )
                    for sec in agg.sections
                ]
            )
        else:
            for sec in agg.sections:
                ResultSectionScore.objects.update_or_create(
                    result=result,
                    section_code=sec.section_code,
                    defaults={
                        "section_id": sec.section_id,
                        "section_name": sec.section_name,
                        "earned": sec.earned,
                        "maximum": sec.maximum,
                        "weight": sec.weight,
                    },
                )

        if rash:
            from apps.tests.rash_results import update_rash_result

            update_rash_result(attempt.pk)

        logger.info(
            "Attempt graded: id=%d, score=%s/%s, pct=%s%%, passed=%s, status=%s",
            attempt.id,
            total_score,
            max_score,
            percentage,
            is_passed,
            grading_status,
        )
        try:
            from apps.tests.mock_service import invalidate_mock_leaderboard_cache

            invalidate_mock_leaderboard_cache(test.id)
        except Exception:
            pass

        # -- Async tasks: PDF + Telegram (faqat to'liq baholanganda) --------
        # PENDING_GRADING attemptlar uchun hech qanday sertifikat/xabar
        # jo'natilmaydi — finalize() yozma baho tayyor bo'lgach dispatch qiladi.
        # is_milliy in-memory hisoblanadi (all_questions dan — query'siz).
        _is_milliy = any(
            q.section_id is not None
            or q.question_type
            in (
                Question.QuestionType.GAP_FILL,
                Question.QuestionType.MATCHING,
                Question.QuestionType.WRITTEN,
            )
            for q in all_questions
        )

        def dispatch_result_task() -> None:
            try:
                from apps.notifications.tasks import process_test_result_task

                process_test_result_task.delay(result_id=result.id)
            except Exception:
                logger.warning(
                    "Could not dispatch async task for result %d. "
                    "Is Celery/Redis running? Falling back to sync.",
                    result.id,
                )
                try:
                    _generate_certificate_sync(
                        result, is_milliy=_is_milliy, profile=profile
                    )
                except Exception:
                    logger.error(
                        "Sync certificate generation also failed for result %d",
                        result.id,
                        exc_info=True,
                    )

        from django.conf import settings

        if grading_status != "graded":
            logger.info(
                "Result %d pending written grading — dispatch deferred.",
                result.id,
            )
        elif attempt.is_preview:
            logger.info("Result %d is a staff preview — no XP/notifications.", result.id)
        elif settings.CELERY_TASK_ALWAYS_EAGER:
            dispatch_result_task()
        else:
            transaction.on_commit(dispatch_result_task)

        from apps.certificates.services.generation import (
            certificate_status as _cert_status,
        )

        attempt.status = new_status
        attempt.completed_at = now
        outcome = AttemptResult(
            attempt_id=attempt.id,
            total_questions=total_questions,
            correct_answers=correct_count,
            wrong_answers=wrong_count,
            unanswered=unanswered_count,
            score=total_score,
            max_score=max_score,
            percentage=percentage,
            is_passed=is_passed and grading_status == "graded",
            time_taken_seconds=time_taken,
            grading_status=grading_status,
            objective_score=agg.objective_earned,
            writing_score=agg.writing_earned,
            pending_written_count=len(pending_written_answers),
            certificate_status=_cert_status(
                result, is_milliy=_is_milliy, profile=profile
            ),
        )
        object.__setattr__(
            outcome,
            "_eco_sync_ctx",
            (attempt, result, answers, {q.id: q for q in all_questions}, _created),
        )
        return outcome

    @staticmethod
    def _dispatch_if_newly_eligible(attempt: TestAttempt) -> None:
        """Dispatch notifications/cert task when a COMPLETED result became
        certificate-eligible after the fact (e.g. profile verified later).

        Best-effort and idempotent: the canonical service refuses when still
        ineligible, and reuses an existing GENERATED certificate.
        """
        try:
            result = Result.objects.select_related("test").get(attempt=attempt)
        except Result.DoesNotExist:
            return
        from apps.certificates.services.generation import certificate_status

        if certificate_status(result) != "eligible":
            return
        from apps.results.models import Certificate

        if Certificate.objects.filter(
            result=result, status=Certificate.Status.GENERATED
        ).exists():
            return
        try:
            from apps.notifications.tasks import process_test_result_task

            process_test_result_task.delay(result_id=result.id)
        except Exception:
            logger.warning(
                "Could not dispatch newly-eligible task for result %d.",
                result.id,
            )
            try:
                _generate_certificate_sync(result)
            except Exception:
                logger.error(
                    "Sync certificate generation also failed for result %d",
                    result.id,
                    exc_info=True,
                )

    @staticmethod
    def _build_result_from_attempt(attempt: TestAttempt) -> AttemptResult:
        """Build AttemptResult from existing Result (for double-submit recovery)."""
        try:
            result = Result.objects.get(attempt=attempt)
            from apps.certificates.services.generation import (
                certificate_status as _cert_status,
            )

            return AttemptResult(
                attempt_id=attempt.id,
                total_questions=result.total_questions,
                correct_answers=result.correct_answers,
                wrong_answers=result.wrong_answers,
                unanswered=result.unanswered,
                score=result.score,
                max_score=result.max_score,
                percentage=result.percentage,
                is_passed=result.is_passed,
                time_taken_seconds=result.time_taken_seconds,
                rasch_score=result.rasch_score,
                max_rasch_score=result.max_rasch_score,
                rasch_grade=result.rasch_grade,
                rasch_mode=result.rasch_mode,
                rasch_explanation=result.rasch_explanation,
                grading_status=result.grading_status,
                objective_score=result.objective_score,
                writing_score=result.writing_score,
                pending_written_count=(
                    ExamWrittenBridge.objects.filter(
                        attempt=attempt, essay_submission__isnull=False
                    ).count()
                    if result.grading_status == "pending_grading"
                    else 0
                ),
                certificate_status=_cert_status(result),
            )
        except Result.DoesNotExist:
            raise ValueError("Attempt yakunlangan, lekin natija topilmadi.")

    @staticmethod
    @transaction.atomic
    def finalize_pending_grading(attempt_id: int, student: Any) -> AttemptResult:
        """Finalize, then let linked homework record the now-official grade."""
        outcome = SubmitAttemptService._finalize_pending_grading(attempt_id, student)
        try:
            from apps.courses.homework_service import homework_pending_for_attempt, sync_homework_for_attempt

            if homework_pending_for_attempt(attempt_id):
                with transaction.atomic():
                    sync_homework_for_attempt(attempt_id)
        except Exception:
            logger.exception("Homework sync after finalize failed: attempt=%s", attempt_id)
        return outcome

    @staticmethod
    def _finalize_pending_grading(attempt_id: int, student: Any) -> AttemptResult:
        """Complete a PENDING_GRADING attempt once writing is graded.

        Idempotent: repeated calls reuse the existing Result when nothing
        changed; raises ValueError while writing is still pending or the
        attempt is not in PENDING_GRADING state (invalid transition).
        """
        try:
            attempt = (
                TestAttempt.objects.select_related("test", "test__course")
                .select_for_update(of=("self",))
                .get(id=attempt_id, student=student)
            )
        except TestAttempt.DoesNotExist:
            raise ValueError("Attempt topilmadi.")
        if attempt.voided_at is not None or attempt.status == TestAttempt.Status.CANCELLED:
            raise AttemptClosedError(
                "Bekor qilingan urinishni yakunlab bo'lmaydi.",
                attempt_status=attempt.status,
            )
        if attempt.status != TestAttempt.Status.PENDING_GRADING:
            if attempt.status in (
                TestAttempt.Status.COMPLETED,
                TestAttempt.Status.TIMEOUT,
            ):
                outcome = SubmitAttemptService._build_result_from_attempt(attempt)
                SubmitAttemptService._dispatch_if_newly_eligible(attempt)
                return outcome
            raise ValueError("Bu attempt yakunlanmagan.")
        bridges = list(
            ExamWrittenBridge.objects.select_related(
                "essay_submission", "answer__question"
            ).filter(attempt=attempt)
        )
        from apps.essays.services import essay_has_grade_result

        still_pending = [
            b
            for b in bridges
            if b.essay_submission is None
            or not essay_has_grade_result(b.essay_submission)
        ]
        # Retry dispatch for submissions stuck in DRAFT (AI failure recovery).
        for b in bridges:
            sub = b.essay_submission
            if sub is not None and not essay_has_grade_result(sub):
                from apps.essays.models import EssaySubmission as _ES

                if sub.status == _ES.Status.DRAFT:
                    ExamBridgeService._dispatch(sub)
        # Also check any linked SpeakingSubmissions inside media_state before finalizing
        spk_map = (
            (attempt.media_state or {}).get("speaking_submissions") or {}
            if isinstance(attempt.media_state, dict)
            else {}
        )
        spk_ids = [
            int(v["submission_id"]) if isinstance(v, dict) and str(v.get("submission_id", "")).isdigit() else int(v)
            for v in spk_map.values()
            if (isinstance(v, dict) and str(v.get("submission_id", "")).isdigit()) or str(v or "").isdigit()
        ]
        pending_spk = 0
        if spk_ids:
            from apps.speaking.models import SpeakingSubmission

            for spk in SpeakingSubmission.objects.filter(pk__in=spk_ids):
                is_done = spk.status == SpeakingSubmission.Status.COMPLETED and (
                    spk.final_score is not None or spk.overall_band is not None or spk.teacher_score is not None
                )
                if not is_done:
                    pending_spk += 1

        if still_pending or pending_spk:
            raise ValueError(
                f"Yozma yoki og'zaki ish baholanmoqda ({len(still_pending) + pending_spk} ta kutilmoqda)."
            )
        return SubmitAttemptService._grade_attempt(attempt)


# ---------------------------------------------------------------------------
# 4. TimerService
# ---------------------------------------------------------------------------


class TimerService:
    """
    Timer boshqaruvi — vaqt holatini tekshirish va timeout amalga oshirish.

    Celery beat yoki request ichida chaqirilishi mumkin.
    """

    @staticmethod
    def check_timeout(attempt: TestAttempt) -> bool:
        """Attempt timeout bo'lganligini tekshirish."""
        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            return False

        if attempt.is_time_expired:
            SubmitAttemptService._timeout_attempt(attempt)
            return True

        return False

    @staticmethod
    def get_remaining_seconds(attempt: TestAttempt) -> int | None:
        """Qolgan vaqtni soniyalarda qaytarish."""
        return attempt.remaining_seconds
