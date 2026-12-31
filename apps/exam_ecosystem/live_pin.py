"""6-Digit PIN Live Test Session engine with frozen snapshots, HMAC shuffling & zero-key-leak serializer."""

from __future__ import annotations

import hashlib
import hmac
import io
import logging
import secrets
from datetime import timedelta
from typing import Any

import openpyxl
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent
from apps.core.spreadsheet import safe_cell

from .models import LivePinEvent, LivePinParticipant, LivePinSession, UnifiedExamResult
from .profiles import normalize_subject_code
from .rasch_pcm import calibrate_pcm_jmle, compute_dtm_scores
from .services import sync_attempt_to_unified_result
from .time_control import (
    VALID_TIME_ACTIONS,
    apply_time_control,
    compute_attempt_deadline,
    validate_duration_minutes,
)

logger = logging.getLogger(__name__)


class LivePinError(Exception):
    def __init__(self, code: str, http_status: int = 400):
        super().__init__(code)
        self.code = code
        self.http_status = http_status


class LiveQuestionStudentSerializer(serializers.Serializer):
    """Strict zero-key-leak student question serializer.

    NEVER includes correct_answer, is_correct, accepted_variants, explanation, or rubric.
    """

    id = serializers.IntegerField()
    position = serializers.IntegerField()
    question_type = serializers.CharField()
    text = serializers.CharField()
    passage = serializers.CharField(allow_blank=True, default="")
    points = serializers.FloatField(default=1.0)
    choices = serializers.ListField(child=serializers.DictField(), default=list)


def serialize_student_questions_safe(
    session: LivePinSession,
    participant: LivePinParticipant,
) -> list[dict[str, Any]]:
    """Build student-safe ordered question list from frozen_snapshot_json (zero keys leaked)."""
    snap = session.frozen_snapshot_json if isinstance(session.frozen_snapshot_json, dict) else {}
    raw_items = snap.get("questions") or []
    by_id = {int(q["id"]): q for q in raw_items if "id" in q}
    ordered_ids = [int(qid) for qid in (participant.question_order_json or []) if int(qid) in by_id]
    if not ordered_ids:
        ordered_ids = [int(q["id"]) for q in raw_items if "id" in q]

    opt_orders = participant.option_orders_json if isinstance(participant.option_orders_json, dict) else {}
    result: list[dict[str, Any]] = []
    for idx, qid in enumerate(ordered_ids, start=1):
        q = by_id[qid]
        raw_choices = q.get("choices") or []
        c_by_id = {int(c["id"]): c for c in raw_choices if "id" in c}
        c_order = [int(cid) for cid in (opt_orders.get(str(qid)) or []) if int(cid) in c_by_id]
        if not c_order:
            c_order = [int(c["id"]) for c in raw_choices if "id" in c]
        safe_choices = [
            {"id": int(cid), "text": str(c_by_id[cid].get("text") or "")}
            for cid in c_order
        ]
        ser = LiveQuestionStudentSerializer(
            data={
                "id": int(q["id"]),
                "position": idx,
                "question_type": str(q.get("question_type") or "single_choice"),
                "text": str(q.get("text") or ""),
                "passage": str(q.get("passage") or ""),
                "points": float(q.get("points") or 1.0),
                "choices": safe_choices,
            }
        )
        ser.is_valid(raise_exception=True)
        result.append(dict(ser.validated_data))
    return result


def can_manage_live_session(user: Any, session: LivePinSession) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False) or is_platform_admin(user):
        return True
    return session.host_teacher_id == user.pk


def _generate_active_unique_pin() -> str:
    for _ in range(25):
        pin = str(secrets.randbelow(900000) + 100000)
        if not LivePinSession.objects.filter(
            pin_code=pin,
            status__in=LivePinSession.ACTIVE_STATUSES,
        ).exists():
            return pin
    raise LivePinError("LIVE_PIN_GENERATION_FAILED", 500)


def _hmac_shuffle(items: list[Any], seed_text: str) -> list[Any]:
    """Deterministic HMAC-SHA256 shuffle reproducible per (session, user)."""
    key = str(settings.SECRET_KEY).encode("utf-8")
    ranked = []
    for idx, item in enumerate(items):
        msg = f"{seed_text}:{idx}:{item}".encode("utf-8")
        digest = hmac.new(key, msg, hashlib.sha256).hexdigest()
        ranked.append((digest, item))
    ranked.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in ranked]


def _build_frozen_snapshot(test: Any) -> dict[str, Any]:
    questions = list(
        test.questions.select_related("reading_passage")
        .prefetch_related("choices")
        .order_by("position", "id")
    )
    q_payload: list[dict[str, Any]] = []
    answer_keys: dict[str, Any] = {}
    for idx, q in enumerate(questions, start=1):
        choices_raw = list(q.choices.order_by("position", "id"))
        correct_ids = [c.pk for c in choices_raw if c.is_correct]
        passage_text = ""
        if getattr(q, "reading_passage", None) is not None:
            passage_text = str(getattr(q.reading_passage, "content", "") or getattr(q.reading_passage, "text", "") or "")
        elif getattr(q, "passage", ""):
            passage_text = str(q.passage)
        q_payload.append(
            {
                "id": q.pk,
                "position": q.position or idx,
                "question_type": q.question_type,
                "text": q.text,
                "passage": passage_text,
                "points": float(q.points or 1.0),
                "choices": [{"id": c.pk, "text": c.text} for c in choices_raw],
            }
        )
        answer_keys[str(q.pk)] = {
            "correct_choice_ids": correct_ids,
            "correct_text": str(getattr(q, "correct_text", "") or ""),
            "explanation": str(getattr(q, "explanation", "") or ""),
        }
    return {
        "test_id": test.pk,
        "test_title": test.title,
        "subject": test.subject,
        "captured_at": timezone.now().isoformat(),
        "questions": q_payload,
        "answer_keys": answer_keys,
    }


def _broadcast_event(session_id: int, event_payload: dict[str, Any]) -> None:
    """Broadcast event to live_pin_<session_id> group safely (no-op if Redis offline)."""
    try:
        channel_layer = get_channel_layer()
        if channel_layer is None:
            return
        async_to_sync(channel_layer.group_send)(
            f"live_pin_{session_id}",
            {"type": "live_event", "event": event_payload},
        )
    except Exception:
        logger.debug("Live WS broadcast skipped for session=%s", session_id)


def _append_event(session: LivePinSession, event_type: str, payload: dict[str, Any] | None = None) -> LivePinEvent:
    session.event_seq = int(session.event_seq or 0) + 1
    session.save(update_fields=["event_seq", "updated_at"])
    evt = LivePinEvent.objects.create(
        session=session,
        seq=session.event_seq,
        event_type=event_type,
        payload_json=payload or {},
    )
    event_dict = {
        "seq": evt.seq,
        "event_type": evt.event_type,
        "payload": evt.payload_json,
        "created_at": evt.created_at.isoformat(),
    }
    transaction.on_commit(lambda: _broadcast_event(session.pk, event_dict))
    return evt


def session_remaining_seconds(session: LivePinSession, *, now=None) -> int | None:
    if session.is_untimed or not session.deadline_at:
        return None
    if session.status in (LivePinSession.Status.ENDED, LivePinSession.Status.CALIBRATED):
        return 0
    anchor = session.paused_at if session.paused_at is not None else (now or timezone.now())
    return max(0, int((session.deadline_at - anchor).total_seconds()))


def create_live_session(
    *,
    host_teacher: Any,
    test: Any,
    title: str = "",
    group: Any = None,
    duration_minutes: Any = 120,
    is_untimed: bool = False,
    shuffle_questions: bool = True,
    shuffle_options: bool = True,
    reveal_answers: bool = False,
) -> LivePinSession:
    dur_min, untimed = validate_duration_minutes(duration_minutes, is_untimed=is_untimed)
    snapshot = _build_frozen_snapshot(test)
    subject_code = normalize_subject_code(getattr(test, "subject", None)) or "ona_tili"
    center = getattr(host_teacher, "learning_center", None)

    for _ in range(5):
        pin = _generate_active_unique_pin()
        try:
            with transaction.atomic():
                session = LivePinSession.objects.create(
                    pin_code=pin,
                    host_teacher=host_teacher,
                    center=center,
                    group=group,
                    test=test,
                    subject_code=subject_code,
                    title=(title or test.title)[:255],
                    status=LivePinSession.Status.LOBBY_OPEN,
                    duration_minutes=dur_min,
                    is_untimed=untimed,
                    shuffle_questions=bool(shuffle_questions),
                    shuffle_options=bool(shuffle_options),
                    reveal_answers=bool(reveal_answers),
                    frozen_snapshot_json=snapshot,
                )
                _append_event(
                    session,
                    LivePinEvent.EventType.LOBBY_UPDATE,
                    {"status": session.status, "participant_count": 0},
                )
                AdministrativeAuditEvent.objects.create(
                    actor_id=host_teacher.pk,
                    subject_id=session.pk,
                    action="live_session_create",
                    reason=f"Created PIN {session.pin_code}",
                    details={"pin_code": session.pin_code, "test_id": test.pk, "duration_minutes": dur_min, "is_untimed": untimed},
                )
                return session
        except IntegrityError:
            continue
    raise LivePinError("LIVE_PIN_GENERATION_FAILED", 500)


def join_live_session(pin_code: str, user: Any) -> tuple[LivePinSession, LivePinParticipant]:
    clean_pin = str(pin_code or "").strip()
    session = (
        LivePinSession.objects.select_related("test", "host_teacher")
        .filter(pin_code=clean_pin)
        .order_by("-created_at")
        .first()
    )
    if session is None:
        raise LivePinError("LIVE_PIN_NOT_FOUND", 404)

    existing = LivePinParticipant.objects.filter(session=session, user=user).first()
    if existing is not None:
        if existing.status == LivePinParticipant.Status.KICKED:
            raise LivePinError("LIVE_PIN_KICKED", 403)
        return session, existing

    if session.status in (LivePinSession.Status.ENDED, LivePinSession.Status.CALIBRATED):
        raise LivePinError("LIVE_PIN_ENDED", 409)
    if session.status == LivePinSession.Status.LOBBY_LOCKED:
        raise LivePinError("LIVE_PIN_LOCKED", 409)

    snap_questions = (session.frozen_snapshot_json or {}).get("questions") or []
    q_ids = [int(q["id"]) for q in snap_questions]
    seed = f"{session.pk}:{user.pk}"
    if session.shuffle_questions:
        q_ids = _hmac_shuffle(q_ids, f"q:{seed}")

    opt_orders: dict[str, list[int]] = {}
    for q in snap_questions:
        c_ids = [int(c["id"]) for c in (q.get("choices") or [])]
        if session.shuffle_options and len(c_ids) > 1:
            c_ids = _hmac_shuffle(c_ids, f"o:{seed}:{q['id']}")
        opt_orders[str(q["id"])] = c_ids

    from apps.tests.national_mock import safe_public_display_name

    display = safe_public_display_name(user)
    with transaction.atomic():
        participant, created = LivePinParticipant.objects.get_or_create(
            session=session,
            user=user,
            defaults={
                "display_name": display[:160],
                "status": LivePinParticipant.Status.JOINED,
                "question_order_json": q_ids,
                "option_orders_json": opt_orders,
            },
        )
        if created:
            count = session.participants.exclude(status=LivePinParticipant.Status.KICKED).count()
            _append_event(
                session,
                LivePinEvent.EventType.LOBBY_UPDATE,
                {"participant_count": count, "joined_name": participant.display_name},
            )
    return session, participant


def start_live_session(session: LivePinSession, actor: Any) -> LivePinSession:
    from apps.tests.models import TestAttempt

    now = timezone.now()
    with transaction.atomic():
        locked = LivePinSession.objects.select_for_update().get(pk=session.pk)
        if locked.status not in (LivePinSession.Status.LOBBY_OPEN, LivePinSession.Status.LOBBY_LOCKED):
            return locked

        deadline = compute_attempt_deadline(
            now,
            locked.duration_minutes,
            is_untimed=locked.is_untimed,
        )
        locked.status = LivePinSession.Status.RUNNING
        locked.started_at = now
        locked.deadline_at = deadline
        locked.save(update_fields=["status", "started_at", "deadline_at", "updated_at"])

        participants = list(
            locked.participants.exclude(status=LivePinParticipant.Status.KICKED).select_related("user")
        )
        for part in participants:
            if part.attempt_id is None:
                attempt = TestAttempt.objects.filter(
                    test=locked.test,
                    student=part.user,
                    status=TestAttempt.Status.IN_PROGRESS,
                ).first()
                if attempt is None:
                    attempt = TestAttempt.objects.create(
                        test=locked.test,
                        student=part.user,
                        status=TestAttempt.Status.IN_PROGRESS,
                        deadline_at=deadline,
                        is_untimed=locked.is_untimed,
                        classroom_group=locked.group,
                        access_source="pin_live",
                    )
                else:
                    attempt.deadline_at = deadline
                    attempt.is_untimed = locked.is_untimed
                    attempt.save(update_fields=["deadline_at", "is_untimed"])
                part.attempt = attempt
            part.status = LivePinParticipant.Status.IN_PROGRESS
            part.save(update_fields=["attempt", "status"])

        _append_event(
            locked,
            LivePinEvent.EventType.SESSION_STARTED,
            {
                "started_at": now.isoformat(),
                "deadline_at": deadline.isoformat() if deadline else None,
                "participant_count": len(participants),
            },
        )
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=locked.pk,
            action="live_session_start",
            reason=f"Started PIN {locked.pin_code}",
            details={"participant_count": len(participants)},
        )
        return locked


def control_live_session(
    session: LivePinSession,
    actor: Any,
    action: str,
    *,
    minutes: int | None = None,
    participant_id: int | None = None,
) -> LivePinSession:
    from apps.tests.models import TestAttempt
    from apps.tests.services import SubmitAttemptService

    now = timezone.now()
    clean_action = str(action or "").strip().lower()

    if clean_action == "start":
        return start_live_session(session, actor)

    with transaction.atomic():
        locked = LivePinSession.objects.select_for_update().get(pk=session.pk)

        if clean_action == "lock_lobby":
            if locked.status == LivePinSession.Status.LOBBY_OPEN:
                locked.status = LivePinSession.Status.LOBBY_LOCKED
                locked.save(update_fields=["status", "updated_at"])
                _append_event(locked, LivePinEvent.EventType.LOBBY_UPDATE, {"status": locked.status})

        elif clean_action == "unlock_lobby":
            if locked.status == LivePinSession.Status.LOBBY_LOCKED:
                locked.status = LivePinSession.Status.LOBBY_OPEN
                locked.save(update_fields=["status", "updated_at"])
                _append_event(locked, LivePinEvent.EventType.LOBBY_UPDATE, {"status": locked.status})

        elif clean_action == "pause":
            if locked.status == LivePinSession.Status.RUNNING:
                locked.status = LivePinSession.Status.PAUSED
                locked.paused_at = now
                locked.save(update_fields=["status", "paused_at", "updated_at"])
                for aid in locked.participants.filter(attempt_id__isnull=False).values_list("attempt_id", flat=True):
                    apply_time_control(aid, "pause", actor=actor, now=now)
                _append_event(locked, LivePinEvent.EventType.SESSION_PAUSED, {"paused_at": now.isoformat()})

        elif clean_action == "resume":
            if locked.status == LivePinSession.Status.PAUSED:
                delta_sec = max(0, int((now - locked.paused_at).total_seconds())) if locked.paused_at else 0
                locked.total_paused_seconds = int(locked.total_paused_seconds or 0) + delta_sec
                if locked.deadline_at is not None:
                    locked.deadline_at = locked.deadline_at + timedelta(seconds=delta_sec)
                locked.paused_at = None
                locked.status = LivePinSession.Status.RUNNING
                locked.save(update_fields=["status", "paused_at", "total_paused_seconds", "deadline_at", "updated_at"])
                for aid in locked.participants.filter(attempt_id__isnull=False).values_list("attempt_id", flat=True):
                    apply_time_control(aid, "resume", actor=actor, now=now)
                _append_event(
                    locked,
                    LivePinEvent.EventType.SESSION_RESUMED,
                    {"deadline_at": locked.deadline_at.isoformat() if locked.deadline_at else None},
                )

        elif clean_action in ("add_minutes", "set_remaining_minutes"):
            if minutes is None or int(minutes) < 1 or int(minutes) > 180:
                raise LivePinError("INVALID_MINUTES", 400)
            m = int(minutes)
            if clean_action == "add_minutes":
                delta_sec = m * 60
                base = locked.deadline_at or now
                locked.deadline_at = base + timedelta(seconds=delta_sec)
                locked.extra_seconds = int(locked.extra_seconds or 0) + delta_sec
            else:
                locked.deadline_at = now + timedelta(seconds=m * 60)
            locked.is_untimed = False
            locked.save(update_fields=["deadline_at", "extra_seconds", "is_untimed", "updated_at"])
            for aid in locked.participants.filter(attempt_id__isnull=False).values_list("attempt_id", flat=True):
                apply_time_control(aid, clean_action, actor=actor, minutes=m, now=now)
            _append_event(
                locked,
                LivePinEvent.EventType.TIME_EXTENDED,
                {
                    "minutes": m,
                    "action": clean_action,
                    "deadline_at": locked.deadline_at.isoformat() if locked.deadline_at else None,
                },
            )

        elif clean_action == "kick_participant":
            part = locked.participants.filter(pk=participant_id).first() if participant_id else None
            if part is not None:
                part.status = LivePinParticipant.Status.KICKED
                part.save(update_fields=["status"])
                _append_event(
                    locked,
                    LivePinEvent.EventType.PARTICIPANT_KICKED,
                    {"participant_id": part.pk, "user_id": part.user_id},
                )

        elif clean_action == "toggle_reveal_answers":
            locked.reveal_answers = not bool(locked.reveal_answers)
            locked.save(update_fields=["reveal_answers", "updated_at"])
            _append_event(locked, LivePinEvent.EventType.LOBBY_UPDATE, {"reveal_answers": locked.reveal_answers})

        elif clean_action == "end_session":
            locked.status = LivePinSession.Status.ENDED
            locked.ended_at = now
            locked.paused_at = None
            locked.save(update_fields=["status", "ended_at", "paused_at", "updated_at"])
            _append_event(locked, LivePinEvent.EventType.SESSION_ENDED, {"ended_at": now.isoformat()})
        else:
            _ = VALID_TIME_ACTIONS
            raise LivePinError("LIVE_INVALID_ACTION", 400)

        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=locked.pk,
            action=f"live_{clean_action}"[:40],
            reason=f"PIN {locked.pin_code}",
            details={"minutes": minutes, "participant_id": participant_id, "status": locked.status},
        )

    if clean_action == "end_session":
        # Finish all active participant attempts idempotently & mark UnifiedExamResult source_mode=pin_live
        parts = list(
            session.participants.exclude(status=LivePinParticipant.Status.KICKED).select_related("user", "attempt")
        )
        for part in parts:
            if part.attempt is not None and part.attempt.status == TestAttempt.Status.IN_PROGRESS:
                try:
                    SubmitAttemptService.execute(part.attempt_id, part.user)
                except Exception:
                    logger.exception("Live end auto-submit failed for attempt=%s", part.attempt_id)
            if part.attempt_id:
                uni = sync_attempt_to_unified_result(part.attempt_id)
                if uni is not None and uni.source_mode != UnifiedExamResult.SourceMode.PIN_LIVE:
                    uni.source_mode = UnifiedExamResult.SourceMode.PIN_LIVE
                    uni.save(update_fields=["source_mode", "updated_at"])
            if part.status != LivePinParticipant.Status.SUBMITTED:
                part.status = LivePinParticipant.Status.SUBMITTED
                part.submitted_at = now
                part.save(update_fields=["status", "submitted_at"])

    session.refresh_from_db()
    return session


def calibrate_live_session(session: LivePinSession, actor: Any, *, lang: str = "uz") -> dict[str, Any]:
    """Run Sprint 2's 1PL+PCM Rasch calibration across all session participants."""
    from apps.results.models import Result
    from apps.tests.models import StudentAnswer

    snap_questions = (session.frozen_snapshot_json or {}).get("questions") or []
    answer_keys = (session.frozen_snapshot_json or {}).get("answer_keys") or {}
    q_ids = [int(q["id"]) for q in snap_questions]
    max_scores = [max(1, int(round(float(q.get("points") or 1.0)))) for q in snap_questions]
    labels = [str(q.get("position") or (i + 1)) for i, q in enumerate(snap_questions)]

    parts = list(
        session.participants.exclude(status=LivePinParticipant.Status.KICKED)
        .filter(attempt_id__isnull=False)
        .select_related("user", "attempt")
        .order_by("id")
    )

    matrix: list[list[int]] = []
    for part in parts:
        ans_map = {
            a.question_id: a
            for a in StudentAnswer.objects.filter(attempt_id=part.attempt_id).prefetch_related("selected_choices")
        }
        row: list[int] = []
        for idx_q, qid in enumerate(q_ids):
            ans = ans_map.get(qid)
            m = max_scores[idx_q]
            earned = 0
            if ans is not None:
                key_info = answer_keys.get(str(qid)) or {}
                expected_ids = {int(cid) for cid in (key_info.get("correct_choice_ids") or [])}
                picked_ids = {c.pk for c in ans.selected_choices.all()}
                if expected_ids and picked_ids:
                    earned = m if picked_ids == expected_ids else 0
                elif ans.is_correct:
                    earned = m
            row.append(earned)
        matrix.append(row)

    cal = calibrate_pcm_jmle(matrix, max_scores, item_labels=labels, lang=lang)
    leaderboard: list[dict[str, Any]] = []
    for idx, part in enumerate(parts):
        p = cal["persons"][idx]
        uni = sync_attempt_to_unified_result(part.attempt_id)
        if uni is not None:
            uni.source_mode = UnifiedExamResult.SourceMode.PIN_LIVE
            uni.rasch_theta = p["theta"]
            uni.rasch_se = p["se"]
            uni.t_score_75 = p["t_score_75"]
            uni.grade_label = p["grade_label"]
            uni.calibration_mode = cal["calibration_mode"]
            uni.explanation_json = p["why_this_grade"]
            uni.save(
                update_fields=[
                    "source_mode",
                    "rasch_theta",
                    "rasch_se",
                    "t_score_75",
                    "grade_label",
                    "calibration_mode",
                    "explanation_json",
                    "updated_at",
                ]
            )
        res = Result.all_objects.filter(attempt_id=part.attempt_id).first()
        if res is not None:
            res.rasch_score = p["t_score_75"]
            res.rasch_grade = p["grade_label"]
            res.save(update_fields=["rasch_score", "rasch_grade"])
        leaderboard.append(
            {
                "participant_id": part.pk,
                "user_id": part.user_id,
                "display_name": part.display_name,
                "raw_score": p["raw_score"],
                "max_score": p["max_score"],
                "score_pct": p["score_pct"],
                "t_score_75": p["t_score_75"],
                "grade_label": p["grade_label"],
                "theta": p["theta"],
                "dtm_scores": compute_dtm_scores(p["t_score_75"]),
            }
        )

    leaderboard.sort(key=lambda r: (-(r["t_score_75"] or 0.0), -r["raw_score"], r["display_name"].lower()))
    for rank, row in enumerate(leaderboard, start=1):
        row["rank"] = rank

    summary = {
        "calibration_mode": cal["calibration_mode"],
        "n_participants": len(parts),
        "mu": cal["mu"],
        "sigma": cal["sigma"],
        "leaderboard": leaderboard,
        "item_diagnostics": cal["item_diagnostics"],
        "broken_key_items": cal["broken_key_items"],
    }
    with transaction.atomic():
        locked = LivePinSession.objects.select_for_update().get(pk=session.pk)
        locked.status = LivePinSession.Status.CALIBRATED
        locked.calibration_summary_json = summary
        locked.save(update_fields=["status", "calibration_summary_json", "updated_at"])
        _append_event(
            locked,
            LivePinEvent.EventType.SESSION_CALIBRATED,
            {"n_participants": len(parts), "calibration_mode": cal["calibration_mode"]},
        )
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=locked.pk,
            action="live_session_calibrate",
            reason=f"Calibrated PIN {locked.pin_code} ({len(parts)} participants)",
            details={"calibration_mode": cal["calibration_mode"], "broken_keys": len(cal["broken_key_items"])},
        )
    return summary


def build_live_session_excel(session: LivePinSession) -> bytes:
    """Export 3-sheet formula-injection-safe Excel workbook for a Live PIN session."""
    wb = openpyxl.Workbook()
    cal = session.calibration_summary_json if isinstance(session.calibration_summary_json, dict) else {}
    leaderboard = cal.get("leaderboard") or []
    diagnostics = cal.get("item_diagnostics") or []

    # Sheet 1: Leaderboard
    ws1 = wb.active
    ws1.title = "Natijalar"
    ws1.append([safe_cell(h) for h in ("#", "O'quvchi", "Xom ball", "Max", "Foiz %", "T-ball (75)", "Daraja", "Theta", "DTM 93", "DTM 63", "DTM 11")])
    for row in leaderboard:
        dtm = row.get("dtm_scores") or {}
        ws1.append(
            [
                safe_cell(row.get("rank", "")),
                safe_cell(row.get("display_name", "")),
                safe_cell(row.get("raw_score", 0)),
                safe_cell(row.get("max_score", 0)),
                safe_cell(row.get("score_pct", 0)),
                safe_cell(row.get("t_score_75", 0)),
                safe_cell(row.get("grade_label", "")),
                safe_cell(row.get("theta", 0)),
                safe_cell(dtm.get("93", 0)),
                safe_cell(dtm.get("63", 0)),
                safe_cell(dtm.get("11", 0)),
            ]
        )

    # Sheet 2: Item Diagnostics
    ws2 = wb.create_sheet("Savollar tahlili")
    ws2.append([safe_cell(h) for h in ("Savol", "Qiyinlik b", "Infit MNSQ", "Outfit MNSQ", "r_pb", "Kalit xatosi?")])
    for d in diagnostics:
        ws2.append(
            [
                safe_cell(d.get("label", "")),
                safe_cell(d.get("difficulty_b", 0)),
                safe_cell(d.get("infit_mnsq", 1)),
                safe_cell(d.get("outfit_mnsq", 1)),
                safe_cell(d.get("r_pb", 0)),
                safe_cell("HA" if d.get("broken_key_suspected") else "YO'Q"),
            ]
        )

    # Sheet 3: Session Summary
    ws3 = wb.create_sheet("Xulosa")
    ws3.append([safe_cell("PIN"), safe_cell(session.pin_code)])
    ws3.append([safe_cell("Sarlavha"), safe_cell(session.title)])
    ws3.append([safe_cell("Fan"), safe_cell(session.subject_code)])
    ws3.append([safe_cell("Holat"), safe_cell(session.status)])
    ws3.append([safe_cell("Kalibratsiya rejimi"), safe_cell(cal.get("calibration_mode", "—"))])
    ws3.append([safe_cell("Ishtirokchilar"), safe_cell(len(leaderboard))])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def get_live_state_payload(session: LivePinSession, user: Any, *, after_event_id: int = 0) -> dict[str, Any]:
    """Build student-safe polling / WS resync payload with zero answer-key leakage."""
    participant = LivePinParticipant.objects.filter(session=session, user=user).first()
    events = [
        {
            "seq": e.seq,
            "event_type": e.event_type,
            "payload": e.payload_json,
            "created_at": e.created_at.isoformat(),
        }
        for e in session.events.filter(seq__gt=max(0, int(after_event_id or 0))).order_by("seq")[:100]
    ]
    participant_count = session.participants.exclude(status=LivePinParticipant.Status.KICKED).count()

    from apps.tests.access_policy import resolve_access_bonus
    from apps.tests.national_mock import safe_public_display_name

    access_bonus = resolve_access_bonus(user, session.test, live_session=session)
    host_teacher_name = (
        safe_public_display_name(session.host_teacher)
        if session.host_teacher_id and getattr(session, "host_teacher", None) is not None
        else ""
    )

    payload: dict[str, Any] = {
        "session_id": session.pk,
        "pin_code": session.pin_code,
        "title": session.title,
        "subject_code": session.subject_code,
        "status": session.status,
        "is_untimed": bool(session.is_untimed),
        "duration_minutes": session.duration_minutes,
        "remaining_seconds": session_remaining_seconds(session),
        "is_paused": session.status == LivePinSession.Status.PAUSED,
        "reveal_answers": bool(session.reveal_answers),
        "participant_count": participant_count,
        "event_seq": int(session.event_seq or 0),
        "events": events,
        "host_teacher_name": host_teacher_name,
        "group_name": session.group.name if session.group_id and getattr(session, "group", None) else "",
        "access_bonus": access_bonus,
        "participant": None,
        "questions": [],
        "result": None,
        "review": None,
    }

    if participant is not None:
        payload["participant"] = {
            "id": participant.pk,
            "status": participant.status,
            "display_name": participant.display_name,
            "attempt_id": participant.attempt_id,
        }
        if session.status in (LivePinSession.Status.RUNNING, LivePinSession.Status.PAUSED) and participant.status != LivePinParticipant.Status.KICKED:
            # Strict zero-key-leak serializer
            payload["questions"] = serialize_student_questions_safe(session, participant)

        if session.status in (LivePinSession.Status.ENDED, LivePinSession.Status.CALIBRATED):
            cal = session.calibration_summary_json if isinstance(session.calibration_summary_json, dict) else {}
            my_row = next(
                (r for r in (cal.get("leaderboard") or []) if r.get("user_id") == user.pk),
                None,
            )
            payload["result"] = my_row
            if session.reveal_answers:
                payload["review"] = (session.frozen_snapshot_json or {}).get("answer_keys") or {}
    return payload


def get_host_snapshot(session: LivePinSession) -> dict[str, Any]:
    from django.db.models import Count

    total_q = len((session.frozen_snapshot_json or {}).get("questions") or [])
    parts = (
        session.participants.select_related("attempt")
        .annotate(answered_count=Count("attempt__answers"))
        .order_by("joined_at")
    )
    roster = [
        {
            "id": p.pk,
            "user_id": p.user_id,
            "display_name": p.display_name,
            "status": p.status,
            "attempt_id": p.attempt_id,
            "answered_count": int(getattr(p, "answered_count", 0) or 0) if p.attempt_id else 0,
            "total_questions": total_q,
        }
        for p in parts
    ]
    cal = session.calibration_summary_json if isinstance(session.calibration_summary_json, dict) else {}
    from apps.tests.national_mock import safe_public_display_name

    host_name = ""
    if session.host_teacher_id and getattr(session, "host_teacher", None) is not None:
        host_name = safe_public_display_name(session.host_teacher)
    group_name = ""
    if session.group_id and getattr(session, "group", None) is not None:
        group_name = session.group.name
    return {
        "session_id": session.pk,
        "pin_code": session.pin_code,
        "test_id": session.test_id,
        "group_id": session.group_id,
        "group_name": group_name,
        "host_teacher_id": session.host_teacher_id,
        "host_teacher_name": host_name,
        "title": session.title,
        "subject_code": session.subject_code,
        "status": session.status,
        "duration_minutes": session.duration_minutes,
        "is_untimed": bool(session.is_untimed),
        "remaining_seconds": session_remaining_seconds(session),
        "is_paused": session.status == LivePinSession.Status.PAUSED,
        "shuffle_questions": bool(session.shuffle_questions),
        "shuffle_options": bool(session.shuffle_options),
        "reveal_answers": bool(session.reveal_answers),
        "total_questions": total_q,
        "event_seq": int(session.event_seq or 0),
        "roster": roster,
        "calibration_summary": cal,
        "broken_key_items": cal.get("broken_key_items") or [],
    }
