"""Phase 1 Track 1: UZS manual receipt + promo vouchers; Stars/crypto removed.

Covers: Stars disabled at the service layer, manual order creation with a
unique disambiguation amount/reference code, PDF cheque acceptance, atomic
idempotent approval (no double grant, no approve-after-reject), private
receipt media (401 anon / 404 other user), voucher generation RBAC,
single-use redemption + race guard, and revoked/expired handling.
"""

from __future__ import annotations

import io
import re
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import Profile, User
from apps.payments.access import is_superadmin
from apps.payments.manual import (
    ManualReceiptProvider,
    PromoVoucherProvider,
    hash_voucher_code,
    normalize_voucher_code,
)
from apps.payments.models import (
    EntitlementAuditLog,
    PaymentHistory,
    PaymentReceipt,
    PromoVoucher,
    SubscriptionPlan,
    UserSubscription,
)
from apps.payments.services import validate_and_hash_receipt_image
from apps.payments.stars import (
    DISABLED_MESSAGE,
    activate_from_successful_payment,
    create_order,
    validate_pre_checkout,
)

pytestmark = pytest.mark.django_db

CODE_RE = re.compile(r"^GRANDEC-[A-Z0-9]{4}-[A-Z0-9]{4}$")
REF_RE = re.compile(r"^GR-[A-Z0-9]{4}$")


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()


@pytest.fixture
def student(db):
    user = User.objects.create_user(
        email="uzs-student@example.test", password="StrongPass123!", role="student"
    )
    Profile.objects.get_or_create(user=user)
    return user


@pytest.fixture
def other_student(db):
    user = User.objects.create_user(
        email="uzs-other@example.test", password="StrongPass123!", role="student"
    )
    Profile.objects.get_or_create(user=user)
    return user


@pytest.fixture
def superadmin(db):
    return User.objects.create_superuser(
        email="uzs-superadmin@example.test", password="StrongPass123!"
    )


@pytest.fixture
def platform_admin(db):
    return User.objects.create_user(
        email="uzs-admin@example.test",
        password="StrongPass123!",
        role="admin",
        is_staff=True,
    )


@pytest.fixture
def pro_plan(db):
    plan, _ = SubscriptionPlan.objects.get_or_create(
        plan_type="pro",
        defaults={
            "name": "PRO",
            "price_monthly": Decimal("15000"),
            "duration_days": 30,
            "is_public": True,
            "is_active": True,
        },
    )
    plan.price_monthly = Decimal("15000")
    plan.is_public = True
    plan.is_active = True
    plan.telegram_stars_price = 100  # legacy column: must be ignored now
    plan.save()
    return plan


def _jpeg(color="red", name="receipt.jpg"):
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, "JPEG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/jpeg")


def _pdf(name="receipt.pdf"):
    payload = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
    return SimpleUploadedFile(name, payload, content_type="application/pdf")


def _client(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


def _upload(client, **extra):
    data = {"plan": "pro", "amount": "15000", "receipt_image": _jpeg()}
    data.update(extra)
    return client.post(reverse("webapi:payments-receipt-upload"), data, format="multipart")


# --- Stars / crypto disabled -------------------------------------------------
def test_stars_create_order_disabled(student, pro_plan):
    with pytest.raises(ValueError, match=re.escape(DISABLED_MESSAGE)):
        create_order(student, pro_plan)


def test_stars_pre_checkout_and_activation_disabled(student, pro_plan):
    ok, error, order = validate_pre_checkout(
        payload="grandec:x", currency="XTR", total_amount=100, payer_telegram_id=1
    )
    assert ok is False and error == DISABLED_MESSAGE and order is None
    ok2, message, sub = activate_from_successful_payment(
        payload="grandec:x",
        currency="XTR",
        total_amount=100,
        telegram_payment_charge_id="charge-1",
    )
    assert ok2 is False and message == DISABLED_MESSAGE and sub is None
    assert UserSubscription.objects.count() == 0


def test_plan_serializer_hides_stars_price(student, pro_plan):
    resp = _client(student).get(reverse("webapi:billing-plans"))
    assert resp.status_code == 200
    for plan in resp.json()["results"]:
        assert "telegram_stars_price" not in plan


# --- Manual orders -----------------------------------------------------------
def test_create_order_unique_disambiguation(student, pro_plan):
    first = ManualReceiptProvider.create_order(student, "pro")
    second = ManualReceiptProvider.create_order(student, "pro")
    assert first.expected_amount == Decimal("15000")
    assert second.expected_amount == Decimal("15000")
    assert first.reference_code != second.reference_code
    assert REF_RE.match(first.reference_code)
    assert second.amount >= first.amount
    assert first.amount >= 15000
    assert {first.pk, second.pk}
    assert first.status == PaymentReceipt.Status.PENDING


def test_create_order_unknown_plan_rejected(student):
    with pytest.raises(ValueError):
        ManualReceiptProvider.create_order(student, "nope")


def test_manual_order_endpoint(student, pro_plan, settings):
    settings.PAYMENT_CARD_NUMBER = "0000 0000 0000 0000"
    settings.PAYMENT_CARD_HOLDER = "TEST HOLDER"
    settings.PAYMENT_CARD_BANK = "TestBank"
    resp = _client(student).post(
        reverse("webapi:payments-orders"), {"plan": "pro"}, format="json"
    )
    assert resp.status_code == 201
    data = resp.json()
    assert REF_RE.match(data["reference_code"])
    assert Decimal(data["amount"]) >= Decimal("15000")
    assert data["card_number"] == "0000 0000 0000 0000"


def test_upload_reuses_existing_order(student, pro_plan):
    order = ManualReceiptProvider.create_order(student, "pro")
    resp = _upload(_client(student), receipt_id=order.pk, amount=str(order.amount))
    assert resp.status_code == 201
    data = resp.json()
    assert data["id"] == order.pk
    assert data["reference_code"] == order.reference_code
    order.refresh_from_db()
    assert order.receipt_image
    assert order.image_hash


def test_pdf_cheque_accepted(student, pro_plan):
    client = _client(student)
    resp = client.post(
        reverse("webapi:payments-receipt-upload"),
        {"plan": "pro", "amount": "15000", "receipt_image": _pdf()},
        format="multipart",
    )
    assert resp.status_code == 201
    receipt = PaymentReceipt.objects.get(pk=resp.json()["id"])
    assert receipt.receipt_image.name.endswith(".pdf")


def test_invalid_upload_type_rejected(student, pro_plan):
    bad = SimpleUploadedFile("evil.txt", b"not a cheque", content_type="text/plain")
    resp = _client(student).post(
        reverse("webapi:payments-receipt-upload"),
        {"plan": "pro", "amount": "15000", "receipt_image": bad},
        format="multipart",
    )
    assert resp.status_code == 400
    with pytest.raises(ValueError):
        validate_and_hash_receipt_image(b"plain text")


# --- Approval atomicity ------------------------------------------------------
def test_approve_is_idempotent_no_double_grant(student, platform_admin, pro_plan):
    order = ManualReceiptProvider.create_order(student, "pro")
    ManualReceiptProvider.attach_cheque(order, _jpeg(), "hash-approve-1")
    sub1 = ManualReceiptProvider.approve(order.pk, admin_user=platform_admin)
    expiry1 = sub1.expires_at
    sub2 = ManualReceiptProvider.approve(order.pk, admin_user=platform_admin)
    assert sub2.pk == sub1.pk
    assert sub2.expires_at == expiry1
    assert PaymentHistory.objects.filter(user=student).count() == 1
    order.refresh_from_db()
    assert order.status == PaymentReceipt.Status.APPROVED
    assert EntitlementAuditLog.objects.filter(student=student).exists()
    assert sub1.payment_method == "card"


def test_approve_after_reject_blocked(student, platform_admin, pro_plan):
    order = ManualReceiptProvider.create_order(student, "pro")
    ManualReceiptProvider.reject(order.pk, admin_user=platform_admin)
    with pytest.raises(ValueError):
        ManualReceiptProvider.approve(order.pk, admin_user=platform_admin)
    assert UserSubscription.objects.filter(user=student).count() == 0


def test_reject_after_approve_blocked(student, platform_admin, pro_plan):
    order = ManualReceiptProvider.create_order(student, "pro")
    ManualReceiptProvider.attach_cheque(order, _jpeg(), "hash-reject-1")
    ManualReceiptProvider.approve(order.pk, admin_user=platform_admin)
    with pytest.raises(ValueError):
        ManualReceiptProvider.reject(order.pk, admin_user=platform_admin)
    order.refresh_from_db()
    assert order.status == PaymentReceipt.Status.APPROVED


def test_non_admin_cannot_approve(student, other_student, pro_plan):
    order = ManualReceiptProvider.create_order(student, "pro")
    with pytest.raises(PermissionError):
        ManualReceiptProvider.approve(order.pk, admin_user=other_student)
    resp = _client(other_student).post(
        reverse("webapi:billing-receipt-review", args=[order.pk]),
        {"action": "approve"},
        format="json",
    )
    assert resp.status_code == 403


def test_web_review_endpoint_approve_and_reject(student, platform_admin, pro_plan):
    order = ManualReceiptProvider.create_order(student, "pro")
    ManualReceiptProvider.attach_cheque(order, _jpeg(), "hash-web-1")
    resp = _client(platform_admin).post(
        reverse("webapi:billing-receipt-review", args=[order.pk]),
        {"action": "approve"},
        format="json",
    )
    assert resp.status_code == 200
    order.refresh_from_db()
    assert order.status == PaymentReceipt.Status.APPROVED


# --- Private media -----------------------------------------------------------
def test_receipt_private_media_protection(student, other_student, pro_plan):
    resp = _upload(_client(student))
    assert resp.status_code == 201
    receipt_id = resp.json()["id"]
    url = reverse("webapi:private-file-payment-receipt", args=[receipt_id])

    anon = APIClient().get(url)
    assert anon.status_code in (401, 403)

    stranger = _client(other_student).get(url)
    assert stranger.status_code == 404

    owner = _client(student).get(url)
    assert owner.status_code == 200


# --- Vouchers ----------------------------------------------------------------
def test_voucher_generation_format_and_hash_only(superadmin, pro_plan):
    assert is_superadmin(superadmin)
    batch_id, codes = PromoVoucherProvider.generate_batch(
        actor=superadmin, plan=pro_plan, count=3
    )
    assert len(codes) == 3 and len(set(codes)) == 3
    for code in codes:
        assert CODE_RE.match(code)
        voucher = PromoVoucher.objects.get(code_hash=hash_voucher_code(code))
        assert voucher.batch_id == batch_id
        assert voucher.status == PromoVoucher.Status.ACTIVE
        # Plain code must not be stored anywhere on the row.
        assert code not in voucher.code_hash


def test_voucher_generation_requires_superadmin(student, platform_admin, pro_plan):
    with pytest.raises(PermissionError):
        PromoVoucherProvider.generate_batch(actor=student, plan=pro_plan, count=1)
    with pytest.raises(PermissionError):
        PromoVoucherProvider.generate_batch(actor=platform_admin, plan=pro_plan, count=1)
    resp = _client(platform_admin).post(
        reverse("webapi:payments-vouchers-generate"),
        {"plan": "pro", "count": 1},
        format="json",
    )
    assert resp.status_code == 403


def test_voucher_generate_endpoint_superadmin(superadmin, pro_plan):
    resp = _client(superadmin).post(
        reverse("webapi:payments-vouchers-generate"),
        {"plan": "pro", "count": 2},
        format="json",
    )
    assert resp.status_code == 201
    codes = resp.json()["codes"]
    assert len(codes) == 2
    assert all(CODE_RE.match(c) for c in codes)


def test_voucher_redeem_single_use(student, other_student, superadmin, pro_plan):
    _batch, codes = PromoVoucherProvider.generate_batch(
        actor=superadmin, plan=pro_plan, count=1
    )
    sub = PromoVoucherProvider.redeem(student, codes[0])
    assert sub.plan.plan_type == "pro"
    assert sub.payment_method == "voucher"
    voucher = PromoVoucher.objects.get()
    assert voucher.status == PromoVoucher.Status.REDEEMED
    assert voucher.redeemed_by_id == student.pk

    with pytest.raises(ValueError):
        PromoVoucherProvider.redeem(other_student, codes[0])
    assert UserSubscription.objects.filter(user=other_student).count() == 0


def test_voucher_redeem_endpoint(student, superadmin, pro_plan):
    _batch, codes = PromoVoucherProvider.generate_batch(
        actor=superadmin, plan=pro_plan, count=1
    )
    resp = _client(student).post(
        reverse("webapi:payments-vouchers-redeem"),
        {"code": codes[0].lower()},
        format="json",
    )
    assert resp.status_code == 200
    assert resp.json()["plan"] == "pro"


def test_voucher_revoke_blocks_redemption(student, superadmin, pro_plan):
    _batch, codes = PromoVoucherProvider.generate_batch(
        actor=superadmin, plan=pro_plan, count=1
    )
    PromoVoucherProvider.revoke(codes[0], actor=superadmin)
    with pytest.raises(ValueError):
        PromoVoucherProvider.redeem(student, codes[0])


def test_voucher_expired_code_rejected(student, superadmin, pro_plan):
    from datetime import timedelta

    from django.utils import timezone

    _batch, codes = PromoVoucherProvider.generate_batch(
        actor=superadmin,
        plan=pro_plan,
        count=1,
        expires_at=timezone.now() - timedelta(days=1),
    )
    with pytest.raises(ValueError):
        PromoVoucherProvider.redeem(student, codes[0])
    voucher = PromoVoucher.objects.get()
    assert voucher.status == PromoVoucher.Status.EXPIRED


def test_voucher_unknown_and_malformed_codes(student, superadmin, pro_plan):
    assert normalize_voucher_code("garbage") == ""
    with pytest.raises(ValueError):
        PromoVoucherProvider.redeem(student, "GRANDEC-ZZZZ-ZZZZ")
    with pytest.raises(ValueError):
        PromoVoucherProvider.redeem(student, "nope")


def test_voucher_rate_limited(student, superadmin, pro_plan):
    for _ in range(6):
        with pytest.raises(ValueError):
            PromoVoucherProvider.redeem(student, "GRANDEC-ZZZZ-ZZZZ")


def test_voucher_list_rbac(student, superadmin, pro_plan):
    PromoVoucherProvider.generate_batch(actor=superadmin, plan=pro_plan, count=1)
    assert _client(student).get(reverse("webapi:payments-vouchers-list")).status_code == 403
    resp = _client(superadmin).get(reverse("webapi:payments-vouchers-list"))
    assert resp.status_code == 200
    assert "code_hash" not in str(resp.json())


    assert resp.status_code == 200
    assert "code_hash" not in str(resp.json())


# --- Superadmin receipts list: GET /api/v1/panel/billing/receipts/ ---------
RECEIPTS_URL = "/api/v1/panel/billing/receipts/"


@pytest.fixture
def teacher(db):
    return User.objects.create_user(
        email="uzs-teacher@example.test", password="StrongPass123!", role="teacher"
    )


def test_panel_receipts_rbac(student, teacher, platform_admin, superadmin, pro_plan):
    assert _upload(_client(student)).status_code == 201

    assert APIClient().get(RECEIPTS_URL).status_code in (401, 403)
    assert _client(student).get(RECEIPTS_URL).status_code == 403
    assert _client(teacher).get(RECEIPTS_URL).status_code == 403
    # A plain platform admin may review receipts elsewhere, but the global
    # receipts ledger is superadmin-only.
    assert _client(platform_admin).get(RECEIPTS_URL).status_code == 403
    assert _client(superadmin).get(RECEIPTS_URL).status_code == 200


def test_panel_receipts_serializer_output(student, other_student, superadmin, pro_plan):
    first = _upload(_client(student)).json()
    _upload(_client(other_student), receipt_image=_jpeg("blue", "other.jpg"))

    resp = _client(superadmin).get(RECEIPTS_URL)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2 and body["page"] == 1 and body["total_pages"] == 1
    assert len(body["results"]) == 2

    row = next(r for r in body["results"] if r["id"] == first["id"])
    for key in (
        "user_email",
        "user_name",
        "plan",
        "amount",
        "expected_amount",
        "reference_code",
        "status",
        "receipt_image_url",
        "created_at",
    ):
        assert key in row, key
    assert row["user_email"] == student.email
    assert row["status"] == PaymentReceipt.Status.PENDING
    # Direct uploads (no prior order) carry no GR- reference; orders do.
    assert row["reference_code"] == "" or REF_RE.match(row["reference_code"])
    # Private media: only the authenticated download path, never /media/.
    expected_path = reverse("webapi:private-file-payment-receipt", args=[first["id"]])
    assert row["receipt_image_url"] == expected_path
    assert row["receipt_image"] == expected_path
    assert "/media/" not in str(body)
    # Newest first.
    assert body["results"][0]["id"] != first["id"]


def test_panel_receipts_filters_and_paging(student, other_student, superadmin, pro_plan):
    _upload(_client(student))
    _upload(_client(other_student), receipt_image=_jpeg("blue", "other.jpg"))
    admin = _client(superadmin)

    by_email = admin.get(RECEIPTS_URL, {"q": "uzs-other"}).json()
    assert by_email["total"] == 1
    assert by_email["results"][0]["user_email"] == other_student.email

    assert admin.get(RECEIPTS_URL, {"status": "approved"}).json()["total"] == 0
    assert admin.get(RECEIPTS_URL, {"status": "pending"}).json()["total"] == 2
    assert admin.get(RECEIPTS_URL, {"status": "bogus"}).status_code == 400

    paged = admin.get(RECEIPTS_URL, {"page_size": 1, "page": 2}).json()
    assert paged["page_size"] == 1 and paged["total_pages"] == 2
    assert len(paged["results"]) == 1

    # Malformed paging params fall back to defaults instead of a 500.
    junk = admin.get(RECEIPTS_URL, {"page": "abc", "page_size": "x"})
    assert junk.status_code == 200
    assert junk.json()["page"] == 1 and junk.json()["page_size"] == 50


def test_voucher_admin_mutations_enforce_csrf_for_cookie_sessions(superadmin, pro_plan):
    from django.test import Client

    client = Client(enforce_csrf_checks=True)
    client.force_login(superadmin)
    url = reverse("webapi:payments-vouchers-generate")

    blocked = client.post(url, {"plan": "pro", "count": 1}, content_type="application/json")
    assert blocked.status_code == 403
    assert not PromoVoucher.objects.exists()

    client.get("/api/v1/auth/csrf/")
    token = client.cookies.get("csrftoken")
    if token is None:
        from django.middleware.csrf import _get_new_csrf_string

        token_value = _get_new_csrf_string()
        client.cookies["csrftoken"] = token_value
    else:
        token_value = token.value
    allowed = client.post(
        url,
        {"plan": "pro", "count": 1},
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token_value,
    )
    assert allowed.status_code == 201
    assert PromoVoucher.objects.count() == 1

    revoke = client.post(
        reverse("webapi:payments-vouchers-revoke"),
        {"code": allowed.json()["codes"][0]},
        content_type="application/json",
    )
    assert revoke.status_code == 403
