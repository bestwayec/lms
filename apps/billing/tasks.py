"""
Billing Celery Tasks — Subscription lifecycle, renewal warnings, and automated checks.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from celery import shared_task
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(name="billing.check_expiring_subscriptions")
def check_and_notify_expiring_subscriptions() -> dict[str, Any]:
    """
    Check active paid subscriptions expiring in 3 days or 1 day and send deduplicated
    Telegram alerts via @uz_essaygrader_bot.
    Excludes admins, free/revoked/cancelled/no-expiry plans, and already-notified buckets.
    """
    from apps.notifications.models import NotificationLog
    from apps.notifications.tasks_stage3a import _send_deduped
    from apps.payments.models import UserSubscription

    now = timezone.now()
    three_days_from_now = now + timedelta(days=3, hours=12)

    expiring_subs = (
        UserSubscription.objects.filter(
            status=UserSubscription.Status.ACTIVE,
            expires_at__isnull=False,
            expires_at__gt=now,
            expires_at__lte=three_days_from_now,
        )
        .exclude(plan__plan_type="free")
        .select_related("user", "plan")
    )

    notified_count = 0
    skipped_dup = 0
    site_url = getattr(settings, "FRONTEND_URL", None) or getattr(settings, "SITE_URL", "https://grandec.uz")
    subscribe_url = f"{site_url.rstrip('/')}/subscribe"

    for sub in expiring_subs:
        user = sub.user
        if not user or not user.is_active:
            continue
        if getattr(user, "is_superuser", False) or getattr(user, "role", "") in ("admin", "center_admin"):
            continue
        chat_id = getattr(user, "telegram_chat_id", None)
        if not chat_id:
            continue

        remaining_hours = (sub.expires_at - now).total_seconds() / 3600.0
        if remaining_hours <= 36:
            bucket_days = 1
        elif remaining_hours <= 84:
            bucket_days = 3
        else:
            continue

        plan_name = sub.plan.name if sub.plan else "PRO"
        dedup_key = f"sub_expiry:{sub.pk}:{bucket_days}d:{sub.expires_at.date().isoformat()}"
        text = (
            f"⚠️ <b>Diqqat: Sizning {plan_name} obunangiz tugashiga {bucket_days} kun qoldi!</b>\n\n"
            f"📅 Tugash vaqti: <b>{sub.expires_at.strftime('%d.%m.%Y')}</b>\n\n"
            "Obunangizni uzluksiz davom ettirish uchun yangilashingiz mumkin 👇"
        )
        buttons = [[{"text": "💳 Obunani yangilash", "url": subscribe_url}]]

        try:
            outcome = _send_deduped(
                dedup_key=dedup_key,
                recipient=user,
                chat_id=int(chat_id),
                notification_type=NotificationLog.NotificationType.REMINDER,
                title="Obuna tugash ogohlantirishi",
                text=text,
                buttons=buttons,
            )
            if outcome == "sent":
                notified_count += 1
            elif outcome == "duplicate":
                skipped_dup += 1
        except Exception as exc:
            logger.warning("Failed to send subscription warning to user_id=%s: %s", user.pk, exc)

    return {"status": "ok", "notified": notified_count, "duplicates_skipped": skipped_dup}
