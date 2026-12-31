"""Comprehensive tests for 1-Click Browser Telegram Login, 0-Click TMA Auto-Login,
Locale Sync, Anti-Cheat Lite Integrity Engine, Deterministic Shuffling, and N+1 Query Bounds.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlencode

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.services.telegram_auth import (
    approve_bot_auth_session,
    hash_session_token,
)
from apps.courses.models import Course
from apps.notifications.bot.handlers import _handle_auth_token
from apps.notifications.models import TelegramAuthToken
from apps.tests.integrity import MAX_INTEGRITY_EVENTS
from apps.tests.models import (
    Choice,
    ErrorNotebookEntry,
    Question,
    ReadingPassage,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.services import StartAttemptService, SubmitAttemptService

User = get_user_model()
BOT_TOKEN = "987654321:TEST_BOT_TOKEN_DO_NOT_LEAK_XYZ987654321"


def _sign_webapp(
    user_obj: dict,
    *,
    auth_date: int | None = None,
    bot_token: str = BOT_TOKEN,
    start_param: str = "",
) -> str:
    params = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "user": json.dumps(user_obj, separators=(",", ":")),
    }
    if start_param:
        params["start_param"] = start_param
    check_string = "\n".join(f"{k}={params[k]}" for k in sorted(params.keys()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    params["hash"] = hmac.new(secret_key, check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    return urlencode(params)


@pytest.fixture(autouse=True)
def _tg_settings(settings):
    settings.TELEGRAM_BOT_TOKEN = BOT_TOKEN
    settings.TELEGRAM_BOT_NAME = "grandec_uz_bot"
    settings.FRONTEND_URL = "https://grandec.uz"
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db(transaction=True)
class TestZeroClickTmaAndOneClickBrowserLogin:
    def test_tma_webapp_hmac_valid_tampered_and_expired(self):
        client = APIClient()
        valid = _sign_webapp(
            {"id": 77112233, "first_name": "Dilnoza", "username": "dilnoza_uz", "language_code": "uz"}
        )
        r1 = client.post("/api/v1/auth/telegram/webapp/", data={"init_data": valid}, format="json")
        assert r1.status_code == 200
        assert r1.data["tokens"]["access"]
        assert r1.data["tokens"]["refresh"]
        assert r1.data["user"]["telegram_chat_id"] == 77112233
        assert BOT_TOKEN not in json.dumps(r1.data)

        # Reloading TMA WebView with the same valid initData succeeds cleanly (no broken loop)
        r_reload = client.post("/api/v1/auth/telegram/webapp/", data={"init_data": valid}, format="json")
        assert r_reload.status_code == 200
        assert r_reload.data["user"]["id"] == r1.data["user"]["id"]
        assert r_reload.data["is_new_user"] is False

        # Tampered signature rejected cleanly without leaking bot token
        tampered = valid.replace("Dilnoza", "Attacker")
        r_bad = client.post("/api/v1/auth/telegram/webapp/", data={"init_data": tampered}, format="json")
        assert r_bad.status_code == 401
        assert r_bad.data["code"] == "INVALID_SIGNATURE"
        assert BOT_TOKEN not in json.dumps(r_bad.data)

        # Expired auth_date (> 24h) rejected cleanly
        expired = _sign_webapp(
            {"id": 77112234, "first_name": "Expired"},
            auth_date=int(time.time()) - 90_000,
        )
        r_exp = client.post("/api/v1/auth/telegram/webapp/", data={"init_data": expired}, format="json")
        assert r_exp.status_code == 401
        assert r_exp.data["code"] == "AUTH_DATE_EXPIRED"

    def test_browser_deeplink_uz_locale_magic_exchange_single_use_and_bot_reply(self):
        client = APIClient()
        start = client.post("/api/v1/auth/telegram/bot-session/", data={"lang": "uz"}, format="json")
        assert start.status_code == 201
        raw_token = start.data["session_token"]
        assert start.data["lang"] == "uz"
        assert start.data["bot_url"] == f"https://t.me/grandec_uz_bot?start=auth_{raw_token}"

        row = TelegramAuthToken.objects.get(token_hash=hash_session_token(raw_token))
        assert row.lang == "uz"
        assert row.exchange_code_hash is None

        # Simulate bot handling /start auth_<token> when user's Telegram app UI is Russian ("ru")
        # Session's explicit lang="uz" MUST win over Russian Telegram client language!
        reply_mock = AsyncMock()
        fake_update = SimpleNamespace(
            effective_user=SimpleNamespace(
                id=77223344,
                first_name="Javohir",
                last_name="Karimov",
                username="javohir_dev",
                language_code="ru",
            ),
            message=SimpleNamespace(reply_text=reply_mock),
        )
        fake_ctx = SimpleNamespace(user_data={})
        asyncio.run(_handle_auth_token(fake_update, fake_ctx, f"auth_{raw_token}"))

        reply_mock.assert_awaited_once()
        sent_text = reply_mock.await_args.args[0]
        sent_markup = reply_mock.await_args.kwargs["reply_markup"]
        # Uzbek confirmation message & buttons (not Russian!)
        assert "Kirish tasdiqlandi" in sent_text
        assert "Вход подтверждён" not in sent_text

        return_btn = sent_markup.inline_keyboard[0][0]
        mini_app_btn = sent_markup.inline_keyboard[1][0]
        assert "Saytga qaytish" in return_btn.text
        assert return_btn.url.startswith("https://grandec.uz/login?tg_exchange=")
        assert mini_app_btn.web_app.url == "https://grandec.uz/"

        exchange_code = return_btn.url.split("tg_exchange=", 1)[1]
        assert len(exchange_code) >= 24

        # DB stores ONLY SHA-256 hash of exchange_code (never raw secret)
        row.refresh_from_db()
        assert row.exchange_code_hash == hash_session_token(exchange_code)
        assert exchange_code not in (row.exchange_code_hash or "")

        # First exchange logs user in cleanly (200)
        ex1 = client.post(
            "/api/v1/auth/telegram/bot-exchange/",
            data={"code": exchange_code},
            format="json",
        )
        assert ex1.status_code == 200
        assert ex1.data["status"] == "APPROVED"
        assert ex1.data["tokens"]["access"]
        assert ex1.data["tokens"]["refresh"]
        assert ex1.data["user"]["telegram_chat_id"] == 77223344

        # Replay of exact same exchange_code MUST fail (401)
        ex2 = client.post(
            "/api/v1/auth/telegram/bot-exchange/",
            data={"code": exchange_code},
            format="json",
        )
        assert ex2.status_code == 401
        assert "tokens" not in ex2.data

        # Original polling token also reports CONSUMED (no double token issuance)
        poll_after = client.get(f"/api/v1/auth/telegram/bot-session/{raw_token}/")
        assert poll_after.status_code == 410
        assert poll_after.data["status"] == "CONSUMED"

    def test_expired_exchange_code_rejected(self):
        client = APIClient()
        start = client.post("/api/v1/auth/telegram/bot-session/", data={"lang": "uz"}, format="json")
        raw_token = start.data["session_token"]
        outcome, sess, _ = approve_bot_auth_session(
            raw_token,
            {"id": 77223355, "first_name": "ExpiredUser", "language_code": "uz"},
            expected_purpose="LOGIN",
        )
        assert outcome == "approved"
        raw_code = getattr(sess, "_raw_exchange_code")

        TelegramAuthToken.objects.filter(pk=sess.pk).update(
            exchange_expires_at=timezone.now() - timedelta(seconds=5)
        )
        resp = client.post(
            "/api/v1/auth/telegram/bot-exchange/",
            data={"code": raw_code},
            format="json",
        )
        assert resp.status_code == 401
        assert resp.data["code"] == "EXCHANGE_EXPIRED"


@pytest.mark.django_db
class TestDeterministicShufflingIntegrityAndQueryBounds:
    def _create_exam(
        self,
        *,
        num_questions: int = 12,
        shuffle_questions: bool = False,
        shuffle_options: bool = False,
        max_tab_switches: int | None = None,
        with_passage: bool = False,
    ) -> tuple[Test, list[Question], dict[int, int]]:
        teacher = User.objects.create_user(
            email=f"teacher_opt_{num_questions}_{int(shuffle_questions)}_{max_tab_switches}@example.com",
            password="StrongPassword123!",
            role=User.Role.TEACHER,
            first_name="Ustoz",
        )
        course = Course.objects.create(
            title="Opt Course",
            description="desc",
            teacher=teacher,
            status=Course.Status.PUBLISHED,
        )
        test = Test.objects.create(
            course=course,
            created_by=teacher,
            title="Opt Exam",
            subject="uzbek",
            time_limit_minutes=60,
            max_attempts=0,
            shuffle_questions=shuffle_questions,
            shuffle_choices=shuffle_options,
            shuffle_options=shuffle_options,
            max_tab_switches=max_tab_switches,
            is_active=True,
            is_free=True,
            audience_mode=Test.AudienceMode.PUBLIC_FREE,
            status=Test.Status.PUBLISHED,
        )
        passage = (
            ReadingPassage.objects.create(
                test=test,
                title="Shared Passage",
                content="Passage body text for grouped questions.",
                order=1,
            )
            if with_passage
            else None
        )
        questions: list[Question] = []
        correct_choice_by_qid: dict[int, int] = {}
        for idx in range(1, num_questions + 1):
            rp = passage if (with_passage and 3 <= idx <= 5) else None
            q = Question.objects.create(
                test=test,
                text=f"Question {idx}?",
                question_type=Question.QuestionType.SINGLE_CHOICE,
                points=1,
                position=idx,
                reading_passage=rp,
            )
            choices = Choice.objects.bulk_create(
                [
                    Choice(question=q, text=f"Opt {j}", is_correct=(j == 0), position=j)
                    for j in range(4)
                ]
            )
            questions.append(q)
            correct_choice_by_qid[q.id] = choices[0].id
        return test, questions, correct_choice_by_qid

    def test_deterministic_shuffling_passage_grouping_and_accurate_grading(self):
        test, questions, correct_map = self._create_exam(
            num_questions=12,
            shuffle_questions=True,
            shuffle_options=True,
            with_passage=True,
        )
        s1 = User.objects.create_user(email="shuf_s1@example.com", password="StrongPassword123!", role=User.Role.STUDENT)
        s2 = User.objects.create_user(email="shuf_s2@example.com", password="StrongPassword123!", role=User.Role.STUDENT)

        a1 = StartAttemptService.execute(test.id, s1)
        a2 = StartAttemptService.execute(test.id, s2)
        assert a1.shuffle_seed and a2.shuffle_seed
        assert a1.shuffle_seed != a2.shuffle_seed

        c1 = APIClient()
        c1.force_authenticate(user=s1)
        c2 = APIClient()
        c2.force_authenticate(user=s2)

        d1_first = c1.get(f"/api/tests/attempts/{a1.id}/")
        d1_reload = c1.get(f"/api/tests/attempts/{a1.id}/")
        d2_first = c2.get(f"/api/tests/attempts/{a2.id}/")
        assert d1_first.status_code == 200
        assert d1_reload.status_code == 200
        assert d2_first.status_code == 200

        order1 = [q["id"] for q in d1_first.data["questions"]]
        order1_reload = [q["id"] for q in d1_reload.data["questions"]]
        order2 = [q["id"] for q in d2_first.data["questions"]]

        # Same student gets 100% identical question & choice order across reloads
        assert order1 == order1_reload
        assert [
            [c["id"] for c in q["choices"]] for q in d1_first.data["questions"]
        ] == [
            [c["id"] for c in q["choices"]] for q in d1_reload.data["questions"]
        ]

        # Two students with different seeds get different orders
        assert order1 != order2

        # Passage-linked questions (positions 3, 4, 5) MUST remain contiguous and in relative order!
        passage_qids = [q.id for q in questions if q.reading_passage_id is not None]
        assert len(passage_qids) == 3
        for order in (order1, order2):
            indices = [order.index(qid) for qid in passage_qids]
            assert indices == [indices[0], indices[0] + 1, indices[0] + 2]

        # Submitting shuffled choices grades 100% accurately
        sync_payload = {
            "answers": [
                {"question_id": q["id"], "choice_ids": [correct_map[q["id"]]]}
                for q in d1_first.data["questions"]
            ]
        }
        sync_resp = c1.post(f"/api/v1/attempts/{a1.id}/sync-answers/", data=sync_payload, format="json")
        assert sync_resp.status_code == 200
        assert sync_resp.data["saved_count"] == 12

        outcome = SubmitAttemptService.execute(a1.id, s1)
        assert outcome.correct_answers == 12
        assert outcome.wrong_answers == 0
        assert float(outcome.percentage) == 100.0

    def test_integrity_telemetry_ownership_cap_speed_run_and_auto_submit(self):
        test, questions, correct_map = self._create_exam(
            num_questions=6,
            max_tab_switches=3,
        )
        student = User.objects.create_user(email="int_s1@example.com", password="StrongPassword123!", role=User.Role.STUDENT)
        other = User.objects.create_user(email="int_s2@example.com", password="StrongPassword123!", role=User.Role.STUDENT)
        attempt = StartAttemptService.execute(test.id, student)

        # Answer 5/6 questions immediately (will also trigger speed-run on instant submit)
        c_student = APIClient()
        c_student.force_authenticate(user=student)
        c_other = APIClient()
        c_other.force_authenticate(user=other)

        c_student.post(
            f"/api/v1/attempts/{attempt.id}/sync-answers/",
            data={
                "answers": [
                    {"question_id": q.id, "choice_ids": [correct_map[q.id]]}
                    for q in questions[:5]
                ]
            },
            format="json",
        )

        # Cross-student telemetry is strictly 403 Forbidden
        forbidden = c_other.post(
            f"/api/v1/attempts/{attempt.id}/integrity-event/",
            data={"event_type": "tab_hidden"},
            format="json",
        )
        assert forbidden.status_code == 403

        # Copy attempts reduce score and respect event list cap
        r_copy = c_student.post(
            f"/api/v1/attempts/{attempt.id}/integrity-event/",
            data={"event_type": "copy_attempt"},
            format="json",
        )
        assert r_copy.status_code == 200
        assert r_copy.data["copy_attempt_count"] == 1
        assert r_copy.data["integrity_score"] == 92

        # Fill up to event cap (MAX_INTEGRITY_EVENTS = 50) using copy_attempt events
        for _ in range(MAX_INTEGRITY_EVENTS + 5):
            cache.clear()
            c_student.post(
                f"/api/v1/attempts/{attempt.id}/integrity-event/",
                data={"event_type": "copy_attempt"},
                format="json",
            )
        attempt.refresh_from_db()
        assert len(attempt.integrity_events) == MAX_INTEGRITY_EVENTS

        # Now test progressive tab switches + auto-submit on breach (fresh attempt)
        attempt2 = StartAttemptService.execute(test.id, other)
        c_other.post(
            f"/api/v1/attempts/{attempt2.id}/sync-answers/",
            data={
                "answers": [
                    {"question_id": q.id, "choice_ids": [correct_map[q.id]]}
                    for q in questions[:5]
                ]
            },
            format="json",
        )
        # Tab switch 1 & 2 -> still in_progress, score drops
        for expected_n in (1, 2):
            res = c_other.post(
                f"/api/v1/attempts/{attempt2.id}/integrity-event/",
                data={"event_type": "tab_hidden"},
                format="json",
            )
            assert res.status_code == 200
            assert res.data["tab_switch_count"] == expected_n
            assert res.data["auto_submitted"] is False
            assert res.data["status"] == TestAttempt.Status.IN_PROGRESS

        # Tab switch 3 == max_tab_switches -> clean auto-submit + speed-run anomaly penalty!
        res3 = c_other.post(
            f"/api/v1/attempts/{attempt2.id}/integrity-event/",
            data={"event_type": "tab_hidden"},
            format="json",
        )
        assert res3.status_code == 200
        assert res3.data["auto_submitted"] is True
        assert res3.data["status"] == TestAttempt.Status.COMPLETED
        assert res3.data["result_id"] is not None
        # 100 - 3*12 (tabs) - 25 (speed-run: 5/6 answered in <1s) = 39
        assert res3.data["integrity_score"] == 39
        assert res3.data["trust_level"] == "low"

        attempt2.refresh_from_db()
        assert attempt2.auto_submitted_for_integrity is True
        assert attempt2.cheating_detected is True

        # Closed attempt rejects further telemetry cleanly (400)
        after = c_other.post(
            f"/api/v1/attempts/{attempt2.id}/integrity-event/",
            data={"event_type": "tab_hidden"},
            format="json",
        )
        assert after.status_code == 400

    def test_45_question_exam_query_count_bounds_zero_n_plus_1(self):
        test, questions, correct_map = self._create_exam(num_questions=45)
        student = User.objects.create_user(
            email="perf_student_45@example.com",
            password="StrongPassword123!",
            role=User.Role.STUDENT,
        )
        client = APIClient()
        client.force_authenticate(user=student)

        attempt = StartAttemptService.execute(test.id, student)

        # 1. Batch sync 45 answers -> strictly bounded SQL queries (zero per-question loop!)
        wrong_choice_by_qid = {
            q.id: Choice.objects.filter(question=q, is_correct=False).first().id
            for q in questions
        }
        payload = {
            "answers": [
                {
                    "question_id": q.id,
                    "choice_ids": [correct_map[q.id] if idx < 15 else wrong_choice_by_qid[q.id]],
                }
                for idx, q in enumerate(questions)
            ]
        }
        with CaptureQueriesContext(connection) as sync_ctx:
            sync_resp = client.post(
                f"/api/v1/attempts/{attempt.id}/sync-answers/",
                data=payload,
                format="json",
            )
        assert sync_resp.status_code == 200
        assert sync_resp.data["saved_count"] == 45
        assert len(sync_ctx) < 20, f"SyncAttemptAnswersView N+1 regression: {len(sync_ctx)} queries"

        # 2. Loading 45-question AttemptDetailView -> strictly bounded SQL queries (zero N+1!)
        with CaptureQueriesContext(connection) as detail_ctx:
            detail_resp = client.get(f"/api/tests/attempts/{attempt.id}/")
        assert detail_resp.status_code == 200
        assert len(detail_resp.data["questions"]) == 45
        assert len(detail_ctx) < 20, f"AttemptDetailView N+1 regression: {len(detail_ctx)} queries"

        # 3. Submitting 45-question attempt (with 30 wrong answers -> ErrorNotebook bulk upsert!)
        with CaptureQueriesContext(connection) as submit_ctx:
            outcome = SubmitAttemptService.execute(attempt.id, student)
        assert outcome.correct_answers == 15
        assert outcome.wrong_answers == 30
        assert ErrorNotebookEntry.objects.filter(user=student).count() == 30
        assert len(submit_ctx) < 55, f"SubmitAttemptService N+1 regression: {len(submit_ctx)} queries"

        # 4. Loading 45-question ResultDetailView -> strictly bounded SQL queries (zero N+1!)
        from apps.results.models import Result

        result_obj = Result.objects.get(attempt_id=attempt.id)
        with CaptureQueriesContext(connection) as res_ctx:
            res_resp = client.get(f"/api/results/{result_obj.id}/detail/")
        assert res_resp.status_code == 200
        assert len(res_resp.data["question_details"]) == 45
        assert "integrity" in res_resp.data
        assert len(res_ctx) < 32, f"ResultDetailView N+1 regression: {len(res_ctx)} queries"
