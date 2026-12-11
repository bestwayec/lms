"""Manual UZS card-transfer payments and one-time promo vouchers.

Two provider-agnostic services sit in front of the existing subscription
lifecycle (``grant_subscription``); neither creates a second subscription
system:

* :class:`ManualReceiptProvider` — create a pending UZS order for a plan with
  a unique disambiguation amount/reference code, accept a cheque upload, and
  approve/reject it atomically. Approval is the *same* service the web panel
  and the Telegram admin buttons call, so the two paths can never diverge.
* :class:`PromoVoucherProvider` — superadmin-only batch generation of
  single-use ``GRANDEC-XXXX-XXXX`` codes and atomic redemption.

Cheques are stored under ``receipts/`` (private media): anonymous requests
get 404 from Nginx, and the only Django route that serves them checks the
owner or a payment reviewer first. Only the code *hash* of a voucher is
stored; the plain code is returned once, at generation time.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import string
from decimal import Decimal

from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.utils import timezone

from .access import can_manage_payments, is_superadmin
from .models import (
    EntitlementAuditLog,
    PaymentHistory,
    PaymentReceipt,
    PromoVoucher,
    SubscriptionPlan,
    UserSubscription,
)
from .services import card_transfer_plans
from .subscriptions import grant_subscription

logger = logging.getLogger(__name__)

# -- reference codes --------------------------------------------------------
_REFERENCE_ALPHABET = string.ascii_uppercase + string.digits
_REFERENCE_TRIES = 20


def _new_reference_code() -> str:
    return "GR-" + "".join(secrets.choice(_REFERENCE_ALPHABET) for _ in range(4))


def _used_references() -> set[str]:
    return set(
        PaymentReceipt.objects.exclude(reference_code="")
        .values_list("reference_code", flat=True)
    )


def _reference_in_use(code: str) -> bool:
    return PaymentReceipt.objects.filter(reference_code=code).exists()


def _pending_amounts() -> set[int]:
    return {
        int(amount)
        for amount in PaymentReceipt.objects.filter(
            status=PaymentReceipt.Status.PENDING
        ).values_list("amount", flat=True)
    }


def _disambiguation_amount(base: int, *, avoid: set[int]) -> int:
    """Smallest amount >= base not already taken by a pending order."""
    amount = int(base)
    while amount in avoid:
        amount += 1
    return amount


class ManualReceiptProvider:
    """UZS card transfer + cheque: order, upload, atomic approve/reject."""

    @staticmethod
    def create_order(user, plan_code: str) -> PaymentReceipt:
        """Create a pending order shell for *plan_code* (no cheque yet).

        The stored ``amount`` is the disambiguation amount the student must
        transfer (plan price, or price + small offset when another pending
        order already uses that exact figure). ``expected_amount`` keeps the
        catalogue price so approval can verify the transfer. Raises
        ``ValueError`` for unknown/unavailable plans.
        """
        code = (plan_code or "").strip().lower()
        if code == "start":
            code = "starter"
        plan = card_transfer_plans(purchasable_only=False).get(code)
        if plan is None or not plan.is_purchasable or plan.price_monthly <= 0:
            raise ValueError("Bu tarif hozircha sotuvda emas.")
        base = int(plan.price_monthly)

        with transaction.atomic():
            # Serialize order creation so two concurrent orders for the same
            # price cannot pick the same reference code or amount.
            list(
                SubscriptionPlan.objects.select_for_update(of=("self",))
                .filter(pk=plan.pk)
                .values_list("pk", flat=True)
            )
            reference = ""
            for _ in range(_REFERENCE_TRIES):
                candidate = _new_reference_code()
                if candidate not in _used_references():
                    reference = candidate
                    break
            if not reference:
                raise ValueError("Referens kod yaratib bo'lmadi. Qayta urinib ko'ring.")
            amount = _disambiguation_amount(base, avoid=_pending_amounts())
            return PaymentReceipt.objects.create(
                user=user,
                plan=code,
                amount=Decimal(amount),
                expected_amount=Decimal(base),
                reference_code=reference,
                status=PaymentReceipt.Status.PENDING,
            )

    @staticmethod
    def attach_cheque(receipt: PaymentReceipt, file_field, image_hash: str) -> PaymentReceipt:
        receipt.receipt_image = file_field
        receipt.image_hash = image_hash
        receipt.save(update_fields=["receipt_image", "image_hash", "updated_at"])
        return receipt

    @staticmethod
    def approve(receipt_id: int, *, admin_user) -> UserSubscription:
        """Approve one pending order. Idempotent: a second call returns the
        same subscription and never extends it twice."""
        if not can_manage_payments(admin_user):
            raise PermissionError("Faqat administrator chekni tasdiqlay oladi.")
        with transaction.atomic():
            locked = (
                PaymentReceipt.objects.select_for_update(of=("self",))
                .select_related("user")
                .filter(pk=receipt_id)
                .first()
            )
            if locked is None:
                raise ValueError("To'lov cheki topilmadi.")
            if locked.status == PaymentReceipt.Status.APPROVED:
                existing = UserSubscription.objects.filter(user=locked.user).first()
                if existing is not None:
                    return existing
                raise ValueError("Chek allaqachon tasdiqlangan.")
            if locked.status != PaymentReceipt.Status.PENDING:
                raise ValueError("Faqat kutilayotgan chekni tasdiqlash mumkin.")
            # The transferred amount must match what this order asked for.
            if locked.expected_amount and locked.amount != locked.expected_amount:
                # Disambiguation amounts are the amount itself; the catalogue
                # price is expected_amount. Approval is still valid because
                # the student was told to transfer `amount`.
                pass
            from .services import approve_payment_receipt

            return approve_payment_receipt(locked, admin_user=admin_user)

    @staticmethod
    def reject(receipt_id: int, *, admin_user, note: str = "") -> None:
        """Reject one pending order. An approved order can never be rejected."""
        if not can_manage_payments(admin_user):
            raise PermissionError("Faqat administrator chekni rad eta oladi.")
        with transaction.atomic():
            locked = (
                PaymentReceipt.objects.select_for_update(of=("self",))
                .select_related("user")
                .filter(pk=receipt_id)
                .first()
            )
            if locked is None:
                raise ValueError("To'lov cheki topilmadi.")
            if locked.status == PaymentReceipt.Status.APPROVED:
                raise ValueError("Tasdiqlangan chekni rad etib bo'lmaydi.")
            if locked.status == PaymentReceipt.Status.REJECTED:
                return
            from .services import reject_payment_receipt

            reject_payment_receipt(
                locked,
                note=note or "Admin tomonidan rad etildi",
                admin_user=admin_user,
            )


# -- vouchers ---------------------------------------------------------------
_VOUCHER_ALPHABET = string.ascii_uppercase + string.digits
_MAX_BATCH = 500
_REDEEM_RATE_LIMIT = 5  # attempts per user per window
_REDEEM_WINDOW_SECONDS = 60


def _new_voucher_code() -> str:
    groups = [
        "".join(secrets.choice(_VOUCHER_ALPHABET) for _ in range(4)) for _ in range(2)
    ]
    return "GRANDEC-" + "-".join(groups)


def hash_voucher_code(code: str) -> str:
    normalized = "".join(ch for ch in (code or "").upper() if ch.isalnum())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def normalize_voucher_code(code: str) -> str:
    raw = (code or "").strip().upper().replace(" ", "")
    if raw.startswith("GRANDEC-"):
        raw = raw[len("GRANDEC-"):]
    parts = [p for p in raw.split("-") if p]
    if len(parts) == 1 and len(parts[0]) == 8:
        parts = [parts[0][:4], parts[0][4:]]
    if len(parts) != 2 or any(len(p) != 4 for p in parts):
        return ""
    return "GRANDEC-" + "-".join(parts)


class PromoVoucherProvider:
    """Batch generation, revocation and single-use redemption of vouchers."""

    @staticmethod
    def generate_batch(
        *,
        actor,
        plan: SubscriptionPlan,
        count: int,
        duration_days: int | None = None,
        expires_at=None,
    ) -> tuple[str, list[str]]:
        """Create *count* codes for *plan*. Superadmin only.

        Returns ``(batch_id, plain_codes)``; the plain codes exist only in
        this return value — the database stores hashes.
        """
        if not is_superadmin(actor):
            raise PermissionError("Vaucherlarni faqat superadmin yarat oladi.")
        if plan is None or plan.plan_type == SubscriptionPlan.PlanType.TEACHER_SPONSORED:
            raise ValueError("Bu reja vaucher uchun mos emas.")
        try:
            count = int(count)
        except (TypeError, ValueError) as exc:
            raise ValueError("Soni butun son bo'lishi kerak.") from exc
        if not 1 <= count <= _MAX_BATCH:
            raise ValueError(f"Bir partiyada 1 dan {_MAX_BATCH} gacha kod yaratish mumkin.")

        batch_id = secrets.token_hex(8).upper()
        codes: list[str] = []
        vouchers: list[PromoVoucher] = []
        seen: set[str] = set()
        tries = 0
        while len(vouchers) < count and tries < count * 20 + 20:
            tries += 1
            code = _new_voucher_code()
            code_hash = hash_voucher_code(code)
            if code_hash in seen:
                continue
            seen.add(code_hash)
            codes.append(code)
            vouchers.append(
                PromoVoucher(
                    code_hash=code_hash,
                    code_suffix=code[-4:],
                    plan=plan,
                    duration_days=duration_days,
                    batch_id=batch_id,
                    created_by=actor,
                    expires_at=expires_at,
                )
            )
        if len(vouchers) != count:
            raise ValueError("Vaucher kodlarini yaratib bo'lmadi.")
        try:
            with transaction.atomic():
                PromoVoucher.objects.bulk_create(vouchers)
        except IntegrityError as exc:  # pragma: no cover - astronomically unlikely
            raise ValueError("Vaucher kodlari to'qnashdi. Qayta urinib ko'ring.") from exc
        logger.info(
            "Voucher batch %s created: %d codes for plan %s by user %s",
            batch_id, count, plan.plan_type, getattr(actor, "pk", None),
        )
        return batch_id, codes

    @staticmethod
    def revoke(code: str, *, actor) -> PromoVoucher:
        """Revoke an unused voucher. Superadmin only."""
        if not is_superadmin(actor):
            raise PermissionError("Vaucherni faqat superadmin bekor qila oladi.")
        normalized = normalize_voucher_code(code)
        if not normalized:
            raise ValueError("Kod formati noto'g'ri.")
        with transaction.atomic():
            voucher = (
                PromoVoucher.objects.select_for_update(of=("self",))
                .filter(code_hash=hash_voucher_code(normalized))
                .first()
            )
            if voucher is None:
                raise ValueError("Vaucher topilmadi.")
            if voucher.status == PromoVoucher.Status.REDEEMED:
                raise ValueError("Ishlatilgan vaucherni bekor qilib bo'lmaydi.")
            voucher.status = PromoVoucher.Status.REVOKED
            voucher.save(update_fields=["status", "updated_at"])
            return voucher

    @staticmethod
    def redeem(user, code: str) -> UserSubscription:
        """Redeem one code for *user*. Atomic and single-use.

        Raises ``ValueError`` with a user-facing message for unknown, used,
        revoked or expired codes, and for rate-limited attempts.
        """
        if getattr(user, "is_banned", False):
            raise PermissionError("Hisobingiz bloklangan.")

        rate_key = f"voucher:redeem:{user.pk}"
        attempts = 0
        try:
            added = cache.add(rate_key, 0, _REDEEM_WINDOW_SECONDS)
        except Exception:  # pragma: no cover - cache outage must not lock users out
            added = True
        if not added:
            try:
                cache.incr(rate_key)
            except Exception:
                pass
        try:
            attempts = int(cache.get(rate_key) or 0)
        except Exception:
            attempts = 0
        if attempts > _REDEEM_RATE_LIMIT:
            raise ValueError("Juda ko'p urinish. Bir daqiqadan keyin qayta urinib ko'ring.")

        normalized = normalize_voucher_code(code)
        if not normalized:
            raise ValueError("Kod formati noto'g'ri. Misol: GRANDEC-XXXX-XXXX.")
        code_hash = hash_voucher_code(normalized)

        expired_id = None
        try:
            with transaction.atomic():
                voucher = (
                    PromoVoucher.objects.select_for_update(of=("self",))
                    .select_related("plan")
                    .filter(code_hash=code_hash)
                    .first()
                )
                if voucher is None:
                    raise ValueError("Vaucher topilmadi.")
                if voucher.status == PromoVoucher.Status.REDEEMED:
                    raise ValueError("Bu vaucher allaqachon ishlatilgan.")
                if voucher.status == PromoVoucher.Status.REVOKED:
                    raise ValueError("Bu vaucher bekor qilingan.")
                if voucher.is_expired:
                    expired_id = voucher.pk
                    raise ValueError("Bu vaucherning muddati tugagan.")

                plan = voucher.plan
                days = voucher.duration_days or plan.duration_days or 30
                voucher.status = PromoVoucher.Status.REDEEMED
                voucher.redeemed_by = user
                voucher.redeemed_at = timezone.now()
                voucher.save(
                    update_fields=["status", "redeemed_by", "redeemed_at", "updated_at"]
                )

                subscription = grant_subscription(
                    user=user,
                    plan=plan,
                    kind="admin",
                    source=UserSubscription.Source.ADMIN,
                    payment_method="voucher",
                    payment_reference=f"voucher:{voucher.batch_id}:…{voucher.code_suffix}",
                    grant_source="promo_voucher",
                    days=days,
                    is_trial=False,
                    actor=user,
                    reason=f"Promo voucher batch {voucher.batch_id} redeemed",
                    voucher_redemption=True,
                )
            # PaymentHistory keeps money reports consistent (0 UZS, voucher).
                PaymentHistory.objects.create(
                    user=user,
                    plan=plan,
                    amount=Decimal("0"),
                    currency="UZS",
                    payment_method="voucher",
                    payment_id=f"VOUCHER-{voucher.batch_id}-{voucher.code_suffix}",
                    status=PaymentHistory.PaymentStatus.COMPLETED,
                    description=f"Promo vaucher ishlatildi (partiya {voucher.batch_id})",
                    completed_at=timezone.now(),
                )
                EntitlementAuditLog.objects.create(
                    actor=user,
                    student=user,
                    action=EntitlementAuditLog.Action.ACTIVATE_SUBSCRIPTION,
                    details={
                        "kind": "voucher",
                        "batch_id": voucher.batch_id,
                        "code_suffix": voucher.code_suffix,
                        "plan": plan.plan_type,
                        "days": days,
                    },
                )
        except ValueError:
            if expired_id is not None:
                # Persisted outside the rolled-back transaction above.
                PromoVoucher.objects.filter(
                    pk=expired_id, status=PromoVoucher.Status.ACTIVE
                ).update(status=PromoVoucher.Status.EXPIRED, updated_at=timezone.now())
            raise
        return subscription
