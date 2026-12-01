"""Classroom Telegram connection and permission checker (mocked Bot API)."""

import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import StudentGroup
from apps.courses.telegram_check import check_connection
from apps.notifications.telegram_webhook import TelegramApiError

pytestmark = pytest.mark.django_db
BOT = {"id": 4242, "username": "grandec_test_bot"}


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


@pytest.fixture
def group():
    teacher = User.objects.create_user(email="tpc-teacher@example.test", role="teacher")
    return StudentGroup.objects.create(teacher=teacher, name="TG-check", telegram_chat_id=-100777, telegram_chat_title="9-A")


def api(member_status="administrator", chat_error=None, member_error=None, me_error=None):
    calls = []

    def call(method, payload):
        calls.append(method)
        if method == "getMe":
            if me_error:
                raise me_error
            return BOT
        if method == "getChat":
            if chat_error:
                raise chat_error
            return {"id": payload["chat_id"], "title": "9-A guruh"}
        if method == "getChatMember":
            if member_error:
                raise member_error
            assert payload["user_id"] == BOT["id"]
            return {"status": member_status}
        raise AssertionError(f"unexpected Telegram method {method}")  # never promote/setChatAdministrator
    call.calls = calls
    return call


def test_connected_when_bot_is_administrator(group):
    result = check_connection(group, call=api(), sleep=lambda s: None)
    assert result["state"] == "connected" and result["bot_admin"] is True
    assert result["operations"] == {"membership_sync": True, "send_messages": True}
    group.refresh_from_db()
    assert group.telegram_check_status == "connected" and group.telegram_checked_at is not None


@pytest.mark.parametrize("kwargs,state", [
    ({"member_status": "member"}, "not_admin"),
    ({"member_status": "left"}, "bot_removed"),
    ({"member_status": "kicked"}, "bot_removed"),
    ({"chat_error": TelegramApiError("getChat rejected: Bad Request: chat not found", retryable=False)}, "bot_not_added"),
    ({"chat_error": TelegramApiError("getChat rejected: Forbidden: bot was kicked from the supergroup chat", retryable=False)}, "bot_removed"),
    ({"chat_error": TelegramApiError("getChat rejected: group chat was upgraded to a supergroup chat", retryable=False)}, "invalid_link"),
    ({"me_error": TelegramApiError("getMe timed out", retryable=True)}, "api_unavailable"),
    ({"chat_error": TelegramApiError("getChat HTTP 502", retryable=True)}, "api_unavailable"),
])
def test_failure_states_are_distinguished(group, kwargs, state):
    previous_success = timezone.now()
    StudentGroup.objects.filter(pk=group.pk).update(telegram_checked_at=previous_success)
    group.refresh_from_db()
    result = check_connection(group, call=api(**kwargs), sleep=lambda s: None)
    assert result["state"] == state
    assert result["operations"]["membership_sync"] is False
    group.refresh_from_db()
    assert group.telegram_check_status == state
    assert group.telegram_checked_at == previous_success  # last success kept


def test_not_linked_makes_no_api_call(group):
    group.telegram_chat_id = None
    calls = api()
    assert check_connection(group, call=calls)["state"] == "not_linked"
    assert calls.calls == []


def test_endpoint_scoping_and_throttle(group, monkeypatch):
    monkeypatch.setattr("apps.courses.telegram_check._default_caller", lambda: api())
    client = APIClient()
    client.force_authenticate(group.teacher)
    url = f"/api/v1/classroom/teacher/groups/{group.pk}/telegram/check/"
    assert client.get(url).json()["state"] == "unchecked"
    assert client.post(url).json()["state"] == "connected"
    assert client.get(url).json()["state"] == "connected"
    other = User.objects.create_user(email="tpc-other@example.test", role="teacher")
    client.force_authenticate(other)
    assert client.post(url).status_code == 404
    student = User.objects.create_user(email="tpc-student@example.test", role="student")
    client.force_authenticate(student)
    assert client.get(url).status_code == 404
    client.force_authenticate(group.teacher)
    codes = [client.post(url).status_code for _ in range(12)]
    assert 429 in codes


def test_unconfigured_server_reports_unavailable(group, settings):
    settings.TELEGRAM_BOT_TOKEN = ""
    assert check_connection(group)["state"] == "api_unavailable"
