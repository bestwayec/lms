"""Feature #4: Umumrespublika Jonli Mock & QR-Verified Official Certificates.

Provides:
- Server-authoritative time-window enforcement (`MOCK_NOT_STARTED`, `MOCK_ENDED`).
- Single official ranked attempt per user per mock event (DB unique constraint + atomic lock).
- Idempotent post-close cohort 1PL+PCM Rasch finalization using `select_for_update(of=("self",))`
  so PostgreSQL never locks nullable outer joins and concurrent triggers never double-process.
- HMAC-SHA256 signed QR certificates (`GRC-XXXXXXXX`) verified against `settings.CERTIFICATE_SECRET_KEY`
  with ZERO private PII (`email`, `.tma`, `phone`, `telegram_id`) on public verification or leaderboards.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import re
import secrets
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.results.models import Result
from apps.tests.access_codes import (
    TEACHER_TESTS_MONTHLY_PRICE_UZS,
    user_has_teacher_code_access,
)
from apps.tests.models import (
    Choice,
    ExamResultCertificate,
    NationalMockEvent,
    NationalMockRegistration,
    Question,
    StudentAnswer,
    Test,
    TestAttempt,
)

logger = logging.getLogger(__name__)

_SYNTHETIC_EMAIL_RE = re.compile(
    r"(?:@|\btg_\d+|\.tma\b|@grandec\.uz|@telegram\.tma)",
    re.IGNORECASE,
)
_PHONE_LIKE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{7,}\d)")
_CERT_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_VALID_REGIONS = frozenset(NationalMockRegistration.Region.values)


class NationalMockError(ValueError):
    """Structured error for National Mock window, entitlement, or validation failures."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "NATIONAL_MOCK_ERROR",
        status_code: int = 400,
        extra: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.extra = extra or {}


def is_staff_admin(user: Any) -> bool:
    """True for platform admin / superuser / Django staff."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    return bool(
        is_platform_admin(user)
        or getattr(user, "is_superuser", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "role", "") == "admin"
    )


def safe_public_display_name(user: Any) -> str:
    """Return a clean public display name — NEVER leaking email, `.tma`, phone, or telegram_id."""
    if user is None:
        return "Ishtirokchi"
    raw = ""
    get_full = getattr(user, "get_full_name", None)
    if callable(get_full):
        raw = str(get_full() or "").strip()
    if not raw:
        first = str(getattr(user, "first_name", "") or "").strip()
        last = str(getattr(user, "last_name", "") or "").strip()
        raw = f"{first} {last}".strip()

    # Strip any email/synthetic/phone-like text defensively
    if raw and not _SYNTHETIC_EMAIL_RE.search(raw) and not _PHONE_LIKE_RE.search(raw):
        cleaned = re.sub(r"\s+", " ", raw).strip()
        if cleaned:
            return cleaned[:120]

    uid = getattr(user, "pk", None) or getattr(user, "id", None)
    return f"Ishtirokchi #{uid}" if uid else "Ishtirokchi"


def format_date_dmy(dt: datetime | None) -> str:
    """Format datetime in DD.MM.YYYY (Tashkent local date)."""
    if dt is None:
        return ""
    local_dt = timezone.localtime(dt) if timezone.is_aware(dt) else dt
    return local_dt.strftime("%d.%m.%Y")


def effective_mock_status(event: NationalMockEvent, now: datetime | None = None) -> str:
    """Compute effective live status from server clock and persisted workflow status."""
    now = now or timezone.now()
    if event.status == NationalMockEvent.Status.PUBLISHED:
        return NationalMockEvent.Status.PUBLISHED
    if event.status == NationalMockEvent.Status.GRADING:
        return NationalMockEvent.Status.GRADING
    if now < event.starts_at:
        return NationalMockEvent.Status.SCHEDULED
    if now <= event.ends_at:
        return NationalMockEvent.Status.LIVE
    return NationalMockEvent.Status.GRADING


def _user_has_paid_mock_entitlement(user: Any, event: NationalMockEvent) -> bool:
    """Check whether user may enter a paid National Mock event."""
    if event.is_free:
        return True
    if is_staff_admin(user) or getattr(user, "role", "") == "teacher":
        return True
    from apps.payments.entitlements import get_effective_entitlement

    ent = get_effective_entitlement(user)
    if ent.is_paid or ent.is_sponsored or ent.source == "override":
        return True
    if event.test_id and user_has_teacher_code_access(user, event.test):
        return True
    return False


def assert_test_not_locked_by_national_mock(user: Any, test: Test) -> NationalMockEvent | None:
    """Prevent students from bypassing National Mock time windows via direct `/tests/<id>/start/`.

    Returns the active live `NationalMockEvent` if the test is currently inside a live mock window
    so `StartAttemptService` can bind the attempt atomically to `NationalMockRegistration`.
    """
    if is_staff_admin(user):
        return None
    events = list(NationalMockEvent.objects.filter(test_id=test.pk).order_by("-starts_at"))
    if not events:
        return None

    now = timezone.now()
    live_events = [
        ev for ev in events
        if ev.status not in (NationalMockEvent.Status.GRADING, NationalMockEvent.Status.PUBLISHED)
        and ev.starts_at <= now <= ev.ends_at
    ]
    if live_events:
        ev = live_events[0]
        if not _user_has_paid_mock_entitlement(user, ev):
            raise NationalMockError(
                "Ushbu mock uchun obuna yoki ustoz bepul kirish kodi talab etiladi.",
                code="DENIED_SUBSCRIPTION_REQUIRED",
                status_code=403,
                extra={
                    "subscription_price_uzs": TEACHER_TESTS_MONTHLY_PRICE_UZS,
                    "can_redeem_teacher_code": True,
                },
            )
        reg = NationalMockRegistration.objects.select_related("attempt").filter(
            event=ev, user=user
        ).first()
        if reg and reg.attempt_id and reg.attempt.status != TestAttempt.Status.IN_PROGRESS:
            raise NationalMockError(
                "Ushbu Umumrespublika mock uchun rasmiy urinishingiz allaqachon yakunlangan.",
                code="MOCK_ALREADY_ATTEMPTED",
                status_code=403,
                extra={"event_id": ev.pk, "attempt_id": reg.attempt_id},
            )
        return ev

    upcoming = [
        ev for ev in events
        if ev.status == NationalMockEvent.Status.SCHEDULED and now < ev.starts_at
    ]
    if upcoming:
        next_ev = min(upcoming, key=lambda e: e.starts_at)
        raise NationalMockError(
            "Umumrespublika mock hali boshlanmagan.",
            code="MOCK_NOT_STARTED",
            status_code=403,
            extra={
                "event_id": next_ev.pk,
                "starts_at": next_ev.starts_at.isoformat(),
                "ends_at": next_ev.ends_at.isoformat(),
                "server_time": now.isoformat(),
            },
        )

    latest = events[0]
    raise NationalMockError(
        "Umumrespublika mock vaqti tugagan.",
        code="MOCK_ENDED",
        status_code=403,
        extra={
            "event_id": latest.pk,
            "starts_at": latest.starts_at.isoformat(),
            "ends_at": latest.ends_at.isoformat(),
            "server_time": now.isoformat(),
        },
    )


def register_for_national_mock(
    *,
    user: Any,
    event_id: int,
    region: str = "",
) -> dict[str, Any]:
    """Register (or update region for) a student in a scheduled or live National Mock event."""
    clean_region = str(region or "").strip().lower()
    if len(clean_region) > 32 or clean_region not in _VALID_REGIONS:
        raise NationalMockError(
            "Hudud qiymati noto'g'ri.",
            code="INVALID_REGION",
            status_code=400,
        )

    with transaction.atomic():
        event = NationalMockEvent.objects.select_for_update(of=("self",)).filter(pk=event_id).first()
        if event is None:
            raise NationalMockError("Mock tadbiri topilmadi.", code="NOT_FOUND", status_code=404)

        now = timezone.now()
        eff_status = effective_mock_status(event, now)
        if eff_status in (NationalMockEvent.Status.GRADING, NationalMockEvent.Status.PUBLISHED) or now > event.ends_at:
            raise NationalMockError(
                "Mock tadbiri yakunlangan — ro'yxatdan o'tish yopilgan.",
                code="MOCK_ENDED",
                status_code=403,
                extra={
                    "starts_at": event.starts_at.isoformat(),
                    "ends_at": event.ends_at.isoformat(),
                    "server_time": now.isoformat(),
                },
            )

        if not _user_has_paid_mock_entitlement(user, event):
            raise NationalMockError(
                "Ushbu mock uchun obuna yoki ustoz bepul kirish kodi talab etiladi.",
                code="DENIED_SUBSCRIPTION_REQUIRED",
                status_code=403,
                extra={
                    "subscription_price_uzs": TEACHER_TESTS_MONTHLY_PRICE_UZS,
                    "can_redeem_teacher_code": True,
                },
            )

        created = False
        try:
            with transaction.atomic():
                reg, created = NationalMockRegistration.objects.get_or_create(
                    event=event,
                    user=user,
                    defaults={"region": clean_region},
                )
        except IntegrityError:
            reg = NationalMockRegistration.objects.get(event=event, user=user)
            created = False

        if not created and clean_region and reg.finalized_at is None and reg.region != clean_region:
            reg.region = clean_region
            reg.save(update_fields=["region"])

        total_count = NationalMockRegistration.objects.filter(event=event).count()
        if event.participant_count != total_count:
            event.participant_count = total_count
            event.save(update_fields=["participant_count", "updated_at"])

    return {
        "registered": True,
        "created": created,
        "event_id": event.pk,
        "registration_id": reg.pk,
        "region": reg.region,
        "participant_count": event.participant_count,
        "status": effective_mock_status(event),
        "starts_at": event.starts_at.isoformat(),
        "ends_at": event.ends_at.isoformat(),
        "server_time": timezone.now().isoformat(),
    }


def start_national_mock_attempt(
    *,
    user: Any,
    event_id: int,
    region: str = "",
) -> dict[str, Any]:
    """Start or resume the single official ranked attempt for a live National Mock event."""
    clean_region = str(region or "").strip().lower()
    if clean_region and (len(clean_region) > 32 or clean_region not in _VALID_REGIONS):
        raise NationalMockError("Hudud qiymati noto'g'ri.", code="INVALID_REGION", status_code=400)

    with transaction.atomic():
        event = NationalMockEvent.objects.select_for_update(of=("self",)).filter(pk=event_id).first()
        if event is None:
            raise NationalMockError("Mock tadbiri topilmadi.", code="NOT_FOUND", status_code=404)

        now = timezone.now()
        if now < event.starts_at:
            raise NationalMockError(
                "Umumrespublika mock hali boshlanmagan.",
                code="MOCK_NOT_STARTED",
                status_code=403,
                extra={
                    "event_id": event.pk,
                    "starts_at": event.starts_at.isoformat(),
                    "ends_at": event.ends_at.isoformat(),
                    "server_time": now.isoformat(),
                },
            )
        if now > event.ends_at or event.status in (
            NationalMockEvent.Status.GRADING,
            NationalMockEvent.Status.PUBLISHED,
        ):
            raise NationalMockError(
                "Umumrespublika mock vaqti tugagan.",
                code="MOCK_ENDED",
                status_code=403,
                extra={
                    "event_id": event.pk,
                    "starts_at": event.starts_at.isoformat(),
                    "ends_at": event.ends_at.isoformat(),
                    "server_time": now.isoformat(),
                },
            )

        if not _user_has_paid_mock_entitlement(user, event):
            raise NationalMockError(
                "Ushbu mock uchun obuna yoki ustoz bepul kirish kodi talab etiladi.",
                code="DENIED_SUBSCRIPTION_REQUIRED",
                status_code=403,
                extra={
                    "subscription_price_uzs": TEACHER_TESTS_MONTHLY_PRICE_UZS,
                    "can_redeem_teacher_code": True,
                },
            )

        # Promote event status to LIVE once the window opens
        if event.status == NationalMockEvent.Status.SCHEDULED:
            event.status = NationalMockEvent.Status.LIVE
            event.save(update_fields=["status", "updated_at"])

        try:
            with transaction.atomic():
                reg, _ = NationalMockRegistration.objects.get_or_create(
                    event=event,
                    user=user,
                    defaults={"region": clean_region},
                )
        except IntegrityError:
            reg = NationalMockRegistration.objects.get(event=event, user=user)

        reg = NationalMockRegistration.objects.select_for_update(of=("self",)).get(pk=reg.pk)
        if clean_region and not reg.region:
            reg.region = clean_region
            reg.save(update_fields=["region"])

        if reg.attempt_id is not None:
            existing_attempt = TestAttempt.objects.filter(pk=reg.attempt_id).first()
            if (
                existing_attempt is not None
                and existing_attempt.status == TestAttempt.Status.IN_PROGRESS
                and not existing_attempt.is_time_expired
            ):
                return {
                    "attempt_id": existing_attempt.pk,
                    "test_id": event.test_id,
                    "event_id": event.pk,
                    "resumed": True,
                    "deadline_at": existing_attempt.deadline_at.isoformat() if existing_attempt.deadline_at else event.ends_at.isoformat(),
                    "server_time": now.isoformat(),
                }
            raise NationalMockError(
                "Har bir o'quvchi Umumrespublika mockda faqat 1 marta rasmiy qatnasha oladi.",
                code="MOCK_ALREADY_ATTEMPTED",
                status_code=403,
                extra={
                    "event_id": event.pk,
                    "attempt_id": reg.attempt_id,
                },
            )

        test = Test.objects.get(pk=event.test_id)
        deadline = event.ends_at
        if test.time_limit_minutes and test.time_limit_minutes > 0:
            candidate = now + timedelta(minutes=int(test.time_limit_minutes))
            if candidate < deadline:
                deadline = candidate

        attempt = TestAttempt.objects.create(
            test=test,
            student=user,
            status=TestAttempt.Status.IN_PROGRESS,
            mode="strict",
            study_mode="strict",
            access_source="national_mock",
            is_preview=False,
            deadline_at=deadline,
            content_version=getattr(test, "content_version", 1) or 1,
            spec_version=getattr(test, "spec_version", 1) or 1,
        )
        reg.attempt = attempt
        reg.save(update_fields=["attempt"])

        total_count = NationalMockRegistration.objects.filter(event=event).count()
        if event.participant_count != total_count:
            event.participant_count = total_count
            event.save(update_fields=["participant_count", "updated_at"])

    return {
        "attempt_id": attempt.pk,
        "test_id": event.test_id,
        "event_id": event.pk,
        "resumed": False,
        "deadline_at": deadline.isoformat(),
        "server_time": timezone.now().isoformat(),
    }


# ---------------------------------------------------------------------------
# HMAC-SHA256 Signed QR Certificates (`GRC-XXXXXXXX`)
# ---------------------------------------------------------------------------
def _certificate_secret_key() -> str:
    key = (getattr(settings, "CERTIFICATE_SECRET_KEY", "") or "").strip()
    if not key:
        key = hashlib.sha256(f"grandec-qr-cert-{settings.SECRET_KEY}".encode("utf-8")).hexdigest()
    return key


def generate_verification_code() -> str:
    """Generate an unpredictable public verification code (`GRC-XXXXXXXX`)."""
    token = "".join(secrets.choice(_CERT_ALPHABET) for _ in range(8))
    return f"GRC-{token}"


def _canonical_certificate_payload(cert: ExamResultCertificate) -> str:
    issued_str = format_date_dmy(cert.issued_at)
    rasch_str = f"{Decimal(str(cert.rasch_score)):.2f}" if cert.rasch_score is not None else ""
    pct_str = f"{Decimal(str(cert.percentage)):.2f}" if cert.percentage is not None else "0.00"
    parts = [
        str(cert.verification_code or "").upper(),
        str(cert.user_id or ""),
        str(cert.display_name or ""),
        str(cert.exam_title or ""),
        str(cert.subject or ""),
        rasch_str,
        pct_str,
        str(cert.grade or ""),
        str(cert.republic_rank or ""),
        str(cert.region or ""),
        str(cert.region_rank or ""),
        issued_str,
        "GRANDEC-QR-CERT-V1",
    ]
    return "|".join(parts)


def compute_certificate_hmac(cert: ExamResultCertificate) -> str:
    """Compute HMAC-SHA256 hex digest using `settings.CERTIFICATE_SECRET_KEY`."""
    secret = _certificate_secret_key().encode("utf-8")
    canonical = _canonical_certificate_payload(cert).encode("utf-8")
    return hmac.new(secret, canonical, hashlib.sha256).hexdigest()


def verify_certificate_hmac(cert: ExamResultCertificate) -> bool:
    """Constant-time verification of an ExamResultCertificate's HMAC-SHA256 signature."""
    if not cert.hmac_signature:
        return False
    expected = compute_certificate_hmac(cert)
    return hmac.compare_digest(expected, str(cert.hmac_signature))


def serialize_certificate_public(cert: ExamResultCertificate, *, verified: bool) -> dict[str, Any]:
    """Serialize certificate for public/authenticated responses with ZERO private PII."""
    site_url = str(getattr(settings, "SITE_URL", "https://grandec.uz") or "https://grandec.uz").rstrip("/")
    if site_url.startswith("http://localhost") or site_url.startswith("http://127.0.0.1"):
        verify_url = f"https://grandec.uz/verify/{cert.verification_code}"
    else:
        verify_url = f"{site_url}/verify/{cert.verification_code}"

    region_label = ""
    if cert.region:
        region_label = str(dict(NationalMockRegistration.Region.choices).get(cert.region, cert.region))

    return {
        "verified": bool(verified),
        "valid": bool(verified),
        "status": "verified" if verified else ("revoked" if cert.is_revoked else "tampered"),
        "certificate_number": cert.verification_code,
        "verification_code": cert.verification_code,
        "verify_url": verify_url,
        "display_name": cert.display_name,
        "student_name": cert.display_name,
        "exam_title": cert.exam_title,
        "test_title": cert.exam_title,
        "subject": cert.subject,
        "rasch_score": float(cert.rasch_score) if cert.rasch_score is not None else None,
        "percentage": float(cert.percentage) if cert.percentage is not None else 0.0,
        "grade": cert.grade or "",
        "level": cert.grade or "",
        "percentile": float(cert.percentile) if cert.percentile is not None else None,
        "republic_rank": cert.republic_rank,
        "region": cert.region or "",
        "region_label": region_label,
        "region_rank": cert.region_rank,
        "national_mock_event_id": cert.national_mock_event_id,
        "issued_at": cert.issued_at.isoformat() if cert.issued_at else None,
        "issued_date": format_date_dmy(cert.issued_at),
        "hmac_verified": bool(verified),
        "kind": "grandec_qr_cert",
    }


def issue_exam_result_certificate(
    *,
    user: Any,
    attempt: TestAttempt | None = None,
    result: Result | None = None,
    national_mock_event: NationalMockEvent | None = None,
    rasch_score: Decimal | None = None,
    grade: str = "",
    percentile: Decimal | None = None,
    republic_rank: int | None = None,
    region: str = "",
    region_rank: int | None = None,
) -> ExamResultCertificate:
    """Idempotently issue or update an HMAC-SHA256 signed ExamResultCertificate."""
    existing: ExamResultCertificate | None = None
    if attempt is not None:
        existing = ExamResultCertificate.objects.filter(attempt=attempt).first()
    if existing is None and result is not None:
        existing = ExamResultCertificate.objects.filter(result=result).first()

    if result is None and attempt is not None:
        result = Result.all_objects.filter(attempt=attempt).first()
    if attempt is None and result is not None and result.attempt_id:
        attempt = result.attempt

    # Resolve National Mock metadata if attempt belonged to a finalized registration
    reg: NationalMockRegistration | None = None
    if attempt is not None:
        reg = NationalMockRegistration.objects.select_related("event").filter(attempt=attempt).first()
        if reg is not None:
            national_mock_event = national_mock_event or reg.event
            if rasch_score is None and reg.rasch_score is not None:
                rasch_score = reg.rasch_score
            if not grade and reg.rasch_grade:
                grade = reg.rasch_grade
            if percentile is None and reg.percentile is not None:
                percentile = reg.percentile
            if republic_rank is None and reg.republic_rank is not None:
                republic_rank = reg.republic_rank
            if not region and reg.region:
                region = reg.region
            if region_rank is None and reg.region_rank is not None:
                region_rank = reg.region_rank

    test = (
        national_mock_event.test
        if national_mock_event is not None
        else (attempt.test if attempt is not None else (result.test if result is not None else None))
    )
    exam_title = (
        national_mock_event.title
        if national_mock_event is not None
        else (test.title if test is not None else "GRANDEC Mock Exam")
    )
    subject = (
        national_mock_event.subject
        if national_mock_event is not None
        else (str(getattr(test, "subject", "uzbek") or "uzbek") if test is not None else "uzbek")
    )

    pct = Decimal("0.00")
    if result is not None and result.percentage is not None:
        pct = Decimal(str(result.percentage)).quantize(Decimal("0.01"))
    elif attempt is not None and attempt.percentage is not None:
        pct = Decimal(str(attempt.percentage)).quantize(Decimal("0.01"))

    if rasch_score is None:
        raw_r = (
            result.rasch_score
            if (result is not None and result.rasch_score and Decimal(str(result.rasch_score)) > 0)
            else (attempt.rasch_score if (attempt is not None and attempt.rasch_score and Decimal(str(attempt.rasch_score)) > 0) else None)
        )
        if raw_r is not None:
            rasch_score = Decimal(str(raw_r)).quantize(Decimal("0.01"))

    if not grade:
        grade = (
            (result.rasch_grade if result is not None else "")
            or (attempt.rasch_grade if attempt is not None else "")
            or ""
        )

    display_name = safe_public_display_name(user)

    if existing is not None:
        existing.display_name = display_name
        existing.exam_title = exam_title[:255]
        existing.subject = subject[:32]
        existing.result = result or existing.result
        existing.national_mock_event = national_mock_event or existing.national_mock_event
        existing.rasch_score = rasch_score
        existing.percentage = pct
        existing.grade = grade[:12]
        existing.percentile = percentile
        existing.republic_rank = republic_rank
        existing.region = region[:32]
        existing.region_rank = region_rank
        existing.hmac_signature = compute_certificate_hmac(existing)
        existing.save(
            update_fields=[
                "display_name",
                "exam_title",
                "subject",
                "result",
                "national_mock_event",
                "rasch_score",
                "percentage",
                "grade",
                "percentile",
                "republic_rank",
                "region",
                "region_rank",
                "hmac_signature",
            ]
        )
        return existing

    # Collision-safe creation with savepoint retries
    for _ in range(8):
        code = generate_verification_code()
        cert = ExamResultCertificate(
            verification_code=code,
            user=user,
            attempt=attempt,
            result=result,
            national_mock_event=national_mock_event,
            display_name=display_name,
            exam_title=exam_title[:255],
            subject=subject[:32],
            rasch_score=rasch_score,
            percentage=pct,
            grade=grade[:12],
            percentile=percentile,
            republic_rank=republic_rank,
            region=region[:32],
            region_rank=region_rank,
            issued_at=timezone.now(),
        )
        cert.hmac_signature = compute_certificate_hmac(cert)
        try:
            with transaction.atomic():
                cert.save()
                return cert
        except IntegrityError:
            # Either verification_code collision or concurrent attempt/result issuance
            if attempt is not None:
                concurrent = ExamResultCertificate.objects.filter(attempt=attempt).first()
                if concurrent is not None:
                    return concurrent
            if result is not None:
                concurrent = ExamResultCertificate.objects.filter(result=result).first()
                if concurrent is not None:
                    return concurrent
            continue

    raise RuntimeError("Could not generate a unique certificate verification code.")


def verify_public_certificate(code: str) -> tuple[dict[str, Any], int]:
    """Verify a certificate code publicly (ExamResultCertificate first, legacy Certificate fallback)."""
    normalized = str(code or "").strip().upper()
    if not normalized or len(normalized) > 40:
        return (
            {
                "verified": False,
                "valid": False,
                "code": "CERTIFICATE_NOT_FOUND",
                "error": "Sertifikat topilmadi.",
            },
            404,
        )

    cert = (
        ExamResultCertificate.objects.select_related("national_mock_event")
        .filter(verification_code__iexact=normalized)
        .first()
    )
    if cert is not None:
        if cert.is_revoked:
            return (
                {
                    "verified": False,
                    "valid": False,
                    "status": "revoked",
                    "code": "CERTIFICATE_REVOKED",
                    "verification_code": cert.verification_code,
                    "certificate_number": cert.verification_code,
                    "error": "Sertifikat bekor qilingan.",
                },
                422,
            )
        hmac_ok = verify_certificate_hmac(cert)
        if not hmac_ok:
            return (
                {
                    "verified": False,
                    "valid": False,
                    "status": "tampered",
                    "code": "INVALID_SIGNATURE",
                    "verification_code": cert.verification_code,
                    "certificate_number": cert.verification_code,
                    "error": "Sertifikat imzosi tasdiqlanmadi.",
                },
                422,
            )
        return serialize_certificate_public(cert, verified=True), 200

    # Fallback to legacy Certificate table so existing LMS-2026-XXXXXX & GRA-... codes keep working
    from apps.certificates.services.anti_fraud import verify_certificate_checksum
    from apps.certificates.services.rash import rash_certificate_current
    from apps.results.models import Certificate, RashCertificateHistory

    legacy = (
        Certificate.objects.select_related("student", "test", "course", "result", "result__attempt", "rash_revision")
        .filter(certificate_number__iexact=normalized)
        .first()
    )
    if legacy is None:
        if normalized.startswith("GRA-") and RashCertificateHistory.objects.filter(
            certificate_number__iexact=normalized
        ).exists():
            return (
                {
                    "verified": False,
                    "valid": False,
                    "status": "superseded",
                    "certificate_number": normalized,
                    "verification_code": normalized,
                },
                422,
            )
        return (
            {
                "verified": False,
                "valid": False,
                "code": "CERTIFICATE_NOT_FOUND",
                "error": "Sertifikat topilmadi.",
            },
            404,
        )

    attempt_voided = bool(legacy.result.attempt_id and legacy.result.attempt.voided_at is not None)
    if (
        legacy.result.certificate_withheld
        or legacy.status == Certificate.Status.REVOKED
        or legacy.revoked_at is not None
        or legacy.result.grading_status == "voided"
        or attempt_voided
    ):
        return (
            {
                "verified": False,
                "valid": False,
                "status": Certificate.Status.REVOKED,
                "certificate_number": legacy.certificate_number,
                "verification_code": legacy.certificate_number,
            },
            422,
        )

    fraud_check = verify_certificate_checksum(legacy)
    if legacy.rash_revision_id:
        current = rash_certificate_current(legacy)
        valid = bool(current and fraud_check["valid"])
        return (
            {
                "verified": valid,
                "valid": valid,
                "status": legacy.status if current else "superseded",
                "kind": "grandec_mock",
                "certificate_number": legacy.certificate_number,
                "verification_code": legacy.certificate_number,
                "display_name": safe_public_display_name(legacy.student),
                "student_name": safe_public_display_name(legacy.student),
                "exam_title": legacy.test.title,
                "test_title": legacy.test.title,
                "subject": str(getattr(legacy.test, "subject", "uzbek") or "uzbek"),
                "rasch_score": float(legacy.rash_revision.score) if legacy.rash_revision.score is not None else None,
                "grade": legacy.rash_revision.level if valid else "",
                "level": legacy.rash_revision.level if valid else None,
                "issued_at": legacy.issued_at.isoformat() if legacy.issued_at else None,
                "issued_date": format_date_dmy(legacy.issued_at),
                "hmac_verified": bool(fraud_check["valid"]),
            },
            200 if valid else 422,
        )

    valid = bool(fraud_check["valid"] and legacy.status == Certificate.Status.GENERATED)
    return (
        {
            "verified": valid,
            "valid": valid,
            "status": legacy.status,
            "certificate_number": legacy.certificate_number,
            "verification_code": legacy.certificate_number,
            "display_name": safe_public_display_name(legacy.student),
            "student_name": safe_public_display_name(legacy.student),
            "course_title": legacy.course.title if legacy.course_id else "",
            "exam_title": legacy.test.title if legacy.test_id else "",
            "test_title": legacy.test.title if legacy.test_id else "",
            "subject": str(getattr(legacy.test, "subject", "uzbek") or "uzbek"),
            "percentage": float(legacy.result.percentage),
            "rasch_score": float(legacy.result.rasch_score) if legacy.result.rasch_score else None,
            "grade": legacy.result.rasch_grade or "",
            "issued_at": legacy.issued_at.isoformat() if legacy.issued_at else None,
            "issued_date": format_date_dmy(legacy.issued_at),
            "hmac_verified": bool(fraud_check["valid"]),
            "anti_fraud": {
                "verified": bool(fraud_check["valid"]),
                "reason": fraud_check["reason"],
            },
        },
        200 if valid else 422,
    )


# ---------------------------------------------------------------------------
# Post-Close Real Cohort 1PL+PCM Rasch Finalization (Idempotent + Locked)
# ---------------------------------------------------------------------------
def _item_max_score(question: Question) -> int:
    qtype = str(getattr(question, "question_type", "") or "").lower()
    if qtype == "dual_open_calc":
        return 2
    if qtype == "matching_matrix":
        return 3
    if qtype in ("matching", "gap_fill", "inline_gap_fill"):
        pts = int(round(float(getattr(question, "points", 1) or 1)))
        return max(1, min(4, pts))
    return 1


def _score_question_for_matrix(
    *,
    question: Question,
    answer: StudentAnswer | None,
    correct_choice_ids: set[int],
    max_pts: int,
    subject: str,
) -> int:
    if answer is None:
        return 0
    from apps.exam_ecosystem.grading_ast import score_item_pcm, single_answer_matches
    from apps.tests.scoring import parse_matching_matrix

    qtype_low = str(getattr(question, "question_type", "") or "").lower()
    selected = {c.pk for c in answer.selected_choices.all()}
    if correct_choice_ids and selected:
        return max_pts if selected == correct_choice_ids else 0
    if qtype_low == "matching_matrix" and question.correct_text:
        earned, _, _ = score_item_pcm(
            parse_matching_matrix(answer.text_answer or ""),
            parse_matching_matrix(question.correct_text),
            item_type="matching",
            subject=subject,
            max_points=max_pts,
        )
        return int(earned)
    if qtype_low == "dual_open_calc" and question.correct_text and "|" in question.correct_text:
        ka, kb = question.correct_text.split("|", 1)
        sa, sb = (
            (answer.text_answer or "").split("|", 1)
            if "|" in (answer.text_answer or "")
            else (answer.text_answer or "", "")
        )
        earned, _, _ = score_item_pcm(
            {"a": sa.strip(), "b": sb.strip()},
            {
                "a": [x.strip() for x in ka.split(";") if x.strip()],
                "b": [x.strip() for x in kb.split(";") if x.strip()],
            },
            item_type="dual_open",
            subject=subject,
            max_points=max_pts,
        )
        return int(earned)
    if question.correct_text:
        accepted = [x.strip() for x in question.correct_text.split(";") if x.strip()]
        return max_pts if single_answer_matches(answer.text_answer, accepted or [question.correct_text], subject=subject) else 0
    if answer.is_correct:
        return max_pts
    return 0


def finalize_national_mock_event(
    event_id: int,
    *,
    actor: Any = None,
    force: bool = False,
) -> dict[str, Any]:
    """Idempotently auto-submit lingering attempts, run cohort 1PL+PCM Rasch, compute ranks & issue QR certs.

    Concurrency-safe: locks ONLY `NationalMockEvent` via `select_for_update(of=("self",))`
    inside `transaction.atomic()` — safe on PostgreSQL (never locks nullable outer joins).
    """
    from apps.exam_ecosystem.rasch_pcm import calibrate_pcm_jmle
    from apps.tests.services import SubmitAttemptService

    with transaction.atomic():
        event = (
            NationalMockEvent.objects.select_for_update(of=("self",))
            .filter(pk=event_id)
            .first()
        )
        if event is None:
            raise NationalMockError("Mock tadbiri topilmadi.", code="NOT_FOUND", status_code=404)

        now = timezone.now()
        if event.status == NationalMockEvent.Status.PUBLISHED and event.finalized_at is not None:
            return {
                "event_id": event.pk,
                "status": event.status,
                "already_finalized": True,
                "finalized_at": event.finalized_at.isoformat(),
                "participant_count": event.participant_count,
                "scored_count": NationalMockRegistration.objects.filter(
                    event=event, republic_rank__isnull=False
                ).count(),
                "calibration_summary": event.calibration_summary or {},
            }

        if not force and now < event.ends_at:
            raise NationalMockError(
                "Mock oynasi hali tugamagan. Yakunlash uchun tugash vaqtini kuting yoki force=true yuboring.",
                code="MOCK_STILL_RUNNING",
                status_code=409,
                extra={"ends_at": event.ends_at.isoformat(), "server_time": now.isoformat()},
            )

        event.status = NationalMockEvent.Status.GRADING
        event.save(update_fields=["status", "updated_at"])

        # Step 1: Auto-submit any lingering IN_PROGRESS attempts for this event
        regs = list(
            NationalMockRegistration.objects.filter(event=event)
            .select_related("user", "attempt")
            .order_by("id")
        )
        auto_submitted = 0
        for reg in regs:
            att = reg.attempt
            if att is not None and att.status == TestAttempt.Status.IN_PROGRESS:
                try:
                    SubmitAttemptService._timeout_attempt(att)
                    att.refresh_from_db()
                    auto_submitted += 1
                except Exception:
                    logger.warning(
                        "Failed to auto-submit attempt=%s for national_mock=%s",
                        att.pk,
                        event.pk,
                        exc_info=True,
                    )

        # Reload scored registrations with attempts + answers
        scored_regs = [
            reg for reg in regs
            if reg.attempt_id is not None
            and reg.attempt.status in (
                TestAttempt.Status.COMPLETED,
                TestAttempt.Status.TIMEOUT,
                TestAttempt.Status.PENDING_GRADING,
            )
            and reg.attempt.voided_at is None
        ]

        test = Test.objects.get(pk=event.test_id)
        questions = list(
            Question.objects.filter(test=test)
            .exclude(question_type__in=("essay", "WRITING_ESSAY", "written"))
            .order_by("position", "id")
        )
        max_scores = [_item_max_score(q) for q in questions]
        item_labels = [f"Q{q.position or idx + 1}" for idx, q in enumerate(questions)]

        correct_choices_by_qid: dict[int, set[int]] = {}
        for ch in Choice.objects.filter(question_id__in=[q.pk for q in questions], is_correct=True):
            correct_choices_by_qid.setdefault(ch.question_id, set()).add(ch.pk)

        attempt_ids = [reg.attempt_id for reg in scored_regs if reg.attempt_id]
        answers_by_att: dict[int, dict[int, StudentAnswer]] = {}
        if attempt_ids:
            for ans in StudentAnswer.objects.filter(attempt_id__in=attempt_ids).prefetch_related("selected_choices"):
                answers_by_att.setdefault(ans.attempt_id, {})[ans.question_id] = ans

        subject = str(event.subject or getattr(test, "subject", "uzbek") or "uzbek")
        matrix: list[list[int]] = []
        for reg in scored_regs:
            ans_map = answers_by_att.get(reg.attempt_id or 0, {})
            row = [
                _score_question_for_matrix(
                    question=q,
                    answer=ans_map.get(q.pk),
                    correct_choice_ids=correct_choices_by_qid.get(q.pk, set()),
                    max_pts=max_scores[i],
                    subject=subject,
                )
                for i, q in enumerate(questions)
            ]
            matrix.append(row)

        cal = calibrate_pcm_jmle(
            matrix,
            max_scores,
            item_labels=item_labels,
            lang="uz",
        )

        # Pair each scored registration with its cohort Rasch result
        ranked_entries: list[dict[str, Any]] = []
        for idx, reg in enumerate(scored_regs):
            person = cal["persons"][idx] if idx < len(cal["persons"]) else {
                "raw_score": 0,
                "max_score": sum(max_scores),
                "score_pct": 0.0,
                "t_score_75": 0.0,
                "grade_label": "NO_CERT",
            }
            att = reg.attempt
            res = Result.all_objects.filter(attempt_id=att.pk).first() if att else None
            time_sec = int(getattr(res, "time_taken_seconds", 0) or 0)
            ranked_entries.append(
                {
                    "reg": reg,
                    "attempt": att,
                    "result": res,
                    "person": person,
                    "t_score": Decimal(str(person["t_score_75"])).quantize(Decimal("0.01")),
                    "raw_score": int(person["raw_score"]),
                    "score_pct": Decimal(str(person["score_pct"])).quantize(Decimal("0.01")),
                    "grade": str(person["grade_label"] or ""),
                    "time_sec": time_sec,
                }
            )

        # Deterministic Republic sorting: higher Rasch score -> higher raw score -> faster completion -> earlier reg
        ranked_entries.sort(
            key=lambda item: (-item["t_score"], -item["raw_score"], item["time_sec"], item["reg"].pk)
        )

        total_scored = len(ranked_entries)
        region_counters: dict[str, int] = {}
        certs_issued = 0

        for pos, item in enumerate(ranked_entries, start=1):
            reg = item["reg"]
            att = item["attempt"]
            res = item["result"]
            t_score = item["t_score"]
            grade = item["grade"]
            percentile = (
                Decimal("100.00")
                if total_scored <= 1
                else Decimal(str(round(((total_scored - pos + 1) / total_scored) * 100.0, 2))).quantize(Decimal("0.01"))
            )

            reg_rank: int | None = None
            if reg.region:
                region_counters[reg.region] = region_counters.get(reg.region, 0) + 1
                reg_rank = region_counters[reg.region]

            reg.rasch_score = t_score
            reg.rasch_grade = grade
            reg.percentile = percentile
            reg.republic_rank = pos
            reg.region_rank = reg_rank
            reg.finalized_at = now
            reg.save(
                update_fields=[
                    "rasch_score",
                    "rasch_grade",
                    "percentile",
                    "republic_rank",
                    "region_rank",
                    "finalized_at",
                ]
            )

            if att is not None:
                att.rasch_score = t_score
                att.rasch_grade = grade
                att.rasch_mode = "official" if cal["calibration_mode"] == "full_pcm_jmle" else "practice"
                att.save(update_fields=["rasch_score", "rasch_grade", "rasch_mode"])

            if res is not None:
                res.rasch_score = t_score
                res.rasch_grade = grade
                res.rasch_mode = "official" if cal["calibration_mode"] == "full_pcm_jmle" else "practice"
                res.save(update_fields=["rasch_score", "rasch_grade", "rasch_mode"])

            issue_exam_result_certificate(
                user=reg.user,
                attempt=att,
                result=res,
                national_mock_event=event,
                rasch_score=t_score,
                grade=grade,
                percentile=percentile,
                republic_rank=pos,
                region=reg.region,
                region_rank=reg_rank,
            )
            certs_issued += 1

        cal_summary = {
            "calibration_mode": cal["calibration_mode"],
            "n_total": cal["n_total"],
            "n_calibration": cal["n_calibration"],
            "mu": cal["mu"],
            "sigma": cal["sigma"],
            "auto_submitted": auto_submitted,
            "certificates_issued": certs_issued,
        }
        event.status = NationalMockEvent.Status.PUBLISHED
        event.finalized_at = now
        event.participant_count = len(regs)
        event.calibration_summary = cal_summary
        event.save(
            update_fields=[
                "status",
                "finalized_at",
                "participant_count",
                "calibration_summary",
                "updated_at",
            ]
        )

    return {
        "event_id": event.pk,
        "status": event.status,
        "already_finalized": False,
        "finalized_at": event.finalized_at.isoformat() if event.finalized_at else None,
        "participant_count": event.participant_count,
        "scored_count": total_scored,
        "auto_submitted": auto_submitted,
        "certificates_issued": certs_issued,
        "calibration_summary": cal_summary,
    }


def list_national_mocks_for_user(user: Any, *, subject: str | None = None) -> list[dict[str, Any]]:
    """Return upcoming, live, and published National Mock events with user registration/rank status."""
    qs = NationalMockEvent.objects.select_related("test").order_by("-starts_at", "-id")
    clean_subj = str(subject or "").strip().lower()
    if clean_subj and clean_subj != "all":
        qs = qs.filter(subject=clean_subj)

    events = list(qs[:50])
    event_ids = [ev.pk for ev in events]

    regs_by_event: dict[int, NationalMockRegistration] = {}
    certs_by_attempt: dict[int, ExamResultCertificate] = {}
    results_by_attempt: dict[int, int] = {}

    if user and getattr(user, "is_authenticated", False) and event_ids:
        regs = list(
            NationalMockRegistration.objects.filter(event_id__in=event_ids, user=user)
            .select_related("attempt")
        )
        regs_by_event = {r.event_id: r for r in regs}
        att_ids = [r.attempt_id for r in regs if r.attempt_id]
        if att_ids:
            for c in ExamResultCertificate.objects.filter(attempt_id__in=att_ids):
                if c.attempt_id:
                    certs_by_attempt[c.attempt_id] = c
            for res_id, att_id in Result.all_objects.filter(attempt_id__in=att_ids).values_list("id", "attempt_id"):
                results_by_attempt[att_id] = res_id

    now = timezone.now()
    items: list[dict[str, Any]] = []
    for ev in events:
        eff_status = effective_mock_status(ev, now)
        reg = regs_by_event.get(ev.pk)
        att = reg.attempt if reg and reg.attempt_id else None
        cert = certs_by_attempt.get(att.pk) if att else None
        res_id = results_by_attempt.get(att.pk) if att else None

        my_reg_payload: dict[str, Any] | None = None
        if reg is not None:
            my_reg_payload = {
                "registered": True,
                "region": reg.region,
                "attempt_id": reg.attempt_id,
                "attempt_status": att.status if att else None,
                "result_id": res_id,
                "rasch_score": float(reg.rasch_score) if reg.rasch_score is not None else None,
                "rasch_grade": reg.rasch_grade or "",
                "percentile": float(reg.percentile) if reg.percentile is not None else None,
                "republic_rank": reg.republic_rank,
                "region_rank": reg.region_rank,
                "verification_code": cert.verification_code if cert else None,
            }

        items.append(
            {
                "id": ev.pk,
                "title": ev.title,
                "test_id": ev.test_id,
                "test_title": ev.test.title if ev.test_id else "",
                "subject": ev.subject,
                "starts_at": ev.starts_at.isoformat(),
                "ends_at": ev.ends_at.isoformat(),
                "starts_date_dmy": format_date_dmy(ev.starts_at),
                "ends_date_dmy": format_date_dmy(ev.ends_at),
                "status": eff_status,
                "persisted_status": ev.status,
                "is_free": bool(ev.is_free),
                "participant_count": ev.participant_count,
                "finalized_at": ev.finalized_at.isoformat() if ev.finalized_at else None,
                "time_limit_minutes": getattr(ev.test, "time_limit_minutes", 0) if ev.test_id else 0,
                "server_time": now.isoformat(),
                "my_registration": my_reg_payload,
            }
        )
    return items


def get_national_mock_leaderboard(
    event_id: int,
    *,
    region: str = "",
    page: int = 1,
    page_size: int = 25,
    user: Any = None,
) -> dict[str, Any]:
    """Return paginated Republic or Region leaderboard with clean display names only (ZERO PII)."""
    event = NationalMockEvent.objects.select_related("test").filter(pk=event_id).first()
    if event is None:
        raise NationalMockError("Mock tadbiri topilmadi.", code="NOT_FOUND", status_code=404)

    clean_region = str(region or "").strip().lower()
    if clean_region and clean_region not in _VALID_REGIONS:
        raise NationalMockError("Hudud qiymati noto'g'ri.", code="INVALID_REGION", status_code=400)

    safe_page = max(1, int(page or 1))
    safe_size = max(1, min(100, int(page_size or 25)))

    qs = (
        NationalMockRegistration.objects.filter(event=event, republic_rank__isnull=False)
        .select_related("user")
    )
    if clean_region:
        qs = qs.filter(region=clean_region).order_by("region_rank", "republic_rank", "id")
    else:
        qs = qs.order_by("republic_rank", "id")

    total = qs.count()
    start = (safe_page - 1) * safe_size
    rows = list(qs[start : start + safe_size])

    region_labels = dict(NationalMockRegistration.Region.choices)
    results = [
        {
            "republic_rank": r.republic_rank,
            "region_rank": r.region_rank,
            "display_name": safe_public_display_name(r.user),
            "region": r.region or "",
            "region_label": str(region_labels.get(r.region, "")) if r.region else "",
            "rasch_score": float(r.rasch_score) if r.rasch_score is not None else None,
            "rasch_grade": r.rasch_grade or "",
            "percentile": float(r.percentile) if r.percentile is not None else None,
            "is_me": bool(user and getattr(user, "is_authenticated", False) and r.user_id == user.id),
        }
        for r in rows
    ]

    my_entry: dict[str, Any] | None = None
    if user and getattr(user, "is_authenticated", False):
        my_reg = (
            NationalMockRegistration.objects.filter(event=event, user=user)
            .select_related("attempt")
            .first()
        )
        if my_reg is not None:
            cert = (
                ExamResultCertificate.objects.filter(attempt_id=my_reg.attempt_id).first()
                if my_reg.attempt_id
                else None
            )
            my_entry = {
                "republic_rank": my_reg.republic_rank,
                "region_rank": my_reg.region_rank,
                "display_name": safe_public_display_name(user),
                "region": my_reg.region or "",
                "region_label": str(region_labels.get(my_reg.region, "")) if my_reg.region else "",
                "rasch_score": float(my_reg.rasch_score) if my_reg.rasch_score is not None else None,
                "rasch_grade": my_reg.rasch_grade or "",
                "percentile": float(my_reg.percentile) if my_reg.percentile is not None else None,
                "verification_code": cert.verification_code if cert else None,
            }

    return {
        "event_id": event.pk,
        "title": event.title,
        "subject": event.subject,
        "status": effective_mock_status(event),
        "participant_count": event.participant_count,
        "finalized_at": event.finalized_at.isoformat() if event.finalized_at else None,
        "region": clean_region,
        "count": total,
        "page": safe_page,
        "page_size": safe_size,
        "has_next": (start + safe_size) < total,
        "has_previous": safe_page > 1,
        "my_entry": my_entry,
        "results": results,
    }
