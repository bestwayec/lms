"""Authorization and audit for platform-level role and account status changes."""

from django.db import router
from django.db.models import Q, QuerySet
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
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


_REMOVABLE_ACCOUNT_DATA = {
    "accounts.user", "accounts.profile", "accounts.teacherprofile",
    "accounts.telegramlinkchallenge", "attendance.notificationpreference",
    "notifications.pushsubscription", "notifications.telegramauthtoken",
    "accounts.user_groups", "accounts.user_user_permissions",
}


def account_removal_review(target):
    """Allow removal of inactive, unused teacher/student accounts only."""
    from apps.courses.models import Homework, StudentGroup
    from apps.tests.models import Test

    groups = StudentGroup.objects.filter(Q(teacher=target) | Q(students=target)).distinct()
    impact = {
        "groups": groups.count(),
        "tests": Test.objects.filter(Q(created_by=target) | Q(course__teacher=target)).distinct().count(),
        "assignments": Homework.objects.filter(Q(created_by=target) | Q(student=target) | Q(group__in=groups)).distinct().count(),
        "students": User.objects.filter(student_groups__in=groups.filter(teacher=target)).distinct().count(),
    }
    if target.is_superuser or target.is_staff or target.role not in (User.Role.TEACHER, User.Role.STUDENT):
        return None, impact, "protected_account"
    if target.is_active:
        return None, impact, "account_active"
    if any(impact.values()):
        return None, impact, "retained_history"

    profile = getattr(target, "teacher_profile", None)
    if profile and (profile.pro_quota_balance or profile.premium_quota_balance):
        return None, impact, "retained_history"

    collector = Collector(using=router.db_for_write(User, instance=target))
    try:
        collector.collect([target])
    except (ProtectedError, RestrictedError):
        return None, impact, "retained_history"
    if any(model._meta.label_lower not in _REMOVABLE_ACCOUNT_DATA for model in collector.data):
        return None, impact, "retained_history"
    fast_deletes = []
    for queryset in collector.fast_deletes:
        if queryset.model._meta.label_lower in _REMOVABLE_ACCOUNT_DATA:
            fast_deletes.append(queryset)
        elif queryset.exists():
            return None, impact, "retained_history"
    collector.fast_deletes = fast_deletes
    for (field, value), batches in list(collector.field_updates.items()):
        if field.model._meta.label_lower == "token_blacklist.outstandingtoken":
            continue
        if any(batch.exists() if isinstance(batch, QuerySet) else bool(batch) for batch in batches):
            return None, impact, "retained_history"
        del collector.field_updates[(field, value)]
    return collector, impact, "eligible"
