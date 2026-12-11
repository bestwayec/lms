"""Legacy Telegram bot payment hooks — permanently disabled.

In-bot checkout was removed: new purchases are manual UZS card transfers
verified by an admin (``apps.payments.manual``) or one-time GRANDEC vouchers.
Historical ``TelegramOrder`` rows stay in the database read-only for audit.

Every function here fails closed. They exist only so that a stale bot button
or a replayed Telegram update is answered with a clear refusal instead of a
crash. Nothing in this module may create an order or grant a subscription.
"""

from __future__ import annotations

from .models import SubscriptionPlan, TelegramOrder, UserSubscription

DISABLED_MESSAGE = (
    "Telegram Stars orqali to'lov o'chirilgan. "
    "Iltimos, karta orqali to'lov qiling va chek yuboring, "
    "yoki GRANDEC vaucher kodidan foydalaning."
)


def _disabled() -> ValueError:
    return ValueError(DISABLED_MESSAGE)


def create_order(user, plan: SubscriptionPlan) -> TelegramOrder:
    """Refuse every new in-bot order (checkout removed)."""
    raise _disabled()


def mark_invoice_sent(order: TelegramOrder) -> TelegramOrder:
    """No invoice is ever sent; legacy callers fail safe."""
    raise _disabled()


def validate_pre_checkout(
    *,
    payload: str,
    currency: str,
    total_amount: int,
    payer_telegram_id: int | None = None,
) -> tuple[bool, str | None, TelegramOrder | None]:
    """Always reject a pre-checkout query."""
    return False, DISABLED_MESSAGE, None


def activate_from_successful_payment(
    *,
    payload: str,
    currency: str,
    total_amount: int,
    telegram_payment_charge_id: str,
    provider_payment_charge_id: str = "",
    raw: dict | None = None,
) -> tuple[bool, str, UserSubscription | None]:
    """Always refuse: a replayed payment update can never grant access."""
    return False, DISABLED_MESSAGE, None
