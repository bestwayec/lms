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
    rash_certificate_current,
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
from apps.tests.rash_calibration import (
    approve_calibration,
    calibration_number,
    item_diagnostics,
    objective_questions,
    store_calibration,
)
from apps.tests.rash_policy import DEFAULT_SCORING_POLICY, assigned_teacher_q, resolve_scoring_policy
from apps.tests.rash_results import preview_calibration_impact, recalculate_package_results
from apps.tests.rash_universal_import import (
    UniversalImportError,
    commit_universal_rash_import,
    export_rash_manifest,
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
        "version": cal.version,
        "dataset_digest": cal.dataset_digest,
        "reference": cal.reference,
        "mean": str(cal.mean),
        "standard_deviation": str(cal.standard_deviation),
        "eligible_count": cal.eligible_count,
        "synthetic": cal.synthetic,
        "difficulties": cal.difficulties,
        "diagnostics": cal.diagnostics,
        "warnings_count": len((cal.diagnostics or {}).get("warnings") or []),
        "is_approved": cal.approved_at is not None,
        "approved_at": cal.approved_at.isoformat() if cal.approved_at else None,
        "approved_by": cal.approved_by.email if cal.approved_by_id else None,
        "created_at": cal.created_at.isoformat(),
        "scale_kind": "synthetic_fixture" if cal.synthetic else "grandec_mock_calibration",
        "official_national_equivalence": False,
    }


@api_view(["GET", "PATCH"])
@permission_classes([IsAuthenticated])
def panel_rash_package_calibrations_view(request, package_id: int):
    if not _require_superuser(request.user):
        return Response(status=403)
    package = get_object_or_404(RashExamPackage.objects.select_related("test"), pk=package_id)

    if request.method == "PATCH":
        # Update configurable/versioned scoring policy or record rubric approval
        updates: list[str] = []
        if "scoring_policy" in request.data:
            if not isinstance(request.data["scoring_policy"], dict):
                return Response({"code": "invalid_scoring_policy", "detail": "scoring_policy must be an object."}, status=400)
            package.scoring_policy = request.data["scoring_policy"]
            try:
                resolve_scoring_policy(package)
            except ValueError as exc:
                return Response({"code": "invalid_scoring_policy", "detail": str(exc)}, status=400)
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

    calibrations = package.calibrations.select_related("approved_by").order_by("-created_at", "-pk")
    active = calibrations.filter(approved_at__isnull=False, synthetic=False).first()
    eligible_attempts = (
        TestAttempt.objects.filter(
            test_id=package.test_id, is_preview=False, voided_at__isnull=True,
            status__in=(TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT),
        )
        .values("student_id")
        .distinct()
        .count()
    )
    policy = resolve_scoring_policy(package)
    return Response({
        "package_id": package.pk,
        "identifier": package.identifier,
        "mode": package.mode,
        "revision": package.revision,
        "is_ready": package.is_ready,
        "is_released": package.is_released,
        "eligible_learners_count": eligible_attempts,
        "readiness_status": "approved" if active else ("ready_for_approval" if calibrations.filter(synthetic=False).exists() else "calibration_pending"),
        "active_calibration_id": active.pk if active else None,
        "scoring_policy": {
            **policy,
            "levels": [[str(m), lvl] for m, lvl in policy["levels"]],
        },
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
    key = secrets.token_bytes(32)
    questions = list(objective_questions(package))
    labels = {q.pk: q.config.get("rash_label") for q in questions}
    expected_labels = set(labels.values())

    attempts = TestAttempt.objects.filter(
        test_id=package.test_id,
        is_preview=False,
        voided_at__isnull=True,
        status__in=(TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT),
    ).order_by("student_id", "completed_at", "pk")

    seen_students: set[int] = set()
    selected_attempts = []
    for att in attempts:
        if att.student_id in seen_students:
            continue
        seen_students.add(att.student_id)
        selected_attempts.append(att)

    answers_by_attempt: dict[int, dict[int, bool | None]] = {}
    if selected_attempts:
        for aid, qid, ok in StudentAnswer.objects.filter(
            attempt_id__in=[a.pk for a in selected_attempts]
        ).values_list("attempt_id", "question_id", "is_correct"):
            answers_by_attempt.setdefault(aid, {})[qid] = ok

    observations = []
    for att in selected_attempts:
        answers = answers_by_attempt.get(att.pk, {})
        items = {label: answers.get(qid) is True for qid, label in labels.items() if label}
        if set(items) == expected_labels:
            alias = hmac.new(key, f"rash-cohort:{package.pk}:{att.student_id}".encode(), hashlib.sha256).hexdigest()
            observations.append({"alias": alias, "items": items})

    return Response({
        "package_id": package.pk,
        "identifier": package.identifier,
        "manifest_sha256": package.manifest_digest,
        "eligible_count": len(observations),
        "field_count": len(expected_labels),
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
        labels = {q.config["rash_label"] for q in objective_questions(package)}
        raw_diff = data.get("difficulties")
        if len(labels) != 49 or not isinstance(raw_diff, dict) or set(raw_diff) != labels:
            raise ValueError("Provide one item logit for each of the 49 objective fields.")
        difficulties = {label: str(calibration_number(v, minimum=-20, maximum=20)) for label, v in raw_diff.items()}
        records = data.get("observations")
        if not isinstance(records, list) or not 2 <= len(records) <= 10000:
            raise ValueError("Provide 2–10,000 pseudonymized observations.")
        rows, aliases = [], set()
        for rec in records:
            if not isinstance(rec, dict) or set(rec) != {"alias", "items"}:
                raise ValueError("Each observation requires alias and items.")
            alias, items = rec["alias"], rec["items"]
            if not isinstance(alias, str) or len(alias) != 64 or alias in aliases:
                raise ValueError("Each learner must have a unique 64-character opaque alias.")
            if not isinstance(items, dict) or set(items) != labels or any(type(v) is not bool for v in items.values()):
                raise ValueError("Each observation must include boolean outcomes for all 49 fields.")
            aliases.add(alias)
            rows.append(items)

        raw_digest = hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        payload = {
            "version": version,
            "dataset_digest": raw_digest,
            "reference": reference,
            "mean": mean,
            "standard_deviation": sd,
            "difficulties": difficulties,
            "eligible_count": len(rows),
            "synthetic": synthetic,
            "diagnostics": item_diagnostics(rows, difficulties),
        }
        calibration = store_calibration(package.pk, payload)
    except ValueError as exc:
        return Response({"code": "invalid_calibration", "detail": str(exc)}, status=400)

    return Response(_serialize_calibration(calibration), status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def panel_rash_calibration_impact_view(request, calibration_id: int):
    if not _require_superuser(request.user):
        return Response(status=403)
    get_object_or_404(RashCalibration, pk=calibration_id)
    return Response(preview_calibration_impact(calibration_id))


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
def panel_rash_recalculate_view(request, package_id: int):
    if not (request.user.is_active and request.user.is_superuser):
        return Response({"code": "superuser_required"}, status=403)
    try:
        report = recalculate_package_results(
            package_id,
            request.user,
            reason=str(request.data.get("reason") or ""),
            calibration_id=request.data.get("calibration_id"),
            dry_run=bool(request.data.get("dry_run", True)),
        )
    except RashExamPackage.DoesNotExist:
        return Response(status=404)
    except ValueError as exc:
        return Response({"code": "recalculation_failed", "detail": str(exc)}, status=400)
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

    packages = (
        RashExamPackage.objects.filter(superseded_at__isnull=True)
        .select_related("test", "rubric_approved_by")
        .prefetch_related("calibrations")
        .order_by("library_order", "pk")
    )
    package_rows = []
    for pkg in packages:
        cals = list(pkg.calibrations.all())
        approved_cal = next((c for c in cals if c.approved_at is not None and not c.synthetic), None)
        package_rows.append({
            "package_id": pkg.pk,
            "test_id": pkg.test_id,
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
            "uzbek_rash_only_enforced": True,
            "smart_builder_2_0": True,
            "universal_import_infrastructure": True,
            "revision_version_control": True,
            "essay_review_studio_2_0": True,
            "multi_reviewer_scoring": True,
            "calibration_admin_and_impact_preview": True,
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

    user = request.user
    is_admin = _require_superuser(user)

    my_exams_qs = Test.objects.filter(subject="uzbek").annotate(
        annotated_questions_count=Count("questions", distinct=True),
    )
    if not is_admin:
        my_exams_qs = my_exams_qs.filter(created_by=user)
    my_exams = [
        {
            "id": t.pk,
            "title": t.title,
            "status": t.status,
            "mode": getattr(getattr(t, "rash_package", None), "mode", None),
            "revision": getattr(getattr(t, "rash_package", None), "revision", None),
            "questions_count": t.annotated_questions_count,
            "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        }
        for t in my_exams_qs.select_related("rash_package").order_by("-updated_at")[:50]
    ]

    hw_qs = Homework.objects.filter(test__subject="uzbek").exclude(status=Homework.Status.CANCELLED).select_related("test", "group")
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
