"""Telegram Stars (XTR) checkout is disabled; history is preserved.

Stars orders can no longer be created, invoiced, pre-checked-out or
activated. Existing ``TelegramOrder`` rows (financial audit history) stay
readable and a historic refund can still be recorded, but nothing in this
module may grant a subscription any more.
"""

from django.test import TestCase

from apps.accounts.models import User
from apps.payments.models import (
    SubscriptionPlan,
    TelegramOrder,
    UserSubscription,
)
from apps.payments.stars import (
    DISABLED_MESSAGE,
    activate_from_successful_payment,
    create_order,
    mark_invoice_sent,
    validate_pre_checkout,
)

STARS = 100


def make_plan(plan_type: str, **overrides) -> SubscriptionPlan:
    defaults = {
        "name": plan_type.upper(),
        "description": "",
        "price_monthly": 15000,
        "price_yearly": 0,
        "duration_days": 30,
        "telegram_stars_price": STARS,
        "is_public": True,
        "is_active": True,
    }
    defaults.update(overrides)
    plan, _created = SubscriptionPlan.objects.get_or_create(
        plan_type=plan_type, defaults=defaults
    )
    for field, value in defaults.items():
        setattr(plan, field, value)
    plan.save()
    return plan


class StarsDisabledTests(TestCase):
    def setUp(self):
        self.student = User.objects.create_user(
            email="stars-disabled-student@example.test",
            password="StrongPass123!",
            role="student",
        )
        self.plan = make_plan("start")

    def test_create_order_is_refused_and_creates_nothing(self):
        with self.assertRaises(ValueError) as ctx:
            create_order(self.student, self.plan)
        self.assertEqual(str(ctx.exception), DISABLED_MESSAGE)
        self.assertEqual(TelegramOrder.objects.count(), 0)
        self.assertEqual(UserSubscription.objects.count(), 0)

    def test_create_order_refused_even_without_stars_price(self):
        plan = make_plan("starter", telegram_stars_price=None)
        with self.assertRaises(ValueError):
            create_order(self.student, plan)
        self.assertEqual(TelegramOrder.objects.count(), 0)

    def test_mark_invoice_sent_is_refused(self):
        order = TelegramOrder.objects.create(
            user=self.student,
            plan=self.plan,
            payload="grandec:legacyhist",
            amount_stars=STARS,
            currency="XTR",
            status=TelegramOrder.Status.CREATED,
        )
        with self.assertRaises(ValueError):
            mark_invoice_sent(order)
        order.refresh_from_db()
        self.assertEqual(order.status, TelegramOrder.Status.CREATED)

    def test_pre_checkout_always_rejected(self):
        ok, error, order = validate_pre_checkout(
            payload="grandec:whatever",
            currency="XTR",
            total_amount=STARS,
            payer_telegram_id=123,
        )
        self.assertFalse(ok)
        self.assertEqual(error, DISABLED_MESSAGE)
        self.assertIsNone(order)

    def test_successful_payment_never_activates(self):
        ok, message, subscription = activate_from_successful_payment(
            payload="grandec:legacyhist",
            currency="XTR",
            total_amount=STARS,
            telegram_payment_charge_id="tg-charge-1",
        )
        self.assertFalse(ok)
        self.assertEqual(message, DISABLED_MESSAGE)
        self.assertIsNone(subscription)
        self.assertEqual(UserSubscription.objects.count(), 0)

    def test_historical_order_history_is_preserved(self):
        order = TelegramOrder.objects.create(
            user=self.student,
            plan=self.plan,
            payload="grandec:hist123",
            amount_stars=STARS,
            currency="XTR",
            status=TelegramOrder.Status.PAID,
            telegram_payment_charge_id="tg-charge-old",
        )
        self.assertEqual(TelegramOrder.objects.count(), 1)
        self.assertEqual(order.currency, "XTR")
        self.assertEqual(self.plan.telegram_stars_price, STARS)
