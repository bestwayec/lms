"""Sprint 3 verification suite: 6-digit PIN Live Sessions, AsyncWebsocketConsumer & Excel export."""

from __future__ import annotations

import asyncio
import io
from decimal import Decimal

import openpyxl
import pytest
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.core.cache import cache
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import Course, StudentGroup
from apps.exam_ecosystem.live_pin import (
    _hmac_shuffle,
    create_live_session,
)
from apps.exam_ecosystem.models import LivePinSession, UnifiedExamResult
from apps.exam_ecosystem.routing import websocket_urlpatterns
from apps.tests.models import Choice, Question, StudentAnswer, Test


def _client(user=None, lang="uz"):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    c.credentials(HTTP_ACCEPT_LANGUAGE=lang)
    return c


@pytest.fixture
def s3_setup(db):
    cache.clear()
    superadmin = User.objects.create_superuser(
        email="s3_super@grandec.test",
        password="StrongPassword123!",
        first_name="Super",
        last_name="Admin",
        role=User.Role.ADMIN,
    )
    host = User.objects.create_user(
        email="s3_host@grandec.test",
        password="StrongPassword123!",
        first_name="Host",
        last_name="Teacher",
        role=User.Role.TEACHER,
    )
    other_teacher = User.objects.create_user(
        email="s3_other@grandec.test",
        password="StrongPassword123!",
        first_name="Other",
        last_name="Teacher",
        role=User.Role.TEACHER,
    )
    st1 = User.objects.create_user(
        email="s3_st1@grandec.test",
        password="StrongPassword123!",
        first_name="=EVIL()",
        last_name="Student",
        role=User.Role.STUDENT,
    )
    st2 = User.objects.create_user(
        email="s3_st2@grandec.test",
        password="StrongPassword123!",
        first_name="Ali",
        last_name="Valiyev",
        role=User.Role.STUDENT,
    )
    course = Course.objects.create(
        title="Live Course",
        slug="live-course-s3",
        description="Live testing course",
        teacher=host,
        status=Course.Status.PUBLISHED,
    )
    group = StudentGroup.objects.create(name="Live Group", teacher=host, subject="uzbek")
    group.students.add(st1, st2)

    test = Test.objects.create(
        title="Live Rasch Exam",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        time_limit_minutes=60,
    )
    questions = []
    choices_correct = []
    for pos in (1, 2, 3):
        q = Question.objects.create(
            test=test,
            text=f"Live Q{pos}?",
            question_type=Question.QuestionType.SINGLE_CHOICE,
            points=Decimal("1.00"),
            position=pos,
            explanation=f"Secret explanation {pos}",
        )
        c_ok = Choice.objects.create(question=q, text=f"Correct {pos}", is_correct=True, position=0)
        Choice.objects.create(question=q, text=f"Wrong {pos}", is_correct=False, position=1)
        questions.append(q)
        choices_correct.append(c_ok)

    return {
        "superadmin": superadmin,
        "host": host,
        "other_teacher": other_teacher,
        "st1": st1,
        "st2": st2,
        "group": group,
        "test": test,
        "questions": questions,
        "choices_correct": choices_correct,
    }


def test_pin_partial_unique_index_recycling_and_anti_enumeration(s3_setup):
    s1 = create_live_session(host_teacher=s3_setup["host"], test=s3_setup["test"], duration_minutes=60)
    pin = s1.pin_code

    # Duplicate active PIN violates partial unique constraint (savepoint protects outer test tx)
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            LivePinSession.objects.create(
                pin_code=pin,
                host_teacher=s3_setup["host"],
                test=s3_setup["test"],
                subject_code="ona_tili",
                title="Duplicate Active",
                status=LivePinSession.Status.LOBBY_OPEN,
            )

    # Once ENDED, the same PIN may be recycled safely
    s1.status = LivePinSession.Status.ENDED
    s1.save(update_fields=["status"])
    s2 = LivePinSession.objects.create(
        pin_code=pin,
        host_teacher=s3_setup["host"],
        test=s3_setup["test"],
        subject_code="ona_tili",
        title="Recycled PIN",
        status=LivePinSession.Status.LOBBY_OPEN,
    )
    assert s2.pin_code == pin

    # Anti-enumeration: 5 consecutive invalid PINs -> 429 LIVE_PIN_RATE_LIMITED
    c = _client(s3_setup["st1"], lang="en")
    for _ in range(5):
        bad = c.post("/api/v1/ecosystem/live/join/", {"pin_code": "000001"}, format="json")
        assert bad.status_code == 404
    limited = c.post("/api/v1/ecosystem/live/join/", {"pin_code": "000001"}, format="json")
    assert limited.status_code == 429
    assert limited.data["code"] == "LIVE_PIN_RATE_LIMITED"
    assert "Retry-After" in limited


def test_full_lifecycle_frozen_snapshot_zero_key_leak_rbac_and_excel(s3_setup):
    host_c = _client(s3_setup["host"])
    other_c = _client(s3_setup["other_teacher"])
    super_c = _client(s3_setup["superadmin"])
    st1_c = _client(s3_setup["st1"])
    st2_c = _client(s3_setup["st2"])

    # Create live session
    created = host_c.post(
        "/api/v1/ecosystem/live/sessions/",
        {
            "test_id": s3_setup["test"].pk,
            "group_id": s3_setup["group"].pk,
            "duration_minutes": 45,
            "shuffle_questions": True,
            "shuffle_options": True,
            "reveal_answers": False,
        },
        format="json",
    )
    assert created.status_code == 201
    pin = created.data["pin_code"]
    assert len(pin) == 6 and pin.isdigit()

    # Mutate base test question AFTER creation -> frozen snapshot MUST remain untouched
    q1 = s3_setup["questions"][0]
    q1.text = "MUTATED QUESTION TEXT"
    q1.save(update_fields=["text"])

    # Students join
    j1 = st1_c.post("/api/v1/ecosystem/live/join/", {"pin_code": pin}, format="json")
    assert j1.status_code == 200
    j2 = st2_c.post("/api/v1/ecosystem/live/join/", {"pin_code": pin}, format="json")
    assert j2.status_code == 200
    # Reproducible deterministic HMAC shuffle
    assert _hmac_shuffle([1, 2, 3], "seed-a") == _hmac_shuffle([1, 2, 3], "seed-a")

    # Non-owner teacher blocked with 403
    assert other_c.get(f"/api/v1/ecosystem/live/sessions/{pin}/host/").status_code == 403
    assert other_c.post(f"/api/v1/ecosystem/live/sessions/{pin}/control/", {"action": "start"}, format="json").status_code == 403

    # State machine: LOBBY_OPEN -> LOBBY_LOCKED -> RUNNING -> PAUSED -> RUNNING (+5m) -> ENDED -> CALIBRATED
    assert host_c.post(f"/api/v1/ecosystem/live/sessions/{pin}/control/", {"action": "lock_lobby"}, format="json").data["status"] == "LOBBY_LOCKED"
    started = host_c.post(f"/api/v1/ecosystem/live/sessions/{pin}/control/", {"action": "start"}, format="json")
    assert started.status_code == 200
    assert started.data["status"] == "RUNNING"

    # Zero-key-leak check & frozen snapshot check for active student
    state1 = st1_c.get(f"/api/v1/ecosystem/live/{pin}/state/?after_event_id=0")
    assert state1.status_code == 200
    qs = state1.data["questions"]
    assert len(qs) == 3
    for q in qs:
        assert "correct_answer" not in q
        assert "explanation" not in q
        assert "accepted_variants" not in q
        assert q["text"] != "MUTATED QUESTION TEXT"
        for ch in q["choices"]:
            assert "is_correct" not in ch
    assert state1.data["review"] is None

    # Incremental resync returns ONLY events with seq > after_event_id
    seq_now = state1.data["event_seq"]
    paused = super_c.post(f"/api/v1/ecosystem/live/sessions/{pin}/control/", {"action": "pause"}, format="json")
    assert paused.status_code == 200 and paused.data["status"] == "PAUSED"
    missed = st1_c.get(f"/api/v1/ecosystem/live/{pin}/state/?after_event_id={seq_now}")
    assert len(missed.data["events"]) >= 1
    assert all(e["seq"] > seq_now for e in missed.data["events"])

    assert super_c.post(f"/api/v1/ecosystem/live/sessions/{pin}/control/", {"action": "resume"}, format="json").data["status"] == "RUNNING"
    ext = super_c.post(f"/api/v1/ecosystem/live/sessions/{pin}/control/", {"action": "add_minutes", "minutes": 5}, format="json")
    assert ext.status_code == 200

    # Record an answer for st1 so calibration produces real scores
    attempt_id = state1.data["participant"]["attempt_id"]
    ans = StudentAnswer.objects.create(attempt_id=attempt_id, question=q1)
    ans.selected_choices.add(s3_setup["choices_correct"][0])

    # End & Calibrate (Superadmin allowed on ANY teacher's session)
    ended = super_c.post(f"/api/v1/ecosystem/live/sessions/{pin}/control/", {"action": "end_session"}, format="json")
    assert ended.status_code == 200 and ended.data["status"] == "ENDED"
    cal = super_c.post(f"/api/v1/ecosystem/live/sessions/{pin}/calibrate/", {}, format="json")
    assert cal.status_code == 200
    assert cal.data["n_participants"] == 2
    assert UnifiedExamResult.objects.filter(source_mode="pin_live", attempt_id=attempt_id).exists()

    # 3-sheet formula-injection-safe .xlsx export
    xlsx_resp = super_c.get(f"/api/v1/ecosystem/live/sessions/{pin}/export-excel/")
    assert xlsx_resp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
    assert len(wb.sheetnames) == 3
    ws1 = wb.worksheets[0]
    exported_names = [ws1.cell(r, 2).value for r in range(2, ws1.max_row + 1)]
    assert any(str(n).startswith("'=") for n in exported_names), f"Formula not escaped: {exported_names}"
    assert AdministrativeAuditEvent.objects.filter(action="live_session_calibrate").exists()


@pytest.mark.django_db(transaction=True)
def test_async_websocket_consumer_connect_ping_and_disconnect():
    host = User.objects.create_user(
        email="s3_ws_host@grandec.test",
        password="StrongPassword123!",
        first_name="WS",
        last_name="Host",
        role=User.Role.TEACHER,
    )
    other = User.objects.create_user(
        email="s3_ws_other@grandec.test",
        password="StrongPassword123!",
        first_name="WS",
        last_name="Other",
        role=User.Role.TEACHER,
    )
    course = Course.objects.create(
        title="WS Course",
        slug="ws-course-s3",
        description="WS course",
        teacher=host,
        status=Course.Status.PUBLISHED,
    )
    test = Test.objects.create(
        title="WS Exam",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
    )
    session = create_live_session(host_teacher=host, test=test, duration_minutes=30)

    async def _run():
        app = URLRouter(websocket_urlpatterns)
        comm = WebsocketCommunicator(app, f"/ws/ecosystem/live/{session.pin_code}/?after_event_id=0")
        comm.scope["user"] = host
        connected, _ = await comm.connect()
        assert connected is True
        snap_msg = await comm.receive_json_from()
        assert snap_msg["type"] == "snapshot"
        assert snap_msg["data"]["pin_code"] == session.pin_code

        await comm.send_json_to({"type": "ping"})
        pong = await comm.receive_json_from()
        assert pong == {"type": "pong"}
        await comm.disconnect()

        bad = WebsocketCommunicator(app, f"/ws/ecosystem/live/{session.pin_code}/")
        bad.scope["user"] = other
        ok, _ = await bad.connect()
        assert ok is False

    asyncio.run(_run())
