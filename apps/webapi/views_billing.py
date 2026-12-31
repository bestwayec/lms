import logging
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from apps.accounts.services.session_tokens import SessionJWTAuthentication

logger = logging.getLogger(__name__)


class CsrfExemptSessionAuthentication(SessionAuthentication):
    """
    SessionAuthentication that completely skips CSRF validation.
    Used for mobile apps, SPAs, and file upload forms where JWT or session
    credentials are sent without Django's default CSRF cookie header.
    """

    def enforce_csrf(self, request):
        return

from apps.payments.entitlements import (
    can_start_test,
    can_submit_essay,
    get_remaining_limits,
)
from apps.payments.models import (
    PaymentHistory,
    PaymentReceipt,
    PromoVoucher,
    SubscriptionPlan,
    SubscriptionUsage,
)

from .serializers import (
    PaymentHistorySerializer,
    PaymentReceiptSerializer,
    PromoVoucherSerializer,
    SubscriptionPlanSerializer,
    UserSubscriptionSerializer,
)


@api_view(["GET"])
@permission_classes([AllowAny])
def plans_view(request):
    """Public plan catalogue.

    Only plans an administrator has published (``is_public``) are listed, so
    the non-purchasable sponsored tier and the default-policy row never appear
    in the store. ``my_plan_id`` is derived from the user's subscription rather
    than from the filtered list, so a subscriber whose plan was later made
    non-public still sees which plan they are on.
    Deduplicates ``start`` and ``starter`` rows so only a single unified
    7 000 UZS Starter tier appears in the catalogue.
    """
    qs = list(
        SubscriptionPlan.objects.filter(
            is_active=True,
            is_public=True,
        ).order_by("sort_order", "id")
    )
    has_starter = any(p.plan_type == "starter" for p in qs)
    seen_types: set[str] = set()
    plans: list[SubscriptionPlan] = []
    for p in qs:
        canonical_type = "starter" if (p.plan_type == "start" and has_starter) else p.plan_type
        if canonical_type in seen_types:
            continue
        seen_types.add(canonical_type)
        plans.append(p)

    sub = getattr(request.user, "subscription", None)
    return Response(
        {
            "results": SubscriptionPlanSerializer(plans, many=True).data,
            "my_plan_id": sub.plan_id if sub else None,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def my_view(request):
    sub = getattr(request.user, "subscription", None)
    history = PaymentHistory.objects.filter(user=request.user)[:10]
    return Response(
        {
            "subscription": UserSubscriptionSerializer(sub).data if sub else None,
            "history": PaymentHistorySerializer(history, many=True).data,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def subscribe_info_view(request, plan_id: int):
    """Manual card-transfer instructions (same ctx as subscribe_view)."""
    plan = get_object_or_404(SubscriptionPlan, id=plan_id, is_active=True)
    free = plan.price_monthly <= 0
    payment_configured = all(
        (
            settings.PAYMENT_CARD_NUMBER,
            settings.PAYMENT_CARD_BANK,
            settings.PAYMENT_CARD_HOLDER,
            settings.PAYMENT_ADMIN_USERNAME,
        )
    )
    return Response(
        {
            "plan": SubscriptionPlanSerializer(plan).data,
            "card_number": settings.PAYMENT_CARD_NUMBER if payment_configured else "",
            "card_bank": settings.PAYMENT_CARD_BANK if payment_configured else "",
            "card_holder": settings.PAYMENT_CARD_HOLDER if payment_configured else "",
            "admin_username": settings.PAYMENT_ADMIN_USERNAME
            if payment_configured
            else "",
            "bot_name": settings.TELEGRAM_BOT_NAME,
            "free": free,
            "payment_available": free or payment_configured,
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def cancel_view(request):
    sub = getattr(request.user, "subscription", None)
    if not sub or not sub.is_active:
        return Response({"detail": "No active subscription."}, status=400)
    from apps.payments.subscriptions import cancel_subscription

    cancel_subscription(sub, actor=request.user)
    return Response(UserSubscriptionSerializer(sub).data)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def entitlement_view(request):
    """GET /api/v1/billing/entitlement/ — the canonical entitlement read model.

    The website, the Telegram bot and the Telegram Mini App all describe a
    student's plan, remaining quotas and text-essay cooldown from this single
    shape. Every number here is calculated server-side by
    ``apps.payments.entitlements``; clients never infer or enforce a limit.
    """
    from apps.payments.entitlement_service import EntitlementService
    from apps.payments.entitlements import get_essay_period_quota

    remaining = get_remaining_limits(request.user)
    can_image = can_submit_essay(
        request.user,
        SubscriptionUsage.Kind.IMAGE_ESSAY,
    )[0]
    can_text = can_submit_essay(
        request.user,
        SubscriptionUsage.Kind.TEXT_ESSAY,
    )[0]
    can_test = can_start_test(request.user)[0]
    essay_quota = get_essay_period_quota(request.user)
    tier = EntitlementService.resolve_tier(request.user)
    return Response(
        {
            **remaining,
            "can_submit_image_essay": can_image,
            "can_submit_text_essay": can_text,
            "can_start_test": can_test,
            "essay_quota": essay_quota,
            "can_use_ai_explain": tier in ("pro", "premium", "staff", "admin"),
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def card_info_view(request):
    """GET /api/v1/payments/card-info/ & /api/v1/billing/card-details/ — card and plan prices.

    Signed-in users only: guests get 401, so a visitor can never read the card number.
    """
    from apps.payments.card import UNAVAILABLE_MESSAGE, get_payment_card, notify_admin_card_missing

    card = get_payment_card()
    if card is None:
        notify_admin_card_missing()
        return Response(
            {"code": "payment_unavailable", "detail": UNAVAILABLE_MESSAGE, "error": UNAVAILABLE_MESSAGE},
            status=503,
        )
    card_number, card_holder, card_bank = card.number, card.holder, card.bank
    from apps.payments.services import card_transfer_plans

    plans = {
        code: {
            "name": plan.name,
            "price": plan.price_monthly,
            "label": f"{plan.price_monthly:,.0f} so'm".replace(",", " "),
        }
        for code, plan in card_transfer_plans().items()
    }
    return Response({
        "card_number": card_number,
        "card_holder": card_holder,
        "card_bank": card_bank,
        "card_type": "visa",
        **{f"{code}_price": plans.get(code, {}).get("price", 0) for code in ("starter", "pro", "premium")},
        "tariffs": [{"id": code.upper(), "code": code, **quote} for code, quote in plans.items()],
        "plans": plans,
    })



@csrf_exempt
@api_view(["POST"])
@authentication_classes([SessionJWTAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def payment_receipt_upload_view(request):
    """POST /api/v1/payments/receipts/ & /api/v1/billing/upload-receipt/ — Upload card payment screenshot/receipt."""
    raw_plan = request.data.get("plan") or request.data.get("tariff") or ""
    plan = str(raw_plan).strip().lower()
    if plan not in ("starter", "pro", "premium"):
        return Response(
            {"detail": "Tarif 'starter', 'pro' yoki 'premium' bo'lishi kerak."},
            status=400,
        )

    from apps.payments.services import card_transfer_plans

    quote = card_transfer_plans().get(plan)
    if not quote:
        return Response({"code": "plan_unavailable", "detail": "Tarif savdoda mavjud emas."}, status=400)
    amount = quote.price_monthly
    # A pre-created manual order (POST /payments/orders/) carries the
    # disambiguation amount + reference code to transfer; reuse it so the
    # uploaded cheque is tied to that exact order.
    order = None
    receipt_id = request.data.get("receipt_id") or request.data.get("order_id")
    if receipt_id:
        order = PaymentReceipt.objects.filter(
            pk=receipt_id, user=request.user, status=PaymentReceipt.Status.PENDING
        ).first()
        if order is None:
            return Response({"detail": "Buyurtma topilmadi yoki allaqachon ko'rib chiqilgan."}, status=404)
        if order.plan != plan:
            return Response({"detail": "Buyurtma tarifi tanlangan tarifga mos kelmaydi."}, status=400)
        amount = order.amount
    amount_val = request.data.get("amount")
    if amount_val is not None:
        try:
            claimed = Decimal(str(amount_val))
        except (InvalidOperation, ValueError):
            claimed = None
        if claimed is None or not claimed.is_finite() or claimed != amount:
            return Response({
                "code": "amount_mismatch",
                "detail": "Summa joriy tarifga mos kelmadi. Narxni yangilang.",
            }, status=400)

    receipt_image = request.FILES.get("receipt_image")
    if not receipt_image:
        return Response({"detail": "To'lov cheki rasmi yuklanishi shart."}, status=400)

    from apps.core.validators import UploadTooLargeError
    from apps.payments.services import (
        validate_and_hash_receipt_image,
        notify_admin_new_receipt,
    )

    try:
        image_hash, _raw_bytes = validate_and_hash_receipt_image(receipt_image)
    except UploadTooLargeError as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)

    if order is not None:
        from apps.payments.manual import ManualReceiptProvider

        ManualReceiptProvider.attach_cheque(order, receipt_image, image_hash)
        receipt = order
    else:
        receipt = PaymentReceipt.objects.create(
            user=request.user,
            plan=plan,
            amount=amount,
            expected_amount=quote.price_monthly,
            receipt_image=receipt_image,
            image_hash=image_hash,
            source=PaymentReceipt.Source.WEB,
            status=PaymentReceipt.Status.PENDING,
        )

    # No access is granted here: an uploaded image proves nothing until an
    # administrator approves the receipt (approve_receipt → grant_subscription).

    try:
        notify_admin_new_receipt(receipt)
    except Exception as exc:
        logger.warning("Failed to notify admin of receipt #%s: %s", receipt.id, exc)

    data = PaymentReceiptSerializer(receipt).data
    data["trial_granted"] = False
    data["message"] = (
        "Chekingiz qabul qilindi. Administrator tekshirib tasdiqlagach, tarifingiz faollashadi."
    )
    return Response(data, status=201)


@csrf_exempt
@api_view(["GET"])
@authentication_classes([SessionJWTAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def my_payment_receipts_view(request):
    """GET /api/v1/payments/my-receipts/ — User's uploaded payment receipts."""
    receipts = PaymentReceipt.objects.filter(user=request.user).order_by("-created_at")
    return Response({"results": PaymentReceiptSerializer(receipts, many=True).data})


@api_view(["POST"])
# Approving a receipt grants a paid plan, so a *session* caller must pass Django's CSRF
# check (SessionAuthentication enforces it); JWT callers are unaffected by CSRF.
@authentication_classes([SessionJWTAuthentication, SessionAuthentication])
@permission_classes([IsAuthenticated])
def receipt_review_view(request, receipt_id: int):
    """
    POST /api/v1/billing/receipts/<id>/review/
    Faoliyat: Admin to'lov chekini tasdiqlaydi ('approve') yoki rad etadi ('reject').
    """
    user = request.user
    is_admin = bool(
        getattr(user, "is_superuser", False)
        or getattr(user, "role", "") in ("admin", "superadmin")
    )
    if not is_admin:
        return Response(
            {"detail": "Faqat administratorlar to'lov chekini ko'rib chiqa oladi."},
            status=status.HTTP_403_FORBIDDEN,
        )

    receipt = get_object_or_404(PaymentReceipt, id=receipt_id)
    action = str(request.data.get("action", "")).strip().lower()
    note = str(request.data.get("note", "") or request.data.get("admin_notes", "")).strip()

    from apps.payments.manual import ManualReceiptProvider

    if action == "approve":
        try:
            subscription = ManualReceiptProvider.approve(receipt_id, admin_user=user)
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            {
                "success": True,
                "status": "APPROVED",
                "receipt_id": receipt.id,
                "detail": "Chek tasdiqlandi.",
                "expires_at": subscription.expires_at.isoformat() if subscription.expires_at else None,
            },
            status=status.HTTP_200_OK,
        )
    elif action == "reject":
        try:
            ManualReceiptProvider.reject(
                receipt_id,
                admin_user=user,
                note=note or "Admin tomonidan rad etildi",
            )
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(
            {
                "success": True,
                "status": "REJECTED",
                "receipt_id": receipt.id,
                "detail": "Chek rad etildi.",
            },
            status=status.HTTP_200_OK,
        )
    else:
        return Response(
            {"detail": "Action 'approve' yoki 'reject' bo'lishi kerak."},
            status=status.HTTP_400_BAD_REQUEST,
        )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def verify_receipt_view(request):
    """
    POST /api/v1/subscriptions/verify-receipt/
    Uploads payment receipt for automated Vision AI verification, fraud detection, and instant activation.
    """
    receipt_image = request.FILES.get("receipt_image")
    if not receipt_image:
        return Response(
            {"detail": "Iltimos, to'lov cheki rasmini yuklang."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    plan_type = request.data.get("plan_type") or request.data.get("plan") or "starter"

    from apps.core.validators import (
        MAX_IMAGE_SIZE,
        UploadTooLargeError,
        read_uploaded_bytes_capped,
        validate_safe_image_bytes,
    )

    try:
        image_bytes = read_uploaded_bytes_capped(receipt_image, max_bytes=MAX_IMAGE_SIZE)
        validate_safe_image_bytes(image_bytes, max_bytes=MAX_IMAGE_SIZE)
    except UploadTooLargeError as exc:
        return Response(
            {"detail": str(exc)},
            status=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )
    except ValueError as exc:
        return Response(
            {"detail": str(exc)},
            status=status.HTTP_400_BAD_REQUEST,
        )
    except Exception as e:
        return Response(
            {"detail": f"Faylni o'qishda xatolik: {e}"},
            status=status.HTTP_400_BAD_REQUEST,
        )

    from apps.subscriptions.services.receipt_verifier import ReceiptVerifier

    result = ReceiptVerifier.verify_receipt(
        user=request.user,
        image_bytes=image_bytes,
        plan_type=plan_type,
        filename=getattr(receipt_image, "name", "receipt.jpg"),
    )

    if result.get("is_banned"):
        return Response(result, status=status.HTTP_403_FORBIDDEN)

    if not result.get("success"):
        return Response(result, status=status.HTTP_400_BAD_REQUEST)

    return Response(result, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Manual UZS orders + promo vouchers
# ---------------------------------------------------------------------------
@csrf_exempt
@api_view(["POST"])
@authentication_classes([SessionJWTAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def manual_order_create_view(request):
    """POST /api/v1/payments/orders/ — create a pending UZS order.

    Returns the exact disambiguation amount + ``GR-XXXX`` reference code the
    student must use for the transfer, plus the configured card details.
    """
    from apps.payments.card import get_payment_card
    from apps.payments.manual import ManualReceiptProvider

    plan_code = str(request.data.get("plan") or request.data.get("tariff") or "").strip()
    try:
        order = ManualReceiptProvider.create_order(request.user, plan_code)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    card = get_payment_card()
    return Response(
        {
            "id": order.pk,
            "receipt_id": order.pk,
            "plan": order.plan,
            "amount": str(order.amount),
            "amount_uzs": int(order.amount),
            "expected_amount": str(order.expected_amount) if order.expected_amount else None,
            "reference_code": order.reference_code,
            "reference": order.reference_code,
            "status": order.status,
            "card_number": card.number if card else "",
            "card_holder": card.holder if card else "",
            "card_bank": card.bank if card else "",
            "created_at": order.created_at.isoformat() if order.created_at else None,
        },
        status=201,
    )


@api_view(["POST"])
# Privileged superadmin mutation: cookie sessions MUST carry a CSRF token
# (the SPA sends X-CSRFToken); Bearer/JWT clients are unaffected.
@authentication_classes([SessionJWTAuthentication, SessionAuthentication])
@permission_classes([IsAuthenticated])
def voucher_generate_view(request):
    """POST /api/v1/payments/vouchers/generate/ — superadmin-only batch."""
    from apps.payments.access import is_superadmin
    from apps.payments.manual import PromoVoucherProvider

    if not is_superadmin(request.user):
        return Response({"detail": "Faqat superadmin vaucher yarat oladi."}, status=403)
    plan_type = str(request.data.get("plan") or request.data.get("plan_type") or "").strip().lower()
    if plan_type == "start":
        plan_type = "starter"
    plan = SubscriptionPlan.objects.filter(plan_type=plan_type, is_active=True).first()
    if plan is None:
        return Response({"detail": "Reja topilmadi."}, status=400)
    duration = request.data.get("duration_days")
    try:
        duration_days = int(duration) if duration not in (None, "") else None
    except (TypeError, ValueError):
        return Response({"detail": "duration_days butun son bo'lishi kerak."}, status=400)
    expires_at = None
    raw_expiry = request.data.get("expires_at")
    if raw_expiry:
        from django.utils.dateparse import parse_datetime
        from django.utils import timezone as _tz

        expires_at = parse_datetime(str(raw_expiry))
        if expires_at is None:
            return Response({"detail": "expires_at ISO formatda bo'lishi kerak."}, status=400)
        if expires_at.tzinfo is None:
            expires_at = _tz.make_aware(expires_at)
    try:
        batch_id, codes = PromoVoucherProvider.generate_batch(
            actor=request.user,
            plan=plan,
            count=request.data.get("count", 1),
            duration_days=duration_days,
            expires_at=expires_at,
        )
    except PermissionError as exc:
        return Response({"detail": str(exc)}, status=403)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response(
        {"batch_id": batch_id, "count": len(codes), "codes": codes, "plan": plan.plan_type},
        status=201,
    )


@csrf_exempt
@api_view(["GET"])
@authentication_classes([SessionJWTAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def voucher_list_view(request):
    """GET /api/v1/payments/vouchers/ — superadmin-only listing (no plain codes)."""
    from apps.payments.access import is_superadmin

    if not is_superadmin(request.user):
        return Response({"detail": "Faqat superadmin vaucherlarni ko'ra oladi."}, status=403)
    qs = PromoVoucher.objects.select_related("plan", "redeemed_by").order_by("-created_at")
    batch_id = request.query_params.get("batch_id")
    if batch_id:
        qs = qs.filter(batch_id=batch_id)
    status_filter = request.query_params.get("status")
    if status_filter:
        qs = qs.filter(status=status_filter)
    return Response({"results": PromoVoucherSerializer(qs[:200], many=True).data})


@api_view(["POST"])
# Privileged superadmin mutation: cookie sessions MUST carry a CSRF token
# (the SPA sends X-CSRFToken); Bearer/JWT clients are unaffected.
@authentication_classes([SessionJWTAuthentication, SessionAuthentication])
@permission_classes([IsAuthenticated])
def voucher_revoke_view(request):
    """POST /api/v1/payments/vouchers/revoke/ — superadmin-only revocation."""
    from apps.payments.access import is_superadmin
    from apps.payments.manual import PromoVoucherProvider

    if not is_superadmin(request.user):
        return Response({"detail": "Faqat superadmin vaucherni bekor qila oladi."}, status=403)
    try:
        voucher = PromoVoucherProvider.revoke(
            str(request.data.get("code") or ""), actor=request.user
        )
    except PermissionError as exc:
        return Response({"detail": str(exc)}, status=403)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response(PromoVoucherSerializer(voucher).data)


@csrf_exempt
@api_view(["POST"])
@authentication_classes([SessionJWTAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def voucher_redeem_view(request):
    """POST /api/v1/payments/vouchers/redeem/ — redeem one single-use code."""
    from apps.payments.manual import PromoVoucherProvider

    code = str(
        request.data.get("code") or request.data.get("voucher_code") or ""
    )
    try:
        subscription = PromoVoucherProvider.redeem(request.user, code)
    except PermissionError as exc:
        return Response({"detail": str(exc)}, status=403)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)
    return Response(
        {
            "success": True,
            "detail": "Vaucher ishlatildi, tarif faollashtirildi.",
            "plan": subscription.plan.plan_type if subscription.plan else None,
            "expires_at": subscription.expires_at.isoformat() if subscription.expires_at else None,
            "subscription": UserSubscriptionSerializer(subscription).data,
        }
    )
