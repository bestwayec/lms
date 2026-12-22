"""Billing administration: plan catalogue edits, payment history and recorded refunds."""

from decimal import Decimal

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.payments.models import PaymentHistory, SubscriptionPlan, UserSubscription
from apps.payments.subscriptions import grant_subscription

pytestmark = pytest.mark.django_db
PASSWORD = "Fixture-password-1"


@pytest.fixture(autouse=True)
def _clear():
    cache.clear()


@pytest.fixture
def admin():
    return User.objects.create_user(email="billing-admin@example.test", role="admin", password=PASSWORD)


@pytest.fixture
def plan():
    plan, _ = SubscriptionPlan.objects.update_or_create(
        plan_type="pro", defaults={"name": "PRO", "is_active": True, "price_monthly": Decimal("49000")},
    )
    return plan


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_plan_catalogue_edit_is_validated_and_audited(admin, plan):
    student = User.objects.create_user(email="billing-student@example.test", role="student")
    grant_subscription(user=student, plan=plan, days=30, kind="admin", reason="fixture",
                       source=UserSubscription.Source.ADMIN, payment_method="fixture", actor=admin)
    client = _client(admin)
    listing = client.get("/api/v1/panel/billing/plans/").json()
    row = next(p for p in listing["results"] if p["id"] == plan.pk)
    assert row["active_subscribers"] == 1 and any(s["value"] == "chemistry" for s in listing["subjects"])
    path = f"/api/v1/panel/billing/plans/{plan.pk}/"
    assert client.patch(path, {"price_monthly": "-1", "reason": "Price update"}, format="json").status_code == 400
    assert client.patch(path, {"premium_test_subjects": ["astrology"], "reason": "Subject scope"}, format="json").status_code == 400
    assert client.patch(path, {"price_monthly": "59000"}, format="json").status_code == 400  # reason required

    response = client.patch(path, {"price_monthly": "59000", "premium_test_subjects": ["law", "chemistry"],
                                   "reason": "New season pricing"}, format="json")

    assert response.status_code == 200
    plan.refresh_from_db()
    assert plan.price_monthly == Decimal("59000") and plan.premium_test_subjects == ["chemistry", "law"]
    event = AdministrativeAuditEvent.objects.get(action="billing.plan_updated", subject_id=plan.pk)
    assert event.details["changes"]["price_monthly"] == {"before": "49000.00", "after": "59000"}
    # Existing subscriptions are untouched by catalogue edits.
    assert UserSubscription.objects.get(user=student).plan_id == plan.pk


def test_payment_history_and_recorded_refund(admin, plan):
    student = User.objects.create_user(email="billing-buyer@example.test", role="student")
    grant_subscription(user=student, plan=plan, days=30, kind="admin", reason="fixture",
                       source=UserSubscription.Source.ADMIN, payment_method="fixture", actor=admin)
    bank = PaymentHistory.objects.create(user=student, plan=plan, amount=49000, payment_method="bank_transfer",
                                         status="completed", currency="UZS")
    stars = PaymentHistory.objects.create(user=student, plan=plan, amount=100, payment_method="telegram_stars",
                                          status="completed", currency="XTR")
    client = _client(admin)
    history = client.get("/api/v1/panel/billing/payments/", {"q": "billing-buyer"}).json()
    rows = {r["id"]: r for r in history["results"]}
    assert rows[bank.pk]["refundable"] is True and rows[stars.pk]["refundable"] is False
    path = f"/api/v1/panel/billing/payments/{bank.pk}/refund/"
    payload = {"reason": "Customer refund by bank", "confirmation": f"REFUND {bank.pk}", "password": PASSWORD, "revoke": True}
    assert client.post(path, {**payload, "password": "bad"}, format="json").status_code == 403

    response = client.post(path, payload, format="json")

    assert response.status_code == 200 and response.json() == {"refunded": True, "already_refunded": False, "revoked": True}
    bank.refresh_from_db()
    assert bank.status == "refunded"
    assert UserSubscription.objects.get(user=student).status == UserSubscription.Status.REFUNDED
    assert AdministrativeAuditEvent.objects.filter(action="billing.refund_recorded", subject_id=bank.pk).count() == 1
    again = client.post(path, payload, format="json")
    assert again.status_code == 200 and again.json()["already_refunded"] is True
    assert AdministrativeAuditEvent.objects.filter(action="billing.refund_recorded").count() == 1
    stars_path = f"/api/v1/panel/billing/payments/{stars.pk}/refund/"
    assert client.post(stars_path, {**payload, "confirmation": f"REFUND {stars.pk}"}, format="json").status_code == 409


def test_billing_admin_requires_platform_admin(plan):
    teacher = User.objects.create_user(email="billing-teacher@example.test", role="teacher")
    assert _client(teacher).get("/api/v1/panel/billing/plans/").status_code == 403
    assert _client(teacher).get("/api/v1/panel/billing/payments/").status_code == 403
