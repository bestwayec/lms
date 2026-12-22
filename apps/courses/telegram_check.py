"""Classroom Telegram connection and permission check (real Bot API calls).

States reported to the teacher:

``not_linked``       no Telegram group is linked to the classroom
``api_unavailable``  Telegram did not answer (timeout, network, 429/5xx)
``invalid_link``     Telegram does not know the linked chat (deleted, migrated)
``bot_not_added``    the bot is not in the group (never added)
``bot_removed``      the bot was removed or banned from the group
``not_admin``        the bot is a member but not an administrator
``connected``        the bot is an administrator: membership updates arrive

Only administrator status is required. GRANDEC reads membership changes and
posts messages; it does not ask for any specific administrator right, and it
never tries to change its own status.
"""

from __future__ import annotations

from typing import Any, Callable

from django.conf import settings
from django.db.models import Count, Max
from django.utils import timezone

from apps.courses.models import ClassroomTelegramMember, StudentGroup
from apps.notifications.telegram_webhook import TelegramApiError, _http_call, _with_retries, redact

Caller = Callable[[str, dict[str, Any] | None], dict[str, Any]]


def _default_caller() -> Caller | None:
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "") or ""
    if not token:
        return None
    return lambda method, payload: _http_call(token, method, payload)


def _classify_chat_error(message: str) -> str:
    text = message.lower()
    if "chat not found" in text or "chat_id is empty" in text:
        return "bot_not_added"
    if "kicked" in text or "bot was blocked" in text:
        return "bot_removed"
    if "migrated" in text or "upgraded to a supergroup" in text:
        return "invalid_link"
    return "invalid_link"


def sync_status(group: StudentGroup) -> dict[str, Any]:
    agg = ClassroomTelegramMember.objects.filter(group=group).aggregate(seen=Count("pk"), last=Max("last_event_at"))
    return {"observed_users": agg["seen"], "last_event_at": agg["last"]}


def check_connection(group: StudentGroup, *, call: Caller | None = None, sleep=None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "linked": bool(group.telegram_chat_id),
        "chat_title": group.telegram_chat_title or "",
        "bot_accessible": None,
        "bot_member": None,
        "bot_admin": None,
        "operations": {"membership_sync": False, "send_messages": False},
        "sync": sync_status(group),
    }
    if not group.telegram_chat_id:
        return _record(group, result, "not_linked")
    caller = call or _default_caller()
    if caller is None:
        return _record(group, result, "api_unavailable", "Telegram integration is not configured on this server.")
    kwargs = {"sleep": sleep} if sleep else {}
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "") or ""
    try:
        me = _with_retries(caller, "getMe", **kwargs)
        result["bot_accessible"] = True
        result["bot_username"] = me.get("username", "")
    except TelegramApiError as exc:
        result["bot_accessible"] = False
        return _record(group, result, "api_unavailable", redact(str(exc), token))
    try:
        chat = _with_retries(caller, "getChat", {"chat_id": group.telegram_chat_id}, **kwargs)
        result["chat_title"] = chat.get("title") or result["chat_title"]
    except TelegramApiError as exc:
        if exc.retryable:
            return _record(group, result, "api_unavailable", redact(str(exc), token))
        result["bot_member"] = False
        return _record(group, result, _classify_chat_error(str(exc)), redact(str(exc), token))
    try:
        member = _with_retries(caller, "getChatMember", {"chat_id": group.telegram_chat_id, "user_id": me.get("id")}, **kwargs)
    except TelegramApiError as exc:
        if exc.retryable:
            return _record(group, result, "api_unavailable", redact(str(exc), token))
        result["bot_member"] = False
        return _record(group, result, "bot_not_added", redact(str(exc), token))
    status = str(member.get("status") or "")
    if status in ("left", "kicked"):
        result["bot_member"] = False
        return _record(group, result, "bot_removed")
    result["bot_member"] = True
    can_send = status in ("administrator", "creator") or member.get("can_send_messages", True) is not False
    result["operations"]["send_messages"] = bool(can_send)
    if status not in ("administrator", "creator"):
        result["bot_admin"] = False
        return _record(group, result, "not_admin")
    result["bot_admin"] = True
    result["operations"]["membership_sync"] = True
    return _record(group, result, "connected")


def _record(group: StudentGroup, result: dict[str, Any], state: str, detail: str = "") -> dict[str, Any]:
    now = timezone.now()
    fields = ["telegram_check_status"]
    group.telegram_check_status = state
    if state == "connected":
        group.telegram_checked_at = now
        fields.append("telegram_checked_at")
    StudentGroup.objects.filter(pk=group.pk).update(**{f: getattr(group, f) for f in fields})
    result.update({
        "state": state,
        "detail": detail[:200],
        "checked_at": now,
        "last_success_at": group.telegram_checked_at,
    })
    return result
