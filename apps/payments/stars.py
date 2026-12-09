"""Telegram Stars (XTR) orders — disabled.

Stars checkout was removed: new purchases are manual UZS card transfers
verified by an admin (``apps.payments.manual``) or one-time vouchers.
This module keeps the historical ``TelegramOrder`` rows readable for audit
and refuses every new order, pre-checkout and activation. Nothing here may
grant a subscription any more.
"""

from __future__ import annotations

import logging
import secrets

from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    EntitlementAuditLog,
    SubscriptionPlan,
    TelegramOrder,
    UserSubscription,
)
from .subscriptions import grant_subscription

logger = logging.getLogger(__name__)

STARS_CURRENCY = "XTR"


def _new_payload() -> str:
    """Opaque, unguessable order payload (never a sequential id)."""
    return f"grandec:{secrets.token_hex(12)}"


DISABLED_MESSAGE = (
    "Telegram Stars orqali to'lov o'chirilgan. "
    "Iltimos, karta orqali to'lov qiling va chek yuboring, "
    "yoki GRANDEC vaucher kodidan foydalaning."
)


def _disabled() -> ValueError:
    return ValueError(DISABLED_MESSAGE)


def create_order(user, plan: SubscriptionPlan) -> TelegramOrder:
    """Refuse every new Stars order (checkout removed)."""
    raise _disabled()


def mark_invoice_sent(order: TelegramOrder) -> TelegramOrder:
    # No new invoices are ever sent; kept only so legacy callers fail safe.
    raise _disabled()


def cancel_order(order: TelegramOrder) -> TelegramOrder:
    if order.status in {
        TelegramOrder.Status.CREATED,
        TelegramOrder.Status.INVOICE_SENT,
    }:
        order.status = TelegramOrder.Status.CANCELLED
        order.save(update_fields=["status", "updated_at"])
    return order


# ---------------------------------------------------------------------------
# Pre-checkout
# ---------------------------------------------------------------------------


def validate_pre_checkout(
    *,
    payload: str,
    currency: str,
    total_amount: int,
    payer_telegram_id: int | None = None,
) -> tuple[bool, str | None, TelegramOrder | None]:
    """Always reject: Stars pre-checkout is disabled."""
    return False, DISABLED_MESSAGE, None
    order = TelegramOrder.objects.filter(payload=payload).select_related("plan", "user").first()
    if order is None:
        return False, "Buyurtma topilmadi.", None
    if payer_telegram_id is not None:
        owner_tg = getattr(order.user, "telegram_chat_id", None)
        if not owner_tg or int(owner_tg) != int(payer_telegram_id):
            logger.warning("Stars pre-checkout by a non-owner for order %s", order.payload)
            return False, "Bu buyurtma boshqa hisob uchun yaratilgan.", order
    if order.status not in {
        TelegramOrder.Status.CREATED,
        TelegramOrder.Status.INVOICE_SENT,
    }:
        return False, "Buyurtma holati to'lovga mos emas.", order
    if currency != STARS_CURRENCY:
        return False, "To'lov valyutasi noto'g'ri.", order
    if int(total_amount) != int(order.amount_stars):
        logger.warning(
            "Stars amount mismatch for order %s: expected %s got %s",
            order.payload,
            order.amount_stars,
            total_amount,
        )
        return False, "To'lov summasi buyurtmaga mos kelmadi.", order
    plan = order.plan
    if not plan.is_active or not plan.is_public:
        return False, "Reja hozircha mavjud emas.", order
    if int(plan.telegram_stars_price or 0) != int(order.amount_stars):
        # An administrator changed the price after the invoice was issued.
        return False, "Reja narxi o'zgargan. Iltimos, qaytadan urinib ko'ring.", order
    return True, None, order


# ---------------------------------------------------------------------------
# Payment confirmation
# ---------------------------------------------------------------------------


def activate_from_successful_payment(
    *,
    payload: str,
    currency: str,
    total_amount: int,
    telegram_payment_charge_id: str,
    provider_payment_charge_id: str = "",
    raw: dict | None = None,
) -> tuple[bool, str, UserSubscription | None]:
    """Always refuse: Stars activation is disabled. Historical orders stay
    in the database for audit; they can no longer grant access."""
    return False, DISABLED_MESSAGE, None
    if not telegram_payment_charge_id:
        return False, "To'lov identifikatori yo'q.", None

    with transaction.atomic():
        order = (
            TelegramOrder.objects.select_for_update()
            .select_related("plan", "user")
            .filter(payload=payload)
            .first()
        )
        if order is None:
            # Unknown payload: could belong to another bot/secret. Never guess.
            logger.warning("successful_payment with unknown payload %r", payload)
            return False, "Buyurtma topilmadi.", None

        if order.status == TelegramOrder.Status.PAID:
            subscription = UserSubscription.objects.filter(user=order.user).first()
            return True, "To'lov allaqachon tasdiqlangan.", subscription

        if currency != STARS_CURRENCY:
            order.status = TelegramOrder.Status.FAILED
            order.raw_payload = raw or {}
            order.save(update_fields=["status", "raw_payload", "updated_at"])
            return False, "To'lov valyutasi noto'g'ri.", None

        if int(total_amount) != int(order.amount_stars):
            order.status = TelegramOrder.Status.FAILED
            order.raw_payload = raw or {}
            order.save(update_fields=["status", "raw_payload", "updated_at"])
            logger.warning(
                "Paid amount mismatch for order %s: expected %s got %s",
                order.payload,
                order.amount_stars,
                total_amount,
            )
            return False, "To'lov summasi mos kelmadi.", None

        if int(order.plan.telegram_stars_price or 0) != int(order.amount_stars):
            order.status = TelegramOrder.Status.FAILED
            order.raw_payload = raw or {}
            order.save(update_fields=["status", "raw_payload", "updated_at"])
            return False, "Reja narxi o'zgargan.", None

        if order.status not in {
            TelegramOrder.Status.CREATED,
            TelegramOrder.Status.INVOICE_SENT,
        }:
            return False, "Buyurtma holati to'lovni qabul qilmaydi.", None

        try:
            order.telegram_payment_charge_id = telegram_payment_charge_id
            order.provider_payment_charge_id = provider_payment_charge_id
            order.raw_payload = raw or {}
            order.status = TelegramOrder.Status.PAID
            order.paid_at = timezone.now()
            # The savepoint is load-bearing: without it the IntegrityError that
            # a concurrent duplicate charge id raises would mark the whole
            # outer transaction as needing rollback, and the follow-up read
            # below would fail with TransactionManagementError on every
            # backend. Same guard as apps/accounts/services/telegram_identity.
            with transaction.atomic():
                order.save(
                    update_fields=[
                        "telegram_payment_charge_id",
                        "provider_payment_charge_id",
                        "raw_payload",
                        "status",
                        "paid_at",
                        "updated_at",
                    ]
                )
        except IntegrityError:
            # The same charge id was recorded concurrently — do not double-grant.
            order.refresh_from_db()
            subscription = UserSubscription.objects.filter(user=order.user).first()
            return True, "To'lov allaqachon tasdiqlangan.", subscription

        subscription = None  # unreachable: disabled above

    return True, "Obuna faollashtirildi.", subscription


def refund_order(order: TelegramOrder, *, actor=None, reason: str = "") -> bool:
    """Record a Telegram refund and revoke the subscription it granted.

    A refund must never leave paid entitlement in place; the individual
    student's essays and history are untouched.
    """
    with transaction.atomic():
        order = TelegramOrder.objects.select_for_update().get(pk=order.pk)
        if order.status == TelegramOrder.Status.REFUNDED:
            return True
        order.status = TelegramOrder.Status.REFUNDED
        order.save(update_fields=["status", "updated_at"])
        subscription = (
            UserSubscription.objects.select_for_update().filter(user=order.user).first()
        )
        if subscription is not None:
            subscription.status = UserSubscription.Status.REFUNDED
            subscription.cancelled_at = timezone.now()
            subscription.save(update_fields=["status", "cancelled_at", "updated_at"])
        EntitlementAuditLog.objects.create(
            actor=actor,
            student=order.user,
            action=EntitlementAuditLog.Action.REFUND_SUBSCRIPTION,
            details={
                "plan": order.plan.plan_type,
                "payload": order.payload,
                "charge_id": order.telegram_payment_charge_id or "",
                "reason": reason,
            },
        )
    return True


def pending_orders_for(user) -> list[TelegramOrder]:
    return list(
        TelegramOrder.objects.filter(
            user=user,
            status__in=(
                TelegramOrder.Status.CREATED,
                TelegramOrder.Status.INVOICE_SENT,
            ),
        ).select_related("plan")
    )
