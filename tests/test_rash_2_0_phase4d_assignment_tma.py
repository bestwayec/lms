"""Focused backend contract tests for Phase 4D additive Assignment Hub, Outbox, and TMA fields."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.services.session_tokens import SessionRefreshToken
from apps.courses.models import Course, Homework, StudentGroup
from apps.notifications.models import OutboxMessage
from apps.tests.models import Choice, Question, Test

User = get_user_model()


@pytest.mark.django_db
def test_phase4d_multi_target_assign_live_board_and_idempotent_reminders():
    teacher = User.objects.create_user(
        email="p4d_teacher@example.com",
        password="Password123!",
        role="teacher",
        first_name="Dilshod",
        last_name="Ustoz",
    )
    s1 = User.objects.create_user(
        email="p4d_s1@example.com",
        password="Password123!",
        role="student",
        first_name="Ali",
        last_name="Karimov",
    )
    s2 = User.objects.create_user(
        email="p4d_s2@example.com",
        password="Password123!",
        role="student",
        first_name="Vali",
        last_name="Toshov",
    )

    g1 = StudentGroup.objects.create(name="Kimyo-1", subject="chemistry", teacher=teacher)
    g1.students.add(s1)
    g2 = StudentGroup.objects.create(name="Kimyo-2", subject="chemistry", teacher=teacher)
    g2.students.add(s2)

    course = Course.objects.create(title="Kimyo Kurs 4D", slug="p4d-chem", teacher=teacher)
    test_obj = Test.objects.create(
        course=course,
        title="Kimyo Nazorat 4D",
        subject="chemistry",
        status=Test.Status.PUBLISHED,
        is_active=True,
        created_by=teacher,
        time_limit_minutes=45,
        max_attempts=1,
    )
    q = Question.objects.create(test=test_obj, text="H2O formula?", question_type="single", position=1)
    Choice.objects.create(question=q, text="Water", is_correct=True, position=1)
    Choice.objects.create(question=q, text="Salt", is_correct=False, position=2)

    client = APIClient()
    client.force_authenticate(user=teacher)

    now = timezone.now()
    avail_from = (now + timedelta(hours=1)).isoformat()
    due_at = (now + timedelta(days=3)).isoformat()

    res = client.post(
        f"/api/v1/teacher/studio/tests/{test_obj.id}/assign/",
        {
            "group_ids": [g1.id, g2.id],
            "available_from": avail_from,
            "due_at": due_at,
            "time_limit_minutes": 40,
            "max_attempts": 2,
            "show_results_immediately": False,
            "unlock_retake": True,
        },
        format="json",
    )
    assert res.status_code == 201
    data = res.json()
    assert len(data["assignments"]) == 2
    assert data["assignments"][0]["max_attempts"] == 2
    assert data["assignments"][0]["time_limit"] == 40
    assert data["assignments"][0]["start_date"] is not None
    test_obj.refresh_from_db()
    assert test_obj.show_results_immediately is False
    assert test_obj.max_attempts == 2

    hw_id = data["assignments"][0]["id"]
    live = client.get(f"/api/v1/school/teacher/homeworks/{hw_id}/live/")
    assert live.status_code == 200
    live_data = live.json()
    assert live_data["test_id"] == test_obj.id
    assert live_data["subject"] == "chemistry"
    assert live_data["is_english"] is False
    assert "attempt_id" in live_data["students"][0]
    assert "result_id" in live_data["students"][0]

    # Idempotent private 1:1 reminder queueing via outbox
    rem1 = client.post(f"/api/v1/school/teacher/homeworks/{hw_id}/remind/", {}, format="json")
    assert rem1.status_code == 200
    assert rem1.json()["queued_count"] == 1
    assert rem1.json()["group_privacy_preserved"] is True

    rem2 = client.post(f"/api/v1/school/teacher/homeworks/{hw_id}/remind/", {}, format="json")
    assert rem2.status_code == 200
    assert rem2.json()["queued_count"] == 0
    assert rem2.json()["already_queued_count"] == 1
    assert OutboxMessage.objects.filter(recipient=s1, event=OutboxMessage.Event.HOMEWORK_REMINDER).count() == 1


@pytest.mark.django_db
def test_phase4d_student_homework_english_isolation_tma_start_and_outbox_retry_failed():
    admin = User.objects.create_superuser(
        email="p4d_admin@example.com",
        password="Password123!",
        first_name="Admin",
        last_name="Root",
    )
    teacher = User.objects.create_user(
        email="p4d_t2@example.com",
        password="Password123!",
        role="teacher",
        first_name="Teacher",
        last_name="Two",
    )
    student = User.objects.create_user(
        email="p4d_s3@example.com",
        password="Password123!",
        role="student",
        first_name="Student",
        last_name="Three",
    )
    group = StudentGroup.objects.create(name="IELTS-A", subject="english", teacher=teacher)
    group.students.add(student)

    course = Course.objects.create(title="English Kurs 4D", slug="p4d-eng", teacher=teacher)
    en_test = Test.objects.create(
        course=course,
        title="IELTS Reading Practice 4D",
        subject="english",
        exam_type="ielts_academic",
        status=Test.Status.PUBLISHED,
        is_active=True,
        created_by=teacher,
        audience_mode=Test.AudienceMode.GROUP_ONLY,
    )
    q = Question.objects.create(test=en_test, text="Choose A", question_type="single", position=1)
    Choice.objects.create(question=q, text="Option A", is_correct=True, position=1)

    hw = Homework.objects.create(
        title=en_test.title,
        group=group,
        test=en_test,
        content_type=Homework.ContentType.TEST,
        due_date=timezone.now() + timedelta(days=2),
        created_by=teacher,
    )

    st_client = APIClient()
    st_client.force_authenticate(user=student)

    hw_res = st_client.get("/api/v1/school/student/homeworks/")
    assert hw_res.status_code == 200
    items = hw_res.json()["results"]
    assert len(items) == 1
    assert items[0]["id"] == hw.id
    assert items[0]["subject"] == "english"
    assert items[0]["is_english"] is True
    assert items[0]["test_id"] == en_test.id

    tma_token = str(SessionRefreshToken.for_user(student).access_token)
    tma_start = st_client.post(
        f"/tma/api/tests/{en_test.id}/start/?runner=structured",
        {},
        format="json",
        HTTP_AUTHORIZATION=f"Bearer {tma_token}",
    )
    assert tma_start.status_code == 200
    tma_data = tma_start.json()
    assert tma_data["subject"] == "english"
    assert tma_data["is_english"] is True

    # Outbox bulk retry-failed endpoint
    OutboxMessage.objects.create(
        recipient=student,
        event=OutboxMessage.Event.HOMEWORK_REMINDER,
        dedup_key="p4d_dead_1",
        status=OutboxMessage.Status.DEAD,
        attempts=3,
        last_error="Temporary timeout",
    )
    adm_client = APIClient()
    adm_client.force_authenticate(user=admin)
    retry_res = adm_client.post(
        "/api/v1/panel/rash/telegram-outbox/retry-failed/?scope=all",
        {"scope": "all"},
        format="json",
    )
    assert retry_res.status_code == 200
    assert retry_res.json()["requeued_count"] == 1
    msg = OutboxMessage.objects.get(dedup_key="p4d_dead_1")
    assert msg.status == OutboxMessage.Status.PENDING
    assert msg.attempts == 0
    assert msg.last_error == ""
