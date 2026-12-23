"""
Payments services: Receipt approval, rejection, notifications, and subscription activation.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from html import escape
from io import BytesIO
from typing import Any

import requests
from PIL import Image

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.notifications.services.telegram_service import TelegramService
from .models import (
    PaymentHistory,
    PaymentReceipt,
    SubscriptionPlan,
    UserSubscription,
)
from .subscriptions import grant_subscription

logger = logging.getLogger(__name__)

MAX_RECEIPT_FILE_SIZE = 5 * 1024 * 1024  # 5 MB


def validate_and_hash_receipt_image(file_or_bytes: Any) -> tuple[str, bytes]:
    """
    Validates uploaded payment receipt image:
    1. Size must not exceed 5MB.
    2. Validates format via magic bytes (JPG/PNG/WEBP).
    3. Calculates SHA-256 hash.
    4. Anti-fraud check: Checks if another receipt with same hash is pending or approved.

    Returns (image_hash, raw_bytes).
    Raises ValueError on validation failure.
    """
    from apps.core.validators import UploadTooLargeError, read_uploaded_bytes_capped

    if hasattr(file_or_bytes, "read"):
        raw_bytes = read_uploaded_bytes_capped(file_or_bytes, max_bytes=MAX_RECEIPT_FILE_SIZE)
    elif isinstance(file_or_bytes, (bytes, bytearray)):
        raw_bytes = bytes(file_or_bytes)
        if len(raw_bytes) > MAX_RECEIPT_FILE_SIZE:
            raise UploadTooLargeError(
                MAX_RECEIPT_FILE_SIZE,
                message="Fayl hajmi 5MB dan oshmasligi kerak.",
            )
    else:
        raise ValueError("Rasm formati noto'g'ri.")

    if not raw_bytes:
        raise ValueError("To'lov cheki fayli bo'sh bo'lishi mumkin emas.")

    # Magic bytes verification:
    # JPEG: starts with \xff\xd8\xff
    # PNG: starts with \x89PNG\r\n\x1a\n
    # WEBP: starts with RIFF and WEBP at bytes 8..12
    # PDF: starts with %PDF-
    from apps.core.validators import MAX_IMAGE_PIXELS, configure_pillow_safety

    if raw_bytes[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
        raise ValueError(
            "Faqat JPG, PNG, WEBP yoki PDF formatidagi cheklar qabul qilinadi."
        )

    is_jpeg = raw_bytes[:3] == b"\xff\xd8\xff"
    is_png = raw_bytes[:8] == b"\x89PNG\r\n\x1a\n"
    is_webp = (
        raw_bytes[:4] == b"RIFF" and len(raw_bytes) > 12 and raw_bytes[8:12] == b"WEBP"
    )
    is_pdf = raw_bytes[:5] == b"%PDF-"

    if not (is_jpeg or is_png or is_webp or is_pdf):
        raise ValueError(
            "Faqat JPG, PNG, WEBP yoki PDF formatidagi cheklar qabul qilinadi."
        )

    if not is_pdf:
        configure_pillow_safety(MAX_IMAGE_PIXELS)
        try:
            with Image.open(BytesIO(raw_bytes)) as img:
                fmt = (img.format or "").upper()
                width, height = img.size
                if fmt not in ("JPEG", "JPG", "PNG", "WEBP"):
                    raise ValueError(
                        "Faqat JPG, PNG, WEBP yoki PDF formatidagi cheklar qabul qilinadi."
                    )
                if width * height > MAX_IMAGE_PIXELS:
                    raise ValueError("Rasm o'lchami ruxsat etilgan maksimal pikseldan oshib ketdi.")
                img.verify()
        except ValueError:
            raise
        except Exception:
            raise ValueError(
                "Faqat JPG, PNG, WEBP yoki PDF formatidagi cheklar qabul qilinadi."
            )

    image_hash = hashlib.sha256(raw_bytes).hexdigest()

    # Anti-fraud duplicate detection
    duplicate = PaymentReceipt.objects.filter(
        image_hash=image_hash,
        status__in=[PaymentReceipt.Status.PENDING, PaymentReceipt.Status.APPROVED],
    ).exists()

    if duplicate:
        raise ValueError(
            "⚠️ Ushbu to'lov cheki avval tizimga yuklangan! Qayta ishlatish taqiqlanadi."
        )

    return image_hash, raw_bytes


def notify_admin_new_receipt(receipt: PaymentReceipt) -> None:
    """Send alert to superadmin Telegram with photo and inline action buttons."""
    bot_token = getattr(settings, "TELEGRAM_BOT_TOKEN", None)
    admin_targets = set()
    configured_admin = getattr(settings, "ADMIN_TELEGRAM_ID", None)
    if configured_admin:
        try:
            admin_targets.add(int(configured_admin))
        except (ValueError, TypeError):
            pass

    user = receipt.user
    user_name = user.get_full_name() or user.email
    tg_handle = f"@{user.telegram_username}" if getattr(user, "telegram_username", None) else f"ID: {user.id}"
    plan_name = receipt.plan.upper()
    created_str = (
        receipt.created_at.strftime("%d.%m.%Y, %H:%M")
        if receipt.created_at
        else timezone.now().strftime("%d.%m.%Y, %H:%M")
    )

    reference = getattr(receipt, "reference_code", "") or ""
    caption = (
        "🧾 <b>Yangi to'lov cheki!</b>\n"
        f"👤 <b>Foydalanuvchi:</b> {user_name} ({tg_handle})\n"
        f"📦 <b>Tanlangan tarif:</b> {plan_name} ({int(receipt.amount):,} so'm)\n"
        f"🔖 <b>Referens:</b> {reference or f'#{receipt.id}'}\n"
        f"📅 <b>Sana:</b> {created_str}\n"
        f"⏳ <b>Holat:</b> admin tasdig'i kutilmoqda (tarif hali yoqilmagan)"
    )

    reply_markup = {
        "inline_keyboard": [
            [
                {
                    "text": "✅ Tasdiqlash",
                    "callback_data": f"approve_receipt_{receipt.id}",
                },
                {"text": "❌ Rad etish", "callback_data": f"reject_receipt_{receipt.id}"},
            ]
        ]
    }

    if not bot_token:
        logger.warning(
            "TELEGRAM_BOT_TOKEN not configured; cannot notify admin of receipt #%s",
            receipt.id,
        )
        return

    # Deliver to superadmin(s)
    for admin_id in admin_targets:
        delivered = False
        if receipt.receipt_image:
            try:
                image_path = getattr(receipt.receipt_image, "path", None)
                if image_path and os.path.exists(image_path):
                    with open(image_path, "rb") as photo_file:
                        resp = requests.post(
                            f"https://api.telegram.org/bot{bot_token}/sendPhoto",
                            data={
                                "chat_id": admin_id,
                                "caption": caption,
                                "parse_mode": "HTML",
                                "reply_markup": json.dumps(reply_markup),
                            },
                            files={"photo": photo_file},
                            timeout=10,
                        )
                        if resp.status_code == 200:
                            delivered = True
            except Exception as exc:
                logger.warning("Failed to send receipt photo to admin %s: %s", admin_id, exc)

        if not delivered:
            try:
                requests.post(
                    f"https://api.telegram.org/bot{bot_token}/sendMessage",
                    json={
                        "chat_id": admin_id,
                        "text": caption,
                        "parse_mode": "HTML",
                        "reply_markup": reply_markup,
                    },
                    timeout=10,
                )
            except Exception as exc:
                logger.warning("Failed to send receipt text message to admin %s: %s", admin_id, exc)


def card_transfer_plans(*, purchasable_only: bool = True) -> dict[str, SubscriptionPlan]:
    """Canonical bank transfer products and their administrator-configured quotes."""
    plans = {
        plan.plan_type: plan
        for plan in SubscriptionPlan.objects.filter(plan_type__in=("start", "starter", "pro", "premium"))
    }
    if "starter" not in plans and "start" in plans:
        plans["starter"] = plans["start"]
    return {
        code: plan
        for code in ("starter", "pro", "premium")
        if (plan := plans.get(code)) and (
            not purchasable_only or (plan.is_purchasable and plan.price_monthly > 0)
        )
    }


@transaction.atomic
def approve_payment_receipt(
    receipt: PaymentReceipt, admin_user=None
) -> UserSubscription:
    """
    To'lov chekini tasdiqlash (race-safe via select_for_update):
    - Status 'approved' qilinadi.
    - UserSubscription faollashtiriladi / +30 kunga uzaytiriladi.
    - User Profile plan maydoni yangilanadi ('starter' yoki 'premium').
    - PaymentHistory yozuvi saqlanadi.
    - Agar foydalanuvchi Telegram bog'lagan bo'lsa, xabarnoma yuboriladi.
    """
    locked_receipt = (
        PaymentReceipt.objects.select_for_update(of=("self",))
        .select_related("user")
        .filter(pk=receipt.pk)
        .first()
    )
    if locked_receipt is not None:
        if locked_receipt.status == PaymentReceipt.Status.APPROVED:
            existing_sub = getattr(locked_receipt.user, "subscription", None)
            if existing_sub is not None:
                return existing_sub
            raise ValueError("Chek allaqachon tasdiqlangan.")
        receipt = locked_receipt
    if receipt.status != PaymentReceipt.Status.PENDING:
        raise ValueError("Faqat kutilayotgan chekni tasdiqlash mumkin.")
    plan_code = "starter" if receipt.plan == "start" else receipt.plan
    plan = card_transfer_plans(purchasable_only=False).get(plan_code)
    if not plan:
        raise ValueError("Chek tarifi topilmadi.")

    receipt.status = PaymentReceipt.Status.APPROVED
    receipt.reviewed_at = timezone.now()
    if admin_user and getattr(admin_user, "is_authenticated", False):
        receipt.reviewed_by = admin_user
    receipt.save(update_fields=["status", "reviewed_at", "reviewed_by", "updated_at"])

    # Honor the configured plan and duration without rewriting the catalogue.
    source = (
        UserSubscription.Source.TELEGRAM_BOT
        if receipt.source == PaymentReceipt.Source.BOT
        else UserSubscription.Source.WEBSITE
    )
    sub = grant_subscription(
        user=receipt.user,
        plan=plan,
        kind="approved_payment",
        source=source,
        payment_method="card",
        payment_reference=f"receipt:{receipt.id}",
        grant_source="admin_card_receipt",
        days=plan.duration_days,
        is_trial=False,
        actor=admin_user,
        reason=f"Payment receipt #{receipt.id} approved ({receipt.plan})",
    )

    # 3. Update user profile plan
    if hasattr(receipt.user, "profile"):
        receipt.user.profile.plan = receipt.plan
        receipt.user.profile.save(update_fields=["plan"])

    # 4. Create PaymentHistory record
    PaymentHistory.objects.create(
        user=receipt.user,
        plan=plan,
        amount=receipt.amount,
        currency="UZS",
        payment_method="card",
        payment_id=f"RECEIPT-{receipt.id}",
        status=PaymentHistory.PaymentStatus.COMPLETED,
        description=f"Karta orqali to'lov cheki (#{receipt.id}) tasdiqlandi",
        completed_at=timezone.now(),
    )

    # 5. Send Telegram notification if user has linked Telegram
    telegram_id = getattr(receipt.user, "telegram_chat_id", None)
    if telegram_id:
        try:
            plan_title = escape(plan.name)
            msg = (
                f"🎉 <b>To'lovingiz tasdiqlandi! Sizda {plan_title} faollashtirildi.</b>\n\n"
                f"📦 Tarif: <b>{plan_title}</b> ({plan.duration_days} kun)\n"
                f"💰 Summa: <b>{int(receipt.amount):,} so'm</b>\n\n"
                f"🚀 Boshlash: https://grandec.uz/dashboard/"
            )
            TelegramService.send_general_notification(
                chat_id=telegram_id,
                text=msg,
                title="To'lov tasdiqlandi",
                recipient=receipt.user,
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning("Failed to notify user via Telegram: %s", e)

    return sub


@transaction.atomic
def reject_payment_receipt(
    receipt: PaymentReceipt, note: str = "", admin_user=None
) -> None:
    """
    To'lov chekini rad etish:
    - Status 'rejected' qilinadi.
    - Admin izohi (admin_note) saqlanadi.
    - Agar Telegram ulangan bo'lsa, xabarnoma yuboriladi.
    """
    locked_receipt = (
        PaymentReceipt.objects.select_for_update(of=("self",))
        .select_related("user")
        .filter(pk=receipt.pk)
        .first()
    )
    if locked_receipt is not None:
        if locked_receipt.status == PaymentReceipt.Status.APPROVED:
            raise ValueError("Tasdiqlangan chekni rad etib bo'lmaydi.")
        if locked_receipt.status == PaymentReceipt.Status.REJECTED:
            return None
        receipt = locked_receipt
    elif receipt.status != PaymentReceipt.Status.PENDING:
        raise ValueError("Faqat kutilayotgan chekni rad etish mumkin.")
    receipt.status = PaymentReceipt.Status.REJECTED
    receipt.admin_note = note
    receipt.reviewed_at = timezone.now()
    if admin_user and getattr(admin_user, "is_authenticated", False):
        receipt.reviewed_by = admin_user
    receipt.save(update_fields=["status", "admin_note", "reviewed_at", "reviewed_by", "updated_at"])

    # Revert trial immediately back to FREE upon rejection
    user = receipt.user
    sub = getattr(user, "subscription", None)
    if sub and (
        getattr(sub, "is_trial", False)
        or getattr(sub, "grant_source", "") == "receipt_trial"
        or getattr(sub, "payment_reference", "") == f"receipt_trial:{receipt.id}"
    ):
        from .subscriptions import revoke_subscription

        revoke_subscription(
            user,
            actor=admin_user if getattr(admin_user, "is_authenticated", False) else None,
            reason=f"Receipt #{receipt.id} rejected: trial revoked",
        )
        if hasattr(user, "profile"):
            user.profile.plan = "free"
            user.profile.save(update_fields=["plan"])
        logger.info("Reverted 24h trial to FREE for user %s after receipt #%s rejection", user.id, receipt.id)

    telegram_id = getattr(receipt.user, "telegram_chat_id", None)
    if telegram_id:
        try:
            reason_text = (
                f"Sabab: <i>{note}</i>"
                if note
                else "Iltimos, to'lov ma'lumotlarini tekshirib qaytadan urinib ko'ring."
            )
            msg = (
                f"⚠️ <b>To'lov chekingiz rad etildi</b>\n\n"
                f"📦 Tarif: <b>{receipt.plan.capitalize()}</b>\n"
                f"{reason_text}\n\n"
                f"Qo'shimcha savollar bo'yicha @grandec_admin bilan bog'lanishingiz mumkin."
            )
            TelegramService.send_general_notification(
                chat_id=telegram_id,
                text=msg,
                title="To'lov rad etildi",
                recipient=receipt.user,
                parse_mode="HTML",
            )
        except Exception as e:
            logger.warning("Failed to notify user via Telegram: %s", e)
