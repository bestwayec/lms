"""Stage 2 Superadmin full-control endpoints.

Provides convenience CRUD, filtering, bulk action, and hard-delete endpoints
for users, results/attempts, subscriptions, sponsorships, receipts, vouchers,
and groups. All destructive operations are strictly atomic, RBAC-guarded, and
reuse existing domain services.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.accounts.models import AdministrativeAuditEvent, Profile, User
from apps.accounts.services.admin_accounts import (
    _purge_audit_events_by_ids,
    _safe_delete_field_file,
    account_removal_review,
    force_delete_account,
    is_system_account,
    lock_account_mutation,
    record_account_change,
    revoke_account_sessions,
)
from apps.courses.models import StudentGroup
from apps.organizations.models import CenterBranch
from apps.payments.models import (
    EntitlementAuditLog,
    PaymentReceipt,
    PromoVoucher,
    SubscriptionPlan,
    TeacherSponsorship,
    UserSubscription,
)
from apps.payments.subscriptions import grant_subscription, revoke_subscription
from apps.results.models import Certificate, RashCertificateHistory, Result
from apps.tests.models import RashResultRevision, Test, TestAttempt

from .permissions import IsPanelAdmin
from .serializers import UserAdminSerializer
from .views_panel import PermanentDeletionThrottle


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _require_superuser(user) -> bool:
    return bool(user and user.is_authenticated and user.is_active and user.is_superuser)


def _parse_int_id(raw: Any, field: str = "id") -> int:
    if isinstance(raw, bool):
        raise ValidationError({field: "Integer identifier required."})
    try:
        val = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError({field: "Invalid integer identifier."}) from exc
    if not 0 < val < 2**63:
        raise ValidationError({field: "Identifier out of range."})
    return val


def _parse_id_list(raw: Any, *, max_items: int = 100) -> list[int]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= max_items:
        raise ValidationError({"ids": f"Provide between 1 and {max_items} distinct identifiers."})
    parsed: list[int] = []
    seen: set[int] = set()
    for item in raw:
        val = _parse_int_id(item, "ids")
        if val not in seen:
            seen.add(val)
            parsed.append(val)
    return parsed


def _parse_reason(data: dict[str, Any], default: str = "Superadmin action") -> str:
    raw = data.get("reason")
    if raw is None or raw == "":
        return default
    if not isinstance(raw, str) or len(raw.strip()) > 500:
        raise ValidationError({"reason": "Reason must be a string up to 500 characters."})
    return raw.strip() or default


def _parse_optional_dt(raw: Any) -> datetime | None:
    if raw in (None, ""):
        return None
    text = str(raw).strip()
    dt = parse_datetime(text)
    if dt is None:
        d = parse_date(text)
        if d is None:
            raise ValidationError({"expires_at": "Invalid date/datetime format."})
        dt = datetime(d.year, d.month, d.day, 23, 59, 59)
    if timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def _clean_user_label(user: User | None) -> dict[str, Any] | None:
    if user is None:
        return None
    full_name = user.get_full_name().strip()
    email = user.email or ""
    is_tg_placeholder = email.startswith("tg_") and email.endswith("@telegram.tma")
    username = ""
    try:
        profile = getattr(user, "profile", None)
        username = (getattr(profile, "telegram_username", "") or "").strip().lstrip("@")
    except Exception:
        username = ""
    if full_name:
        display = full_name
    elif username:
        display = f"@{username}"
    elif is_tg_placeholder:
        display = "Telegram foydalanuvchi"
    else:
        display = email or f"#{user.pk}"
    return {
        "id": user.pk,
        "display_name": display,
        "email": email,
        "username": username,
        "role": user.role,
        "is_telegram_placeholder": is_tg_placeholder,
    }


def _cascade_delete_results(result_ids: list[int]) -> int:
    """Safely delete Result rows (including voided/superseded) and their PROTECT children."""
    if not result_ids:
        return 0
    Certificate.objects.filter(
        Q(result_id__in=result_ids) | Q(rash_revision__result_id__in=result_ids)
    ).delete()
    RashCertificateHistory.objects.filter(revision__result_id__in=result_ids).delete()
    RashResultRevision.objects.filter(result_id__in=result_ids).delete()
    deleted, _ = Result.all_objects.filter(pk__in=result_ids).delete()
    return deleted


def _cascade_delete_attempts(attempt_ids: list[int]) -> tuple[int, int]:
    """Safely delete TestAttempt rows and their linked Results/Certificates/Revisions."""
    if not attempt_ids:
        return 0, 0
    result_ids = list(Result.all_objects.filter(attempt_id__in=attempt_ids).values_list("pk", flat=True))
    deleted_results = _cascade_delete_results(result_ids)
    deleted_attempts, _ = TestAttempt.objects.filter(pk__in=attempt_ids).delete()
    return deleted_attempts, deleted_results


def _serialize_result_row(r: Result) -> dict[str, Any]:
    attempt = r.attempt
    voided_at = getattr(attempt, "voided_at", None) if attempt else None
    return {
        "id": r.pk,
        "attempt_id": r.attempt_id,
        "student": _clean_user_label(r.student),
        "test": {
            "id": r.test_id,
            "title": r.test.title if r.test else f"#{r.test_id}",
            "subject": getattr(r.test, "subject", ""),
        },
        "score": float(r.score),
        "max_score": float(r.max_score),
        "percentage": float(r.percentage),
        "is_passed": r.is_passed,
        "rasch_score": float(r.rasch_score) if r.rasch_score is not None else None,
        "rasch_grade": r.rasch_grade or "",
        "rasch_mode": r.rasch_mode or "",
        "grading_status": r.grading_status,
        "is_voided": voided_at is not None,
        "voided_at": voided_at.isoformat() if voided_at else None,
        "void_reason": getattr(attempt, "void_reason", "") if attempt else "",
        "attempt_status": getattr(attempt, "status", "") if attempt else "",
        "calculated_at": r.calculated_at.isoformat() if r.calculated_at else None,
        "correct_answers": r.correct_answers,
        "wrong_answers": r.wrong_answers,
        "unanswered": r.unanswered,
        "total_questions": r.total_questions,
        "time_taken_seconds": r.time_taken_seconds,
    }


def _serialize_subscription(sub: UserSubscription) -> dict[str, Any]:
    now = timezone.now()
    if sub.status == UserSubscription.Status.ACTIVE:
        computed_state = "active" if (sub.expires_at is None or sub.expires_at > now) else "expired"
    else:
        computed_state = sub.status
    return {
        "id": sub.pk,
        "user": _clean_user_label(sub.user),
        "plan_id": sub.plan_id,
        "plan_type": sub.plan.plan_type if sub.plan else "",
        "plan_name": sub.plan.name if sub.plan else "",
        "status": sub.status,
        "computed_state": computed_state,
        "purchase_source": sub.purchase_source,
        "payment_method": sub.payment_method,
        "grant_source": sub.grant_source,
        "started_at": sub.started_at.isoformat() if sub.started_at else None,
        "expires_at": sub.expires_at.isoformat() if sub.expires_at else None,
        "no_expiry": sub.expires_at is None,
        "cancelled_at": sub.cancelled_at.isoformat() if sub.cancelled_at else None,
        "is_trial": sub.is_trial,
    }


# ---------------------------------------------------------------------------
# 1. Users Bulk Actions, Bulk Hard Delete & Password Reset
# ---------------------------------------------------------------------------
@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_users_bulk_delete_view(request):
    """POST /api/v1/panel/users/bulk-delete/ — Superuser bulk force hard delete."""
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can bulk-delete accounts."}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    ids = _parse_id_list(data.get("ids"), max_items=50)
    reason = _parse_reason(data, "Superadmin bulk account deletion")
    purge_finance_and_audit = data.get("purge_finance_and_audit") is True

    deleted_ids: list[int] = []
    skipped: list[dict[str, Any]] = []

    with transaction.atomic():
        actor = User.objects.select_for_update().get(pk=request.user.pk)
        for uid in ids:
            if uid == actor.pk:
                skipped.append({"id": uid, "reason": "self_delete_forbidden"})
                continue
            target = User.objects.select_for_update().filter(pk=uid).first()
            if target is None:
                skipped.append({"id": uid, "reason": "not_found"})
                continue
            if is_system_account(target):
                skipped.append({"id": uid, "reason": "system_account"})
                continue
            if target.is_superuser and target.is_active:
                others = User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target.pk).exists()
                if not others:
                    skipped.append({"id": uid, "reason": "last_active_superuser"})
                    continue
            _collector, impact, _code = account_removal_review(target, actor=actor, force=True)
            try:
                force_delete_account(
                    target,
                    actor=actor,
                    reason=reason,
                    impact=impact or {},
                    purge_finance_and_audit=purge_finance_and_audit,
                )
            except (DjangoPermissionDenied, DjangoValidationError) as exc:
                skipped.append({"id": uid, "reason": str(exc)})
                continue
            deleted_ids.append(uid)

    return Response(
        {
            "deleted": len(deleted_ids),
            "deleted_ids": deleted_ids,
            "skipped": skipped,
            "purge_finance_and_audit": purge_finance_and_audit,
        }
    )


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def admin_users_bulk_action_view(request):
    """POST /api/v1/panel/users/bulk-action/ — block, restore, or grant_subscription."""
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can run bulk user actions."}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    action = str(data.get("action") or "").strip().lower()
    if action not in ("block", "restore", "grant_subscription"):
        return Response({"detail": "Action must be block, restore, or grant_subscription."}, status=400)
    ids = _parse_id_list(data.get("ids"), max_items=100)
    reason = _parse_reason(data, f"Superadmin bulk {action}")

    plan = None
    days = 30
    no_expiry = False
    if action == "grant_subscription":
        plan_type = str(data.get("plan_type") or "pro").strip().lower()
        plan = SubscriptionPlan.objects.filter(plan_type=plan_type, is_active=True).first()
        if plan is None:
            return Response({"detail": f"'{plan_type}' plan not found."}, status=400)
        no_expiry = data.get("no_expiry") is True
        if no_expiry:
            days = 3650
        else:
            raw_days = data.get("days", 30)
            if isinstance(raw_days, bool):
                return Response({"detail": "days must be an integer."}, status=400)
            try:
                days = int(raw_days)
            except (TypeError, ValueError):
                return Response({"detail": "days must be between 1 and 3650."}, status=400)
            if not 1 <= days <= 3650:
                return Response({"detail": "days must be between 1 and 3650."}, status=400)

    updated = 0
    skipped: list[dict[str, Any]] = []
    with transaction.atomic():
        for uid in ids:
            target = User.objects.select_for_update().filter(pk=uid).first()
            if target is None:
                skipped.append({"id": uid, "reason": "not_found"})
                continue
            if action == "block":
                if uid == request.user.pk:
                    skipped.append({"id": uid, "reason": "self_block_forbidden"})
                    continue
                if target.is_superuser and target.is_active:
                    if not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target.pk).exists():
                        skipped.append({"id": uid, "reason": "last_active_superuser"})
                        continue
                target.is_active = False
                revoke_account_sessions(target)
                target.save(update_fields=["is_active", "session_version"])
                record_account_change(request.user, target, "account.blocked", reason=reason)
                updated += 1
            elif action == "restore":
                target.is_active = True
                target.save(update_fields=["is_active"])
                record_account_change(request.user, target, "account.restored", reason=reason)
                updated += 1
            elif action == "grant_subscription" and plan is not None:
                sub = grant_subscription(
                    user=target,
                    plan=plan,
                    days=days,
                    kind="admin",
                    source=UserSubscription.Source.ADMIN,
                    payment_method="admin_grant",
                    grant_source="admin_panel_bulk",
                    actor=request.user,
                    reason=reason,
                )
                if no_expiry:
                    sub.expires_at = None
                    sub.save(update_fields=["expires_at"])
                profile, _ = Profile.objects.get_or_create(user=target)
                profile.plan = sub.plan.plan_type
                profile.save(update_fields=["plan"])
                updated += 1

    return Response({"updated": updated, "skipped": skipped})


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def admin_user_reset_password_view(request, user_id: int):
    """POST /api/v1/panel/users/<user_id>/reset-password/ — Superuser resets account password."""
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can reset user passwords."}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    new_password = data.get("password")
    if not isinstance(new_password, str) or not 8 <= len(new_password) <= 4096:
        return Response({"detail": "Password must be between 8 and 4096 characters."}, status=400)
    reason = _parse_reason(data, "Superadmin password reset")
    with transaction.atomic():
        actor, target = lock_account_mutation(request.user.pk, user_id)
        target.set_password(new_password)
        revoke_account_sessions(target)
        target.save(update_fields=["password", "session_version"])
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=target.pk,
            action="account.password_reset",
            reason=reason,
            details={"reauthenticated": False},
        )
    return Response({"ok": True, "user_id": target.pk})


# ---------------------------------------------------------------------------
# 2. Admin Results & Attempts (Full CRUD, Filters, Void/Reopen, Bulk Delete)
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def admin_results_list_view(request):
    """GET /api/v1/panel/results/ — Search/filter across ALL results (including voided)."""
    qs = Result.all_objects.select_related(
        "student", "student__profile", "test", "attempt"
    ).order_by("-calculated_at", "-pk")

    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.filter(
            Q(student__first_name__icontains=q)
            | Q(student__last_name__icontains=q)
            | Q(student__email__icontains=q)
            | Q(test__title__icontains=q)
        )
    student_id = request.GET.get("student_id")
    if student_id and student_id.isdigit():
        qs = qs.filter(student_id=int(student_id))
    test_id = request.GET.get("test_id")
    if test_id and test_id.isdigit():
        qs = qs.filter(test_id=int(test_id))
    group_id = request.GET.get("group_id")
    if group_id and group_id.isdigit():
        qs = qs.filter(student__student_groups__id=int(group_id))
    branch_id = request.GET.get("branch_id")
    if branch_id and branch_id.isdigit():
        qs = qs.filter(student__branch_id=int(branch_id))
    subject = (request.GET.get("subject") or "").strip().lower()
    if subject:
        qs = qs.filter(test__subject__iexact=subject)
    grading_status = (request.GET.get("status") or "").strip().lower()
    if grading_status == "voided":
        qs = qs.filter(attempt__voided_at__isnull=False)
    elif grading_status == "active":
        qs = qs.filter(attempt__voided_at__isnull=True)
    elif grading_status:
        qs = qs.filter(grading_status=grading_status)
    rasch_grade = (request.GET.get("rasch_grade") or "").strip()
    if rasch_grade:
        qs = qs.filter(rasch_grade__iexact=rasch_grade)
    date_from = parse_date(request.GET.get("date_from") or "")
    if date_from:
        qs = qs.filter(calculated_at__date__gte=date_from)
    date_to = parse_date(request.GET.get("date_to") or "")
    if date_to:
        qs = qs.filter(calculated_at__date__lte=date_to)

    page = Paginator(qs.distinct(), 25).get_page(request.GET.get("page", 1))
    return Response(
        {
            "results": [_serialize_result_row(r) for r in page.object_list],
            "total": page.paginator.count,
            "page": page.number,
            "total_pages": page.paginator.num_pages,
        }
    )


@api_view(["GET", "DELETE"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_result_detail_view(request, result_id: int):
    """GET/DELETE /api/v1/panel/results/<result_id>/"""
    result = get_object_or_404(
        Result.all_objects.select_related("student", "student__profile", "test", "attempt"),
        pk=result_id,
    )
    if request.method == "GET":
        payload = _serialize_result_row(result)
        payload["rasch_explanation"] = result.rasch_explanation
        payload["objective_score"] = float(result.objective_score) if result.objective_score is not None else None
        payload["writing_score"] = float(result.writing_score) if result.writing_score is not None else None
        payload["certificates_count"] = Certificate.objects.filter(result=result).count()
        return Response(payload)

    from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin, is_force_requested

    if is_force_requested(request):
        if not is_force_delete_admin(request.user):
            return Response({"detail": "Only a platform admin can force-delete results.", "code": "FORBIDDEN"}, status=403)
        reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
        try:
            return Response(force_delete_entity("result", result.pk, actor=request.user, reason=reason), status=200)
        except AdminDeleteError as exc:
            return Response({"detail": exc.message, "code": exc.code}, status=exc.status_code)

    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can permanently delete results."}, status=403)
    with transaction.atomic():
        _cascade_delete_results([result.pk])
        AdministrativeAuditEvent.objects.create(
            actor_id=request.user.pk,
            subject_id=result.student_id,
            action="result.hard_delete",
            reason=_parse_reason(request.data if isinstance(request.data, dict) else {}, "Superadmin result delete"),
            details={"result_id": result.pk, "test_id": result.test_id},
        )
    return Response(status=204)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def admin_result_void_view(request, result_id: int):
    """POST /api/v1/panel/results/<result_id>/void/ — {action: void|reopen, reason?}"""
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can void or reopen results."}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    action = str(data.get("action") or "void").strip().lower()
    if action not in ("void", "reopen"):
        return Response({"detail": "action must be 'void' or 'reopen'."}, status=400)
    reason = _parse_reason(data, f"Result {action} by superadmin")
    with transaction.atomic():
        result = get_object_or_404(Result.all_objects.select_related("attempt"), pk=result_id)
        attempt = result.attempt
        if attempt is None:
            return Response({"detail": "Linked attempt not found."}, status=404)
        if action == "void":
            attempt.voided_at = timezone.now()
            attempt.void_reason = reason
        else:
            attempt.voided_at = None
            attempt.void_reason = ""
        attempt.save(update_fields=["voided_at", "void_reason"])
        AdministrativeAuditEvent.objects.create(
            actor_id=request.user.pk,
            subject_id=result.student_id,
            action=f"result.{action}",
            reason=reason,
            details={"result_id": result.pk, "attempt_id": attempt.pk},
        )
    return Response(_serialize_result_row(Result.all_objects.select_related("student", "student__profile", "test", "attempt").get(pk=result.pk)))


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_results_bulk_delete_view(request):
    """POST /api/v1/panel/results/bulk-delete/

    Supports:
    - {result_ids: [...]} — delete specific results (and optional delete_attempts=True)
    - {student_id: X} — delete ALL results & attempts for student X
    - {test_id: Y} — delete ALL results & attempts for test Y
    """
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can permanently delete results."}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    reason = _parse_reason(data, "Superadmin bulk result deletion")
    purge_audit = data.get("purge_finance_and_audit") is True

    with transaction.atomic():
        if data.get("student_id") is not None:
            sid = _parse_int_id(data.get("student_id"), "student_id")
            if not User.objects.filter(pk=sid).exists():
                return Response({"detail": "Student not found."}, status=404)
            attempt_ids = list(TestAttempt.objects.filter(student_id=sid).values_list("pk", flat=True))
            extra_result_ids = list(
                Result.all_objects.filter(student_id=sid).exclude(attempt_id__in=attempt_ids).values_list("pk", flat=True)
            )
            del_attempts, del_results = _cascade_delete_attempts(attempt_ids)
            del_results += _cascade_delete_results(extra_result_ids)
            if not purge_audit:
                AdministrativeAuditEvent.objects.create(
                    actor_id=request.user.pk,
                    subject_id=sid,
                    action="results.bulk_delete_student",
                    reason=reason,
                    details={"deleted_attempts": del_attempts, "deleted_results": del_results},
                )
            return Response({"deleted_results": del_results, "deleted_attempts": del_attempts, "scope": "student", "student_id": sid})

        if data.get("test_id") is not None:
            tid = _parse_int_id(data.get("test_id"), "test_id")
            if not Test.objects.filter(pk=tid).exists():
                return Response({"detail": "Test not found."}, status=404)
            attempt_ids = list(TestAttempt.objects.filter(test_id=tid).values_list("pk", flat=True))
            extra_result_ids = list(
                Result.all_objects.filter(test_id=tid).exclude(attempt_id__in=attempt_ids).values_list("pk", flat=True)
            )
            del_attempts, del_results = _cascade_delete_attempts(attempt_ids)
            del_results += _cascade_delete_results(extra_result_ids)
            if not purge_audit:
                AdministrativeAuditEvent.objects.create(
                    actor_id=request.user.pk,
                    subject_id=tid,
                    action="results.bulk_delete_test",
                    reason=reason,
                    details={"deleted_attempts": del_attempts, "deleted_results": del_results},
                )
            return Response({"deleted_results": del_results, "deleted_attempts": del_attempts, "scope": "test", "test_id": tid})

        ids = _parse_id_list(data.get("result_ids") or data.get("ids"), max_items=100)
        delete_attempts = data.get("delete_attempts") is True
        if delete_attempts:
            attempt_ids = list(Result.all_objects.filter(pk__in=ids).values_list("attempt_id", flat=True))
            del_attempts, del_results = _cascade_delete_attempts([aid for aid in attempt_ids if aid])
            remaining_ids = list(Result.all_objects.filter(pk__in=ids).values_list("pk", flat=True))
            del_results += _cascade_delete_results(remaining_ids)
        else:
            del_results = _cascade_delete_results(ids)
            del_attempts = 0
        if not purge_audit:
            AdministrativeAuditEvent.objects.create(
                actor_id=request.user.pk,
                subject_id=request.user.pk,
                action="results.bulk_delete",
                reason=reason,
                details={"deleted_results": del_results, "deleted_attempts": del_attempts, "count": len(ids)},
            )
    return Response({"deleted_results": del_results, "deleted_attempts": del_attempts, "scope": "ids"})


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def admin_attempts_list_view(request):
    """GET /api/v1/panel/attempts/ — Search/filter across TestAttempt records."""
    qs = TestAttempt.objects.select_related("student", "student__profile", "test").order_by("-started_at", "-pk")
    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.filter(
            Q(student__first_name__icontains=q)
            | Q(student__last_name__icontains=q)
            | Q(student__email__icontains=q)
            | Q(test__title__icontains=q)
        )
    student_id = request.GET.get("student_id")
    if student_id and student_id.isdigit():
        qs = qs.filter(student_id=int(student_id))
    test_id = request.GET.get("test_id")
    if test_id and test_id.isdigit():
        qs = qs.filter(test_id=int(test_id))
    status_f = (request.GET.get("status") or "").strip().lower()
    if status_f == "voided":
        qs = qs.filter(voided_at__isnull=False)
    elif status_f:
        qs = qs.filter(status=status_f)

    page = Paginator(qs, 25).get_page(request.GET.get("page", 1))
    rows = [
        {
            "id": a.pk,
            "student": _clean_user_label(a.student),
            "test": {"id": a.test_id, "title": a.test.title if a.test else f"#{a.test_id}"},
            "status": a.status,
            "score": float(a.score) if a.score is not None else None,
            "percentage": float(a.percentage) if a.percentage is not None else None,
            "rasch_grade": a.rasch_grade or "",
            "started_at": a.started_at.isoformat() if a.started_at else None,
            "completed_at": a.completed_at.isoformat() if a.completed_at else None,
            "voided_at": a.voided_at.isoformat() if a.voided_at else None,
            "void_reason": a.void_reason or "",
        }
        for a in page.object_list
    ]
    return Response({"results": rows, "total": page.paginator.count, "page": page.number, "total_pages": page.paginator.num_pages})


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def admin_attempt_void_view(request, attempt_id: int):
    """POST /api/v1/panel/attempts/<attempt_id>/void/ — {action: void|reopen, reason?}"""
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can void or reopen attempts."}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    action = str(data.get("action") or "void").strip().lower()
    if action not in ("void", "reopen"):
        return Response({"detail": "action must be 'void' or 'reopen'."}, status=400)
    reason = _parse_reason(data, f"Attempt {action} by superadmin")
    with transaction.atomic():
        attempt = get_object_or_404(TestAttempt.objects.select_for_update(), pk=attempt_id)
        if action == "void":
            attempt.voided_at = timezone.now()
            attempt.void_reason = reason
        else:
            attempt.voided_at = None
            attempt.void_reason = ""
        attempt.save(update_fields=["voided_at", "void_reason"])
    return Response({"ok": True, "id": attempt.pk, "voided_at": attempt.voided_at.isoformat() if attempt.voided_at else None})


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_attempts_bulk_delete_view(request):
    """POST /api/v1/panel/attempts/bulk-delete/"""
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can permanently delete attempts."}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    with transaction.atomic():
        if data.get("student_id") is not None:
            sid = _parse_int_id(data.get("student_id"), "student_id")
            ids = list(TestAttempt.objects.filter(student_id=sid).values_list("pk", flat=True))
        elif data.get("test_id") is not None:
            tid = _parse_int_id(data.get("test_id"), "test_id")
            ids = list(TestAttempt.objects.filter(test_id=tid).values_list("pk", flat=True))
        else:
            ids = _parse_id_list(data.get("ids") or data.get("attempt_ids"), max_items=100)
        del_attempts, del_results = _cascade_delete_attempts(ids)
    return Response({"deleted_attempts": del_attempts, "deleted_results": del_results})


# ---------------------------------------------------------------------------
# 3. Admin Subscriptions, Sponsorships, Receipts & Vouchers
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def admin_subscriptions_view(request):
    """GET list/filter subscriptions; POST grant/override subscription for any user."""
    if request.method == "POST":
        if not _require_superuser(request.user):
            return Response({"detail": "Only a platform superuser can create subscriptions manually."}, status=403)
        data = request.data if isinstance(request.data, dict) else {}
        user_id = _parse_int_id(data.get("user_id"), "user_id")
        target = get_object_or_404(User, pk=user_id)
        plan_type = str(data.get("plan_type") or "pro").strip().lower()
        plan = SubscriptionPlan.objects.filter(plan_type=plan_type).first()
        if plan is None:
            return Response({"detail": f"Plan '{plan_type}' not found."}, status=404)
        no_expiry = data.get("no_expiry") is True
        custom_exp = _parse_optional_dt(data.get("expires_at"))
        reason = _parse_reason(data, "Superadmin manual subscription grant")
        if custom_exp is not None:
            days = max(1, min(3650, (custom_exp - timezone.now()).days + 1))
        elif no_expiry:
            days = 3650
        else:
            raw_days = data.get("days", 30)
            if isinstance(raw_days, bool):
                return Response({"detail": "days must be an integer."}, status=400)
            try:
                days = int(raw_days)
            except (TypeError, ValueError):
                return Response({"detail": "days must be between 1 and 3650."}, status=400)
            if not 1 <= days <= 3650:
                return Response({"detail": "days must be between 1 and 3650."}, status=400)

        with transaction.atomic():
            sub = grant_subscription(
                user=target,
                plan=plan,
                days=days,
                kind="admin",
                source=UserSubscription.Source.ADMIN,
                payment_method="admin_grant",
                grant_source="admin_panel_stage2",
                actor=request.user,
                reason=reason,
            )
            if no_expiry:
                sub.expires_at = None
                sub.save(update_fields=["expires_at"])
            elif custom_exp is not None:
                sub.expires_at = custom_exp
                sub.save(update_fields=["expires_at"])
            profile, _ = Profile.objects.get_or_create(user=target)
            profile.plan = sub.plan.plan_type
            profile.save(update_fields=["plan"])
        return Response(_serialize_subscription(sub), status=201)

    now = timezone.now()
    qs = UserSubscription.objects.select_related("user", "user__profile", "plan").order_by("-updated_at", "-pk")
    q = (request.GET.get("q") or "").strip()
    if q:
        qs = qs.filter(
            Q(user__email__icontains=q)
            | Q(user__first_name__icontains=q)
            | Q(user__last_name__icontains=q)
            | Q(plan__name__icontains=q)
        )
    status_f = (request.GET.get("status") or "").strip().lower()
    if status_f == "active":
        qs = qs.filter(status=UserSubscription.Status.ACTIVE).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now))
    elif status_f == "expired":
        qs = qs.filter(Q(status=UserSubscription.Status.EXPIRED) | Q(status=UserSubscription.Status.ACTIVE, expires_at__lte=now))
    elif status_f in ("revoked", "cancelled"):
        qs = qs.filter(status__in=(UserSubscription.Status.REVOKED, UserSubscription.Status.CANCELLED))
    plan_f = (request.GET.get("plan") or "").strip().lower()
    if plan_f:
        qs = qs.filter(plan__plan_type__iexact=plan_f)

    page = Paginator(qs, 25).get_page(request.GET.get("page", 1))
    plans = list(SubscriptionPlan.objects.order_by("price_monthly", "pk").values("id", "plan_type", "name", "price_monthly", "duration_days", "is_active"))
    return Response(
        {
            "results": [_serialize_subscription(s) for s in page.object_list],
            "plans": plans,
            "total": page.paginator.count,
            "page": page.number,
            "total_pages": page.paginator.num_pages,
        }
    )


@api_view(["PATCH", "DELETE"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_subscription_detail_view(request, sub_id: int):
    """PATCH extend/change/revoke; DELETE hard-delete subscription."""
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can modify or delete subscriptions."}, status=403)
    sub = get_object_or_404(UserSubscription.objects.select_related("user", "plan"), pk=sub_id)
    if request.method == "DELETE":
        from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin, is_force_requested

        if is_force_requested(request):
            if not is_force_delete_admin(request.user):
                return Response({"detail": "Only a platform admin can force-delete subscriptions.", "code": "FORBIDDEN"}, status=403)
            reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
            try:
                return Response(force_delete_entity("subscription", sub_id, actor=request.user, reason=reason), status=200)
            except AdminDeleteError as exc:
                return Response({"detail": exc.message, "code": exc.code}, status=exc.status_code)

        data = request.data if isinstance(request.data, dict) else {}
        purge_audit = data.get("purge_finance_and_audit") is True
        with transaction.atomic():
            user = sub.user
            sub.delete()
            if hasattr(user, "profile") and user.profile:
                user.profile.plan = "free"
                user.profile.save(update_fields=["plan"])
            if purge_audit:
                EntitlementAuditLog.objects.filter(student=user).delete()
                audit_ids = list(
                    AdministrativeAuditEvent.objects.filter(
                        subject_id=user.pk, action__startswith="account.subscription"
                    ).values_list("pk", flat=True)
                )
                _purge_audit_events_by_ids(audit_ids)
        return Response(status=204)

    data = request.data if isinstance(request.data, dict) else {}
    action = str(data.get("action") or "").strip().lower()
    reason = _parse_reason(data, "Superadmin subscription update")
    with transaction.atomic():
        if action == "revoke":
            revoke_subscription(sub.user, actor=request.user, reason=reason)
            sub.refresh_from_db()
            return Response(_serialize_subscription(sub))

        update_fields: list[str] = []
        if data.get("plan_type"):
            new_plan = SubscriptionPlan.objects.filter(plan_type=str(data["plan_type"]).strip().lower()).first()
            if new_plan is None:
                return Response({"detail": "Plan not found."}, status=404)
            sub.plan = new_plan
            sub.plan_snapshot = new_plan.quota_snapshot()
            sub.entitlement_snapshot = new_plan.quota_snapshot()
            update_fields.extend(["plan", "plan_snapshot", "entitlement_snapshot"])
        if data.get("no_expiry") is True:
            sub.expires_at = None
            sub.status = UserSubscription.Status.ACTIVE
            update_fields.extend(["expires_at", "status"])
        elif "expires_at" in data:
            sub.expires_at = _parse_optional_dt(data.get("expires_at"))
            sub.status = UserSubscription.Status.ACTIVE
            update_fields.extend(["expires_at", "status"])
        elif "extend_days" in data:
            raw_ext = data.get("extend_days")
            if isinstance(raw_ext, bool):
                return Response({"detail": "extend_days must be an integer."}, status=400)
            try:
                ext = int(raw_ext)
            except (TypeError, ValueError):
                return Response({"detail": "extend_days must be between 1 and 3650."}, status=400)
            if not 1 <= ext <= 3650:
                return Response({"detail": "extend_days must be between 1 and 3650."}, status=400)
            base = sub.expires_at if (sub.expires_at and sub.expires_at > timezone.now()) else timezone.now()
            sub.expires_at = base + timezone.timedelta(days=ext)
            sub.status = UserSubscription.Status.ACTIVE
            update_fields.extend(["expires_at", "status"])
        if update_fields:
            sub.save(update_fields=list(dict.fromkeys(update_fields)))
            if hasattr(sub.user, "profile") and sub.user.profile:
                sub.user.profile.plan = sub.plan.plan_type
                sub.user.profile.save(update_fields=["plan"])
    return Response(_serialize_subscription(sub))


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_subscriptions_bulk_delete_view(request):
    """POST /api/v1/panel/subscriptions/bulk-delete/"""
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can bulk-delete subscriptions."}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    ids = _parse_id_list(data.get("ids"), max_items=100)
    with transaction.atomic():
        user_ids = list(UserSubscription.objects.filter(pk__in=ids).values_list("user_id", flat=True))
        deleted, _ = UserSubscription.objects.filter(pk__in=ids).delete()
        if user_ids:
            Profile.objects.filter(user_id__in=user_ids).update(plan="free")
    return Response({"deleted": deleted})


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def admin_sponsorships_view(request):
    """GET list sponsorships; POST create sponsorship."""
    if request.method == "POST":
        if not _require_superuser(request.user):
            return Response({"detail": "Only a platform superuser can create sponsorships."}, status=403)
        data = request.data if isinstance(request.data, dict) else {}
        student = get_object_or_404(User, pk=_parse_int_id(data.get("student_id"), "student_id"))
        if not data.get("group_id"):
            return Response({"detail": "group_id is required."}, status=400)
        group = get_object_or_404(StudentGroup, pk=_parse_int_id(data.get("group_id"), "group_id"))
        sp = TeacherSponsorship.objects.create(
            student=student,
            group=group,
            is_active=True,
            approved_at=timezone.now(),
            approved_by=request.user,
            expires_at=_parse_optional_dt(data.get("expires_at")),
            note=str(data.get("note") or "")[:500],
            is_unlimited_tests=data.get("is_unlimited_tests") is True,
            is_unlimited_text_essays=data.get("is_unlimited_text_essays") is True,
            is_unlimited_image_essays=data.get("is_unlimited_image_essays") is True,
        )
        return Response({"id": sp.pk, "student_id": sp.student_id, "group_id": sp.group_id, "is_active": sp.is_active}, status=201)

    qs = TeacherSponsorship.objects.select_related("student", "student__profile", "group", "approved_by").order_by("-created_at", "-pk")
    page = Paginator(qs, 25).get_page(request.GET.get("page", 1))
    rows = [
        {
            "id": sp.pk,
            "student": _clean_user_label(sp.student),
            "group": {"id": sp.group_id, "name": sp.group.name} if sp.group else None,
            "is_active": sp.is_active,
            "approved_by": _clean_user_label(sp.approved_by) if sp.approved_by else None,
            "expires_at": sp.expires_at.isoformat() if sp.expires_at else None,
            "note": sp.note,
            "created_at": sp.created_at.isoformat() if sp.created_at else None,
        }
        for sp in page.object_list
    ]
    return Response({"results": rows, "total": page.paginator.count, "page": page.number, "total_pages": page.paginator.num_pages})


@api_view(["PATCH", "DELETE"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_sponsorship_detail_view(request, sp_id: int):
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can modify or delete sponsorships."}, status=403)
    sp = get_object_or_404(TeacherSponsorship, pk=sp_id)
    if request.method == "DELETE":
        sp.delete()
        return Response(status=204)
    data = request.data if isinstance(request.data, dict) else {}
    fields: list[str] = []
    if "is_active" in data and isinstance(data["is_active"], bool):
        sp.is_active = data["is_active"]
        fields.append("is_active")
        if not sp.is_active:
            sp.revoked_at = timezone.now()
            fields.append("revoked_at")
    if "expires_at" in data:
        sp.expires_at = _parse_optional_dt(data.get("expires_at"))
        fields.append("expires_at")
    if "note" in data:
        sp.note = str(data.get("note") or "")[:500]
        fields.append("note")
    if fields:
        sp.save(update_fields=fields)
    return Response({"id": sp.pk, "is_active": sp.is_active, "expires_at": sp.expires_at.isoformat() if sp.expires_at else None, "note": sp.note})


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_sponsorships_bulk_delete_view(request):
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can bulk-delete sponsorships."}, status=403)
    ids = _parse_id_list((request.data if isinstance(request.data, dict) else {}).get("ids"), max_items=100)
    deleted, _ = TeacherSponsorship.objects.filter(pk__in=ids).delete()
    return Response({"deleted": deleted})


@api_view(["DELETE"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_receipt_delete_view(request, receipt_id: int):
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can delete payment receipts."}, status=403)
    receipt = get_object_or_404(PaymentReceipt, pk=receipt_id)
    with transaction.atomic():
        _safe_delete_field_file(receipt.receipt_image)
        receipt.delete()
    return Response(status=204)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_receipts_bulk_delete_view(request):
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can bulk-delete payment receipts."}, status=403)
    ids = _parse_id_list((request.data if isinstance(request.data, dict) else {}).get("ids"), max_items=100)
    with transaction.atomic():
        for receipt in PaymentReceipt.objects.filter(pk__in=ids).only("id", "receipt_image"):
            _safe_delete_field_file(receipt.receipt_image)
        deleted, _ = PaymentReceipt.objects.filter(pk__in=ids).delete()
    return Response({"deleted": deleted})


@api_view(["DELETE"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_voucher_delete_view(request, voucher_id: int):
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can delete vouchers."}, status=403)
    voucher = get_object_or_404(PromoVoucher, pk=voucher_id)
    voucher.delete()
    return Response(status=204)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_vouchers_bulk_delete_view(request):
    if not _require_superuser(request.user):
        return Response({"detail": "Only a platform superuser can bulk-delete vouchers."}, status=403)
    ids = _parse_id_list((request.data if isinstance(request.data, dict) else {}).get("ids"), max_items=100)
    deleted, _ = PromoVoucher.objects.filter(pk__in=ids).delete()
    return Response({"deleted": deleted})


# ---------------------------------------------------------------------------
# 4. Admin Group Detail (Edit / Archive / Restore / Hard Delete)
# ---------------------------------------------------------------------------
@api_view(["PATCH", "DELETE"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def admin_group_detail_view(request, group_id: int):
    """PATCH/DELETE /api/v1/panel/groups/<group_id>/"""
    group = get_object_or_404(StudentGroup, pk=group_id)
    if request.method == "DELETE":
        from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin, is_force_requested

        if is_force_requested(request):
            if not is_force_delete_admin(request.user):
                return Response({"detail": "Only a platform admin can force-delete groups.", "code": "FORBIDDEN"}, status=403)
            reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
            try:
                return Response(force_delete_entity("group", group_id, actor=request.user, reason=reason), status=200)
            except AdminDeleteError as exc:
                return Response({"detail": exc.message, "code": exc.code}, status=exc.status_code)

        if not _require_superuser(request.user):
            return Response({"detail": "Only a platform superuser can delete groups directly."}, status=403)
        from apps.panel import resource_center as rc

        with transaction.atomic():
            spec = rc.get_spec("groups", request.user)
            locked = rc.lock(spec, group_id)
            _collector, plan = rc.build_deletion_plan(spec, locked, exam_records=True, assignments=True, dependency_mode="cascade")
            rc.delete(
                spec,
                locked,
                request.user,
                reason=_parse_reason(request.data if isinstance(request.data, dict) else {}, "Superadmin group delete"),
                exam_records=True,
                assignments=True,
                review_token=plan.get("review_token"),
                dependency_mode="cascade",
            )
        return Response(status=204)

    data = request.data if isinstance(request.data, dict) else {}
    fields: list[str] = []
    if "name" in data and isinstance(data["name"], str) and data["name"].strip():
        group.name = data["name"].strip()[:120]
        fields.append("name")
    if "status" in data and data["status"] in (StudentGroup.Status.ACTIVE, StudentGroup.Status.ARCHIVED):
        group.status = data["status"]
        fields.append("status")
    if "teacher_id" in data and data["teacher_id"] is not None:
        teacher = get_object_or_404(User, pk=_parse_int_id(data["teacher_id"], "teacher_id"))
        group.teacher = teacher
        fields.append("teacher")
    if "branch_id" in data:
        if data["branch_id"] in (None, ""):
            group.branch = None
        else:
            group.branch = get_object_or_404(CenterBranch, pk=_parse_int_id(data["branch_id"], "branch_id"))
        fields.append("branch")
    if "monthly_fee" in data and not isinstance(data["monthly_fee"], bool):
        try:
            group.monthly_fee = max(0, int(data["monthly_fee"]))
            fields.append("monthly_fee")
        except (ValueError, TypeError):
            return Response({"detail": "Invalid monthly_fee."}, status=400)
    if fields:
        group.save(update_fields=fields)
    return Response(
        {
            "id": group.pk,
            "name": group.name,
            "status": group.status,
            "is_active": group.is_active,
            "teacher_id": group.teacher_id,
            "branch_id": group.branch_id,
            "monthly_fee": getattr(group, "monthly_fee", 400000),
        }
    )
