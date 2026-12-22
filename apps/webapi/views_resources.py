"""Platform-wide resource management API (superadmin Resource Center).

Read endpoints require a platform admin. Every mutation also requires an
administrative reason. Permanent deletion additionally requires the exact
typed confirmation and the current password, is throttled, recomputes the
dependency plan with the row locked, and is audited.
"""

from __future__ import annotations

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from apps.accounts.access import is_platform_admin
from apps.accounts.models import User
from apps.panel import resource_center as rc

from .permissions import IsPanelAdmin
from .views_panel import PermanentDeletionThrottle, _admin_reason, _deletion_credentials


def _error(exc: rc.ResourceError) -> Response:
    return Response({"detail": str(exc), "code": exc.code}, status=exc.status)


def _reauthenticate(request):
    """Lock the acting admin and verify the current password inside the transaction."""
    actor = User.objects.select_for_update().filter(pk=request.user.pk).first()
    password = request.data.get("password")
    if actor is None or not is_platform_admin(actor) or not actor.check_password(password):
        raise rc.ResourceError("Confirm with your current password.", code="reauth_failed", status=403)
    return actor


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def resource_catalogue_view(request):
    return Response({"resources": rc.catalogue(request.user)})


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def resource_search_view(request):
    return Response({"results": rc.search_all(request.query_params.get("q", ""), request.user)})


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def resource_list_view(request, resource: str):
    try:
        spec = rc.get_spec(resource, request.user)
        if request.method == "GET":
            return Response(rc.list_resources(
                spec, search=request.query_params.get("q", ""), state=request.query_params.get("state", ""),
                page=_int(request.query_params.get("page"), 1), size=_int(request.query_params.get("page_size"), 25),
            ))
        reason = _admin_reason(request)
        with transaction.atomic():
            obj = rc.create(spec, request.user, request.data.get("fields") or {}, reason=reason)
        return Response(rc.serialize(spec, obj), status=201)
    except rc.ResourceError as exc:
        return _error(exc)


@api_view(["GET", "PATCH"])
@permission_classes([IsPanelAdmin])
def resource_detail_view(request, resource: str, pk: int):
    try:
        spec = rc.get_spec(resource, request.user)
        if request.method == "GET":
            obj = get_object_or_404(spec.model._default_manager.select_related(*spec.select_related), pk=pk)
            return Response({**rc.serialize(spec, obj), "audit": rc.audit_history(spec, obj)})
        reason = _admin_reason(request)
        with transaction.atomic():
            obj = rc.lock(spec, pk)
            rc.update_fields(spec, obj, request.user, request.data.get("fields") or {}, reason=reason)
        return Response(rc.serialize(spec, obj))
    except rc.ResourceError as exc:
        return _error(exc)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def resource_archive_view(request, resource: str, pk: int, action: str):
    if action not in ("archive", "restore"):
        return Response({"detail": "Not found."}, status=404)
    try:
        spec = rc.get_spec(resource, request.user)
        reason = _admin_reason(request)
        with transaction.atomic():
            obj = rc.lock(spec, pk)
            rc.set_archived(spec, obj, request.user, archived=(action == "archive"), reason=reason)
        return Response(rc.serialize(spec, obj))
    except rc.ResourceError as exc:
        return _error(exc)


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def resource_transfer_view(request, resource: str, pk: int):
    try:
        spec = rc.get_spec(resource, request.user)
        if request.method == "GET":
            obj = get_object_or_404(spec.manager, pk=pk)
            if not spec.owner_field:
                raise rc.ResourceError("This resource has no owner.", code="not_transferable")
            owners = rc.eligible_owners(spec, obj, (request.query_params.get("q") or "")[:100])[:25]
            return Response({"owners": [
                {"id": u.pk, "label": u.email or u.get_full_name(), "role": u.role} for u in owners
            ]})
        reason = _admin_reason(request)
        owner_id = request.data.get("owner_id")
        if type(owner_id) is not int or not 0 < owner_id < 2**63:
            raise rc.ResourceError("Choose the new owner.")
        with transaction.atomic():
            obj = rc.lock(spec, pk)
            rc.transfer(spec, obj, request.user, owner_id, reason=reason)
        return Response(rc.serialize(spec, obj))
    except rc.ResourceError as exc:
        return _error(exc)


def _optional_positive_int(raw):
    if raw in (None, ""):
        return None
    if isinstance(raw, bool):
        raise rc.ResourceError("Invalid identifier.")
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise rc.ResourceError("Invalid identifier.") from exc
    if not 0 < val < 2**63:
        raise rc.ResourceError("Invalid identifier.")
    return val


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def resource_delete_view(request, resource: str, pk: int):
    """GET: dependency review. POST {reason, confirmation, password, review_token?, dependency_mode?, reassign_to_id?}: permanent deletion."""
    try:
        spec = rc.get_spec(resource, request.user)
        if request.method == "GET":
            obj = get_object_or_404(spec.manager, pk=pk)
            mode = (request.query_params.get("dependency_mode") or "default").strip().lower()
            reassign_to_id = _optional_positive_int(request.query_params.get("reassign_to_id"))
            if mode == "cascade" and not request.user.is_superuser:
                raise rc.ResourceError("Platform superuser required.", status=403, code="superuser_required")
            select_records = request.user.is_superuser and (
                request.query_params.get("exam_records") == "1"
                or (mode == "cascade" and spec.key in rc.ASSESSMENT_RESOURCES)
            )
            _collector, plan = rc.build_deletion_plan(
                spec,
                obj,
                exam_records=select_records,
                assignments=request.query_params.get("remove_assignments") == "1",
                dependency_mode=mode,
                reassign_to_id=reassign_to_id,
            )
            plan["can_select_exam_records"] &= request.user.is_superuser
            if spec.key == "certificates" and not request.user.is_superuser:
                plan["eligible"] = False
            return Response(plan)
        reason, _password = _deletion_credentials(request, f"DELETE {spec.key} {pk}")
        mode = str(request.data.get("dependency_mode") or "default").strip().lower()
        reassign_to_id = _optional_positive_int(request.data.get("reassign_to_id"))
        review_token = request.data.get("review_token") if "review_token" in request.data else None
        strict_review = request.data.get("strict_review") is True
        purge_finance_and_audit = request.data.get("purge_finance_and_audit") is True
        if purge_finance_and_audit and not request.user.is_superuser:
            raise rc.ResourceError("Platform superuser required to purge finance and audit records.", status=403, code="superuser_required")
        with transaction.atomic():
            actor = _reauthenticate(request)
            obj = rc.lock(spec, pk)
            plan = rc.delete(
                spec,
                obj,
                actor,
                reason=reason,
                exam_records=request.data.get("exam_records") is True,
                assignments=request.data.get("remove_assignments") is True,
                review_token=review_token,
                dependency_mode=mode,
                reassign_to_id=reassign_to_id,
                strict_review=strict_review,
                purge_finance_and_audit=purge_finance_and_audit,
            )
        return Response({"deleted": True, "plan": plan})
    except rc.ResourceError as exc:
        return _error(exc)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def resource_bulk_review_view(request, resource: str):
    """POST {ids, exam_records?, remove_assignments?, dependency_mode?, reassign_to_id?}: per-item dependency review."""
    try:
        spec = rc.get_spec(resource, request.user)
        mode = str(request.data.get("dependency_mode") or "default").strip().lower()
        reassign_to_id = _optional_positive_int(request.data.get("reassign_to_id"))
        if mode == "cascade" and not request.user.is_superuser:
            raise rc.ResourceError("Platform superuser required.", status=403, code="superuser_required")
        select_records = (
            request.user.is_superuser
            and spec.key in rc.ASSESSMENT_RESOURCES
            and (request.data.get("exam_records") is True or mode == "cascade")
        )
        assignments = (
            request.data.get("remove_assignments") is True
            or (request.user.is_superuser and mode == "cascade" and spec.key in rc.ASSIGNMENT_RESOURCES)
        )
        return Response(
            rc.bulk_review(
                spec,
                rc.validate_ids(request.data.get("ids")),
                exam_records=select_records,
                assignments=assignments,
                dependency_mode=mode,
                reassign_to_id=reassign_to_id,
            )
        )
    except rc.ResourceError as exc:
        return _error(exc)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def resource_bulk_delete_view(request, resource: str):
    """POST {ids, archived_only, reason, confirmation, password, review_tokens?, dependency_mode?, reassign_to_id?}."""
    try:
        spec = rc.get_spec(resource, request.user)
        ids = rc.validate_ids(request.data.get("ids"))
        reason, _password = _deletion_credentials(request, rc.bulk_phrase(spec, ids))
        mode = str(request.data.get("dependency_mode") or "default").strip().lower()
        reassign_to_id = _optional_positive_int(request.data.get("reassign_to_id"))
        archived_only = False if mode == "cascade" else (request.data.get("archived_only", True) is not False)
        select_records = request.data.get("exam_records") is True or (mode == "cascade" and spec.key in rc.ASSESSMENT_RESOURCES)
        assignments = request.data.get("remove_assignments") is True or (mode == "cascade" and spec.key in rc.ASSIGNMENT_RESOURCES)
        purge_finance_and_audit = request.data.get("purge_finance_and_audit") is True
        if purge_finance_and_audit and not request.user.is_superuser:
            raise rc.ResourceError("Platform superuser required to purge finance and audit records.", status=403, code="superuser_required")
        with transaction.atomic():
            actor = _reauthenticate(request)
            outcome = rc.bulk_delete(
                spec,
                ids,
                actor,
                reason=reason,
                archived_only=archived_only,
                exam_records=select_records,
                review_tokens=request.data.get("review_tokens"),
                assignments=assignments,
                dependency_mode=mode,
                reassign_to_id=reassign_to_id,
                purge_finance_and_audit=purge_finance_and_audit,
            )
        return Response(outcome)
    except rc.ResourceError as exc:
        return _error(exc)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def resource_bulk_action_view(request, resource: str):
    """POST {ids, action: archive|restore|transfer, owner_id?, reason}."""
    try:
        spec = rc.get_spec(resource, request.user)
        ids = rc.validate_ids(request.data.get("ids"))
        action = str(request.data.get("action") or "").strip().lower()
        reason = _admin_reason(request)
        owner_id = request.data.get("owner_id")
        if owner_id is not None and (type(owner_id) is not int or not 0 < owner_id < 2**63):
            raise rc.ResourceError("Invalid owner_id.")
        with transaction.atomic():
            outcome = rc.bulk_action(
                spec,
                ids,
                request.user,
                action=action,
                reason=reason,
                owner_id=owner_id,
            )
        return Response(outcome)
    except rc.ResourceError as exc:
        return _error(exc)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def resource_action_view(request, resource: str, pk: int, name: str):
    """POST {reason}: a resource-specific, audited administrative action (e.g. unlink_telegram)."""
    try:
        spec = rc.get_spec(resource, request.user)
        phrase = rc.REAUTH_ACTIONS.get(name)
        if phrase:
            reason, _password = _deletion_credentials(request, f"{phrase} {pk}")
        else:
            reason = _admin_reason(request)
        with transaction.atomic():
            actor = _reauthenticate(request) if phrase else request.user
            if phrase and not actor.is_superuser:
                raise rc.ResourceError("Platform superuser required.", status=403)
            obj = rc.lock(spec, pk)
            outcome = rc.run_action(spec, obj, actor, name, reason=reason)
        return Response({"outcome": outcome, "row": rc.serialize(spec, obj)})
    except rc.ResourceError as exc:
        return _error(exc)


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def media_cleanup_report_view(request):
    """GET: dry-run orphan scan with signed preview token. POST: superuser-reauthenticated orphan cleanup execution."""
    from apps.core.media_cleanup import scan, verify_cleanup_review_token

    if request.method == "GET":
        min_age_days = max(_int(request.query_params.get("min_age_days"), 7), 1)
        limit = min(max(_int(request.query_params.get("limit"), 200), 1), 500)
        return Response(scan(min_age_days=min_age_days, limit=limit, dry_run=True).summary())

    if not request.user.is_superuser:
        return Response({"detail": "Platform superuser required.", "code": "superuser_required"}, status=403)
    try:
        reason, _password = _deletion_credentials(request, "CLEANUP ORPHAN MEDIA")
        with transaction.atomic():
            actor = _reauthenticate(request)
            min_age_days = max(int(request.data.get("min_age_days", 7)), 1)
            limit = min(max(int(request.data.get("limit", 200)), 1), 500)
            selected_files = request.data.get("selected_files")
            if selected_files is not None and not isinstance(selected_files, list):
                return Response({"detail": "selected_files must be a list of relative paths."}, status=400)
            must_check_token = (
                "review_token" in request.data
                or request.data.get("require_review_token") is True
                or selected_files is not None
            )
            if must_check_token:
                preview = scan(
                    min_age_days=min_age_days,
                    limit=limit,
                    dry_run=True,
                    selected_files=selected_files,
                )
                if not verify_cleanup_review_token(request.data.get("review_token") or "", preview):
                    return Response(
                        {"detail": "Media cleanup preview expired or eligible files changed. Scan again.", "code": "review_changed"},
                        status=409,
                    )
            report = scan(
                min_age_days=min_age_days,
                limit=limit,
                dry_run=False,
                actor_id=actor.pk,
                reason=reason,
                selected_files=selected_files,
            )
        return Response(report.summary())
    except rc.ResourceError as exc:
        return _error(exc)
    except (TypeError, ValueError) as exc:
        return Response({"detail": str(exc)}, status=400)
