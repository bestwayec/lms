"""Anti-Cheat Lite & Exam Integrity Engine.

Provides:
- Deterministic integrity score calculation (0–100) from bounded telemetry events
  plus post-submit speed-running anomaly detection.
- Student-owned, rate-limited telemetry endpoint (`POST /api/v1/attempts/<id>/integrity-event/`).
- Progressive proctor threshold enforcement (`test.max_tab_switches`) with clean auto-submit.
"""

from __future__ import annotations

import logging
from typing import Any

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tests.models import TestAttempt

logger = logging.getLogger(__name__)

MAX_INTEGRITY_EVENTS = 50
ALLOWED_INTEGRITY_EVENTS = frozenset(
    {
        "tab_hidden",
        "window_blur",
        "copy_attempt",
        "paste_attempt",
        "fullscreen_exit",
    }
)
TAB_SWITCH_EVENTS = frozenset({"tab_hidden", "window_blur"})
COPY_PASTE_EVENTS = frozenset({"copy_attempt", "paste_attempt"})

SPEED_RUN_MIN_ANSWERED_RATIO = 0.70
SPEED_RUN_MAX_AVG_SECONDS = 2.5
SPEED_RUN_MIN_QUESTIONS = 3


def trust_level_for_score(score: int | None) -> str:
    val = 100 if score is None else int(score)
    if val >= 85:
        return "high"
    if val >= 60:
        return "medium"
    return "low"


def evaluate_speed_run_anomaly(
    *,
    total_questions: int,
    answered_count: int,
    time_taken_seconds: int | float,
) -> bool:
    """Detect implausibly fast exam completion (>=70% answered at <2.5s/question)."""
    if total_questions < SPEED_RUN_MIN_QUESTIONS or answered_count < SPEED_RUN_MIN_QUESTIONS:
        return False
    ratio = answered_count / float(total_questions)
    if ratio < SPEED_RUN_MIN_ANSWERED_RATIO:
        return False
    avg_sec = max(0.0, float(time_taken_seconds)) / float(answered_count)
    return avg_sec < SPEED_RUN_MAX_AVG_SECONDS


def compute_integrity_score(
    *,
    tab_switch_count: int = 0,
    copy_attempt_count: int = 0,
    fullscreen_exit_count: int = 0,
    speed_run_anomaly: bool = False,
) -> int:
    """Compute bounded 0..100 trust score for an exam attempt."""
    score = 100
    score -= max(0, int(tab_switch_count)) * 12
    score -= max(0, int(copy_attempt_count)) * 8
    score -= max(0, int(fullscreen_exit_count)) * 5
    if speed_run_anomaly:
        score -= 25
    return max(0, min(100, score))


def count_event_type(events: Any, event_types: frozenset[str]) -> int:
    if not isinstance(events, list):
        return 0
    return sum(
        1
        for item in events
        if isinstance(item, dict) and item.get("type") in event_types
    )


def serialize_attempt_integrity(attempt: TestAttempt | None) -> dict[str, Any]:
    if attempt is None:
        return {
            "integrity_score": 100,
            "trust_level": "high",
            "tab_switch_count": 0,
            "copy_attempt_count": 0,
            "auto_submitted_for_integrity": False,
            "max_tab_switches": None,
            "events_count": 0,
            "speed_run_flagged": False,
        }
    score = int(getattr(attempt, "integrity_score", 100) if getattr(attempt, "integrity_score", None) is not None else 100)
    events = getattr(attempt, "integrity_events", None)
    events_list = events if isinstance(events, list) else []
    speed_flagged = any(
        isinstance(ev, dict) and ev.get("type") == "speed_run_anomaly"
        for ev in events_list
    )
    test = getattr(attempt, "test", None)
    return {
        "integrity_score": score,
        "trust_level": trust_level_for_score(score),
        "tab_switch_count": int(getattr(attempt, "tab_switch_count", 0) or 0),
        "copy_attempt_count": int(getattr(attempt, "copy_attempt_count", 0) or 0),
        "auto_submitted_for_integrity": bool(getattr(attempt, "auto_submitted_for_integrity", False)),
        "max_tab_switches": getattr(test, "max_tab_switches", None) if test else None,
        "events_count": len(events_list),
        "speed_run_flagged": speed_flagged,
    }


def _check_integrity_rate_limit(user_id: int, attempt_id: int, limit: int = 60, window_seconds: int = 60) -> bool:
    key = f"exam-integrity-rl:{user_id}:{attempt_id}"
    if cache.add(key, 1, timeout=window_seconds):
        return True
    try:
        cnt = cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=window_seconds)
        return True
    return cnt <= limit


class AttemptIntegrityEventView(APIView):
    """POST /api/v1/attempts/<attempt_id>/integrity-event/ — Anti-Cheat Lite telemetry."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, attempt_id: int) -> Response:
        if not _check_integrity_rate_limit(request.user.id, attempt_id):
            return Response(
                {"error": "Juda ko'p so'rov.", "code": "RATE_LIMITED"},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        data = request.data if isinstance(request.data, dict) else {}
        event_type = str(data.get("event_type") or data.get("type") or "").strip().lower()
        if event_type not in ALLOWED_INTEGRITY_EVENTS:
            return Response(
                {
                    "error": "Noto'g'ri integrity hodisa turi.",
                    "code": "INVALID_EVENT_TYPE",
                    "allowed": sorted(ALLOWED_INTEGRITY_EVENTS),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        auto_submit_needed = False
        result_id: int | None = None

        with transaction.atomic():
            attempt = (
                TestAttempt.objects.select_for_update(of=("self",))
                .select_related("test")
                .filter(pk=attempt_id)
                .first()
            )
            if attempt is None:
                return Response(
                    {"error": "Urinish topilmadi.", "code": "NOT_FOUND"},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if attempt.student_id != request.user.id:
                return Response(
                    {"error": "Bu urinish sizga tegishli emas.", "code": "FORBIDDEN"},
                    status=status.HTTP_403_FORBIDDEN,
                )
            if attempt.status != TestAttempt.Status.IN_PROGRESS:
                return Response(
                    {
                        "error": "Bu urinish faol emas.",
                        "code": "ATTEMPT_CLOSED",
                        "status": attempt.status,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

            now_iso = timezone.now().isoformat()
            events = list(attempt.integrity_events) if isinstance(attempt.integrity_events, list) else []
            if len(events) < MAX_INTEGRITY_EVENTS:
                events.append({"type": event_type, "ts": now_iso})

            if event_type in TAB_SWITCH_EVENTS:
                attempt.tab_switch_count = min(32767, int(attempt.tab_switch_count or 0) + 1)
                attempt.violation_count = min(32767, int(attempt.violation_count or 0) + 1)
            elif event_type in COPY_PASTE_EVENTS:
                attempt.copy_attempt_count = min(32767, int(attempt.copy_attempt_count or 0) + 1)

            fs_exits = count_event_type(events, frozenset({"fullscreen_exit"}))
            attempt.integrity_events = events
            attempt.integrity_score = compute_integrity_score(
                tab_switch_count=attempt.tab_switch_count,
                copy_attempt_count=attempt.copy_attempt_count,
                fullscreen_exit_count=fs_exits,
            )

            max_tabs = getattr(attempt.test, "max_tab_switches", None)
            is_practice = (
                getattr(attempt, "mode", None) == TestAttempt.Mode.PRACTICE
                or getattr(attempt, "study_mode", "") == "practice"
            )
            if (
                not is_practice
                and max_tabs is not None
                and int(max_tabs) > 0
                and attempt.tab_switch_count >= int(max_tabs)
            ):
                attempt.auto_submitted_for_integrity = True
                attempt.cheating_detected = True
                auto_submit_needed = True

            attempt.save(
                update_fields=[
                    "integrity_events",
                    "integrity_score",
                    "tab_switch_count",
                    "copy_attempt_count",
                    "violation_count",
                    "auto_submitted_for_integrity",
                    "cheating_detected",
                ]
            )
            payload = {
                "recorded": True,
                "event_type": event_type,
                "integrity_score": attempt.integrity_score,
                "trust_level": trust_level_for_score(attempt.integrity_score),
                "tab_switch_count": attempt.tab_switch_count,
                "copy_attempt_count": attempt.copy_attempt_count,
                "max_tab_switches": max_tabs,
                "events_count": len(events),
                "auto_submitted": False,
                "status": attempt.status,
            }

        if auto_submit_needed:
            from apps.results.models import Result
            from apps.tests.services import SubmitAttemptService

            try:
                SubmitAttemptService.execute(
                    attempt_id=attempt_id,
                    student=request.user,
                )
                result_id = (
                    Result.objects.filter(attempt_id=attempt_id)
                    .values_list("id", flat=True)
                    .first()
                )
                payload["auto_submitted"] = True
                payload["status"] = TestAttempt.Status.COMPLETED
                payload["result_id"] = result_id
                # Refresh post-submit integrity score in case speed-run also triggered
                fresh = TestAttempt.objects.filter(pk=attempt_id).values("integrity_score", "status").first()
                if fresh:
                    payload["integrity_score"] = fresh["integrity_score"]
                    payload["trust_level"] = trust_level_for_score(fresh["integrity_score"])
                    payload["status"] = fresh["status"]
            except Exception as exc:
                logger.warning("Integrity auto-submit failed for attempt=%s: %s", attempt_id, exc)

        return Response(payload, status=status.HTTP_200_OK)
