"""RASH 1.0 API views for Smart Builder 2.0, Universal Import, Calibration Admin,
Release Readiness Dashboard, and Authorized Certificate Management."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent
from apps.certificates.services.rash import (
    generate_rash_certificate,
    reinstate_rash_certificate,
    revoke_rash_certificate,
)
from apps.courses.models import StudentGroup
from apps.notifications.models import OutboxMessage
from apps.results.models import Certificate, Result
from apps.tests import studio_service as studio_svc
from apps.tests.models import (
    Question,
    RashCalibration,
    RashExamPackage,
    RashImportRecord,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rash_builder import (
    RashBuilderError,
    build_rash_scaffold,
    publish_rash_builder_test,
    save_rash_builder_draft,
)
from apps.tests.rasch_core import MODEL_RASCH_1PL, MODEL_RASCH_PCM_1PL
from apps.tests.rash_architecture import is_english_assessment
from apps.tests.rash_calibration import (
    approve_calibration,
    build_eligible_cohort,
    calibration_number,
    detect_partial_credit_items,
    estimate_rasch_calibration,
    parse_calibration_parameters,
    objective_questions,
    question_rash_label,
    reject_calibration,
    store_calibration,
    supersede_calibration,
)
from apps.tests.rash_policy import (
    DEFAULT_SCORING_POLICY,
    assigned_teacher_q,
    resolve_scoring_policy,
    scoring_policy_snapshot,
)
from apps.tests.rash_results import preview_calibration_impact, recalculate_package_results
from apps.tests.rash_subjects import SUBJECT_RASCH_SPECS, spec_for_subject
from apps.tests.rash_universal_import import (
    UniversalImportError,
    commit_universal_rash_import,
    export_rash_manifest,
    inspect_rash_manifest,
    preview_universal_rash_import,
    rollback_universal_rash_import,
)
from apps.tests.views_studio import IsStudioTeacher


def _require_superuser(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and (user.is_superuser or is_platform_admin(user)))


# ---------------------------------------------------------------------------
# Smart RASH Builder 2.0 endpoints (§3)
# ---------------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_builder_scaffold_view(request):
    mode = str(request.query_params.get("mode") or "practice").strip().lower()
    title = str(request.query_params.get("title") or "Yangi RASH imtihoni").strip()[:200]
    identifier = str(request.query_params.get("identifier") or f"teacher-{request.user.pk}-rash").strip().lower()[:60]
    try:
        scaffold = build_rash_scaffold(mode=mode, title=title, identifier=identifier)
    except RashBuilderError as exc:
        return Response({"code": exc.code, "detail": str(exc)}, status=400)
    return Response(scaffold)


@api_view(["POST", "PUT"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_builder_save_view(request, test_id: int | None = None):
    test = get_object_or_404(studio_svc.teacher_tests(request.user), pk=test_id) if test_id is not None else None
    try:
        out = save_rash_builder_draft(request.user, request.data, test=test)
    except RashBuilderError as exc:
        code = status.HTTP_409_CONFLICT if exc.code in ("rash_manifest_immutable", "published_revision_required") else 400
        return Response({"code": exc.code, "detail": str(exc), **exc.extra}, status=code)
    return Response(out, status=201 if test is None else 200)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_builder_publish_view(request, test_id: int):
    test = get_object_or_404(studio_svc.teacher_tests(request.user), pk=test_id)
    try:
        out = publish_rash_builder_test(request.user, test)
    except RashBuilderError as exc:
        return Response({"code": exc.code, "detail": str(exc), **exc.extra}, status=400)
    return Response(out)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_builder_export_view(request, test_id: int):
    test = get_object_or_404(studio_svc.teacher_tests(request.user), pk=test_id)
    pkg = getattr(test, "rash_package", None)
    if pkg and pkg.source_origin == RashExamPackage.SourceOrigin.MANIFEST and not request.user.is_superuser:
        return Response({"code": "content_locked", "detail": "Rasmiy manifestni faqat superadmin eksport qila oladi."}, status=409)
    return Response(export_rash_manifest(test))


# ---------------------------------------------------------------------------
# Universal RASH Import endpoints (§4)
# ---------------------------------------------------------------------------


MAX_IMPORT_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_KEY_UPLOAD_BYTES = 2 * 1024 * 1024


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def rash_import_preview_view(request):
    upload = request.FILES.get("file")
    key_upload = request.FILES.get("answer_key")
    if upload and upload.size and upload.size > MAX_IMPORT_UPLOAD_BYTES:
        return Response({"code": "file_too_large", "detail": "Fayl hajmi 25 MB dan oshmasligi kerak."}, status=400)
    if key_upload and key_upload.size and key_upload.size > MAX_KEY_UPLOAD_BYTES:
        return Response({"code": "key_too_large", "detail": "Javob kaliti fayli 2 MB dan oshmasligi kerak."}, status=400)
    json_payload = request.data.get("manifest") if isinstance(request.data.get("manifest"), dict) else None
    if isinstance(request.data.get("manifest"), str):
        try:
            json_payload = json.loads(request.data["manifest"])
        except json.JSONDecodeError:
            return Response({"code": "invalid_json", "detail": "Manifest JSON formati noto'g'ri."}, status=400)
    try:
        preview = preview_universal_rash_import(
            request.user,
            file_bytes=upload.read() if upload else None,
            filename=upload.name if upload else str(request.data.get("filename") or ""),
            pasted_text=str(request.data.get("text") or ""),
            json_payload=json_payload,
            answer_key_bytes=key_upload.read() if key_upload else None,
            answer_key_filename=key_upload.name if key_upload else "",
            identifier=str(request.data.get("identifier") or ""),
            title=str(request.data.get("title") or ""),
            mode=str(request.data.get("mode") or "practice").strip().lower(),
            processing_mode=str(request.data.get("processing_mode") or "auto").strip().lower(),
            allow_reserved_premium=bool(request.user.is_superuser and request.data.get("allow_reserved_premium")),
        )
    except UniversalImportError as exc:
        return Response({"code": exc.code, "detail": str(exc), **exc.extra}, status=400)
    return Response(preview)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_import_commit_view(request):
    manifest = request.data.get("manifest")
    if not isinstance(manifest, dict):
        return Response({"code": "manifest_required", "detail": "Manifest obyekti talab qilinadi."}, status=400)
    try:
        out = commit_universal_rash_import(
            request.user,
            manifest,
            mode=str(request.data.get("mode") or manifest.get("mode") or "practice").strip().lower(),
            dry_run=bool(request.data.get("dry_run", False)),
            filename=str(request.data.get("filename") or "manifest.json"),
            source_format=str(request.data.get("source_format") or "json"),
            allow_reserved_premium=bool(request.user.is_superuser and request.data.get("allow_reserved_premium")),
            supersede_unreleased=bool(request.data.get("supersede_unreleased", False)),
        )
    except UniversalImportError as exc:
        return Response({"code": exc.code, "detail": str(exc), **exc.extra}, status=400)
    return Response(out, status=200 if out.get("dry_run") or out.get("reused") else 201)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_import_history_view(request):
    qs = RashImportRecord.objects.select_related("actor", "package", "package__test")
    if not _require_superuser(request.user):
        qs = qs.filter(actor=request.user)
    rows = [
        {
            "id": r.pk,
            "actor_email": r.actor.email,
            "source_format": r.source_format,
            "filename": r.filename,
            "source_digest": r.source_digest,
            "manifest_digest": r.manifest_digest,
            "mode": r.mode,
            "dry_run": r.dry_run,
            "status": r.status,
            "package_id": r.package_id,
            "test_id": r.package.test_id if r.package_id else None,
            "summary": r.summary,
            "issues": r.issues,
            "created_at": r.created_at.isoformat(),
            "rolled_back_at": r.rolled_back_at.isoformat() if r.rolled_back_at else None,
        }
        for r in qs[:50]
    ]
    return Response({"results": rows})


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_import_rollback_view(request, record_id: int):
    qs = RashImportRecord.objects.all()
    if not _require_superuser(request.user):
        qs = qs.filter(actor=request.user)
    record = get_object_or_404(qs, pk=record_id)
    try:
        out = rollback_universal_rash_import(record.pk, request.user, reason=str(request.data.get("reason") or ""))
    except UniversalImportError as exc:
        return Response({"code": exc.code, "detail": str(exc)}, status=409)
    return Response(out)


# ---------------------------------------------------------------------------
# Calibration Administration (§9) & Scoring Policy (§8)
# ---------------------------------------------------------------------------


def _serialize_calibration(cal: RashCalibration) -> dict[str, Any]:
    return {
        "id": cal.pk,
        "package_id": cal.package_id,
        "subject": cal.subject,
        "model_type": cal.model_type,
        "status": cal.status,
        "version": cal.version,
        "dataset_digest": cal.dataset_digest,
        "reference": cal.reference,
        "mean": str(cal.mean),
        "standard_deviation": str(cal.standard_deviation),
        "eligible_count": cal.eligible_count,
        "result_revisions_count": getattr(cal, "revisions_count", None),
        "synthetic": cal.synthetic,
        "difficulties": cal.difficulties,
        "diagnostics": cal.diagnostics,
        "warnings_count": len((cal.diagnostics or {}).get("warnings") or []),
        "is_approved": cal.approved_at is not None and cal.status == RashCalibration.Status.APPROVED,
        "approved_at": cal.approved_at.isoformat() if cal.approved_at else None,
        "approved_by": cal.approved_by.email if cal.approved_by_id else None,
        "rejected_at": cal.rejected_at.isoformat() if cal.rejected_at else None,
        "rejected_by": cal.rejected_by.email if cal.rejected_by_id else None,
        "rejection_reason": cal.rejection_reason,
        "superseded_at": cal.superseded_at.isoformat() if cal.superseded_at else None,
        "superseded_by": cal.superseded_by.email if cal.superseded_by_id else None,
        "created_at": cal.created_at.isoformat(),
        "scale_kind": "synthetic_fixture" if cal.synthetic else "grandec_mock_calibration",
        "official_national_equivalence": False,
    }


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def panel_rash_package_calibrations_view(request, package_id: int):
    if not _require_superuser(request.user):
        return Response(status=403)
    packages = RashExamPackage.objects.select_related("test")
    if request.method == "PATCH":
        packages = packages.select_for_update(of=("self",))
    package = get_object_or_404(packages, pk=package_id)

    if request.method == "PATCH":
        # Update configurable/versioned scoring policy or record rubric approval
        updates: list[str] = []
        if "scoring_policy" in request.data:
            if not isinstance(request.data["scoring_policy"], dict):
                return Response({"code": "invalid_scoring_policy", "detail": "scoring_policy must be an object."}, status=400)
            prior_model = resolve_scoring_policy(package)["model_type"]
            package.scoring_policy = request.data["scoring_policy"]
            try:
                new_model = resolve_scoring_policy(package)["model_type"]
            except ValueError as exc:
                return Response({"code": "invalid_scoring_policy", "detail": str(exc)}, status=400)
            if new_model != prior_model and (package.published_at or package.test.attempts.filter(is_preview=False).exists()):
                return Response({"code": "rash_studio_new_version_required"}, status=409)
            updates.append("scoring_policy")
        if request.data.get("approve_rubric") is True:
            ref = str(request.data.get("rubric_approval_reference") or "").strip()
            if not request.user.is_superuser or len(ref) < 12:
                return Response({"code": "rubric_approval_requires_superuser_ref"}, status=400)
            package.rubric_approved_at = timezone.now()
            package.rubric_approved_by = request.user
            package.rubric_approval_reference = ref[:500]
            updates.extend(["rubric_approved_at", "rubric_approved_by", "rubric_approval_reference"])
            AdministrativeAuditEvent.objects.create(
                actor_id=request.user.pk,
                subject_id=package.pk,
                action="rash.rubric_approved",
                reason=ref[:500],
                details={"identifier": package.identifier, "revision": package.revision},
            )
        if updates:
            package.save(update_fields=list(dict.fromkeys(updates)))

    calibrations = (
        package.calibrations.annotate(revisions_count=Count("result_revisions"))
        .select_related("approved_by", "rejected_by", "superseded_by")
        .order_by("-created_at", "-pk")
    )
    policy = resolve_scoring_policy(package)
    active = calibrations.filter(approved_at__isnull=False, synthetic=False, model_type=policy["model_type"]).exclude(
        status__in=(RashCalibration.Status.REJECTED, RashCalibration.Status.SUPERSEDED),
    ).first()
    if is_english_assessment(package.test):
        exclusion_stats = {"eligible": 0, "english_excluded": True}
    else:
        _, exclusion_stats = build_eligible_cohort(package.pk)
    return Response({
        "package_id": package.pk,
        "subject": package.subject,
        "profile_key": package.profile_key,
        "identifier": package.identifier,
        "mode": package.mode,
        "revision": package.revision,
        "is_ready": package.is_ready,
        "is_released": package.is_released,
        "eligible_learners_count": exclusion_stats["eligible"],
        "cohort_exclusion_stats": exclusion_stats,
        "readiness_status": "approved" if active else ("ready_for_approval" if calibrations.filter(synthetic=False).exists() else "calibration_pending"),
        "active_calibration_id": active.pk if active else None,
        "scoring_policy": scoring_policy_snapshot(package),
        "rubric_approved": package.rubric_approved_at is not None,
        "rubric_approval_reference": package.rubric_approval_reference,
        "calibrations": [_serialize_calibration(c) for c in calibrations],
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_export_cohort_view(request, package_id: int):
    """Privacy-preserving deduplicated pseudonymized response export for calibration."""
    if not _require_superuser(request.user):
        return Response(status=403)
    package = get_object_or_404(RashExamPackage.objects.select_related("test"), pk=package_id)
    if is_english_assessment(package.test):
        return Response({"code": "english_excluded", "detail": "English assessments are excluded from Rasch calibration."}, status=400)
    key = secrets.token_bytes(32)
    observations, exclusion_stats = build_eligible_cohort(package.pk, hmac_secret=key)
    expected_labels = [question_rash_label(q) for q in objective_questions(package)]

    return Response({
        "package_id": package.pk,
        "subject": package.subject,
        "identifier": package.identifier,
        "manifest_sha256": package.manifest_digest,
        "eligible_count": len(observations),
        "field_count": len(expected_labels),
        "cohort_exclusion_stats": exclusion_stats,
        "privacy_notice": "Pseudonymized with an ephemeral HMAC key; contains no learner PII.",
        "observations": observations,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_import_calibration_view(request, package_id: int):
    """Import and validate a calibration JSON dataset (item difficulties + reference mean/SD + observations)."""
    if not _require_superuser(request.user):
        return Response(status=403)
    package = get_object_or_404(RashExamPackage.objects.select_related("test"), pk=package_id)
    if is_english_assessment(package.test):
        return Response({"code": "english_excluded", "detail": "English assessments cannot store Rasch calibrations."}, status=400)
    data = request.data
    if not isinstance(data, dict):
        return Response({"code": "invalid_payload"}, status=400)

    try:
        if data.get("manifest_sha256") != package.manifest_digest:
            raise ValueError("Calibration manifest_sha256 must match the exact package manifest.")
        version = str(data.get("version") or "").strip()
        reference = str(data.get("reference") or "").strip()
        synthetic = data.get("synthetic")
        if not version or len(version) > 45 or not 12 <= len(reference) <= 500 or type(synthetic) is not bool:
            raise ValueError("Version, reference details (12–500 chars), and explicit synthetic boolean are required.")
        mean = calibration_number(data.get("mean"), minimum=-40, maximum=40)
        sd = calibration_number(data.get("standard_deviation"), minimum=Decimal("0.0000000001"), maximum=80)
        parameters = parse_calibration_parameters(data, package)
        raw_digest = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        payload = {
            **parameters,
            "version": version,
            "status": RashCalibration.Status.DRAFT,
            "dataset_digest": raw_digest,
            "reference": reference,
            "mean": mean,
            "standard_deviation": sd,
            "synthetic": synthetic,
        }
        calibration = store_calibration(package.pk, payload)
    except ValueError as exc:
        return Response({"code": "invalid_calibration", "detail": str(exc)}, status=400)

    return Response(_serialize_calibration(calibration), status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def panel_rash_calibration_detail_view(request, calibration_id: int):
    if not _require_superuser(request.user):
        return Response(status=403)
    cal = get_object_or_404(
        RashCalibration.objects.annotate(revisions_count=Count("result_revisions")).select_related(
            "package", "approved_by", "rejected_by", "superseded_by"
        ),
        pk=calibration_id,
    )
    audit_events = [
        {
            "id": ev.pk,
            "actor_id": ev.actor_id,
            "action": ev.action,
            "reason": ev.reason,
            "details": ev.details,
            "created_at": ev.created_at.isoformat() if ev.created_at else None,
        }
        for ev in AdministrativeAuditEvent.objects.filter(
            subject_id=cal.pk, action__startswith="rash."
        ).order_by("-created_at", "-pk")[:50]
    ]
    return Response({
        **_serialize_calibration(cal),
        "package_identifier": cal.package.identifier,
        "package_revision": cal.package.revision,
        "manifest_digest": cal.package.manifest_digest,
        "audit_events": audit_events,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def panel_rash_calibration_impact_view(request, calibration_id: int):
    if not _require_superuser(request.user):
        return Response(status=403)
    cal = get_object_or_404(RashCalibration, pk=calibration_id)
    try:
        impact = preview_calibration_impact(calibration_id)
    except ValueError as exc:
        return Response({"code": "impact_preview_denied", "detail": str(exc)}, status=400)
    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk,
        subject_id=cal.pk,
        action="rash.calibration_impact_previewed",
        reason="Calibration impact preview inspected",
        details={
            "package_id": cal.package_id,
            "calibration_id": cal.pk,
            "impact_digest": impact["impact_digest"],
            "eligible_results": impact["eligible_results"],
            "changed_count": impact["changed_count"],
        },
    )
    return Response(impact)


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_calibration_approve_view(request, calibration_id: int):
    if not (request.user.is_active and request.user.is_superuser):
        return Response({"code": "superuser_required", "detail": "Faqat faol superuser kalibratsiyani tasdiqlay oladi."}, status=403)
    reason = str(request.data.get("reason") or "")
    try:
        cal = approve_calibration(calibration_id, request.user, reason)
    except RashCalibration.DoesNotExist:
        return Response(status=404)
    except ValueError as exc:
        return Response({"code": "calibration_approval_denied", "detail": str(exc)}, status=400)
    return Response(_serialize_calibration(cal))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_calibration_reject_view(request, calibration_id: int):
    if not (request.user.is_active and request.user.is_superuser):
        return Response({"code": "superuser_required", "detail": "Faqat faol superuser kalibratsiyani rad eta oladi."}, status=403)
    reason = str(request.data.get("reason") or "")
    try:
        cal = reject_calibration(calibration_id, request.user, reason)
    except RashCalibration.DoesNotExist:
        return Response(status=404)
    except ValueError as exc:
        return Response({"code": "calibration_reject_denied", "detail": str(exc)}, status=400)
    return Response(_serialize_calibration(cal))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_calibration_supersede_view(request, calibration_id: int):
    if not (request.user.is_active and request.user.is_superuser):
        return Response({"code": "superuser_required", "detail": "Faqat faol superuser kalibratsiyani almashtira oladi."}, status=403)
    reason = str(request.data.get("reason") or "")
    try:
        cal = supersede_calibration(calibration_id, request.user, reason)
    except RashCalibration.DoesNotExist:
        return Response(status=404)
    except ValueError as exc:
        return Response({"code": "calibration_supersede_denied", "detail": str(exc)}, status=400)
    return Response(_serialize_calibration(cal))


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_recalculate_view(request, package_id: int):
    if not (request.user.is_active and request.user.is_superuser):
        return Response({"code": "superuser_required"}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    cal_id = data.get("calibration_id")
    dry_run = bool(data.get("dry_run", True))
    reason = str(data.get("reason") or "")
    pkg = get_object_or_404(RashExamPackage.objects.select_related("test"), pk=package_id)

    precomputed = None
    if not dry_run:
        cal_qs = RashCalibration.objects.filter(
            package=pkg, approved_at__isnull=False, synthetic=False,
        ).exclude(status__in=(RashCalibration.Status.REJECTED, RashCalibration.Status.SUPERSEDED))
        target_cal = cal_qs.filter(pk=cal_id).first() if cal_id is not None else cal_qs.order_by("-approved_at", "-pk").first()
        if target_cal is not None:
            preview_event = AdministrativeAuditEvent.objects.filter(
                actor_id=request.user.pk,
                subject_id=target_cal.pk,
                action="rash.calibration_impact_previewed",
            ).order_by("-created_at", "-pk").first()
            if preview_event is None:
                return Response(
                    {
                        "code": "impact_preview_required",
                        "detail": "Run calibration impact preview before applying recalculation.",
                    },
                    status=409,
                )
            try:
                precomputed = preview_calibration_impact(target_cal.pk)
            except ValueError as exc:
                return Response({"code": "recalculation_failed", "detail": str(exc)}, status=400)
            supplied_digest = str(data.get("impact_digest") or "").strip()
            recorded_digest = (preview_event.details or {}).get("impact_digest")
            if (supplied_digest and supplied_digest != precomputed["impact_digest"]) or (
                recorded_digest != precomputed["impact_digest"]
            ):
                return Response(
                    {
                        "code": "stale_impact_preview",
                        "detail": "Cohort or scores changed since impact preview; run impact preview again.",
                        "expected_impact_digest": precomputed["impact_digest"],
                    },
                    status=409,
                )

    try:
        report = recalculate_package_results(
            package_id,
            request.user,
            reason=reason,
            calibration_id=cal_id,
            dry_run=dry_run,
            precomputed_impact=precomputed,
        )
    except RashExamPackage.DoesNotExist:
        return Response(status=404)
    except ValueError as exc:
        return Response({"code": "recalculation_failed", "detail": str(exc)}, status=400)

    if dry_run and report.get("calibration_id"):
        AdministrativeAuditEvent.objects.create(
            actor_id=request.user.pk,
            subject_id=report["calibration_id"],
            action="rash.calibration_impact_previewed",
            reason="Calibration impact dry-run previewed",
            details={
                "package_id": package_id,
                "calibration_id": report["calibration_id"],
                "impact_digest": report.get("impact_digest"),
                "eligible_results": report.get("eligible_results"),
                "changed_count": report.get("changed_count"),
            },
        )
    return Response(report)


# ---------------------------------------------------------------------------
# Release Readiness Dashboard (§19)
# ---------------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def panel_rash_readiness_view(request):
    """Admin Release Readiness Dashboard separating engineering readiness from content readiness."""
    if not _require_superuser(request.user):
        return Response(status=403)

    subject_filter = str(request.query_params.get("subject") or "").strip().lower()
    qs = RashExamPackage.objects.filter(superseded_at__isnull=True)
    if subject_filter and subject_filter in SUBJECT_RASCH_SPECS:
        qs = qs.filter(subject=subject_filter)

    packages = (
        qs.select_related("test", "rubric_approved_by")
        .prefetch_related("calibrations")
        .order_by("library_order", "pk")
    )
    package_rows = []
    for pkg in packages:
        cals = list(pkg.calibrations.all())
        approved_cal = next(
            (
                c
                for c in cals
                if c.approved_at is not None
                and not c.synthetic
                and c.status not in (RashCalibration.Status.REJECTED, RashCalibration.Status.SUPERSEDED)
            ),
            None,
        )
        package_rows.append({
            "package_id": pkg.pk,
            "test_id": pkg.test_id,
            "subject": pkg.subject,
            "profile_key": pkg.profile_key,
            "identifier": pkg.identifier,
            "title": pkg.test.title,
            "mode": pkg.mode,
            "source_origin": pkg.source_origin,
            "revision": pkg.revision,
            "test_status": pkg.test.status,
            "content_validation_passed": not bool(pkg.editorial_issues),
            "unresolved_editorial_issues": list(pkg.editorial_issues or []),
            "unresolved_issues_count": len(pkg.editorial_issues or []),
            "review_confirmed": pkg.review_confirmed,
            "distribution_confirmed": pkg.distribution_confirmed,
            "classroom_distribution_confirmed": pkg.classroom_distribution_confirmed,
            "is_released": pkg.is_released,
            "calibration_status": "approved" if approved_cal else ("pending_approval" if cals else "missing"),
            "approved_calibration_version": approved_cal.version if approved_cal else None,
            "rubric_status": "approved" if pkg.rubric_approved_at else "awaiting_official_verification",
            "rubric_approval_reference": pkg.rubric_approval_reference,
            "scoring_policy_version": resolve_scoring_policy(pkg)["policy_version"],
        })

    bound_groups = StudentGroup.objects.filter(
        status=StudentGroup.Status.ACTIVE, telegram_chat_id__lt=0, telegram_check_status="connected",
    ).count()
    outbox_counts = dict(
        OutboxMessage.objects.filter(
            event__in=(
                OutboxMessage.Event.RASH_RESULT,
                OutboxMessage.Event.RASH_REVIEW,
                OutboxMessage.Event.RASH_CERTIFICATE,
                OutboxMessage.Event.RASH_GROUP_SUMMARY,
            )
        )
        .values_list("status")
        .annotate(n=Count("pk"))
    )
    recent_imports = [
        {
            "id": r.pk,
            "filename": r.filename,
            "source_format": r.source_format,
            "mode": r.mode,
            "status": r.status,
            "dry_run": r.dry_run,
            "issues_count": len(r.issues or []),
            "created_at": r.created_at.isoformat(),
        }
        for r in RashImportRecord.objects.order_by("-created_at", "-pk")[:15]
    ]

    return Response({
        "engineering_readiness": {
            "status": "ready",
            "universal_rasch_subjects": sorted(SUBJECT_RASCH_SPECS.keys()),
            "english_rasch_excluded": True,
            "official_national_equivalence": False,
            "smart_builder_3_0": True,
            "universal_import_infrastructure": True,
            "revision_version_control": True,
            "essay_review_studio_2_0": True,
            "multi_reviewer_scoring": True,
            "calibration_governance_2_0": True,
            "mistake_notebook_and_retry": True,
            "live_classroom_6_states": True,
            "certificate_lifecycle_and_qr": True,
            "telegram_outbox_and_mini_app": True,
            "default_scoring_policy": DEFAULT_SCORING_POLICY,
        },
        "content_readiness": {
            "total_active_packages": len(package_rows),
            "released_packages": sum(1 for row in package_rows if row["is_released"]),
            "packages_with_unresolved_issues": sum(1 for row in package_rows if row["unresolved_issues_count"] > 0),
            "packages_with_approved_calibration": sum(1 for row in package_rows if row["calibration_status"] == "approved"),
            "packages_with_approved_rubric": sum(1 for row in package_rows if row["rubric_status"] == "approved"),
            "mock_certificates_enabled": bool(getattr(settings, "RASH_MOCK_CERTIFICATES_ENABLED", False)),
            "packages": package_rows,
        },
        "telegram_readiness": {
            "connected_groups": bound_groups,
            "rash_outbox_by_status": outbox_counts,
        },
        "import_history": recent_imports,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def panel_rash_register_package_view(request):
    """Register an existing non-English subject test as a RASH-governed exam package."""
    if not _require_superuser(request.user):
        return Response(status=403)
    data = request.data if isinstance(request.data, dict) else {}
    test_id = data.get("test_id")
    if not str(test_id or "").isdigit():
        return Response({"code": "test_id_required", "detail": "Valid test_id is required."}, status=400)
    test = get_object_or_404(Test.objects.select_for_update(), pk=int(test_id))
    if is_english_assessment(test):
        return Response(
            {
                "code": "english_excluded",
                "detail": "English (IELTS/CEFR Multilevel) tests are permanently excluded from Rasch conversion.",
            },
            status=400,
        )
    subj = (test.subject or "").strip().lower()
    spec = spec_for_subject(subj)
    if spec is None:
        return Response(
            {"code": "unsupported_subject", "detail": f"Subject '{subj}' does not use a Rasch calibration package."},
            status=400,
        )
    studio_subject = subj != "uzbek"
    confirmed = data.get("confirm_review") is True and data.get("confirm_distribution") is True
    existing = RashExamPackage.objects.select_for_update().filter(test=test, superseded_at__isnull=True).first()
    if existing:
        if studio_subject and confirmed and existing.source_origin == RashExamPackage.SourceOrigin.STUDIO_PACKAGE and not existing.published_at:
            digest = studio_svc.studio_package_digest(test, studio_svc.load_blocks(test))
            if digest != existing.manifest_digest and existing.calibrations.exists():
                return Response({"code": "rash_studio_calibration_revision_required"}, status=409)
            existing.review_confirmed = existing.distribution_confirmed = existing.classroom_distribution_confirmed = True
            existing.manifest_digest = digest
            existing.save(update_fields=["review_confirmed", "distribution_confirmed", "classroom_distribution_confirmed", "manifest_digest"])
            AdministrativeAuditEvent.objects.create(
                actor_id=request.user.pk, subject_id=existing.pk, action="rash.studio_review_confirmed",
                reason="Confirmed the saved Studio assessment and its distribution",
                details={"test_id": test.pk, "content_sha256": digest},
            )
        return Response(
            {
                "created": False,
                "package_id": existing.pk,
                "identifier": existing.identifier,
                "subject": existing.subject,
                "profile_key": existing.profile_key,
                "mode": existing.mode,
            },
            status=200,
        )
    if studio_subject and test.attempts.filter(is_preview=False).exists():
        return Response({"code": "rash_studio_new_version_required"}, status=409)

    obj_qs = list(
        test.questions.exclude(
            question_type__in=(Question.QuestionType.WRITTEN, Question.QuestionType.SPEAKING_PROMPT)
        ).order_by("position", "pk")
    )
    if len(obj_qs) < 2:
        return Response(
            {"code": "insufficient_objective_questions", "detail": "At least 2 objective questions are required."},
            status=400,
        )

    if test.assessment_category == Test.AssessmentCategory.ATTESTATION:
        raw_mode = str(data.get("mode") or RashExamPackage.Mode.PRACTICE).strip().lower()
        if raw_mode == RashExamPackage.Mode.FULL:
            return Response(
                {
                    "code": "attestation_practice_only",
                    "detail": "Attestatsiya imtihonlari faqat mustaqil sozlanadigan 'practice' Rasch rejimida qo'llaniladi.",
                },
                status=400,
            )
        mode = RashExamPackage.Mode.PRACTICE
        profile_key = str(data.get("profile_key") or "attestation_general").strip()[:48]
    else:
        mode = str(data.get("mode") or RashExamPackage.Mode.FULL).strip().lower()
        if mode not in (RashExamPackage.Mode.PRACTICE, RashExamPackage.Mode.FULL):
            mode = RashExamPackage.Mode.FULL
        profile_key = str(data.get("profile_key") or spec.profile_key).strip()[:48]
    identifier = str(data.get("identifier") or f"{subj}-test-{test.pk}").strip().lower()[:64]
    confirm_review = confirmed if studio_subject else bool(data.get("confirm_review", True))

    digest = hashlib.sha256(
        json.dumps(
            {
                "test_id": test.pk,
                "subject": subj,
                "mode": mode,
                "question_ids": [q.pk for q in obj_qs],
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    manifest_digest = studio_svc.studio_package_digest(test, studio_svc.load_blocks(test)) if studio_subject else digest

    pkg = RashExamPackage.objects.create(
        identifier=identifier,
        test=test,
        subject=subj,
        profile_key=profile_key,
        mode=mode,
        source_origin=RashExamPackage.SourceOrigin.STUDIO_PACKAGE,
        revision="1.0",
        source_digest=digest,
        manifest_digest=manifest_digest,
        review_confirmed=confirm_review,
        distribution_confirmed=confirmed if studio_subject else True,
        classroom_distribution_confirmed=confirmed if studio_subject else True,
        essay_topic=None,
    )
    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk,
        subject_id=pkg.pk,
        action="rash.package_registered",
        reason=str(data.get("reason") or f"Registered {subj} test #{test.pk} for 1PL Rasch governance")[:500],
        details={"test_id": test.pk, "subject": subj, "profile_key": profile_key, "mode": mode,
                 "review_confirmed": confirm_review, "content_sha256": manifest_digest},
    )
    return Response(
        {
            "created": True,
            "package_id": pkg.pk,
            "identifier": pkg.identifier,
            "subject": pkg.subject,
            "profile_key": pkg.profile_key,
            "mode": pkg.mode,
            "objective_count": len(obj_qs),
        },
        status=201,
    )


# ---------------------------------------------------------------------------
# Authorized Teacher & Admin RASH Certificate Center endpoints (§14)
# ---------------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def rash_certificates_list_view(request):
    """List GRANDEC mock certificates scoped to student (own), teacher (assigned attempts), or admin (all)."""
    user = request.user
    qs = (
        Certificate.objects.filter(rash_revision__isnull=False)
        .select_related(
            "student", "test", "result", "result__attempt", "rash_revision", "rash_revision__calibration",
        )
        .prefetch_related("result__rash_revisions__calibration")
        .order_by("-issued_at", "-pk")
    )

    if _require_superuser(user):
        pass
    elif getattr(user, "role", "") == "teacher":
        qs = qs.filter(Q(result__attempt__isnull=False) & assigned_teacher_q(user, "result__attempt__"))
    else:
        qs = qs.filter(student=user)

    rows = []
    for cert in qs[:100]:
        revs = list(cert.result.rash_revisions.all())
        latest = revs[0] if revs else None
        qualifies = bool(
            latest
            and latest.state == "final"
            and latest.level
            and latest.calibration_id
            and latest.calibration.approved_at
            and not latest.calibration.synthetic
        )
        current = bool(
            cert.status == Certificate.Status.GENERATED
            and not cert.result.certificate_withheld
            and qualifies
            and latest.pk == cert.rash_revision_id
            and cert.result.attempt_id is not None
            and not cert.result.attempt.voided_at
        )
        rows.append({
            "id": cert.pk,
            "certificate_number": cert.certificate_number,
            "kind": "grandec_mock",
            "is_government_certificate": False,
            "student_id": cert.student_id,
            "student_name": cert.student.get_full_name() or cert.student.email,
            "test_id": cert.test_id,
            "test_title": cert.test.title,
            "result_id": cert.result_id,
            "score": str(cert.rash_revision.score) if cert.rash_revision.score is not None else None,
            "level": cert.rash_revision.level,
            "status": cert.status if current else ("revoked" if cert.status == Certificate.Status.REVOKED else "superseded"),
            "is_current": current,
            "issued_at": cert.issued_at.isoformat() if cert.issued_at else None,
            "download_url": f"/api/certificates/{cert.pk}/download/" if current else None,
            "verify_url": f"/verify/{cert.certificate_number}",
        })
    return Response({"results": rows, "mock_certificates_enabled": bool(getattr(settings, "RASH_MOCK_CERTIFICATES_ENABLED", False))})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_certificate_revoke_view(request, number: str):
    if not (request.user.is_active and request.user.is_superuser):
        return Response({"code": "superuser_required"}, status=403)
    try:
        cert = revoke_rash_certificate(number, request.user, str(request.data.get("reason") or ""))
    except ValueError as exc:
        return Response({"code": "revoke_failed", "detail": str(exc)}, status=400)
    return Response({"certificate_number": cert.certificate_number, "status": cert.status})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_certificate_reinstate_view(request, number: str):
    if not (request.user.is_active and request.user.is_superuser):
        return Response({"code": "superuser_required"}, status=403)
    try:
        cert = reinstate_rash_certificate(number, request.user, str(request.data.get("reason") or ""))
    except ValueError as exc:
        return Response({"code": "reinstate_failed", "detail": str(exc)}, status=400)
    return Response({"certificate_number": cert.certificate_number, "status": cert.status})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def panel_rash_certificate_regenerate_view(request, result_id: int):
    if not (request.user.is_active and request.user.is_superuser):
        return Response({"code": "superuser_required"}, status=403)
    result = get_object_or_404(Result.objects.select_related("test", "student", "course"), pk=result_id)
    cert, created = generate_rash_certificate(result)
    if cert is None:
        return Response({"code": "certificate_not_eligible"}, status=409)
    return Response({
        "certificate_number": cert.certificate_number,
        "status": cert.status,
        "regenerated": created,
        "download_url": f"/api/certificates/{cert.pk}/download/",
    })


# ---------------------------------------------------------------------------
# Advanced Teacher Workspace unified RASH overview (§12)
# ---------------------------------------------------------------------------


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_teacher_workspace_view(request):
    """Unified teacher dashboard summary for RASH exams, assignments, live attempts, essays, claims, and certificates."""
    from apps.courses.models import Homework
    from apps.essays.models import EssaySubmission
    from apps.tests.models import ExamWrittenBridge, RashExternalEssayScore

    from apps.tests.rash_architecture import ENGLISH_EXAM_TYPES, RASCH_ELIGIBLE_SUBJECTS, assessment_subject_filter

    user = request.user
    is_admin = _require_superuser(user)
    req_subject = str(request.query_params.get("subject") or "").strip().lower()
    if req_subject and req_subject in RASCH_ELIGIBLE_SUBJECTS:
        test_filter = assessment_subject_filter(req_subject)
        hw_filter = assessment_subject_filter(req_subject, prefix="test__")
    else:
        test_filter = Q(subject__in=RASCH_ELIGIBLE_SUBJECTS) & ~Q(exam_type__in=ENGLISH_EXAM_TYPES)
        hw_filter = Q(test__subject__in=RASCH_ELIGIBLE_SUBJECTS) & ~Q(test__exam_type__in=ENGLISH_EXAM_TYPES)

    my_exams_qs = Test.objects.filter(test_filter).annotate(
        annotated_questions_count=Count("questions", distinct=True),
    )
    if not is_admin:
        my_exams_qs = my_exams_qs.filter(created_by=user)
    my_exams = [
        {
            "id": t.pk,
            "subject": t.subject,
            "title": t.title,
            "status": t.status,
            "mode": getattr(getattr(t, "rash_package", None), "mode", None),
            "revision": getattr(getattr(t, "rash_package", None), "revision", None),
            "questions_count": t.annotated_questions_count,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        }
        for t in my_exams_qs.select_related("rash_package").order_by("-updated_at")[:50]
    ]

    hw_qs = Homework.objects.filter(hw_filter).exclude(status=Homework.Status.CANCELLED).select_related("test", "group")
    if not is_admin:
        hw_qs = hw_qs.filter(Q(group__teacher=user) | Q(group__isnull=True, created_by=user))
    assigned_exams = [
        {
            "assignment_id": hw.pk,
            "test_id": hw.test_id,
            "title": hw.test.title if hw.test_id else hw.title,
            "group_id": hw.group_id,
            "group_name": hw.group.name if hw.group_id else "",
            "due_date": hw.due_date.isoformat() if hw.due_date else None,
            "live_url": f"/api/v1/school/teacher/homeworks/{hw.pk}/live/",
            "report_url": f"/api/v1/teacher/studio/tests/{hw.test_id}/report/?group={hw.group_id}" if hw.test_id and hw.group_id else None,
        }
        for hw in hw_qs.order_by("-created_at")[:50]
    ]

    groups_qs = StudentGroup.objects.filter(status=StudentGroup.Status.ACTIVE).annotate(
        active_student_count=Count("students", filter=Q(students__is_active=True), distinct=True),
    )
    if not is_admin:
        groups_qs = groups_qs.filter(teacher=user)
    my_groups = [
        {
            "id": g.pk,
            "name": g.name,
            "subject": g.subject,
            "student_count": g.active_student_count,
            "telegram_connected": bool(g.telegram_chat_id and g.telegram_chat_id < 0 and g.telegram_check_status == "connected"),
        }
        for g in groups_qs.order_by("name")[:50]
    ]

    att_qs = TestAttempt.objects.filter(test__rash_package__isnull=False, is_preview=False, voided_at__isnull=True)
    if not is_admin:
        att_qs = att_qs.filter(assigned_teacher_q(user))
    active_attempts_count = att_qs.filter(status=TestAttempt.Status.IN_PROGRESS).count()
    completed_attempts_count = att_qs.filter(
        status__in=(TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT, TestAttempt.Status.PENDING_GRADING)
    ).count()

    pending_online_qs = ExamWrittenBridge.objects.filter(
        attempt__in=att_qs,
        essay_submission__status=EssaySubmission.Status.PENDING_TEACHER,
    ).select_related("attempt__student", "attempt__test", "essay_submission")
    pending_online_essays = [
        {
            "submission_id": b.essay_submission_id,
            "attempt_id": b.attempt_id,
            "student_name": b.attempt.student.get_full_name() or b.attempt.student.email,
            "test_title": b.attempt.test.title,
            "word_count": b.essay_submission.word_count,
            "submitted_at": b.essay_submission.submitted_at.isoformat() if b.essay_submission.submitted_at else None,
            "review_url": f"/teacher/essays/{b.essay_submission_id}/review",
        }
        for b in pending_online_qs[:50]
    ]

    pending_ext_qs = RashExternalEssayScore.objects.filter(
        attempt__in=att_qs,
        status=RashExternalEssayScore.Status.PENDING,
    ).select_related("attempt__student", "attempt__test")
    pending_external_claims = [
        {
            "attempt_id": ext.attempt_id,
            "student_name": ext.attempt.student.get_full_name() or ext.attempt.student.email,
            "test_title": ext.attempt.test.title,
            "claim": str(ext.claim) if ext.claim is not None else None,
            "has_evidence": bool(ext.evidence_file),
            "revision": ext.revision,
            "updated_at": ext.updated_at.isoformat(),
        }
        for ext in pending_ext_qs[:50]
    ]

    cert_qs = Certificate.objects.filter(rash_revision__isnull=False)
    if not is_admin:
        cert_qs = cert_qs.filter(Q(result__attempt__isnull=False) & assigned_teacher_q(user, "result__attempt__"))

    return Response({
        "my_exams": my_exams,
        "assigned_exams": assigned_exams,
        "my_groups": my_groups,
        "counts": {
            "my_exams": len(my_exams),
            "assigned_exams": len(assigned_exams),
            "my_groups": len(my_groups),
            "active_attempts": active_attempts_count,
            "completed_attempts": completed_attempts_count,
            "pending_online_essays": len(pending_online_essays),
            "pending_external_claims": len(pending_external_claims),
            "certificates": cert_qs.count(),
        },
        "pending_online_essays": pending_online_essays,
        "pending_external_claims": pending_external_claims,
    })


# ---------------------------------------------------------------------------
# Smart RASH Builder 2.1: Validation Inspector & Question Bank (§4)
# ---------------------------------------------------------------------------


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_builder_inspect_view(request):
    """Run the structured Examination Validation Inspector on a builder manifest."""
    data = request.data if isinstance(request.data, dict) else {}
    manifest = data.get("manifest") if isinstance(data.get("manifest"), dict) else data
    mode = str(data.get("mode") or manifest.get("mode") or "practice").strip().lower()
    report = inspect_rash_manifest({**manifest, "mode": mode})
    return Response(report)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def rash_builder_question_bank_view(request):
    """Search teacher-authorized Uzbek RASH questions for insertion into Smart RASH Builder 2.1."""
    q_query = str(request.query_params.get("q") or "").strip()
    topic = str(request.query_params.get("topic") or "").strip().lower()
    kind = str(request.query_params.get("kind") or "").strip().lower()
    try:
        limit = min(50, max(1, int(request.query_params.get("limit") or 25)))
    except (TypeError, ValueError):
        limit = 25

    allowed_tests = studio_svc.teacher_tests(request.user).filter(subject="uzbek")
    qs = (
        Question.objects.filter(test__in=allowed_tests)
        .select_related("test", "reading_passage")
        .prefetch_related("choices")
        .order_by("-test__updated_at", "position", "pk")
    )
    if q_query:
        qs = qs.filter(Q(text__icontains=q_query) | Q(explanation__icontains=q_query) | Q(test__title__icontains=q_query))

    items: list[dict[str, Any]] = []
    for question in qs[:200]:
        cfg = question.config or {}
        q_topic = str(cfg.get("topic") or "").strip()
        if topic and q_topic.lower() != topic:
            continue
        choices_list = list(question.choices.all())
        if question.question_type == Question.QuestionType.TEXT_MATCH:
            q_kind = "short_answer"
        elif len(choices_list) == 6 or cfg.get("rash_kind") == "matching":
            q_kind = "matching"
        else:
            q_kind = "single_choice"
        if kind and q_kind != kind:
            continue

        correct_choice = next((c for c in choices_list if c.is_correct), None)
        letters = "ABCDEF"
        choice_labels = [
            {"label": letters[i] if i < len(letters) else str(i + 1), "text": c.text}
            for i, c in enumerate(choices_list[:6])
        ]
        correct_label = ""
        if correct_choice is not None:
            idx = choices_list.index(correct_choice)
            correct_label = letters[idx] if idx < len(letters) else ""
        accepted_answers = [
            part.strip()
            for part in (question.correct_text or "").split("|")
            if part.strip()
        ]
        items.append({
            "id": question.pk,
            "test_id": question.test_id,
            "test_title": question.test.title,
            "rash_label": str(cfg.get("rash_label") or question.position),
            "kind": q_kind,
            "topic": q_topic,
            "text": question.text,
            "choices": choice_labels,
            "correct_choice": correct_label,
            "correct_answers": accepted_answers,
            "explanation": question.explanation or "",
            "passage_title": question.reading_passage.title if question.reading_passage_id else "",
            "fragment": str(cfg.get("rash_fragment") or ""),
        })
        if len(items) >= limit:
            break

    return Response({"count": len(items), "results": items})


# ---------------------------------------------------------------------------
# Calibration Engine 2.0: 1PL Rasch JMLE Estimation from Cohort (§8)
# ---------------------------------------------------------------------------


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_estimate_calibration_view(request, package_id: int):
    """Estimate a draft 1PL Rasch JMLE calibration from a package's real cohort or supplied observations.

    Stores the result as an UNAPPROVED draft RashCalibration; superuser review
    and explicit approval remain mandatory before any student score is affected.
    """
    if not _require_superuser(request.user):
        return Response(status=403)
    package = get_object_or_404(RashExamPackage.objects.select_related("test"), pk=package_id)
    data = request.data if isinstance(request.data, dict) else {}

    if is_english_assessment(package.test):
        return Response({"code": "english_excluded", "detail": "English assessments are excluded from Rasch estimation."}, status=400)
    if resolve_scoring_policy(package)["model_type"] == MODEL_RASCH_PCM_1PL:
        return Response({"code": "pcm_requires_step_calibration", "detail": "Import calibrated PCM step thresholds for this profile."}, status=400)

    version = str(data.get("version") or f"jmle-{timezone.now().strftime('%Y%m%d-%H%M')}").strip()
    reference = str(
        data.get("reference")
        or f"GRANDEC 1PL JMLE cohort calibration for {package.identifier} r{package.revision}"
    ).strip()
    synthetic = bool(data.get("synthetic", False))

    if not version or len(version) > 45 or not 12 <= len(reference) <= 500:
        return Response(
            {"code": "invalid_calibration", "detail": "Version (<=45 chars) and reference (12–500 chars) are required."},
            status=400,
        )

    pkg_subject = (package.subject or package.test.subject or "uzbek").strip().lower()
    questions = list(objective_questions(package).order_by("position", "pk"))
    pc_items = detect_partial_credit_items(package, questions=questions)
    if pc_items:
        return Response(
            {
                "code": "partial_credit_requires_pcm",
                "detail": (
                    f"Partial-credit/multipart items ({', '.join(pc_items[:5])}) require explicit "
                    f"'{MODEL_RASCH_PCM_1PL}' calibration rather than dichotomous 1PL estimation."
                ),
                "partial_credit_items": pc_items,
            },
            status=400,
        )
    labels = [question_rash_label(q) for q in questions]
    expected_labels = set(labels)
    strict_49 = (package.profile_key or "") == "ms_uzbek" or (
        pkg_subject == "uzbek" and package.source_origin == RashExamPackage.SourceOrigin.MANIFEST
    )
    if strict_49 and len(expected_labels) != 49:
        return Response(
            {"code": "invalid_package_items", "detail": f"Expected 49 objective fields, found {len(expected_labels)}."},
            status=400,
        )
    if len(expected_labels) < 2:
        return Response(
            {"code": "invalid_package_items", "detail": f"At least 2 objective fields are required, found {len(expected_labels)}."},
            status=400,
        )

    supplied_obs = data.get("observations")
    rows: list[dict[str, bool]] = []
    exclusion_stats = None
    if isinstance(supplied_obs, list) and supplied_obs:
        for rec in supplied_obs:
            items = rec.get("items") if isinstance(rec, dict) and "items" in rec else rec
            if not isinstance(items, dict) or set(items) != expected_labels or any(type(v) is not bool for v in items.values()):
                return Response(
                    {"code": "invalid_observations", "detail": "Each observation must provide boolean outcomes for all package fields."},
                    status=400,
                )
            rows.append(items)
    else:
        cohort_rows, exclusion_stats = build_eligible_cohort(package.pk)
        rows = [r["items"] for r in cohort_rows]

    try:
        estimated = estimate_rasch_calibration(rows, labels, subject=pkg_subject)
        diagnostics = dict(estimated["diagnostics"])
        if exclusion_stats is not None:
            diagnostics["cohort_exclusion_stats"] = exclusion_stats
        digest = hashlib.sha256(
            json.dumps(
                {
                    "package_id": package.pk,
                    "subject": pkg_subject,
                    "manifest_sha256": package.manifest_digest,
                    "version": version,
                    "difficulties": estimated["difficulties"],
                    "eligible_count": estimated["eligible_count"],
                },
                sort_keys=True,
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()
        payload = {
            "version": version,
            "subject": pkg_subject,
            "model_type": MODEL_RASCH_1PL,
            "status": RashCalibration.Status.DRAFT,
            "dataset_digest": digest,
            "reference": reference,
            "mean": calibration_number(estimated["mean"], minimum=-40, maximum=40),
            "standard_deviation": calibration_number(
                estimated["standard_deviation"], minimum=Decimal("0.0000000001"), maximum=80
            ),
            "difficulties": estimated["difficulties"],
            "eligible_count": estimated["eligible_count"],
            "synthetic": synthetic,
            "diagnostics": diagnostics,
        }
        calibration = store_calibration(package.pk, payload)
    except ValueError as exc:
        return Response({"code": "estimation_failed", "detail": str(exc)}, status=400)

    out = _serialize_calibration(calibration)
    if exclusion_stats is not None:
        out["cohort_exclusion_stats"] = exclusion_stats
    return Response(out, status=201)


# ---------------------------------------------------------------------------
# Telegram Outbox Diagnostics & Safe Admin Retry (§15)
# ---------------------------------------------------------------------------


RASH_OUTBOX_EVENTS = (
    OutboxMessage.Event.RASH_RESULT,
    OutboxMessage.Event.RASH_REVIEW,
    OutboxMessage.Event.RASH_CERTIFICATE,
    OutboxMessage.Event.RASH_GROUP_SUMMARY,
)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def panel_rash_telegram_outbox_view(request):
    """Admin diagnostics for Telegram outbox delivery state, errors, and retry status."""
    from apps.notifications.outbox import outbox_enabled

    if not _require_superuser(request.user):
        return Response(status=403)
    status_filter = str(request.query_params.get("status") or "").strip().lower()
    event_filter = str(request.query_params.get("event") or "").strip().lower()
    scope = str(request.query_params.get("scope") or "rash").strip().lower()

    base = OutboxMessage.objects.all() if scope == "all" else OutboxMessage.objects.filter(event__in=RASH_OUTBOX_EVENTS)
    counts = dict(base.values_list("status").annotate(n=Count("pk")))
    counts_by_event = dict(base.values_list("event").annotate(n=Count("pk")))

    qs = base.select_related("recipient").order_by("-created_at", "-pk")
    if status_filter:
        qs = qs.filter(status=status_filter)
    if event_filter:
        qs = qs.filter(event=event_filter)

    rows = [
        {
            "id": m.pk,
            "event": m.event,
            "status": m.status,
            "recipient_id": m.recipient_id,
            "recipient_email": m.recipient.email if m.recipient_id else "",
            "dedup_key": m.dedup_key,
            "attempts": m.attempts,
            "max_attempts": m.max_attempts,
            "last_error": m.last_error,
            "external_id": m.external_id,
            "next_attempt_at": m.next_attempt_at.isoformat() if m.next_attempt_at else None,
            "sent_at": m.sent_at.isoformat() if m.sent_at else None,
            "created_at": m.created_at.isoformat() if m.created_at else None,
            "can_retry": m.status in (OutboxMessage.Status.DEAD, OutboxMessage.Status.SUPPRESSED, OutboxMessage.Status.PENDING),
        }
        for m in qs[:100]
    ]
    return Response({
        "outbox_enabled": outbox_enabled(),
        "scope": scope,
        "counts_by_status": counts,
        "counts_by_event": counts_by_event,
        "results": rows,
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_telegram_outbox_retry_view(request, msg_id: int):
    """Safely re-queue a failed/dead/suppressed Telegram outbox message for worker delivery."""
    if not _require_superuser(request.user):
        return Response(status=403)
    scope = str(request.query_params.get("scope") or request.data.get("scope") or "rash").strip().lower()
    if scope == "all":
        msg = get_object_or_404(OutboxMessage, pk=msg_id)
    else:
        msg = get_object_or_404(OutboxMessage, pk=msg_id, event__in=RASH_OUTBOX_EVENTS)
    if msg.status == OutboxMessage.Status.SENT:
        return Response({"code": "already_sent", "detail": "Xabar allaqachon yuborilgan."}, status=409)
    now = timezone.now()
    msg.status = OutboxMessage.Status.PENDING
    msg.attempts = 0
    msg.next_attempt_at = now
    msg.lease_owner = ""
    msg.lease_expires_at = None
    msg.last_error = ""
    msg.save(update_fields=["status", "attempts", "next_attempt_at", "lease_owner", "lease_expires_at", "last_error"])
    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk,
        subject_id=msg.pk,
        action="rash.telegram_outbox_retry",
        reason=str(request.data.get("reason") or "Manual admin retry")[:500],
        details={"event": msg.event, "dedup_key": msg.dedup_key, "scope": scope},
    )
    return Response({
        "id": msg.pk,
        "status": msg.status,
        "attempts": msg.attempts,
        "next_attempt_at": msg.next_attempt_at.isoformat(),
    })


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def panel_rash_telegram_outbox_retry_failed_view(request):
    """Safely re-queue all dead/suppressed outbox messages within scope for delivery."""
    if not _require_superuser(request.user):
        return Response(status=403)
    scope = str(request.query_params.get("scope") or request.data.get("scope") or "rash").strip().lower()
    qs = OutboxMessage.objects.filter(
        status__in=[OutboxMessage.Status.DEAD, OutboxMessage.Status.SUPPRESSED],
    )
    if scope != "all":
        qs = qs.filter(event__in=RASH_OUTBOX_EVENTS)
    now = timezone.now()
    with transaction.atomic():
        ids = list(qs.values_list("pk", flat=True))
        if ids:
            OutboxMessage.objects.filter(pk__in=ids).update(
                status=OutboxMessage.Status.PENDING,
                attempts=0,
                next_attempt_at=now,
                lease_owner="",
                lease_expires_at=None,
                last_error="",
            )
            AdministrativeAuditEvent.objects.create(
                actor_id=request.user.pk,
                subject_id=ids[0],
                action="rash.telegram_outbox_retry_failed",
                reason=str(request.data.get("reason") or "Bulk admin retry failed outbox messages")[:500],
                details={"requeued_count": len(ids), "scope": scope, "message_ids": ids[:50]},
            )
    return Response({"requeued_count": len(ids), "scope": scope})


