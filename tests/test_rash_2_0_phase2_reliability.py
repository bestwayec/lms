"""
Phase 2C — Exam Reliability 5.0 & Phase 2 Final Exit Gate Test Suite.

Covers:
1. Server-authoritative timer expiry, scheduled deadline enforcement, and heartbeat sync across all 5 subjects.
2. Offline answer queue batch sync, idempotent replays, and server-confirmed acknowledgement payloads.
3. Transactional & idempotent finalization (zero duplicate Attempts, Results, Certificates, XP, Notifications).
4. Multi-device conflict detection, authorized session takeover, and Web<->Telegram continuation.
5. All-5-subject pending_grading -> completed transitions, teacher essay review/override, admin regrading, and result deletion consistency.
6. Safe read-only-by-default backfill_inconsistent_results management command (--dry-run 0-write proof + synthetic fixture repair).
"""

from __future__ import annotations

import io
import json
from datetime import timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import EducationalXPEvent, Profile, User
from apps.core.tasks import check_timeout_attempts
from apps.courses.models import Course, Homework, HomeworkSubmission, StudentGroup
from apps.essays.models import EssaySubmission
from apps.essays.services import TeacherReviewService
from apps.notifications.models import NotificationLog
from apps.notifications.tasks import process_test_result_task
from apps.results.models import VOIDED, Certificate, Result
from apps.tests.attempt_admin_service import correct_answer_key, regrade_attempt
from apps.tests.models import (
    Choice,
    ExamWrittenBridge,
    GapBlank,
    MatchingOption,
    MatchingPair,
    MatchingPrompt,
    Question,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.record_removal import discard_derived_outcomes
from apps.tests.services import (
    SaveAnswerService,
    StartAttemptService,
    SubmitAttemptService,
)

pytestmark = pytest.mark.django_db

ALL_FIVE_SUBJECTS = ("uzbek", "chemistry", "biology", "law", "english")


@pytest.fixture(autouse=True)
def _clear_cache_between_tests():
    cache.clear()


def _api(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _jwt_headers(user: User) -> dict[str, str]:
    token = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {token}"}


def _build_subject_test(
    *,
    teacher: User,
    subject: str,
    title: str = "Reliability Test",
    time_limit_minutes: int = 20,
    available_until=None,
    with_written: bool = False,
    with_gap_and_matching: bool = False,
    pass_percentage: int = 60,
):
    course, _ = Course.objects.get_or_create(
        slug=f"rel-course-{subject}-{teacher.pk}",
        defaults={"title": f"Reliability {subject.title()}", "teacher": teacher},
    )
    test = Test.objects.create(
        title=f"{title} ({subject})",
        course=course,
        created_by=teacher,
        subject=subject,
        status="published",
        is_active=True,
        time_limit_minutes=time_limit_minutes,
        available_until=available_until,
        pass_percentage=pass_percentage,
        access_type="PUBLIC",
        audience_mode="PUBLIC_FREE",
        show_results_immediately=True,
    )
    q1 = Question.objects.create(test=test, text="Q1 single", question_type=Question.QuestionType.SINGLE_CHOICE, position=1, points=1)
    q1_ok = Choice.objects.create(question=q1, text="Right 1", is_correct=True, position=0)
    q1_no = Choice.objects.create(question=q1, text="Wrong 1", is_correct=False, position=1)

    q2 = Question.objects.create(test=test, text="Q2 single", question_type=Question.QuestionType.SINGLE_CHOICE, position=2, points=1)
    q2_ok = Choice.objects.create(question=q2, text="Right 2", is_correct=True, position=0)
    q2_no = Choice.objects.create(question=q2, text="Wrong 2", is_correct=False, position=1)

    extra: dict = {
        "course": course,
        "test": test,
        "q1": q1,
        "q1_ok": q1_ok,
        "q1_no": q1_no,
        "q2": q2,
        "q2_ok": q2_ok,
        "q2_no": q2_no,
    }
    pos = 3
    if with_gap_and_matching:
        q_gap = Question.objects.create(
            test=test,
            text="Gap ___ and ___",
            question_type=Question.QuestionType.GAP_FILL,
            position=pos,
            points=2,
        )
        GapBlank.objects.create(question=q_gap, position=0, answer_text="H2O")
        GapBlank.objects.create(question=q_gap, position=1, answer_text="CO2")
        pos += 1

        q_match = Question.objects.create(
            test=test,
            text="Match pairs",
            question_type=Question.QuestionType.MATCHING,
            position=pos,
            points=2,
        )
        p1 = MatchingPrompt.objects.create(question=q_match, text="Prompt A", position=0)
        o1 = MatchingOption.objects.create(question=q_match, text="Opt A", position=0)
        MatchingPair.objects.create(prompt=p1, correct_option=o1)
        pos += 1
        extra.update({"q_gap": q_gap, "q_match": q_match, "m_prompt": p1, "m_option": o1})

    if with_written:
        q_w = Question.objects.create(
            test=test,
            text="Written open essay",
            question_type=Question.QuestionType.WRITTEN,
            position=pos,
            points=10,
        )
        extra["q_written"] = q_w

    return extra


@pytest.fixture
def actors():
    teacher = User.objects.create_user(
        email="rel-teacher@example.test",
        first_name="Teacher",
        last_name="Rel",
        role="teacher",
    )
    admin = User.objects.create_user(
        email="rel-admin@example.test",
        first_name="Admin",
        last_name="Rel",
        role="admin",
        is_superuser=True,
    )
    student = User.objects.create_user(
        email="rel-student@example.test",
        first_name="Student",
        last_name="Rel",
        role="student",
        telegram_chat_id=987654321,
        telegram_identity_verified_at=timezone.now(),
    )
    Profile.objects.get_or_create(user=student)
    return {"teacher": teacher, "admin": admin, "student": student}


# ===========================================================================
# 1. Server-Authoritative Timer Expiry, Scheduled Deadline & Heartbeat
# ===========================================================================


@pytest.mark.parametrize("subject", ALL_FIVE_SUBJECTS)
def test_server_authoritative_timer_and_scheduled_deadline_rejection_all_subjects(actors, subject):
    env = _build_subject_test(
        teacher=actors["teacher"],
        subject=subject,
        time_limit_minutes=15,
        available_until=timezone.now() + timedelta(minutes=10),
    )
    client = _api(actors["student"])

    start = client.post(f"/api/tests/{env['test'].pk}/start/", {}, format="json")
    assert start.status_code in (200, 201)
    att_id = start.data["id"]
    token = start.data["session_token"]

    # Save Q1 while within time
    ok_save = client.post(
        f"/api/tests/attempts/{att_id}/save-answer/",
        {"question_id": env["q1"].pk, "choice_ids": [env["q1_ok"].pk], "session_token": token},
        format="json",
    )
    assert ok_save.status_code == 200
    assert ok_save.data["confirmed"] is True
    assert ok_save.data["revision"] >= 1
    assert ok_save.data["acknowledged_at"]

    # Heartbeat while active returns authoritative clock & confirmed question IDs
    hb = client.post(
        f"/api/tests/attempts/{att_id}/heartbeat/",
        {"session_token": token, "channel": "web"},
        format="json",
    )
    assert hb.status_code == 200
    assert hb.data["status"] == TestAttempt.Status.IN_PROGRESS
    assert hb.data["time_expired"] is False
    assert env["q1"].pk in hb.data["confirmed_question_ids"]

    # Scheduled exam deadline elapses before the 15-minute timer
    Test.objects.filter(pk=env["test"].pk).update(available_until=timezone.now() - timedelta(seconds=5))

    late_save = client.post(
        f"/api/tests/attempts/{att_id}/save-answer/",
        {"question_id": env["q2"].pk, "choice_ids": [env["q2_ok"].pk], "session_token": token},
        format="json",
    )
    assert late_save.status_code == 408
    assert late_save.data["code"] == "DEADLINE_EXCEEDED"
    assert late_save.data["deadline_exceeded"] is True
    assert late_save.data["time_expired"] is True
    assert late_save.data["confirmed"] is False

    # Attempt was auto-finalized with Q1 preserved and Q2 rejected
    att = TestAttempt.objects.get(pk=att_id)
    assert att.status == TestAttempt.Status.TIMEOUT
    result = Result.objects.get(attempt=att)
    assert result.correct_answers == 1
    assert not StudentAnswer.objects.filter(attempt=att, question=env["q2"]).exists()

    # Subsequent mutation on closed attempt returns explicit ATTEMPT_CLOSED
    after_close = client.post(
        f"/api/tests/attempts/{att_id}/save-answer/",
        {"question_id": env["q2"].pk, "choice_ids": [env["q2_ok"].pk], "session_token": token},
        format="json",
    )
    assert after_close.status_code == 400
    assert after_close.data["code"] == "ATTEMPT_CLOSED"


def test_batch_save_on_expired_timer_commits_timeout_and_rejects_late_answers(actors):
    env = _build_subject_test(teacher=actors["teacher"], subject="chemistry", time_limit_minutes=5)
    client = _api(actors["student"])
    start = client.post(f"/api/tests/{env['test'].pk}/start/", {}, format="json")
    att_id = start.data["id"]
    token = start.data["session_token"]

    # Save Q1 before expiry, then expire the timer
    assert client.post(
        f"/api/tests/attempts/{att_id}/save-answer/",
        {"question_id": env["q1"].pk, "choice_ids": [env["q1_ok"].pk], "session_token": token},
        format="json",
    ).status_code == 200
    TestAttempt.objects.filter(pk=att_id).update(started_at=timezone.now() - timedelta(minutes=6))

    late_batch = client.post(
        f"/api/tests/attempts/{att_id}/save-batch/",
        {
            "session_token": token,
            "answers": [{"question_id": env["q2"].pk, "choice_ids": [env["q2_ok"].pk], "revision": 2}],
        },
        format="json",
    )
    assert late_batch.status_code == 408
    assert late_batch.data["code"] == "ATTEMPT_EXPIRED"
    assert late_batch.data["confirmed"] is False

    # Timeout MUST have committed (not rolled back!) with Q1 preserved and Q2 absent
    att = TestAttempt.objects.get(pk=att_id)
    assert att.status == TestAttempt.Status.TIMEOUT
    assert Result.objects.filter(attempt=att).count() == 1
    assert Result.objects.get(attempt=att).correct_answers == 1


def test_heartbeat_auto_finalizes_expired_attempt(actors):
    env = _build_subject_test(teacher=actors["teacher"], subject="biology", time_limit_minutes=5)
    client = _api(actors["student"])
    start = client.post(f"/api/tests/{env['test'].pk}/start/", {}, format="json")
    att_id = start.data["id"]
    token = start.data["session_token"]

    TestAttempt.objects.filter(pk=att_id).update(started_at=timezone.now() - timedelta(minutes=7))
    hb = client.post(
        f"/api/tests/attempts/{att_id}/heartbeat/",
        {"session_token": token},
        format="json",
    )
    assert hb.status_code == 200
    assert hb.data["status"] == TestAttempt.Status.TIMEOUT
    assert hb.data["time_expired"] is True
    assert hb.data["remaining_seconds"] == 0
    assert Result.objects.filter(attempt_id=att_id).count() == 1


# ===========================================================================
# 2. Offline Queue Batch Sync, Idempotent Replays & Server-Confirmed ACKs
# ===========================================================================


def test_offline_queue_batch_sync_idempotent_replay_and_confirmation_payload(actors):
    env = _build_subject_test(
        teacher=actors["teacher"],
        subject="chemistry",
        with_gap_and_matching=True,
    )
    client = _api(actors["student"])
    start = client.post(f"/api/tests/{env['test'].pk}/start/", {}, format="json")
    att_id = start.data["id"]
    token = start.data["session_token"]

    offline_queue = {
        "session_token": token,
        "answers": [
            {"question_id": env["q1"].pk, "choice_ids": [env["q1_ok"].pk], "revision": 1},
            {"question_id": env["q_gap"].pk, "gap_answers": {"0": "H2O", "1": "CO2"}, "revision": 2},
            {"question_id": env["q_match"].pk, "matching": {str(env["m_prompt"].pk): env["m_option"].pk}, "revision": 3},
        ],
    }

    first = client.post(f"/api/tests/attempts/{att_id}/save-batch/", offline_queue, format="json")
    assert first.status_code == 200
    assert first.data["confirmed"] is True
    assert first.data["synced"] is True
    assert first.data["saved_count"] == 3
    assert first.data["attempt_last_revision"] == 3
    assert set(first.data["confirmed_question_ids"]) == {env["q1"].pk, env["q_gap"].pk, env["q_match"].pk}
    assert f"{env['q_gap'].pk}:0" in first.data["confirmed_blank_keys"]
    assert f"{env['q_gap'].pk}:1" in first.data["confirmed_blank_keys"]
    assert f"q:{env['q_gap'].pk}:blank:0" in first.data["confirmed_keys"]
    assert f"q:{env['q_match'].pk}:match:{env['m_prompt'].pk}" in first.data["confirmed_keys"]
    assert first.data["acknowledged_at"]
    assert first.data["server_time"]

    # Idempotent replay of the exact same offline queue (e.g., network drop before ACK received)
    replay = client.post(f"/api/tests/attempts/{att_id}/save-batch/", offline_queue, format="json")
    assert replay.status_code == 200
    assert replay.data["confirmed"] is True
    assert replay.data["attempt_last_revision"] == 3
    assert StudentAnswer.objects.filter(attempt_id=att_id).count() == 3

    # Stale revision strictly rejected by default (409 STALE_REVISION)
    stale_strict = client.post(
        f"/api/tests/attempts/{att_id}/save-batch/",
        {
            "session_token": token,
            "answers": [{"question_id": env["q_gap"].pk, "gap_answers": {"0": "OLD"}, "revision": 1}],
        },
        format="json",
    )
    assert stale_strict.status_code == 409
    assert stale_strict.data["code"] == "STALE_REVISION"
    assert stale_strict.data["confirmed"] is False

    # With ignore_stale=True, stale item is skipped cleanly while newer item confirms
    mixed_batch = client.post(
        f"/api/tests/attempts/{att_id}/save-batch/",
        {
            "session_token": token,
            "ignore_stale": True,
            "answers": [
                {"question_id": env["q_gap"].pk, "gap_answers": {"0": "OLD"}, "revision": 1},
                {"question_id": env["q2"].pk, "choice_ids": [env["q2_ok"].pk], "revision": 4},
            ],
        },
        format="json",
    )
    assert mixed_batch.status_code == 200
    assert mixed_batch.data["saved_count"] == 1
    assert mixed_batch.data["confirmed_question_ids"] == [env["q2"].pk]
    assert len(mixed_batch.data["skipped_stale_items"]) == 1
    assert mixed_batch.data["skipped_stale_items"][0]["question_id"] == env["q_gap"].pk


# ===========================================================================
# 3. Transactional & Idempotent Finalization (Zero Duplicates)
# ===========================================================================


def test_concurrent_duplicate_submit_and_worker_retries_produce_single_artifacts(actors, settings):
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.TELEGRAM_BOT_TOKEN = "123456:TEST_TOKEN"
    env = _build_subject_test(teacher=actors["teacher"], subject="law", time_limit_minutes=10)
    client = _api(actors["student"])

    start = client.post(f"/api/tests/{env['test'].pk}/start/", {}, format="json")
    att_id = start.data["id"]
    token = start.data["session_token"]

    # Backdate started_at by 60s so attempt satisfies anti-XP-farming MIN_SECONDS=20
    TestAttempt.objects.filter(pk=att_id).update(started_at=timezone.now() - timedelta(seconds=60))

    client.post(
        f"/api/tests/attempts/{att_id}/save-answer/",
        {"question_id": env["q1"].pk, "choice_ids": [env["q1_ok"].pk], "session_token": token},
        format="json",
    )
    client.post(
        f"/api/tests/attempts/{att_id}/save-answer/",
        {"question_id": env["q2"].pk, "choice_ids": [env["q2_ok"].pk], "session_token": token},
        format="json",
    )

    idem = f"submit-idem-{att_id}"
    r1 = client.post(
        f"/api/tests/attempts/{att_id}/submit/",
        {"session_token": token},
        format="json",
        HTTP_IDEMPOTENCY_KEY=idem,
    )
    assert r1.status_code == 200
    assert r1.data["result"]["is_passed"] is True
    assert r1.data["result"]["streak_info"]["xp_earned"] > 0

    # Replay same idempotency key (duplicate client retry)
    r2 = client.post(
        f"/api/tests/attempts/{att_id}/submit/",
        {"session_token": token},
        format="json",
        HTTP_IDEMPOTENCY_KEY=idem,
    )
    assert r2.status_code == 200
    assert r2.data["result"]["result_id"] == r1.data["result"]["result_id"]
    assert r2.data["result"]["streak_info"]["already_awarded"] is True
    assert r2.data["result"]["streak_info"]["xp_earned"] == 0

    # Race with server timeout task & direct _timeout_attempt call
    att = TestAttempt.objects.get(pk=att_id)
    SubmitAttemptService._timeout_attempt(att)
    check_timeout_attempts()

    result = Result.objects.get(attempt=att)

    # Simulate Celery worker retrying process_test_result_task 3 times
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"ok": True, "result": {"message_id": 4242}}
    mock_client_inst = MagicMock()
    mock_client_inst.__enter__.return_value.post.return_value = mock_resp
    with (
        patch("apps.notifications.services.telegram_service.httpx.Client", return_value=mock_client_inst),
        patch("apps.notifications.tasks_parent.send_parent_test_alert_task.delay"),
    ):
        for _ in range(3):
            out = process_test_result_task.run(result_id=result.pk)
            assert out["status"] == "completed"

    # Exactly 1 of every downstream artifact!
    assert TestAttempt.objects.filter(test=env["test"], student=actors["student"]).count() == 1
    assert Result.objects.filter(attempt=att).count() == 1
    assert Certificate.objects.filter(result=result).count() == 1
    assert EducationalXPEvent.objects.filter(
        user=actors["student"], event_type="test_completed", reference_id=f"attempt_{att.pk}"
    ).count() == 1
    assert NotificationLog.objects.filter(
        recipient=actors["student"],
        channel=NotificationLog.Channel.TELEGRAM,
        notification_type="test_result",
        related_test_attempt=att,
    ).count() == 1
    assert NotificationLog.objects.filter(
        recipient=actors["student"],
        channel=NotificationLog.Channel.EMAIL,
        notification_type="test_result",
        related_test_attempt=att,
    ).count() == 1
    # Verify Telegram API was only called once for test_result (plus cert message/doc once each)
    assert NotificationLog.objects.filter(
        recipient=actors["student"],
        channel=NotificationLog.Channel.TELEGRAM,
        notification_type="test_result",
        status=NotificationLog.Status.SENT,
    ).count() == 1


# ===========================================================================
# 4. Multi-Device Conflict, Authorized Takeover & Web<->Telegram Continuation
# ===========================================================================


def test_multi_device_conflict_and_authorized_session_takeover_zero_loss(actors):
    env = _build_subject_test(teacher=actors["teacher"], subject="uzbek")
    client = _api(actors["student"])

    # Device A starts & saves Q1
    start = client.post(f"/api/tests/{env['test'].pk}/start/", {}, format="json")
    att_id = start.data["id"]
    token_a = start.data["session_token"]

    assert client.post(
        f"/api/tests/attempts/{att_id}/save-answer/",
        {"question_id": env["q1"].pk, "choice_ids": [env["q1_ok"].pk], "session_token": token_a},
        format="json",
    ).status_code == 200

    # Device B executes authorized takeover
    takeover = client.post(
        f"/api/tests/attempts/{att_id}/session-takeover/",
        {"channel": "mobile_web"},
        format="json",
    )
    assert takeover.status_code == 200
    token_b = takeover.data["session_token"]
    assert token_b and token_b != token_a
    assert takeover.data["previous_token_invalidated"] is True
    assert takeover.data["confirmed_question_ids"] == [env["q1"].pk]
    assert takeover.data["confirmed_answers_count"] == 1

    # Stale Device A is blocked on save-answer, save-batch, heartbeat, AND submit
    for url, body in [
        (f"/api/tests/attempts/{att_id}/save-answer/", {"question_id": env["q2"].pk, "choice_ids": [env["q2_no"].pk], "session_token": token_a}),
        (f"/api/tests/attempts/{att_id}/save-batch/", {"session_token": token_a, "answers": [{"question_id": env["q2"].pk, "choice_ids": [env["q2_no"].pk]}]}),
        (f"/api/tests/attempts/{att_id}/heartbeat/", {"session_token": token_a}),
        (f"/api/tests/attempts/{att_id}/submit/", {"session_token": token_a}),
    ]:
        resp = client.post(url, body, format="json")
        assert resp.status_code == 409, f"Expected 409 on stale Device A call to {url}, got {resp.status_code}"
        assert resp.data["code"] == "SESSION_TAKEN_OVER"

    # Active Device B saves Q2 and submits — both Q1 (Device A) and Q2 (Device B) are scored
    assert client.post(
        f"/api/tests/attempts/{att_id}/save-answer/",
        {"question_id": env["q2"].pk, "choice_ids": [env["q2_ok"].pk], "session_token": token_b},
        format="json",
    ).status_code == 200
    sub = client.post(
        f"/api/tests/attempts/{att_id}/submit/",
        {"session_token": token_b},
        format="json",
    )
    assert sub.status_code == 200
    assert sub.data["result"]["correct_answers"] == 2
    assert Decimal(sub.data["result"]["percentage"]) == Decimal("100.00")


def test_web_to_telegram_and_telegram_to_web_continuation_without_duplicates(actors):
    # A) Web -> Telegram Mini App continuation
    env1 = _build_subject_test(teacher=actors["teacher"], subject="chemistry", title="WebToTMA")
    web_client = _api(actors["student"])
    tma_client = APIClient()
    jwt_hdr = _jwt_headers(actors["student"])

    web_start = web_client.post(f"/api/tests/{env1['test'].pk}/start/", {}, format="json")
    att1_id = web_start.data["id"]
    web_token = web_start.data["session_token"]

    assert web_client.post(
        f"/api/tests/attempts/{att1_id}/save-answer/",
        {"question_id": env1["q1"].pk, "choice_ids": [env1["q1_ok"].pk], "session_token": web_token},
        format="json",
    ).status_code == 200

    # Continue seamlessly in Telegram Mini App with explicit takeover
    tma_resume = tma_client.post(
        f"/tma/api/tests/{env1['test'].pk}/start/",
        data=json.dumps({"takeover": True}),
        content_type="application/json",
        **jwt_hdr,
    )
    assert tma_resume.status_code == 200
    tma_data = tma_resume.json()
    assert tma_data["attempt_id"] == att1_id
    assert env1["q1"].pk in tma_data["confirmed_question_ids"]
    tma_token = tma_data["session_token"]
    assert tma_token != web_token
    assert TestAttempt.objects.filter(test=env1["test"], student=actors["student"]).count() == 1

    # Old web session is now invalidated
    stale_web = web_client.post(
        f"/api/tests/attempts/{att1_id}/save-answer/",
        {"question_id": env1["q2"].pk, "choice_ids": [env1["q2_no"].pk], "session_token": web_token},
        format="json",
    )
    assert stale_web.status_code == 409
    assert stale_web.data["code"] == "SESSION_TAKEN_OVER"

    # Answer Q2 & submit idempotently from Telegram Mini App
    tma_ans = tma_client.post(
        f"/tma/api/tests/{env1['test'].pk}/answer/",
        data=json.dumps(
            {
                "attempt_id": att1_id,
                "question_id": env1["q2"].pk,
                "choice_ids": [env1["q2_ok"].pk],
                "session_token": tma_token,
            }
        ),
        content_type="application/json",
        **jwt_hdr,
    )
    assert tma_ans.status_code == 200
    assert tma_ans.json()["confirmed"] is True

    tma_sub1 = tma_client.post(
        f"/tma/api/tests/{env1['test'].pk}/submit/",
        data=json.dumps({"attempt_id": att1_id, "answers": {}, "session_token": tma_token}),
        content_type="application/json",
        HTTP_IDEMPOTENCY_KEY=f"tma-sub-{att1_id}",
        **jwt_hdr,
    )
    tma_sub2 = tma_client.post(
        f"/tma/api/tests/{env1['test'].pk}/submit/",
        data=json.dumps({"attempt_id": att1_id, "answers": {}, "session_token": tma_token}),
        content_type="application/json",
        HTTP_IDEMPOTENCY_KEY=f"tma-sub-{att1_id}",
        **jwt_hdr,
    )
    assert tma_sub1.status_code == 200
    assert tma_sub2.status_code == 200
    assert tma_sub1.json()["correct_answers"] == 2
    assert tma_sub1.json()["result_id"] == tma_sub2.json()["result_id"]
    assert Result.objects.filter(attempt_id=att1_id).count() == 1

    # B) Telegram Mini App -> Web continuation (separate student to respect free daily quota)
    student2 = User.objects.create_user(
        email="rel-student2@example.test",
        first_name="Student2",
        last_name="Rel",
        role="student",
        telegram_chat_id=987654322,
        telegram_identity_verified_at=timezone.now(),
    )
    Profile.objects.get_or_create(user=student2)
    web_client2 = _api(student2)
    jwt_hdr2 = _jwt_headers(student2)

    env2 = _build_subject_test(teacher=actors["teacher"], subject="biology", title="TMAToWeb")
    tma_start2 = tma_client.post(
        f"/tma/api/tests/{env2['test'].pk}/start/",
        data=json.dumps({}),
        content_type="application/json",
        **jwt_hdr2,
    )
    assert tma_start2.status_code == 200
    att2_id = tma_start2.json()["attempt_id"]
    tma_token2 = tma_start2.json()["session_token"]

    assert tma_client.post(
        f"/tma/api/tests/{env2['test'].pk}/answer/",
        data=json.dumps(
            {
                "attempt_id": att2_id,
                "question_id": env2["q1"].pk,
                "choice_ids": [env2["q1_ok"].pk],
                "session_token": tma_token2,
            }
        ),
        content_type="application/json",
        **jwt_hdr2,
    ).status_code == 200

    # Resume same attempt on Web (no duplicate attempt created!)
    web_resume2 = web_client2.post(f"/api/tests/{env2['test'].pk}/start/", {}, format="json")
    assert web_resume2.status_code in (200, 201)
    assert web_resume2.data["id"] == att2_id
    assert TestAttempt.objects.filter(test=env2["test"], student=student2).count() == 1

    web_takeover2 = web_client2.post(
        f"/api/tests/attempts/{att2_id}/session-takeover/",
        {"channel": "web"},
        format="json",
    )
    web_token2 = web_takeover2.data["session_token"]
    assert web_client2.post(
        f"/api/tests/attempts/{att2_id}/save-answer/",
        {"question_id": env2["q2"].pk, "choice_ids": [env2["q2_ok"].pk], "session_token": web_token2},
        format="json",
    ).status_code == 200
    web_sub2 = web_client2.post(
        f"/api/tests/attempts/{att2_id}/submit/",
        {"session_token": web_token2},
        format="json",
    )
    assert web_sub2.status_code == 200
    assert web_sub2.data["result"]["correct_answers"] == 2


# ===========================================================================
# 5. All-Subject Grading Transitions, Teacher Review, Regrade & Result Deletion
# ===========================================================================


@pytest.mark.parametrize("subject", ALL_FIVE_SUBJECTS)
def test_pending_grading_to_completed_on_teacher_essay_review_all_subjects(actors, subject):
    env = _build_subject_test(
        teacher=actors["teacher"],
        subject=subject,
        with_written=True,
        pass_percentage=60,
    )
    student = actors["student"]
    attempt = StartAttemptService.execute(test_id=env["test"].pk, student=student)
    SaveAnswerService.execute(attempt.pk, env["q1"].pk, [env["q1_ok"].pk], student=student)
    SaveAnswerService.execute(attempt.pk, env["q2"].pk, [env["q2_ok"].pk], student=student)
    SaveAnswerService.execute(
        attempt.pk,
        env["q_written"].pk,
        student=student,
        written_text="Detailed analytical written response " * 15,
    )

    with patch("apps.tests.services.ExamBridgeService._dispatch"):
        outcome = SubmitAttemptService.execute(attempt.pk, student)

    attempt.refresh_from_db()
    result = Result.objects.get(attempt=attempt)
    assert outcome.grading_status == "pending_grading"
    assert attempt.status == TestAttempt.Status.PENDING_GRADING
    assert result.grading_status == "pending_grading"
    assert result.is_passed is False
    assert Certificate.objects.filter(result=result).count() == 0

    bridge = ExamWrittenBridge.objects.get(attempt=attempt, question=env["q_written"])
    submission = bridge.essay_submission
    assert submission is not None

    # Teacher reviews the written essay -> automatically transitions attempt & result to COMPLETED/graded
    from apps.essays.models import EssayCriterionScore

    full_scores = {
        i: float(EssayCriterionScore.CRITERION_MAX_SCORES.get(i, Decimal("2.0")))
        for i in range(1, 13)
    }
    TeacherReviewService.submit_review(
        submission=submission,
        teacher=actors["admin"],
        criteria_scores=full_scores,
        teacher_comments="Well structured analysis.",
    )

    attempt.refresh_from_db()
    result.refresh_from_db()
    assert attempt.status == TestAttempt.Status.COMPLETED
    assert result.grading_status == "graded"
    assert result.writing_score > Decimal("0")
    assert result.score > Decimal("2")
    assert result.is_passed is True

    # Teacher lowers essay score on re-review -> completed result & certificate stay consistent
    cert, _ = Certificate.objects.get_or_create(
        result=result,
        defaults={
            "student": student,
            "test": env["test"],
            "course": env["course"],
            "status": Certificate.Status.GENERATED,
        },
    )
    if cert.status != Certificate.Status.GENERATED:
        Certificate.objects.filter(pk=cert.pk).update(status=Certificate.Status.GENERATED)
    TeacherReviewService.submit_review(
        submission=submission,
        teacher=actors["admin"],
        criteria_scores={i: 0.0 for i in range(1, 13)},
        teacher_comments="Revised score after moderation.",
    )
    attempt.refresh_from_db()
    result.refresh_from_db()
    cert.refresh_from_db()
    assert result.is_passed is False
    assert result.certificate_withheld is True
    assert cert.status == Certificate.Status.REVOKED


def test_teacher_override_admin_regrade_and_result_deletion_consistency(actors):
    env = _build_subject_test(teacher=actors["teacher"], subject="biology", pass_percentage=60)
    student = actors["student"]
    attempt = StartAttemptService.execute(test_id=env["test"].pk, student=student)
    SaveAnswerService.execute(attempt.pk, env["q1"].pk, [env["q1_ok"].pk], student=student)
    SaveAnswerService.execute(attempt.pk, env["q2"].pk, [env["q2_ok"].pk], student=student)
    SubmitAttemptService.execute(attempt.pk, student)

    attempt.refresh_from_db()
    result = Result.objects.get(attempt=attempt)
    assert result.is_passed is True

    cert, _ = Certificate.objects.get_or_create(
        result=result,
        defaults={
            "student": student,
            "test": env["test"],
            "course": env["course"],
            "status": Certificate.Status.GENERATED,
        },
    )
    if cert.status != Certificate.Status.GENERATED:
        Certificate.objects.filter(pk=cert.pk).update(status=Certificate.Status.GENERATED)

    # 1. Admin answer-key correction causes student to fail -> regrade revokes active certificate
    correct_answer_key(
        env["q1"].pk,
        actors["admin"],
        reason="Correction of key for Q1",
        correct_choice_ids=[env["q1_no"].pk],
    )
    result.refresh_from_db()
    cert.refresh_from_db()
    assert result.correct_answers == 1
    assert result.percentage == Decimal("50.00")
    assert result.is_passed is False
    assert result.certificate_withheld is True
    assert cert.status == Certificate.Status.REVOKED

    # Restore key and re-verify admin regrade preserves COMPLETED status
    correct_answer_key(
        env["q1"].pk,
        actors["admin"],
        reason="Restore key for Q1",
        correct_choice_ids=[env["q1_ok"].pk],
    )
    regrade_out = regrade_attempt(attempt.pk, actors["admin"], reason="Routine check")
    assert regrade_out["result_after"]["correct_answers"] == 2

    # 2. Teacher score override lowering score revokes newly active certificate
    Result.all_objects.filter(pk=result.pk).update(certificate_withheld=False)
    Certificate.objects.filter(pk=cert.pk).update(status=Certificate.Status.GENERATED, revoked_at=None)
    t_client = _api(actors["teacher"])
    patch_resp = t_client.patch(
        f"/api/tests/teacher/attempts/{attempt.pk}/update-score/",
        {"score": "0.50", "teacher_comment": "Manual moderation"},
        format="json",
    )
    assert patch_resp.status_code == 200
    assert patch_resp.data["is_passed"] is False
    cert.refresh_from_db()
    result.refresh_from_db()
    assert cert.status == Certificate.Status.REVOKED
    assert result.certificate_withheld is True

    # 3. Result deletion cleanup (discard_derived_outcomes) reverses XP, resets homework, voids attempt & result
    group = StudentGroup.objects.create(name="Bio Group", teacher=actors["teacher"])
    group.students.add(student)
    hw = Homework.objects.create(
        title="Bio HW",
        group=group,
        created_by=actors["teacher"],
        due_date=timezone.now() + timedelta(days=3),
        content_type="test",
        test=env["test"],
    )
    hw_sub = HomeworkSubmission.objects.create(
        homework=hw,
        student=student,
        test_attempt=attempt,
        result=result,
        status=HomeworkSubmission.Status.GRADED,
        is_completed=True,
    )
    EducationalXPEvent.objects.create(
        user=student,
        event_type="test_completed",
        reference_id=f"attempt_{attempt.pk}",
        xp_amount=40,
    )
    Profile.objects.filter(user=student).update(xp_points=100, weekly_xp=100)

    discard_derived_outcomes(TestAttempt.objects.filter(pk=attempt.pk), reason="Removed duplicate test result")

    attempt.refresh_from_db()
    hw_sub.refresh_from_db()
    profile = Profile.objects.get(user=student)
    assert attempt.status == TestAttempt.Status.CANCELLED
    assert attempt.voided_at is not None
    assert not Result.objects.filter(attempt=attempt).exists()
    assert Result.all_objects.get(attempt=attempt).grading_status == VOIDED
    assert hw_sub.status == HomeworkSubmission.Status.NOT_STARTED
    assert hw_sub.test_attempt is None
    assert profile.xp_points == 60
    assert not EducationalXPEvent.objects.filter(user=student, reference_id=f"attempt_{attempt.pk}").exists()

    # Teacher score override on voided attempt MUST be rejected with 409
    void_patch = t_client.patch(
        f"/api/tests/teacher/attempts/{attempt.pk}/update-score/",
        {"score": "2.00"},
        format="json",
    )
    assert void_patch.status_code == 409
    assert void_patch.data["code"] == "attempt_voided"


# ===========================================================================
# 6. Safe Dry-Run Backfill Management Command Verification
# ===========================================================================


def test_backfill_inconsistent_results_dry_run_is_zero_writes_and_apply_repairs_all(actors):
    teacher = actors["teacher"]
    student = actors["student"]

    # Fixture 1: stale_pending_grading (Uzbek written essay already TEACHER_REVIEWED, attempt stuck in PENDING_GRADING)
    env_stale = _build_subject_test(teacher=teacher, subject="uzbek", title="StalePending", with_written=True)
    att_stale = TestAttempt.objects.create(
        test=env_stale["test"],
        student=student,
        status=TestAttempt.Status.PENDING_GRADING,
        completed_at=timezone.now(),
    )
    SaveAnswerService._persist_answer(
        attempt=att_stale,
        question=env_stale["q1"],
        choice_ids=[env_stale["q1_ok"].pk],
    )
    w_ans = SaveAnswerService._persist_answer(
        attempt=att_stale,
        question=env_stale["q_written"],
        choice_ids=[],
        written_text="Insho matni " * 20,
    )
    graded_sub = EssaySubmission.objects.create(
        student=student,
        essay_text="Insho matni " * 20,
        word_count=40,
        status=EssaySubmission.Status.TEACHER_REVIEWED,
        final_score=Decimal("20.0"),
        source=EssaySubmission.Source.EXAM,
    )
    ExamWrittenBridge.objects.create(
        attempt=att_stale,
        question=env_stale["q_written"],
        answer=w_ans,
        essay_submission=graded_sub,
    )
    Result.objects.create(
        attempt=att_stale,
        student=student,
        test=env_stale["test"],
        course=env_stale["course"],
        total_questions=3,
        correct_answers=1,
        wrong_answers=0,
        unanswered=1,
        score=Decimal("1.00"),
        max_score=Decimal("12.00"),
        percentage=Decimal("8.33"),
        is_passed=False,
        grading_status="pending_grading",
    )

    # Fixture 2: orphaned_completed_attempts (Chemistry completed attempt with no Result row)
    env_orphan = _build_subject_test(teacher=teacher, subject="chemistry", title="OrphanCompleted")
    att_orphan = TestAttempt.objects.create(
        test=env_orphan["test"],
        student=student,
        status=TestAttempt.Status.COMPLETED,
        completed_at=timezone.now(),
    )
    SaveAnswerService._persist_answer(
        attempt=att_orphan,
        question=env_orphan["q1"],
        choice_ids=[env_orphan["q1_ok"].pk],
    )

    # Fixture 3: status_mismatch + invalid_active_certificates (Law voided attempt with graded result & active cert)
    env_void = _build_subject_test(teacher=teacher, subject="law", title="VoidMismatch")
    att_void = TestAttempt.objects.create(
        test=env_void["test"],
        student=student,
        status=TestAttempt.Status.CANCELLED,
        voided_at=timezone.now(),
        void_reason="Cheating confirmed",
    )
    res_void = Result.objects.create(
        attempt=att_void,
        student=student,
        test=env_void["test"],
        course=env_void["course"],
        total_questions=2,
        correct_answers=2,
        wrong_answers=0,
        unanswered=0,
        score=Decimal("2.00"),
        max_score=Decimal("2.00"),
        percentage=Decimal("100.00"),
        is_passed=True,
        grading_status="graded",
    )
    cert_bad = Certificate.objects.create(
        result=res_void,
        student=student,
        test=env_void["test"],
        course=env_void["course"],
        status=Certificate.Status.GENERATED,
    )

    # Fixture 4: score_mismatch (Biology attempt score != Result score)
    env_score = _build_subject_test(teacher=teacher, subject="biology", title="ScoreMismatch")
    att_score = TestAttempt.objects.create(
        test=env_score["test"],
        student=student,
        status=TestAttempt.Status.COMPLETED,
        completed_at=timezone.now(),
        score=Decimal("2.00"),
        percentage=Decimal("100.00"),
        is_passed=True,
    )
    res_score = Result.objects.create(
        attempt=att_score,
        student=student,
        test=env_score["test"],
        course=env_score["course"],
        total_questions=2,
        correct_answers=2,
        wrong_answers=0,
        unanswered=0,
        score=Decimal("1.00"),
        max_score=Decimal("2.00"),
        percentage=Decimal("50.00"),
        is_passed=False,
        grading_status="graded",
    )

    # Mutual exclusion guard
    with pytest.raises(CommandError):
        call_command("backfill_inconsistent_results", dry_run=True, apply=True)

    # Run DEFAULT dry-run and prove ZERO DB writes!
    stdout = io.StringIO()
    with CaptureQueriesContext(connection) as queries:
        call_command("backfill_inconsistent_results", format="json", stdout=stdout)

    write_sql = [
        q["sql"]
        for q in queries
        if q["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
    ]
    assert write_sql == [], f"Dry-run MUST NOT perform DB writes, found: {write_sql}"

    dry_summary = json.loads(stdout.getvalue())
    assert dry_summary["mode"] == "dry_run"
    assert dry_summary["repaired_count"] == 0
    assert dry_summary["counts"]["stale_pending_grading"] == 1
    assert dry_summary["counts"]["orphaned_completed_attempts"] == 1
    assert dry_summary["counts"]["status_mismatch"] == 1
    assert dry_summary["counts"]["score_mismatch"] == 1
    assert dry_summary["counts"]["invalid_active_certificates"] == 1
    assert dry_summary["total_inconsistent"] == 5

    # Verify DB untouched after dry-run
    att_stale.refresh_from_db()
    assert att_stale.status == TestAttempt.Status.PENDING_GRADING
    assert not Result.all_objects.filter(attempt=att_orphan).exists()

    # Now execute explicit --apply on the synthetic test fixtures
    apply_out = io.StringIO()
    call_command("backfill_inconsistent_results", apply=True, json=True, stdout=apply_out)
    apply_summary = json.loads(apply_out.getvalue())
    assert apply_summary["mode"] == "apply"
    assert apply_summary["repaired_count"] == 5
    assert apply_summary["errors"] == []

    # Verify every single fixture was repaired consistently
    att_stale.refresh_from_db()
    assert att_stale.status == TestAttempt.Status.COMPLETED
    assert Result.objects.get(attempt=att_stale).grading_status == "graded"

    assert Result.objects.filter(attempt=att_orphan).count() == 1

    res_void.refresh_from_db()
    cert_bad.refresh_from_db()
    assert res_void.grading_status == VOIDED
    assert cert_bad.status == Certificate.Status.REVOKED

    res_score.refresh_from_db()
    assert res_score.score == Decimal("2.00")
    assert res_score.percentage == Decimal("100.00")
    assert res_score.is_passed is True

    # Follow-up dry-run MUST report 0 inconsistencies
    verify_out = io.StringIO()
    call_command("backfill_inconsistent_results", format="json", stdout=verify_out)
    assert json.loads(verify_out.getvalue())["total_inconsistent"] == 0
