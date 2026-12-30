"""Wave A tests: Offline-resilient CBT sync, BMB grading, cognitive telemetry, item analysis, Error Notebook & bot reminders."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.courses.models import Course
from apps.notifications.models import NotificationLog
from apps.notifications.tasks import send_error_notebook_reminders
from apps.tests.bmb_diagnostics import (
    MAX_QUESTION_TIME_MS,
    evaluate_bmb_short_answer,
    extract_accepted_text_variants,
)
from apps.tests.models import (
    Choice,
    ErrorNotebookEntry,
    MatchingOption,
    MatchingPair,
    MatchingPrompt,
    Question,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.services import StartAttemptService, SubmitAttemptService

User = get_user_model()


def _make_bmb_test(teacher, title: str = "BMB Ona tili Mock"):
    course = Course.objects.create(
        title=f"{title} Course",
        slug=f"{title.lower().replace(' ', '-')}-{teacher.pk}-{timezone.now().microsecond}",
        teacher=teacher,
        status=Course.Status.PUBLISHED,
    )
    test = Test.objects.create(
        title=title,
        course=course,
        created_by=teacher,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        access_type=Test.AccessType.PUBLIC,
        audience_mode="PUBLIC_FREE",
        time_limit_minutes=60,
        max_attempts=5,
        show_results_immediately=True,
    )
    # Q1: Single choice MCQ
    q1 = Question.objects.create(
        test=test,
        text="Q1: Qaysi gapda kesim ot bilan ifodalangan?",
        question_type=Question.QuestionType.SINGLE_CHOICE,
        position=1,
        points=2,
        explanation="Ot kesim qoidasi.",
    )
    q1_ok = Choice.objects.create(question=q1, text="Kitob — bilim manbai.", is_correct=True, position=1)
    q1_bad = Choice.objects.create(question=q1, text="U maktabga bordi.", is_correct=False, position=2)

    # Q2: Single choice MCQ (used for wrong->right recovery)
    q2 = Question.objects.create(
        test=test,
        text="Q2: Fe'l nisbatini toping.",
        question_type=Question.QuestionType.SINGLE_CHOICE,
        position=2,
        points=2,
    )
    q2_ok = Choice.objects.create(question=q2, text="O'zlik nisbat", is_correct=True, position=1)
    q2_bad = Choice.objects.create(question=q2, text="Majhul nisbat", is_correct=False, position=2)

    # Q3: BMB open short-answer with decimal and multi-variant accepted answers
    q3 = Question.objects.create(
        test=test,
        text="Q3: Hisoblang (BMB 33-savol).",
        question_type=Question.QuestionType.SHORT_ANSWER,
        correct_text="3.5 | uch yarim",
        config={"accepted_answers": ["3,50", "7/2"]},
        position=3,
        points=2,
    )

    # Q4: Matching pairs question
    q4 = Question.objects.create(
        test=test,
        text="Q4: Asar va muallifni moslashtiring.",
        question_type=Question.QuestionType.MATCHING,
        position=4,
        points=2,
    )
    p1 = MatchingPrompt.objects.create(question=q4, text="O'tkan kunlar", position=1)
    p2 = MatchingPrompt.objects.create(question=q4, text="Kecha va kunduz", position=2)
    o1 = MatchingOption.objects.create(question=q4, text="Abdulla Qodiriy", position=1)
    o2 = MatchingOption.objects.create(question=q4, text="Cho'lpon", position=2)
    MatchingPair.objects.create(prompt=p1, correct_option=o1)
    MatchingPair.objects.create(prompt=p2, correct_option=o2)

    return {
        "test": test,
        "q1": q1,
        "q1_ok": q1_ok,
        "q1_bad": q1_bad,
        "q2": q2,
        "q2_ok": q2_ok,
        "q2_bad": q2_bad,
        "q3": q3,
        "q4": q4,
        "p1": p1,
        "p2": p2,
        "o1": o1,
        "o2": o2,
    }


@pytest.fixture
def env(db):
    teacher_a = User.objects.create_user(
        email="wavea_teacher_a@grandec.test", password="Password123!", first_name="UstozA", role="teacher"
    )
    teacher_b = User.objects.create_user(
        email="wavea_teacher_b@grandec.test", password="Password123!", first_name="UstozB", role="teacher"
    )
    student_1 = User.objects.create_user(
        email="wavea_student_1@grandec.test",
        password="Password123!",
        first_name="Student1",
        role="student",
        telegram_chat_id=9900112233,
    )
    student_2 = User.objects.create_user(
        email="wavea_student_2@grandec.test",
        password="Password123!",
        first_name="Student2",
        role="student",
    )
    admin = User.objects.create_superuser(
        email="wavea_admin@grandec.test", password="Password123!", first_name="Admin"
    )
    data = _make_bmb_test(teacher_a)
    return {
        **data,
        "teacher_a": teacher_a,
        "teacher_b": teacher_b,
        "student_1": student_1,
        "student_2": student_2,
        "admin": admin,
    }


@pytest.mark.django_db
class TestOfflineSyncAndTelemetry:
    def test_sync_answers_idempotency_ownership_expiry_and_cognitive_diagnostics(self, env):
        s1 = env["student_1"]
        s2 = env["student_2"]
        test = env["test"]

        attempt = StartAttemptService.execute(test_id=test.pk, student=s1)

        # Cross-student access -> 403 FORBIDDEN
        s2_client = APIClient()
        s2_client.force_authenticate(user=s2)
        cross = s2_client.post(
            f"/api/v1/attempts/{attempt.pk}/sync-answers/",
            {"answers": [{"question_id": env["q1"].pk, "answer_payload": {"choice_ids": [env["q1_ok"].pk]}}]},
            format="json",
        )
        assert cross.status_code == 403

        s1_client = APIClient()
        s1_client.force_authenticate(user=s1)

        # 1st sync: Q1 initially RIGHT, Q2 initially WRONG, Q3 normalized decimal "3,50", Q4 matching correct
        first_batch = {
            "expires_at": (timezone.now() + timedelta(days=99)).isoformat(),  # spoofed client field must be ignored
            "answers": [
                {
                    "question_id": env["q1"].pk,
                    "answer_payload": {"choice_ids": [env["q1_ok"].pk]},
                    "time_spent_ms": 42_000,
                    "answer_changes": 0,
                    "client_updated_at": timezone.now().isoformat(),
                },
                {
                    "question_id": env["q2"].pk,
                    "answer_payload": {"choice_ids": [env["q2_bad"].pk]},
                    "time_spent_ms": 15_000,
                    "answer_changes": 0,
                    "client_updated_at": timezone.now().isoformat(),
                },
                {
                    "question_id": env["q3"].pk,
                    "answer_payload": {"text_answer": "  3,50  "},
                    "time_spent_ms": 999_999_999,  # must be server-capped to MAX_QUESTION_TIME_MS
                    "answer_changes": 0,
                    "client_updated_at": timezone.now().isoformat(),
                },
                {
                    "question_id": env["q4"].pk,
                    "answer_payload": {
                        "matching": {
                            str(env["p1"].pk): env["o1"].pk,
                            str(env["p2"].pk): env["o2"].pk,
                        }
                    },
                    "time_spent_ms": 20_000,
                    "answer_changes": 0,
                    "client_updated_at": timezone.now().isoformat(),
                },
            ],
        }
        r1 = s1_client.post(f"/api/v1/attempts/{attempt.pk}/sync-answers/", first_batch, format="json")
        assert r1.status_code == 200
        assert r1.data["confirmed"] is True
        assert r1.data["saved_count"] == 4

        # Replay exact same batch -> idempotent (no duplicate answers, no change_count inflation)
        r1_replay = s1_client.post(f"/api/v1/attempts/{attempt.pk}/sync-answers/", first_batch, format="json")
        assert r1_replay.status_code == 200
        assert StudentAnswer.objects.filter(attempt=attempt).count() == 4
        q3_ans = StudentAnswer.objects.get(attempt=attempt, question=env["q3"])
        assert q3_ans.time_spent_ms == MAX_QUESTION_TIME_MS
        assert q3_ans.change_count == 0

        # 2nd sync: student second-guesses Q1 (right -> wrong) and fixes Q2 (wrong -> right)
        second_batch = {
            "answers": [
                {
                    "question_id": env["q1"].pk,
                    "answer_payload": {"choice_ids": [env["q1_bad"].pk]},
                    "time_spent_ms": 65_000,
                    "answer_changes": 1,
                },
                {
                    "question_id": env["q2"].pk,
                    "answer_payload": {"choice_ids": [env["q2_ok"].pk]},
                    "time_spent_ms": 28_000,
                    "answer_changes": 1,
                },
            ],
        }
        r2 = s1_client.post(f"/api/v1/attempts/{attempt.pk}/sync-answers/", second_batch, format="json")
        assert r2.status_code == 200

        # Submit attempt -> grade & check telemetry + cognitive diagnostics
        outcome = SubmitAttemptService.execute(attempt_id=attempt.pk, student=s1)
        # Q1 wrong (changed right->wrong), Q2 right (changed wrong->right), Q3 right (3,50==3.5), Q4 right (matching)
        assert outcome.correct_answers == 3
        assert outcome.wrong_answers == 1

        q1_ans = StudentAnswer.objects.get(attempt=attempt, question=env["q1"])
        q2_ans = StudentAnswer.objects.get(attempt=attempt, question=env["q2"])
        assert q1_ans.first_choice_correct is True and q1_ans.is_correct is False
        assert q2_ans.first_choice_correct is False and q2_ans.is_correct is True

        # Post-submit sync MUST be rejected cleanly (400 ATTEMPT_CLOSED)
        post_submit = s1_client.post(f"/api/v1/attempts/{attempt.pk}/sync-answers/", second_batch, format="json")
        assert post_submit.status_code == 400
        assert post_submit.data["code"] == "ATTEMPT_CLOSED"

        # Results detail API includes cognitive_diagnostics with right->wrong & slowest questions
        from apps.results.models import Result

        test_result = Result.objects.get(attempt=attempt)
        res_resp = s1_client.get(f"/api/results/{test_result.pk}/detail/")
        assert res_resp.status_code == 200
        diag = res_resp.data["cognitive_diagnostics"]
        assert diag["answered_with_timing"] == 4
        assert diag["right_to_wrong_count"] == 1
        assert diag["wrong_to_right_count"] == 1
        assert len(diag["slowest_questions"]) == 3
        assert diag["slowest_questions"][0]["question_id"] == env["q3"].pk

    def test_expired_attempt_rejects_sync_even_with_spoofed_client_timer(self, env):
        s1 = env["student_1"]
        attempt = StartAttemptService.execute(test_id=env["test"].pk, student=s1)
        attempt.started_at = timezone.now() - timedelta(hours=3)
        attempt.deadline_at = timezone.now() - timedelta(minutes=5)
        attempt.save(update_fields=["started_at", "deadline_at"])

        client = APIClient()
        client.force_authenticate(user=s1)
        resp = client.post(
            f"/api/v1/attempts/{attempt.pk}/sync-answers/",
            {
                "expires_at": (timezone.now() + timedelta(hours=5)).isoformat(),
                "answers": [{"question_id": env["q1"].pk, "answer_payload": {"choice_ids": [env["q1_ok"].pk]}}],
            },
            format="json",
        )
        assert resp.status_code == 408
        assert resp.data["time_expired"] is True

    def test_bmb_short_answer_normalization(self, env):
        variants = extract_accepted_text_variants(env["q3"])
        assert evaluate_bmb_short_answer("3,5", variants) is True
        assert evaluate_bmb_short_answer("3.50", variants) is True
        assert evaluate_bmb_short_answer("  UCH   YARIM ", variants) is True
        assert evaluate_bmb_short_answer("7/2", variants) is True
        assert evaluate_bmb_short_answer("4.2", variants) is False


@pytest.mark.django_db
class TestTeacherItemAnalysisAndErrorNotebook:
    def test_teacher_item_analysis_rbac_and_metrics(self, env):
        test = env["test"]
        # Create 3 student submissions where Q1 is missed by all 3 (0% accuracy -> flagged + potentially_miskeyed)
        for idx in range(3):
            stu = User.objects.create_user(
                email=f"ia_stu_{idx}@grandec.test", password="Password123!", role="student"
            )
            att = StartAttemptService.execute(test_id=test.pk, student=stu)
            cli = APIClient()
            cli.force_authenticate(user=stu)
            cli.post(
                f"/api/v1/attempts/{att.pk}/sync-answers/",
                {
                    "answers": [
                        {
                            "question_id": env["q1"].pk,
                            "answer_payload": {"choice_ids": [env["q1_bad"].pk]},
                            "time_spent_ms": 30_000,
                        },
                        {
                            "question_id": env["q2"].pk,
                            "answer_payload": {"choice_ids": [env["q2_ok"].pk]},
                            "time_spent_ms": 10_000,
                        },
                    ]
                },
                format="json",
            )
            SubmitAttemptService.execute(attempt_id=att.pk, student=stu)

        # Student -> 403
        stu_cli = APIClient()
        stu_cli.force_authenticate(user=env["student_1"])
        assert stu_cli.get(f"/api/v1/teacher/tests/{test.pk}/item-analysis/").status_code == 403

        # Other teacher -> 403
        tb_cli = APIClient()
        tb_cli.force_authenticate(user=env["teacher_b"])
        assert tb_cli.get(f"/api/v1/teacher/tests/{test.pk}/item-analysis/").status_code == 403

        # Author teacher -> 200 with accurate metrics
        ta_cli = APIClient()
        ta_cli.force_authenticate(user=env["teacher_a"])
        ok = ta_cli.get(f"/api/v1/teacher/tests/{test.pk}/item-analysis/")
        assert ok.status_code == 200
        assert ok.data["total_attempts"] == 3
        assert ok.data["flagged_count"] >= 1
        by_qid = {row["question_id"]: row for row in ok.data["items"]}
        q1_row = by_qid[env["q1"].pk]
        assert q1_row["attempt_count"] == 3
        assert q1_row["correct_count"] == 0
        assert q1_row["accuracy_rate"] == 0.0
        assert q1_row["avg_time_ms"] == 30_000
        assert q1_row["flagged_low_accuracy"] is True
        assert q1_row["potentially_miskeyed"] is True

        q2_row = by_qid[env["q2"].pk]
        assert q2_row["accuracy_rate"] == 100.0
        assert q2_row["flagged_low_accuracy"] is False

        # Superadmin -> 200
        adm_cli = APIClient()
        adm_cli.force_authenticate(user=env["admin"])
        assert adm_cli.get(f"/api/v1/teacher/tests/{test.pk}/item-analysis/").status_code == 200

    def test_error_notebook_auto_enroll_sm2_progression_and_bot_reminder(self, env):
        s1 = env["student_1"]
        s2 = env["student_2"]
        test = env["test"]

        # Student 1 misses Q1 and gets Q2 right -> Q1 auto-enrolled into ErrorNotebookEntry
        att = StartAttemptService.execute(test_id=test.pk, student=s1)
        s1_cli = APIClient()
        s1_cli.force_authenticate(user=s1)
        s1_cli.post(
            f"/api/v1/attempts/{att.pk}/sync-answers/",
            {
                "answers": [
                    {"question_id": env["q1"].pk, "answer_payload": {"choice_ids": [env["q1_bad"].pk]}},
                    {"question_id": env["q2"].pk, "answer_payload": {"choice_ids": [env["q2_ok"].pk]}},
                ]
            },
            format="json",
        )
        SubmitAttemptService.execute(attempt_id=att.pk, student=s1)

        # List endpoint shows Q1 as due and NEVER leaks is_correct
        nb_resp = s1_cli.get("/api/v1/error-notebook/")
        assert nb_resp.status_code == 200
        assert nb_resp.data["due_count"] == 1
        item = nb_resp.data["items"][0]
        assert item["question_id"] == env["q1"].pk
        assert "is_correct" not in item["choices"][0]
        assert "correct_text" not in item
        entry_id = item["id"]

        # Empty practice payload -> 400 ANSWER_REQUIRED (must NOT unfairly reset mastery or bump wrong_count)
        empty_resp = s1_cli.post(
            f"/api/v1/error-notebook/{entry_id}/practice/",
            {},
            format="json",
        )
        assert empty_resp.status_code == 400
        assert empty_resp.data["error"] == "ANSWER_REQUIRED"

        # Cross-student practice -> 404
        s2_cli = APIClient()
        s2_cli.force_authenticate(user=s2)
        assert (
            s2_cli.post(
                f"/api/v1/error-notebook/{entry_id}/practice/",
                {"choice_ids": [env["q1_ok"].pk]},
                format="json",
            ).status_code
            == 404
        )

        # Telegram Bot reminder task: verify WebApp button URL, 24h dedup, and zero token leak
        assert "error-notebook-daily-reminders" in settings.CELERY_BEAT_SCHEDULE
        fake_token = "123456789:AA" + "z" * 33
        sent_payloads: list[dict] = []

        def _mock_post(url, json=None, **kwargs):
            sent_payloads.append({"url": url, "json": json})
            m = MagicMock()
            m.status_code = 200
            m.content = b'{"ok": true}'
            m.json.return_value = {"ok": True}
            return m

        with (
            patch.object(settings, "TELEGRAM_BOT_TOKEN", fake_token),
            patch("httpx.Client.post", side_effect=_mock_post),
        ):
            r_first = send_error_notebook_reminders()
            assert r_first["sent"] == 1
            assert r_first["skipped_dedup"] == 0
            assert len(sent_payloads) == 1
            kb = sent_payloads[0]["json"]["reply_markup"]["inline_keyboard"]
            assert kb[0][0]["web_app"]["url"].endswith("/tests?tab=errors")
            assert (
                NotificationLog.objects.filter(
                    recipient=s1,
                    notification_type=NotificationLog.NotificationType.REMINDER,
                    status=NotificationLog.Status.SENT,
                    dedup_key__startswith="error_notebook:",
                ).count()
                == 1
            )

            # Second call within 24h MUST be deduplicated
            r_second = send_error_notebook_reminders()
            assert r_second["sent"] == 0
            assert r_second["skipped_dedup"] == 1
            assert len(sent_payloads) == 1

        # Verify bot token never leaks on transport error
        from apps.notifications.tasks import _send_error_notebook_telegram

        with (
            patch.object(settings, "TELEGRAM_BOT_TOKEN", fake_token),
            patch("httpx.Client.post", side_effect=RuntimeError(f"POST /bot{fake_token}/sendMessage failed")),
        ):
            err_res = _send_error_notebook_telegram(
                chat_id=9900112233,
                text="test",
                cta_label="Open",
                webapp_url="https://grandec.uz/tests?tab=errors",
            )
            assert err_res["ok"] is False
            assert fake_token not in err_res["error"]

        # SM-2-lite progression: Stage 0 -> 1 (+1d) -> 2 (+3d) -> 3 (+7d, mastered), then wrong resets to 0 (+1d)
        p1 = s1_cli.post(
            f"/api/v1/error-notebook/{entry_id}/practice/",
            {"choice_ids": [env["q1_ok"].pk]},
            format="json",
        )
        assert p1.status_code == 200
        assert p1.data["is_correct"] is True
        assert p1.data["mastery_stage"] == 1
        assert p1.data["is_mastered"] is False

        p2 = s1_cli.post(
            f"/api/v1/error-notebook/{entry_id}/practice/",
            {"choice_ids": [env["q1_ok"].pk]},
            format="json",
        )
        assert p2.data["mastery_stage"] == 2
        assert p2.data["is_mastered"] is False

        p3 = s1_cli.post(
            f"/api/v1/error-notebook/{entry_id}/practice/",
            {"choice_ids": [env["q1_ok"].pk]},
            format="json",
        )
        assert p3.data["mastery_stage"] == 3
        assert p3.data["is_mastered"] is True

        # Wrong retry resets stage to 0 and increments wrong_count
        p4 = s1_cli.post(
            f"/api/v1/error-notebook/{entry_id}/practice/",
            {"choice_ids": [env["q1_bad"].pk]},
            format="json",
        )
        assert p4.data["is_correct"] is False
        assert p4.data["mastery_stage"] == 0
        assert p4.data["is_mastered"] is False
        entry = ErrorNotebookEntry.objects.get(pk=entry_id)
        assert entry.wrong_count == 2
        assert entry.next_review_at > timezone.now() + timedelta(hours=23)
