"""Revision-scoped issuance for GRANDEC mock certificates."""

from secrets import token_hex

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.results.models import Certificate, RashCertificateHistory, Result
from apps.tests.models import RashResultRevision, TestAttempt
from apps.tests.rash_policy import package_for

State = RashResultRevision.State


def qualifying_revision(result):
    revision = result.rash_revisions.select_related("calibration").first()
    if (revision and revision.state == State.FINAL and revision.level and revision.calibration_id
            and revision.calibration.approved_at and not revision.calibration.synthetic):
        return revision
    return None


def rash_certificate_status(result):
    if result.certificate_withheld:
        return "revoked"
    package = package_for(result.test)
    if not package or package.mode != package.Mode.FULL:
        return "calibration_pending"
    revision = qualifying_revision(result)
    if revision is None:
        return "calibration_pending"
    existing = Certificate.objects.filter(result=result, rash_revision=revision).first()
    if existing and existing.status == Certificate.Status.REVOKED:
        return "revoked"
    return "eligible" if settings.RASH_MOCK_CERTIFICATES_ENABLED else "rules_unverified"


def rash_certificate_current(certificate):
    if not certificate.rash_revision_id:
        return True
    revision = qualifying_revision(certificate.result)
    return (
        certificate.status == Certificate.Status.GENERATED
        and not certificate.result.certificate_withheld
        and revision is not None and revision.pk == certificate.rash_revision_id
        and certificate.result.attempt_id is not None and not certificate.result.attempt.voided_at
    )


@transaction.atomic
def generate_rash_certificate(result):
    from apps.certificates.services.anti_fraud import generate_and_store_checksum
    from apps.results.services.pdf_service import generate_certificate_pdf

    if not result.attempt_id:
        return None, False
    attempt = TestAttempt.objects.select_for_update(of=("self",)).get(pk=result.attempt_id)
    result = Result.objects.select_for_update().filter(pk=result.pk).first()
    if result is None or attempt.voided_at or rash_certificate_status(result) != "eligible":
        return None, False
    revision = qualifying_revision(result)
    cert = Certificate.objects.select_for_update().filter(result=result).first()
    if cert and cert.rash_revision_id == revision.pk and cert.status == Certificate.Status.GENERATED and cert.file:
        return cert, False
    if cert is None:
        cert = Certificate(result=result, student=result.student, test=result.test, course=result.course)
    elif cert.rash_revision_id and cert.rash_revision_id != revision.pk:
        RashCertificateHistory.objects.get_or_create(
            certificate_number=cert.certificate_number, defaults={"revision_id": cert.rash_revision_id},
        )
    if cert.rash_revision_id != revision.pk or not cert.certificate_number:
        cert.certificate_number = "GRA-" + token_hex(12).upper()
        cert.issued_at = timezone.now()
        cert.rash_revision = revision
    base_url = settings.SITE_URL.rstrip("/")
    verify_url = f"{base_url}/certificates/verify/{cert.certificate_number}/"
    pdf = generate_certificate_pdf(
        certificate_number=cert.certificate_number,
        student_full_name=result.student.get_full_name() or result.student.email,
        course_title=result.course.title, test_title=result.test.title, percentage=float(revision.score),
        issued_at=cert.issued_at, verify_url=verify_url, rash_level=revision.level,
        subject=result.test.subject,
    )
    cert.file = cert.file.storage.save(f"certificates/private/{token_hex(24)}.pdf", ContentFile(pdf))
    cert.status = Certificate.Status.GENERATED
    cert.save()
    generate_and_store_checksum(cert)
    from apps.notifications.rash_cards import enqueue_rash_certificate

    enqueue_rash_certificate(cert)
    return cert, True


@transaction.atomic
def revoke_rash_certificate(number, actor, reason):
    if not (actor.is_active and actor.is_superuser and 12 <= len(reason.strip()) <= 500):
        raise ValueError("An active superuser and a revocation reason are required.")
    cert = (
        Certificate.objects.select_for_update()
        .select_related("result")
        .filter(certificate_number=number, rash_revision__isnull=False)
        .first()
    )
    if cert is None:
        raise ValueError("GRANDEC mock certificate not found.")
    Result.all_objects.filter(pk=cert.result_id, certificate_withheld=False).update(certificate_withheld=True)
    if cert.status != Certificate.Status.REVOKED or cert.revoked_at is None:
        now = timezone.now()
        cert.status = Certificate.Status.REVOKED
        cert.revoked_at = now
        cert.revoked_by = actor
        cert.revocation_reason = reason.strip()
        cert.save(update_fields=["status", "revoked_at", "revoked_by", "revocation_reason"])
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=cert.pk,
            action="rash.certificate_revoked",
            reason=reason.strip(),
            details={"certificate_number": number, "revision": cert.rash_revision_id, "result_id": cert.result_id},
        )
    return cert


@transaction.atomic
def reinstate_rash_certificate(number, actor, reason):
    if not (actor.is_active and actor.is_superuser and 12 <= len(reason.strip()) <= 500):
        raise ValueError("An active superuser and a reinstatement reason (12–500 chars) are required.")
    cert = (
        Certificate.objects.select_for_update()
        .select_related("result", "result__attempt")
        .filter(certificate_number=number, rash_revision__isnull=False)
        .first()
    )
    if cert is None:
        raise ValueError("GRANDEC mock certificate not found.")
    attempt = cert.result.attempt if cert.result_id else None
    if attempt is not None and attempt.voided_at is not None:
        raise ValueError("Bekor qilingan urinish sertifikatini qayta tiklab bo'lmaydi.")
    if qualifying_revision(cert.result) is None:
        raise ValueError("Ushbu natija uchun tasdiqlangan RASH kalibratsiyasi mavjud emas.")
    Result.all_objects.filter(pk=cert.result_id).update(certificate_withheld=False)
    cert.status = Certificate.Status.GENERATED if cert.file else Certificate.Status.PENDING
    cert.revoked_at = None
    cert.revoked_by = None
    cert.revocation_reason = ""
    cert.save(update_fields=["status", "revoked_at", "revoked_by", "revocation_reason"])
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=cert.pk,
        action="rash.certificate_reinstated",
        reason=reason.strip(),
        details={"certificate_number": number, "revision": cert.rash_revision_id, "result_id": cert.result_id},
    )
    return cert
