"""Authorization and audit for platform-level role and account status changes."""

from django.db.models import Q
from django.http import Http404
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent, User


def lock_account_mutation(actor_id, target_id, *, new_role=None):
    """Call inside a transaction. Serialize changes to platform-admin accounts."""
    platform_users = Q(role=User.Role.ADMIN) | Q(is_superuser=True)
    accounts = {
        user.pk: user for user in User.objects.select_for_update().filter(
            platform_users | Q(pk__in=(actor_id, target_id)),
        ).order_by("pk")
    }
    actor = accounts.get(actor_id)
    if not is_platform_admin(actor):
        raise PermissionDenied()
    target = accounts.get(target_id)
    if target is None:
        raise Http404
    if actor.pk == target.pk:
        raise ValidationError({"detail": "You cannot change your own administrative role or account status."})
    if (target.role == User.Role.ADMIN or target.is_superuser or new_role == User.Role.ADMIN) and not actor.is_superuser:
        raise PermissionDenied("Only a platform superuser can change platform administrator accounts.")
    return actor, target


def revoke_account_sessions(user):
    """Persist this version with the account change in the same transaction."""
    user.session_version += 1
    token_ids = OutstandingToken.objects.filter(user=user, blacklistedtoken__isnull=True).values_list("pk", flat=True)
    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token_id=token_id) for token_id in token_ids], ignore_conflicts=True,
    )


def record_account_change(actor, target, action, **details):
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=target.pk, action=action, details=details,
    )
