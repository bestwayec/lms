"""Stage 3A tests: Telegram Kursxona automation (test alerts, RASH result cards, weekly leaderboard, expiry)."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from django.utils import timezone

from apps.accounts.models import ParentStudentRelation, User
from apps.billing.tasks import check_and_notify_expiring_subscriptions
from apps.courses.models import Course, StudentGroup
from apps.notifications.models import NotificationLog
from apps.notifications.tasks_stage3a import (
    _bot_username,
    notify_test_published_assigned_task,
    send_rash_result_card_task,
    send_weekly_group_leaderboard_task,
)
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.results.models import Result
from apps.tests.models import Test, TestAttempt


def _mock_tg_response(*, ok: bool = True, status_code: int = 200, message_id: int = 101, description: str = ""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.content = b"{}"
    resp.json.return_value = (
        {"ok": True, "result": {"message_id": message_id}}
        if ok
        else {"ok": False, "description": description}
    )
    return resp


@pytest.fixture
def teacher(db):
    return User.objects.create_user(
        email="t_s3a@grandec.test",
        password="Password123!",
        first_name="Ustoz",
        last_name="One",
        role=User.Role.TEACHER,
        is_active=True,
        telegram_chat_id=900001,
    )


@pytest.fixture
def student_linked(db):
    return User.objects.create_user(
        email="s1_s3a@grandec.test",
        password="Password123!",
        first_name="Aziza",
        last_name="Karimova",
        role=User.Role.STUDENT,
        is_active=True,
        telegram_chat_id=900010,
    )


@pytest.fixture
def student_blocked(db):
    return User.objects.create_user(
        email="s2_s3a@grandec.test",
        password="Password123!",
        first_name="Jasur",
        last_name="Toshmatov",
        role=User.Role.STUDENT,
        is_active=True,
        telegram_chat_id=900020,
    )


@pytest.mark.django_db
def test_bot_username_fallback_never_uses_legacy_bot(settings):
    settings.TELEGRAM_BOT_NAME = ""
    assert _bot_username() == "uz_essaygrader_bot"
    settings.TELEGRAM_BOT_NAME = "grandec_bot"
    assert _bot_username() == "uz_essaygrader_bot"


@pytest.mark.django_db
def test_test_published_assigned_alert_dedupe_and_blocked_user(settings, teacher, student_linked, student_blocked):
    settings.TELEGRAM_BOT_TOKEN = "test-token"
    settings.TELEGRAM_BOT_NAME = "uz_essaygrader_bot"
    course = Course.objects.create(title="Ona tili", teacher=teacher, status=Course.Status.PUBLISHED)
    group = StudentGroup.objects.create(
        name="10-A", teacher=teacher, status=StudentGroup.Status.ACTIVE, telegram_chat_id=-100999
    )
    group.students.add(student_linked, student_blocked)
    test = Test.objects.create(
        title="Milliy sertifikat mock",
        course=course,
        created_by=teacher,
        assigned_group=group,
        status=Test.Status.PUBLISHED,
        time_limit_minutes=60,
        enable_rash=True,
    )

    sent_payloads = []

    def fake_post(url, json):
        sent_payloads.append(json)
        if json["chat_id"] == student_blocked.telegram_chat_id:
            return _mock_tg_response(ok=False, status_code=403, description="Forbidden: bot was blocked by the user")
        return _mock_tg_response(ok=True, message_id=len(sent_payloads))

    with patch("apps.notifications.tasks_stage3a.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.post.side_effect = fake_post
        out1 = notify_test_published_assigned_task(test.pk, group.pk)
        out2 = notify_test_published_assigned_task(test.pk, group.pk)

    assert out1["sent"] == 2  # group chat + student_linked
    assert out1["blocked"] == 1  # student_blocked handled gracefully
    assert out2["sent"] == 0
    assert out2["duplicate"] == 3
    assert any("uz_essaygrader_bot" in str(p.get("reply_markup", "")) for p in sent_payloads)


@pytest.mark.django_db
def test_result_card_respects_enable_rash_and_notifies_parent(settings, teacher, student_linked):
    settings.TELEGRAM_BOT_TOKEN = "test-token"
    ParentStudentRelation.objects.create(
        parent_telegram_id=900999,
        parent_name="Ota-ona",
        student=student_linked,
        is_verified=True,
        instant_alerts_enabled=True,
    )
    course = Course.objects.create(title="Kurs", teacher=teacher, status=Course.Status.PUBLISHED)

    # 1) RASH enabled -> includes RASH grade & scaled score
    rash_test = Test.objects.create(
        title="RASH Test", course=course, created_by=teacher, status=Test.Status.PUBLISHED, enable_rash=True
    )
    att1 = TestAttempt.objects.create(test=rash_test, student=student_linked, status=TestAttempt.Status.COMPLETED)
    res1 = Result.objects.create(
        attempt=att1, student=student_linked, test=rash_test, course=course,
        total_questions=20, correct_answers=18, wrong_answers=2, unanswered=0,
        score=18, max_score=20, percentage=90, is_passed=True, rasch_grade="A+", rasch_score=74.5,
    )

    # 2) Non-RASH test -> omits RASH terms
    plain_test = Test.objects.create(
        title="Plain Test", course=course, created_by=teacher, status=Test.Status.PUBLISHED, enable_rash=False
    )
    att2 = TestAttempt.objects.create(test=plain_test, student=student_linked, status=TestAttempt.Status.COMPLETED)
    res2 = Result.objects.create(
        attempt=att2, student=student_linked, test=plain_test, course=course,
        total_questions=10, correct_answers=8, wrong_answers=2, unanswered=0,
        score=8, max_score=10, percentage=80, is_passed=True,
    )

    payloads = []

    def fake_post(url, json):
        payloads.append(json)
        return _mock_tg_response(ok=True, message_id=len(payloads))

    with patch("apps.notifications.tasks_stage3a.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.post.side_effect = fake_post
        r1 = send_rash_result_card_task(res1.pk)
        r1_dup = send_rash_result_card_task(res1.pk)
        r2 = send_rash_result_card_task(res2.pk)

    assert r1["sent"] == 2  # student + parent
    assert r1_dup["duplicate"] == 2
    assert r2["sent"] == 2

    rash_texts = [p["text"] for p in payloads[:2]]
    assert all("RASH" in t and "A+" in t and "74.5" in t for t in rash_texts)

    plain_texts = [p["text"] for p in payloads[2:]]
    assert all("RASH" not in t for t in plain_texts)


@pytest.mark.django_db
def test_weekly_leaderboard_skips_archived_group_and_blocked_teacher(settings, teacher, student_linked):
    settings.TELEGRAM_BOT_TOKEN = "test-token"
    blocked_teacher = User.objects.create_user(
        email="bt_s3a@grandec.test", password="Password123!", role=User.Role.TEACHER, is_active=False, telegram_chat_id=900888
    )
    course = Course.objects.create(title="C", teacher=teacher, status=Course.Status.PUBLISHED)
    test = Test.objects.create(title="T", course=course, created_by=teacher, status=Test.Status.PUBLISHED)
    att = TestAttempt.objects.create(test=test, student=student_linked, status=TestAttempt.Status.COMPLETED)
    Result.objects.create(
        attempt=att, student=student_linked, test=test, course=course,
        total_questions=10, correct_answers=9, wrong_answers=1, unanswered=0,
        score=9, max_score=10, percentage=90, is_passed=True,
    )

    active_g = StudentGroup.objects.create(name="Active", teacher=teacher, status=StudentGroup.Status.ACTIVE)
    active_g.students.add(student_linked)
    archived_g = StudentGroup.objects.create(name="Archived", teacher=teacher, status=StudentGroup.Status.ARCHIVED)
    archived_g.students.add(student_linked)
    blocked_t_g = StudentGroup.objects.create(name="BlockedTeacher", teacher=blocked_teacher, status=StudentGroup.Status.ACTIVE)
    blocked_t_g.students.add(student_linked)

    with patch("apps.notifications.tasks_stage3a.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.post.return_value = _mock_tg_response(ok=True, message_id=55)
        out = send_weekly_group_leaderboard_task()
        out_dup = send_weekly_group_leaderboard_task()

    assert out["groups_checked"] == 1
    assert out["sent"] == 1
    assert out_dup["duplicate"] == 1


@pytest.mark.django_db
def test_expiry_reminder_skips_free_revoked_and_deduplicates(settings, student_linked):
    settings.TELEGRAM_BOT_TOKEN = "test-token"
    pro_plan, _ = SubscriptionPlan.objects.get_or_create(
        plan_type="pro", defaults={"name": "PRO", "price_monthly": 49000, "duration_days": 30, "is_active": True}
    )
    free_plan, _ = SubscriptionPlan.objects.get_or_create(
        plan_type="free", defaults={"name": "Free", "price_monthly": 0, "duration_days": 30, "is_active": True}
    )
    s_free = User.objects.create_user(email="free_s3a@grandec.test", password="Password123!", telegram_chat_id=900111)
    s_rev = User.objects.create_user(email="rev_s3a@grandec.test", password="Password123!", telegram_chat_id=900222)

    now = timezone.now()
    UserSubscription.objects.create(user=student_linked, plan=pro_plan, status=UserSubscription.Status.ACTIVE, expires_at=now + timedelta(days=2, hours=12))
    UserSubscription.objects.create(user=s_free, plan=free_plan, status=UserSubscription.Status.ACTIVE, expires_at=now + timedelta(days=2))
    UserSubscription.objects.create(user=s_rev, plan=pro_plan, status=UserSubscription.Status.REVOKED, expires_at=now + timedelta(days=2))

    with patch("apps.notifications.tasks_stage3a.httpx.Client") as mock_client:
        mock_client.return_value.__enter__.return_value.post.return_value = _mock_tg_response(ok=True, message_id=77)
        first = check_and_notify_expiring_subscriptions()
        second = check_and_notify_expiring_subscriptions()

    assert first["notified"] == 1
    assert second["notified"] == 0
    assert second["duplicates_skipped"] == 1
    assert NotificationLog.objects.filter(recipient=student_linked, dedup_key__startswith="sub_expiry:").count() == 1


@pytest.mark.django_db
def test_ai_converter_direct_publish_dispatches_group_alert(teacher, student_linked):
    from apps.tests.ai_converter import save_converted_test

    group = StudentGroup.objects.create(name="SmartPaste Grp", teacher=teacher, status=StudentGroup.Status.ACTIVE)
    group.students.add(student_linked)

    payload = {
        "title": "Direct Publish Test",
        "subject": "uzbek",
        "time_limit_minutes": 30,
        "enable_rash": True,
        "save_as_draft": False,
        "assigned_group_id": group.pk,
        "questions": [
            {
                "text": "Savol 1?",
                "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
                "correct_answer": "A",
            }
        ],
    }
    with patch("django.db.transaction.on_commit", side_effect=lambda fn: fn()):
        with patch("apps.notifications.tasks_stage3a._safe_enqueue") as mock_enq:
            res = save_converted_test(teacher, payload)

    assert res["success"] is True
    mock_enq.assert_called_once()
    args = mock_enq.call_args[0]
    assert args[1] == res["test_id"]
    assert args[2] == group.pk
