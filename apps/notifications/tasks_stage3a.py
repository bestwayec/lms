"""Stage 3A Telegram Kursxona automation tasks.

Provides idempotent, failure-isolated Celery tasks for:
1. Test published & assigned to a group alert (linked students + group chat).
2. RASH/standard result card to student and linked active parents (respects `enable_rash`).
3. Weekly top summary per active group (skips archived groups and blocked teachers).

Uses `NotificationLog.dedup_key` (unique DB constraint) for strict deduplication
and catches blocked-bot (`Forbidden`), timeout, and network errors per recipient.
"""

from __future__ import annotations

import html
import logging
from datetime import timedelta
from typing import Any

import httpx
from celery import shared_task
from django.conf import settings
from django.db import IntegrityError
from django.db.models import Avg, Count
from django.utils import timezone

logger = logging.getLogger(__name__)

DEFAULT_BOT_USERNAME = "uz_essaygrader_bot"


def _bot_username() -> str:
    raw = (
        getattr(settings, "TELEGRAM_BOT_NAME", "")
        or getattr(settings, "TELEGRAM_BOT_USERNAME", "")
        or DEFAULT_BOT_USERNAME
    )
    cleaned = str(raw).strip().lstrip("@")
    if not cleaned or cleaned.lower() == "grandec_bot":
        return DEFAULT_BOT_USERNAME
    return cleaned


def _site_url() -> str:
    return (
        getattr(settings, "FRONTEND_URL", None)
        or getattr(settings, "SITE_URL", None)
        or "https://grandec.uz"
    ).rstrip("/")


def _tma_app_url() -> str:
    return f"https://t.me/{_bot_username()}/app"


def _post_telegram_message(
    *,
    chat_id: int,
    text: str,
    buttons: list[list[dict[str, str]]] | None = None,
    parse_mode: str = "HTML",
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Send a Telegram Bot API message safely, distinguishing blocked/Forbidden users."""
    token = getattr(settings, "TELEGRAM_BOT_TOKEN", "") or ""
    if not token:
        return {"ok": False, "error": "missing_bot_token", "blocked": False}

    url = f"{getattr(settings, 'TELEGRAM_API_URL', 'https://api.telegram.org').rstrip('/')}/bot{token}/sendMessage"
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": parse_mode,
        "disable_web_page_preview": True,
    }
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}

    try:
        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=payload)
        data = resp.json() if resp.content else {}
    except httpx.TimeoutException:
        return {"ok": False, "error": "timeout", "blocked": False}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300], "blocked": False}

    if data.get("ok"):
        msg_id = (data.get("result") or {}).get("message_id")
        return {"ok": True, "message_id": msg_id, "error": None, "blocked": False}

    desc = str(data.get("description") or f"http_{resp.status_code}")
    is_blocked = resp.status_code == 403 or "forbidden" in desc.lower() or "blocked" in desc.lower()
    return {"ok": False, "error": desc[:300], "blocked": is_blocked}


def _send_deduped(
    *,
    dedup_key: str,
    recipient,
    chat_id: int,
    notification_type: str,
    title: str,
    text: str,
    buttons: list[list[dict[str, str]]] | None = None,
) -> str:
    """Reserve a `NotificationLog` row by `dedup_key` before sending.

    Returns: "sent" | "duplicate" | "blocked" | "failed"
    """
    from apps.notifications.models import NotificationLog

    if NotificationLog.objects.filter(dedup_key=dedup_key).exists():
        return "duplicate"

    try:
        log = NotificationLog.objects.create(
            recipient=recipient,
            channel=NotificationLog.Channel.TELEGRAM,
            notification_type=notification_type,
            title=title[:200],
            message=text,
            dedup_key=dedup_key[:200],
            status=NotificationLog.Status.PENDING,
        )
    except IntegrityError:
        return "duplicate"

    outcome = _post_telegram_message(chat_id=chat_id, text=text, buttons=buttons)
    if outcome["ok"]:
        log.status = NotificationLog.Status.SENT
        log.external_id = str(outcome.get("message_id") or "")
        log.sent_at = timezone.now()
        log.save(update_fields=["status", "external_id", "sent_at"])
        return "sent"

    log.status = NotificationLog.Status.FAILED
    log.error_message = str(outcome.get("error") or "send_failed")[:500]
    log.save(update_fields=["status", "error_message"])
    if outcome.get("blocked"):
        logger.info("Telegram user blocked bot (chat_id=%s dedup=%s)", chat_id, dedup_key)
        return "blocked"
    logger.warning("Telegram send failed (chat_id=%s dedup=%s err=%s)", chat_id, dedup_key, log.error_message)
    return "failed"


def _safe_enqueue(task, *args: Any, **kwargs: Any) -> None:
    """Dispatch a Celery task without ever breaking the caller API transaction."""
    try:
        task.delay(*args, **kwargs)
    except Exception:
        logger.warning("Failed to enqueue %s args=%s", getattr(task, "name", task), args, exc_info=True)


# ---------------------------------------------------------------------------
# 1. Test published & assigned to group alert
# ---------------------------------------------------------------------------
@shared_task(name="notifications.stage3a_notify_test_assigned")
def notify_test_published_assigned_task(test_id: int, group_id: int | None = None) -> dict[str, Any]:
    """Notify linked group members (and group chat if configured) when a test is published."""
    from apps.courses.models import StudentGroup
    from apps.notifications.models import NotificationLog
    from apps.tests.models import Test

    test = Test.objects.select_related("assigned_group", "assigned_group__teacher").filter(pk=test_id).first()
    if test is None or test.status != Test.Status.PUBLISHED:
        return {"status": "skipped_not_published", "sent": 0}

    target_group = None
    if group_id:
        target_group = StudentGroup.objects.select_related("teacher").filter(pk=group_id).first()
    elif test.assigned_group_id:
        target_group = test.assigned_group

    if target_group is None or target_group.status != StudentGroup.Status.ACTIVE:
        return {"status": "skipped_no_active_group", "sent": 0}

    title = html.escape(test.title)
    group_name = html.escape(target_group.name)
    duration_line = (
        f"⏱ Vaqt: <b>{test.time_limit_minutes} daqiqa</b>"
        if getattr(test, "time_limit_minutes", 0)
        else "⏱ Vaqt: <b>Cheksiz</b>"
    )
    rash_tag = " · <b>RASH</b>" if getattr(test, "enable_rash", False) else ""
    web_url = f"{_site_url()}/tests/{test.pk}"
    tma_url = _tma_app_url()

    text = (
        f"📝 <b>Yangi test e’lon qilindi!</b>{rash_tag}\n\n"
        f"<b>{title}</b>\n"
        f"👥 Guruh: <b>{group_name}</b>\n"
        f"{duration_line}\n\n"
        "Testni hoziroq boshlashingiz mumkin 👇"
    )
    buttons = [
        [{"text": "🌐 Web-da ochish", "url": web_url}],
        [{"text": "📱 Telegram ilovada ochish", "url": tma_url}],
    ]

    counts = {"sent": 0, "duplicate": 0, "blocked": 0, "failed": 0}

    # Group Telegram chat (optional)
    group_chat_id = getattr(target_group, "telegram_chat_id", None)
    if group_chat_id:
        res = _send_deduped(
            dedup_key=f"test_pub:{test.pk}:g:{target_group.pk}:chat:{group_chat_id}",
            recipient=target_group.teacher,
            chat_id=int(group_chat_id),
            notification_type=NotificationLog.NotificationType.REMINDER,
            title=f"Yangi test: {test.title}",
            text=text,
            buttons=buttons,
        )
        counts[res] += 1

    # Individual linked group members
    members = target_group.students.filter(is_active=True, telegram_chat_id__isnull=False)
    for student in members:
        res = _send_deduped(
            dedup_key=f"test_pub:{test.pk}:g:{target_group.pk}:u:{student.pk}",
            recipient=student,
            chat_id=int(student.telegram_chat_id),
            notification_type=NotificationLog.NotificationType.REMINDER,
            title=f"Yangi test: {test.title}",
            text=text,
            buttons=buttons,
        )
        counts[res] += 1

    return {"status": "ok", "test_id": test.pk, "group_id": target_group.pk, **counts}


# ---------------------------------------------------------------------------
# 2. RASH / Standard Result Card (Student + Linked Active Parent)
# ---------------------------------------------------------------------------
@shared_task(name="notifications.stage3a_send_rash_result_card")
def send_rash_result_card_task(result_id: int) -> dict[str, Any]:
    """Send a clean Uzbek result card to student and linked active parents.

    Strictly respects `test.enable_rash`: RASH grade & scaled score are shown ONLY
    when `enable_rash` is explicitly True.
    """
    from apps.accounts.models import ParentStudentRelation
    from apps.notifications.models import NotificationLog
    from apps.results.models import Result

    result = (
        Result.objects.select_related("student", "test")
        .filter(pk=result_id)
        .first()
    )
    if result is None:
        return {"status": "not_found", "sent": 0}

    student = result.student
    test = result.test
    rash_enabled = bool(getattr(test, "enable_rash", False))
    pct = float(result.percentage)
    correct = int(result.correct_answers or 0)
    total_q = int(result.total_questions or 0)
    student_name = html.escape(student.get_full_name() or student.email)
    test_title = html.escape(test.title)
    review_url = f"{_site_url()}/results/{result.pk}"

    lines = [
        "📊 <b>Test natijangiz tayyor!</b>" if rash_enabled else "✅ <b>Test yakunlandi!</b>",
        "",
        f"👤 O‘quvchi: <b>{student_name}</b>",
        f"📘 Test: <b>{test_title}</b>",
        f"🎯 To‘g‘ri javoblar: <b>{correct}/{total_q}</b> ({pct:.1f}%)",
    ]
    if rash_enabled:
        grade = (result.rasch_grade or "").strip() or "—"
        scaled = f"{float(result.rasch_score):.1f}" if result.rasch_score is not None else "—"
        lines.append(f"🏅 RASH darajasi: <b>{html.escape(grade)}</b> · Ball: <b>{scaled}</b>")

    lines.append("")
    lines.append("Xatolarni ko‘rib chiqish va tahlil uchun tugmani bosing 👇")
    text = "\n".join(lines)
    buttons = [
        [{"text": "🔎 Xatolarni ko‘rish", "url": review_url}],
        [{"text": "📱 Telegram ilovada ochish", "url": _tma_app_url()}],
    ]

    counts = {"sent": 0, "duplicate": 0, "blocked": 0, "failed": 0}

    if student.is_active and getattr(student, "telegram_chat_id", None):
        res = _send_deduped(
            dedup_key=f"rash_res:{result.pk}:u:{student.pk}",
            recipient=student,
            chat_id=int(student.telegram_chat_id),
            notification_type=NotificationLog.NotificationType.TEST_RESULT,
            title=f"Natija: {test.title}",
            text=text,
            buttons=buttons,
        )
        counts[res] += 1

    parent_rels = ParentStudentRelation.objects.filter(
        student=student,
        is_verified=True,
        instant_alerts_enabled=True,
        parent_telegram_id__isnull=False,
    )
    for rel in parent_rels:
        parent_chat = int(rel.parent_telegram_id)
        if student.telegram_chat_id and parent_chat == int(student.telegram_chat_id):
            continue
        res = _send_deduped(
            dedup_key=f"rash_res:{result.pk}:p:{parent_chat}",
            recipient=student,
            chat_id=parent_chat,
            notification_type=NotificationLog.NotificationType.TEST_RESULT,
            title=f"Ota-ona xabarnomasi: {test.title}",
            text=text,
            buttons=buttons,
        )
        counts[res] += 1

    return {"status": "ok", "result_id": result.pk, "rash_enabled": rash_enabled, **counts}


# ---------------------------------------------------------------------------
# 3. Weekly Group Leaderboard Summary (Active Groups & Active Teachers Only)
# ---------------------------------------------------------------------------
@shared_task(name="notifications.stage3a_send_weekly_group_leaderboard")
def send_weekly_group_leaderboard_task() -> dict[str, Any]:
    """Send weekly top-5 leaderboard summary per active group (idempotent per ISO week)."""
    from apps.courses.models import StudentGroup
    from apps.notifications.models import NotificationLog
    from apps.results.models import Result

    now = timezone.now()
    since = now - timedelta(days=7)
    iso = now.isocalendar()
    week_key = f"{iso.year}-W{iso.week:02d}"

    groups = StudentGroup.objects.filter(
        status=StudentGroup.Status.ACTIVE,
        teacher__is_active=True,
    ).select_related("teacher")

    counts = {"groups_checked": 0, "sent": 0, "duplicate": 0, "blocked": 0, "failed": 0}
    medals = ("🥇", "🥈", "🥉", "4.", "5.")

    for group in groups:
        counts["groups_checked"] += 1
        chat_id = getattr(group, "telegram_chat_id", None) or getattr(group.teacher, "telegram_chat_id", None)
        if not chat_id:
            continue

        top_rows = list(
            Result.objects.filter(
                student__student_groups=group,
                calculated_at__gte=since,
            )
            .values("student_id", "student__first_name", "student__last_name", "student__email")
            .annotate(avg_pct=Avg("percentage"), tests_count=Count("id"))
            .order_by("-avg_pct", "-tests_count")[:5]
        )
        if not top_rows:
            continue

        lines = [
            f"🏆 <b>Haftalik guruh reytingi — {html.escape(group.name)}</b>",
            f"📅 Hafta: <code>{week_key}</code>",
            "",
        ]
        for idx, row in enumerate(top_rows):
            full_name = f"{row['student__first_name'] or ''} {row['student__last_name'] or ''}".strip() or row["student__email"]
            avg_pct = float(row["avg_pct"] or 0.0)
            lines.append(f"{medals[idx]} <b>{html.escape(full_name)}</b> — {avg_pct:.1f}% ({row['tests_count']} test)")

        lines.append("")
        lines.append("Barchaga yangi haftada omad! 🚀")
        res = _send_deduped(
            dedup_key=f"weekly_lb:{group.pk}:{week_key}",
            recipient=group.teacher,
            chat_id=int(chat_id),
            notification_type=NotificationLog.NotificationType.GENERAL,
            title=f"Haftalik reyting: {group.name}",
            text="\n".join(lines),
            buttons=[[{"text": "📱 Reytingni ko‘rish", "url": _tma_app_url()}]],
        )
        counts[res] += 1

    return {"status": "ok", "week": week_key, **counts}
