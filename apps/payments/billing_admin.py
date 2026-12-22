"""Platform billing administration: plan catalogue, payment history and refunds.

Prices are configuration, never invented: the API edits existing plan rows and
creates plans only with values an administrator enters. Changing a price never
touches existing subscriptions or payment records. Refunds here only *record*
a refund that was settled outside the application (bank transfer, cash); no
money is moved, and Telegram Stars refunds stay with the Telegram flow.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.payments.models import PaymentHistory, SubscriptionPlan, UserSubscription, validate_test_subjects

EDITABLE_PLAN_FIELDS = {
    "name": str, "description": str, "price_monthly": Decimal, "price_yearly": Decimal, "is_active": bool,
    "sort_order": int, "premium_test_subjects": list, "max_tests_per_day": int, "max_essays_per_week": int,
}
_MONEY_LIMIT = Decimal("1000000000")


class BillingError(ValueError):
    pass


def plan_payload(plan: SubscriptionPlan) -> dict[str, Any]:
    return {
        "id": plan.pk, "name": plan.name, "plan_type": plan.plan_type, "description": plan.description,
        "price_monthly": str(plan.price_monthly), "price_yearly": str(plan.price_yearly),
        "is_active": plan.is_active, "sort_order": plan.sort_order,
        "premium_test_subjects": list(plan.premium_test_subjects or []),
        "max_tests_per_day": plan.max_tests_per_day, "max_essays_per_week": plan.max_essays_per_week,
        "active_subscribers": getattr(plan, "active_subscribers", None),
    }


def list_plans():
    now = timezone.now()
    counts = dict(
        UserSubscription.objects.filter(status=UserSubscription.Status.ACTIVE)
        .filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        .values("plan_id").annotate(n=Count("pk")).values_list("plan_id", "n")
    )
    plans = list(SubscriptionPlan.objects.order_by("sort_order", "pk"))
    for plan in plans:
        plan.active_subscribers = counts.get(plan.pk, 0)
    return [plan_payload(p) for p in plans]


def _clean(field: str, value):
    kind = EDITABLE_PLAN_FIELDS[field]
    if kind is Decimal:
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise BillingError(f"{field}: enter a number.") from exc
        if amount < 0 or amount >= _MONEY_LIMIT or amount.as_tuple().exponent < -2:
            raise BillingError(f"{field}: enter a non-negative amount with at most two decimals.")
        return amount
    if kind is bool:
        if not isinstance(value, bool):
            raise BillingError(f"{field}: true or false.")
        return value
    if kind is int:
        if type(value) is not int or not 0 <= value <= 100_000:
            raise BillingError(f"{field}: enter a whole number between 0 and 100000.")
        return value
    if kind is list:
        try:
            validate_test_subjects(value)
        except DjangoValidationError as exc:
            raise BillingError("premium_test_subjects: choose subjects from the catalogue.") from exc
        return sorted(set(value))
    if not isinstance(value, str) or len(value.strip()) > (100 if field == "name" else 2000):
        raise BillingError(f"{field}: text is too long.")
    if field == "name" and not value.strip():
        raise BillingError("name: required.")
    return value.strip()


@transaction.atomic
def update_plan(plan_id: int, data: dict[str, Any], actor, *, reason: str) -> SubscriptionPlan:
    plan = SubscriptionPlan.objects.select_for_update().get(pk=plan_id)
    changes = {}
    for field, value in data.items():
        if field not in EDITABLE_PLAN_FIELDS:
            continue
        cleaned = _clean(field, value)
        current = getattr(plan, field)
        if current != cleaned:
            changes[field] = {"before": _plain(current), "after": _plain(cleaned)}
            setattr(plan, field, cleaned)
    if not changes:
        return plan
    plan.full_clean(exclude=["plan_type"])
    plan.save()
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=plan.pk, action="billing.plan_updated", reason=reason,
        details={"changes": changes},
    )
    return plan


def _plain(value):
    if isinstance(value, Decimal):
        return str(value)
    return value


def payment_history(*, status: str = "", method: str = "", query: str = "", page: int = 1, page_size: int = 25):
    from django.core.paginator import Paginator

    qs = PaymentHistory.objects.select_related("user", "plan").order_by("-created_at", "-pk")
    if status in PaymentHistory.PaymentStatus.values:
        qs = qs.filter(status=status)
    if method:
        qs = qs.filter(payment_method=method[:40])
    if query:
        query = query.strip()[:100]
        qs = qs.filter(Q(user__email__icontains=query) | Q(payment_id__icontains=query)
                       | Q(user__first_name__icontains=query) | Q(user__last_name__icontains=query))
    totals = {row["currency"]: str(row["total"]) for row in qs.filter(status=PaymentHistory.PaymentStatus.COMPLETED)
              .values("currency").annotate(total=Sum("amount"))}
    pager = Paginator(qs, page_size).get_page(page)
    return {
        "results": [{
            "id": p.pk, "user": {"id": p.user_id, "name": p.user.get_full_name() or p.user.email, "email": p.user.email},
            "plan": p.plan.name if p.plan_id else None, "amount": str(p.amount), "currency": p.currency,
            "method": p.payment_method, "payment_id": p.payment_id, "status": p.status,
            "created_at": p.created_at, "completed_at": p.completed_at,
            "refundable": p.status == PaymentHistory.PaymentStatus.COMPLETED and not _is_stars(p),
        } for p in pager.object_list],
        "methods": sorted(set(PaymentHistory.objects.values_list("payment_method", flat=True).distinct())),
        "completed_totals": totals,
        "page": pager.number, "total_pages": pager.paginator.num_pages, "total": pager.paginator.count,
    }


def _is_stars(payment: PaymentHistory) -> bool:
    return "star" in (payment.payment_method or "").lower() or (payment.currency or "").upper() == "XTR"


@transaction.atomic
def record_refund(payment_id: int, actor, *, reason: str, revoke: bool) -> dict[str, Any]:
    """Record a refund settled outside the app; optionally revoke the access it bought."""
    from apps.payments.subscriptions import revoke_subscription

    payment = PaymentHistory.objects.select_for_update().select_related("user").get(pk=payment_id)
    if payment.status == PaymentHistory.PaymentStatus.REFUNDED:
        return {"refunded": False, "already_refunded": True, "revoked": False}
    if payment.status != PaymentHistory.PaymentStatus.COMPLETED:
        raise BillingError("Only completed payments can be refunded.")
    if _is_stars(payment):
        raise BillingError("Telegram Stars refunds are issued in Telegram and recorded automatically.")
    payment.status = PaymentHistory.PaymentStatus.REFUNDED
    payment.save(update_fields=["status"])
    revoked = False
    if revoke:
        revoked = revoke_subscription(payment.user, actor=actor, reason=f"Refund #{payment.pk}: {reason}",
                                      status=UserSubscription.Status.REFUNDED)
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=payment.pk, action="billing.refund_recorded", reason=reason,
        details={"user_id": payment.user_id, "amount": str(payment.amount), "currency": payment.currency,
                 "method": payment.payment_method, "subscription_revoked": revoked},
    )
    return {"refunded": True, "already_refunded": False, "revoked": revoked}
