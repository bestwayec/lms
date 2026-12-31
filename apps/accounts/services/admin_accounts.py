"""Authorization and audit for platform-level role and account status changes."""

from django.db import router, transaction
from django.db.models import Q, QuerySet
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
from django.http import Http404
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent, User


def lock_account_mutation(actor_id, target_id, *, new_role=None):
    """Call inside a transaction. Serialize changes to platform-admin accounts."""
    actor, targets = lock_account_mutations(actor_id, [target_id])
    target = targets[0]
    if new_role == User.Role.ADMIN and not actor.is_superuser:
        raise PermissionDenied("Only a platform superuser can change platform administrator accounts.")
    return actor, target


def lock_account_mutations(actor_id, target_ids):
    """Lock all requested and privileged accounts in one stable order."""
    platform_users = Q(role=User.Role.ADMIN) | Q(is_superuser=True)
    accounts = {
        user.pk: user for user in User.objects.select_for_update().filter(
            platform_users | Q(pk__in=[actor_id, *target_ids]),
        ).order_by("pk")
    }
    actor = accounts.get(actor_id)
    if not is_platform_admin(actor):
        raise PermissionDenied()
    try:
        targets = [accounts[i] for i in target_ids]
    except KeyError as exc:
        raise Http404 from exc
    for target in targets:
        _check_account_mutation(actor, target)
        if target.is_superuser and target.is_active:
            remaining = [
                user for user in accounts.values()
                if user.is_superuser and user.is_active and user.pk not in target_ids
            ]
            if not remaining:
                raise ValidationError({"detail": "The last active platform superuser must be kept."})
    return actor, targets


def _check_account_mutation(actor, target):
    if is_system_account(target):
        raise ValidationError({"code": "system_account", "detail": "This Arena service identity is managed by server configuration."})
    if actor.pk == target.pk:
        raise ValidationError({"detail": "You cannot change your own administrative role or account status."})
    if (target.role == User.Role.ADMIN or target.is_superuser) and not actor.is_superuser:
        raise PermissionDenied("Only a platform superuser can change platform administrator accounts.")


def revoke_account_sessions(user):
    """Persist this version with the account change in the same transaction."""
    from apps.accounts.services.session_tokens import disconnect_account_sockets

    user.session_version += 1
    transaction.on_commit(lambda: disconnect_account_sockets(user.pk))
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



def is_system_account(user):
    from apps.arena.services import _get_bot_email

    return user.is_bot or user.email.casefold() == _get_bot_email().casefold()


_TRANSFERABLE_ACCOUNT_FIELDS = {
    "courses.course": {"teacher"},
    "courses.studentgroup": {"teacher"},
    "tests.test": {"created_by"},
}


def account_dependency_report(target, *, code):
    """Read direct dependency counts by model and identify authorized remedies."""
    from django.conf import settings

    from apps.arena.models import ArenaAnswerLog, ArenaRoom
    from apps.panel.resource_center import AUDIT, FINANCIAL

    system = is_system_account(target)
    human = not system and not (target.is_staff or target.is_superuser) and target.role in (
        User.Role.TEACHER, User.Role.STUDENT,
    )
    db = router.db_for_write(User, instance=target)
    by_model = {}
    for relation in User._meta.related_objects:
        if not relation.many_to_many:
            by_model.setdefault(relation.related_model, []).append(relation.field)
    rows = []
    for model, fields in sorted(by_model.items(), key=lambda item: item[0]._meta.label_lower):
        label = model._meta.label_lower
        query = model._base_manager.using(db)
        matches = Q()
        for field in fields:
            matches |= Q(**{field.attname: field.target_field.value_from_object(target)})
        count = query.filter(matches).count()
        if not count:
            continue
        ownership = _TRANSFERABLE_ACCOUNT_FIELDS.get(label, set())
        transferable = human and any(
            field.name in ownership
            and query.filter(**{field.attname: field.target_field.value_from_object(target)}).exists()
            for field in fields
        )
        if label in FINANCIAL:
            policy = "financial"
        elif label in AUDIT or label == "token_blacklist.outstandingtoken":
            policy = "audit"
        elif label in _REMOVABLE_ACCOUNT_DATA:
            policy = "disposable"
        elif label.startswith("arena."):
            policy = "arena_history"
        else:
            policy = "retained"
        rows.append({
            "type": label, "count": count, "policy": policy,
            "can_remove": human and policy == "disposable",
            "can_transfer": transferable,
            "can_anonymize": human and policy != "disposable",
        })

    # M2M memberships and append-only audit IDs are deliberately not User FKs.
    explicit_rows = [
        ("courses.classroom_membership", target.student_groups.count(), "retained"),
        ("accounts.administrativeauditevent", AdministrativeAuditEvent.objects.using(db).filter(
            Q(subject_id=target.pk) | Q(actor_id=target.pk),
        ).count(), "audit"),
        ("accounts.telegram_identity", int(bool(target.telegram_chat_id)), "disposable"),
    ]
    rooms = ArenaRoom.objects.using(db).filter(Q(player1=target) | Q(player2=target))
    explicit_rows.append(("arena.arenaanswerlog", ArenaAnswerLog.objects.using(db).filter(room__in=rooms).count(), "arena_history"))
    profile = getattr(target, "teacher_profile", None)
    quotas = {
        "pro_quota_balance": int(profile.pro_quota_balance or 0),
        "premium_quota_balance": int(profile.premium_quota_balance or 0),
    } if profile else None
    for label, count, policy in explicit_rows:
        if count:
            rows.append({
                "type": label, "count": count, "policy": policy,
                "can_remove": human and policy == "disposable",
                "can_transfer": False, "can_anonymize": human,
            })

    actions = []
    if human and not target.anonymized_at:
        actions.append("revoke_sessions")
        actions.append("archive" if target.is_active else "restore")
        if any(row["can_transfer"] for row in rows):
            actions.append("reassign")
        elif code == "retained_history":
            actions.append("anonymize")
        if target.telegram_chat_id and (target.has_usable_password() or target.google_id):
            actions.append("telegram")
        if target.role == User.Role.STUDENT and target.is_active and target.student_groups.exists():
            actions.append("transfer")
    return {
        "dependencies": rows,
        "quotas": quotas,
        "actions": actions,
        "system": {
            "kind": "arena",
            "fallback_enabled": settings.ARENA_BOT_ENABLED,
        } if system else None,
    }

def account_removal_digest(target, impact, code, *, force: bool = False) -> str:
    """Deterministic digest over the target account's state and deletion impact."""
    from hashlib import sha256

    report = account_dependency_report(target, code=code)
    h = sha256(
        f"user:{target.pk}:{target.role}:{int(target.is_active)}:{int(target.is_staff)}:"
        f"{int(target.is_superuser)}:{target.session_version}:{code}:force={int(force)}".encode("utf-8")
    )
    for key in sorted(impact):
        h.update(f"|imp:{key}={impact[key]}".encode("utf-8"))
    for row in sorted(report["dependencies"], key=lambda r: r["type"]):
        h.update(f"|dep:{row['type']}={row['count']}:{row['policy']}".encode("utf-8"))
    return h.hexdigest()


ACCOUNT_REMOVAL_SALT = "reviewed-account-removal"


def account_removal_review_token(target, impact, code, *, force: bool = False) -> str:
    from django.core import signing

    return signing.dumps(
        {
            "user_id": target.pk,
            "code": code,
            "force": bool(force),
            "digest": account_removal_digest(target, impact, code, force=force),
        },
        salt=ACCOUNT_REMOVAL_SALT,
    )


def verify_account_removal_review_token(
    token: str, target, impact, code, *, force: bool = False, max_age: int = 900
) -> bool:
    from django.core import signing

    if not isinstance(token, str) or not token:
        return False
    try:
        payload = signing.loads(token, salt=ACCOUNT_REMOVAL_SALT, max_age=max_age)
    except (signing.BadSignature, TypeError, ValueError):
        return False
    return (
        isinstance(payload, dict)
        and payload.get("user_id") == target.pk
        and payload.get("code") == code
        and bool(payload.get("force", False)) == bool(force)
        and payload.get("digest") == account_removal_digest(target, impact, code, force=force)
    )


class _ForceAccountDeleteSentinel:
    """Marker returned by account_removal_review(..., force=True) for superadmin cascade deletion."""


def account_removal_review(target, *, actor=None, force: bool = False):
    """Allow removal of inactive, unused teacher/student accounts, eligible admin accounts, or superuser force deletion."""
    from apps.courses.models import Homework, StudentGroup
    from apps.tests.models import Test

    groups = StudentGroup.objects.filter(Q(teacher=target) | Q(students=target)).distinct()
    impact = {
        "groups": groups.count(),
        "tests": Test.objects.filter(Q(created_by=target) | Q(course__teacher=target)).distinct().count(),
        "assignments": Homework.objects.filter(Q(created_by=target) | Q(student=target) | Q(group__in=groups)).distinct().count(),
        "students": User.objects.filter(student_groups__in=groups.filter(teacher=target)).distinct().count(),
    }
    if is_system_account(target):
        return None, impact, "system_account"
    is_privileged = target.is_superuser or target.is_staff or target.role == User.Role.ADMIN
    if actor is not None and actor.pk == target.pk:
        return None, impact, "protected_account"
    if is_privileged:
        if actor is None or not getattr(actor, "is_superuser", False):
            return None, impact, "protected_account"
        if target.is_superuser and not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target.pk).exists():
            return None, impact, "last_superadmin"
    elif target.role not in (User.Role.TEACHER, User.Role.STUDENT, User.Role.CENTER_ADMIN, User.Role.PARENT):
        return None, impact, "protected_account"

    if force and actor is not None and getattr(actor, "is_superuser", False):
        return _ForceAccountDeleteSentinel(), impact, "force_eligible"

    if target.role not in (User.Role.TEACHER, User.Role.STUDENT) and not is_privileged:
        return None, impact, "protected_account"
    if target.is_active:
        return None, impact, "account_active"
    if is_privileged and AdministrativeAuditEvent.objects.filter(actor_id=target.pk).exists():
        return None, impact, "retained_audit_actor"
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
        if field.model._meta.label_lower == "token_blacklist.outstandingtoken" or (
            field.model._meta.label_lower == "tests.studiodraftrevision" and field.name == "saved_by" and value is None
        ):
            continue
        if any(batch.exists() if isinstance(batch, QuerySet) else bool(batch) for batch in batches):
            return None, impact, "retained_history"
        del collector.field_updates[(field, value)]
    return collector, impact, "eligible"


def _purge_audit_events_by_ids(event_ids: list[int]) -> int:
    """Superuser-only transactional removal of AdministrativeAuditEvent rows (bypasses append-only guard)."""
    if not event_ids:
        return 0
    from django.db import connection

    table = AdministrativeAuditEvent._meta.db_table
    placeholders = ", ".join(["%s"] * len(event_ids))
    with connection.cursor() as cursor:
        cursor.execute(f"DELETE FROM {table} WHERE id IN ({placeholders})", event_ids)
        return cursor.rowcount


def _safe_delete_field_file(field_file) -> None:
    """Delete a stored FileField/ImageField safely, ignoring missing files on disk."""
    if not field_file or not getattr(field_file, "name", ""):
        return
    try:
        storage = field_file.storage
        name = field_file.name
        if storage.exists(name):
            storage.delete(name)
    except (FileNotFoundError, OSError):
        pass


def force_delete_account(
    target,
    *,
    actor,
    reason: str,
    impact: dict[str, int],
    purge_finance_and_audit: bool = False,
) -> None:
    """Superadmin-only hard delete for an account and its blocking/protected relations inside an atomic tx."""
    from apps.courses.models import ClassroomTelegramMember, Course, Homework, StudentGroup
    from apps.organizations.models import CenterBranch, LearningCenter
    from apps.results.models import Certificate, RashCertificateHistory, Result
    from apps.tests.models import (
        RashCalibration,
        RashEditorialDecision,
        RashExamPackage,
        RashImportRecord,
        RashResultRevision,
        Test,
        TestAttempt,
    )

    if not getattr(actor, "is_superuser", False) or actor.pk == target.pk or is_system_account(target):
        raise PermissionDenied("Only a platform superuser can force-delete other non-system accounts.")
    if purge_finance_and_audit and not getattr(actor, "is_superuser", False):
        raise PermissionDenied("Only a platform superuser can purge finance and audit records.")
    if target.is_superuser and not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target.pk).exists():
        raise ValidationError({"detail": "The last active platform superuser must be kept."})

    revoke_account_sessions(target)

    # Preserve centers while detaching/transferring governance to acting superadmin
    LearningCenter.objects.filter(owner=target).update(owner=actor)
    CenterBranch.objects.filter(director=target).update(director=None)

    # Clean up stored media files owned by this account safely (ignore missing files on disk)
    from apps.essays.models import EssayTopic, TeacherReview

    for review in TeacherReview.objects.filter(submission__student=target).only("id", "voice_feedback"):
        if review.voice_feedback:
            _safe_delete_field_file(review.voice_feedback)
    for topic in EssayTopic.objects.filter(created_by=target).only("id", "stimulus_image"):
        if topic.stimulus_image:
            _safe_delete_field_file(topic.stimulus_image)

    # Remove group memberships and owned courses/groups/tests + resolve PROTECT links
    target.student_groups.clear()
    owned_test_ids = list(
        Test.objects.filter(Q(created_by=target) | Q(course__teacher=target)).values_list("pk", flat=True)
    )
    owned_group_ids = list(StudentGroup.objects.filter(teacher=target).values_list("pk", flat=True))

    # Clear Certificate & Result PROTECT links on RashResultRevision (including voided results)
    related_results = Result.all_objects.filter(Q(student=target) | Q(test_id__in=owned_test_ids))
    related_result_ids = list(related_results.values_list("pk", flat=True))
    Certificate.objects.filter(
        Q(result_id__in=related_result_ids)
        | Q(rash_revision__result_id__in=related_result_ids)
        | Q(rash_revision__calibration__package__test_id__in=owned_test_ids)
    ).delete()
    RashCertificateHistory.objects.filter(
        Q(revision__result_id__in=related_result_ids)
        | Q(revision__calibration__package__test_id__in=owned_test_ids)
    ).delete()
    RashResultRevision.objects.filter(
        Q(result_id__in=related_result_ids)
        | Q(calibration__package__test_id__in=owned_test_ids)
    ).delete()

    # Clear RASH editorial/import/calibration PROTECT references
    RashEditorialDecision.objects.filter(Q(reviewer=target) | Q(package__test_id__in=owned_test_ids)).delete()
    RashCalibration.objects.filter(package__test_id__in=owned_test_ids).delete()
    RashCalibration.objects.filter(approved_by=target).update(approved_by=None)
    RashImportRecord.objects.filter(actor=target).delete()
    RashExamPackage.objects.filter(rubric_approved_by=target).update(rubric_approved_by=None)
    RashExamPackage.objects.filter(
        Q(test_id__in=owned_test_ids) | Q(supersedes__test_id__in=owned_test_ids)
    ).update(supersedes=None)
    RashExamPackage.objects.filter(test_id__in=owned_test_ids).delete()

    # Clean up PR #187 / #188 / #189 dependent tables
    from apps.tests.models import (
        ErrorNotebookEntry,
        ExamResultCertificate,
        NationalMockEvent,
        NationalMockRegistration,
        QuestionExplanationCache,
        TeacherTestAccessCode,
        TeacherTestAccessRedemption,
    )

    ExamResultCertificate.objects.filter(
        Q(user=target)
        | Q(result_id__in=related_result_ids)
        | Q(national_mock_event__created_by=target)
        | Q(national_mock_event__test_id__in=owned_test_ids)
    ).delete()
    NationalMockRegistration.objects.filter(
        Q(user=target) | Q(event__created_by=target) | Q(event__test_id__in=owned_test_ids)
    ).delete()
    NationalMockEvent.objects.filter(Q(created_by=target) | Q(test_id__in=owned_test_ids)).delete()
    if owned_test_ids:
        QuestionExplanationCache.objects.filter(question__test_id__in=owned_test_ids).delete()
    ErrorNotebookEntry.objects.filter(Q(user=target) | Q(source_test_id__in=owned_test_ids)).delete()
    TeacherTestAccessRedemption.objects.filter(
        Q(student=target) | Q(access_code__teacher=target) | Q(access_code__test_id__in=owned_test_ids)
    ).delete()
    TeacherTestAccessCode.objects.filter(Q(teacher=target) | Q(test_id__in=owned_test_ids)).delete()

    # Delete owned attempts, results, homeworks, groups, tests, courses cleanly
    TestAttempt.objects.filter(Q(student=target) | Q(test_id__in=owned_test_ids)).delete()
    ClassroomTelegramMember.objects.filter(Q(user=target) | Q(group_id__in=owned_group_ids)).delete()
    Homework.objects.filter(
        Q(created_by=target) | Q(student=target) | Q(group_id__in=owned_group_ids) | Q(test_id__in=owned_test_ids)
    ).delete()
    Test.objects.filter(pk__in=owned_test_ids).delete()
    StudentGroup.objects.filter(pk__in=owned_group_ids).delete()
    Course.objects.filter(teacher=target).delete()

    if purge_finance_and_audit:
        from apps.payments.models import (
            EntitlementAuditLog,
            PaymentHistory,
            PaymentReceipt,
            PaymentRequest,
            PromoVoucher,
            SubscriptionOverride,
            TeacherSponsorship,
            TelegramOrder,
            UserSubscription,
        )

        # Safely clean up receipt files on disk before deleting DB rows
        for receipt in PaymentReceipt.objects.filter(user=target).only("id", "receipt_image"):
            _safe_delete_field_file(receipt.receipt_image)

        PaymentReceipt.objects.filter(user=target).delete()
        PaymentReceipt.objects.filter(reviewed_by=target).update(reviewed_by=None)
        PaymentRequest.objects.filter(user=target).delete()
        PaymentRequest.objects.filter(reviewed_by=target).update(reviewed_by=None)
        PaymentHistory.objects.filter(user=target).delete()
        TelegramOrder.objects.filter(user=target).delete()
        PromoVoucher.objects.filter(redeemed_by=target).update(redeemed_by=None)
        PromoVoucher.objects.filter(created_by=target).update(created_by=None)
        TeacherSponsorship.objects.filter(student=target).delete()
        TeacherSponsorship.objects.filter(approved_by=target).update(approved_by=None)
        SubscriptionOverride.objects.filter(user=target).delete()
        SubscriptionOverride.objects.filter(granted_by=target).update(granted_by=None)
        UserSubscription.objects.filter(user=target).delete()
        EntitlementAuditLog.objects.filter(student=target).delete()
        EntitlementAuditLog.objects.filter(actor=target).update(actor=None)
        audit_ids = list(
            AdministrativeAuditEvent.objects.filter(subject_id=target.pk).values_list("pk", flat=True)
        )
        _purge_audit_events_by_ids(audit_ids)
    else:
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=target.pk,
            action="account.force_delete",
            reason=reason,
            details={"role": target.role, "force": True, "reauthenticated": True, **impact},
        )
    target.delete()


# ---------------------------------------------------------------------------
# Teacher resource reassignment and account anonymization
# ---------------------------------------------------------------------------
def owned_resources(user):
    """Resources a teacher must hand over before their account can be removed or anonymized."""
    from apps.courses.models import Course, StudentGroup
    from apps.tests.models import Test

    return {
        "groups": StudentGroup.objects.filter(teacher=user).count(),
        "tests": Test.objects.filter(created_by=user).count(),
        "courses": Course.objects.filter(teacher=user).count(),
    }


def retained_records(user):
    """Academic and financial history kept when an account is anonymized."""
    from apps.courses.models import HomeworkSubmission
    from apps.payments.models import PaymentHistory
    from apps.results.models import ManualAssessmentResult, Result
    from apps.tests.models import TestAttempt

    return {
        "attempts": TestAttempt.objects.filter(student=user).count(),
        "results": Result.objects.filter(student=user).count(),
        "manual_results": ManualAssessmentResult.objects.filter(student=user).count(),
        "submissions": HomeworkSubmission.objects.filter(student=user).count(),
        "payments": PaymentHistory.objects.filter(user=user).count(),
    }


def _center_of(user):
    return user.learning_center_id or (user.branch.center_id if user.branch_id else None)


def reassign_teacher_resources(source, destination, actor, *, reason):
    """Move classrooms, authored tests, courses, assignments, topics and jobs to another teacher."""
    from apps.courses.group_service import transfer_group_teacher
    from apps.courses.models import Course, Homework, StudentGroup
    from apps.essays.models import EssayAssignment, EssaySubmission, EssayTopic
    from apps.tests.admin_test_service import transfer_test_ownership
    from apps.tests.models import ConversionJob, Test

    if source.pk == destination.pk:
        raise ValidationError({"detail": "Choose a different teacher."})
    if destination.role != User.Role.TEACHER or not destination.is_active or destination.anonymized_at or is_system_account(destination):
        raise ValidationError({"detail": "Resources can only be assigned to an active teacher."})
    source_center, destination_center = _center_of(source), _center_of(destination)
    if source_center and destination_center and source_center != destination_center:
        raise ValidationError({"detail": "The receiving teacher belongs to another learning center."})
    moved = {
        "groups": 0,
        "tests": 0,
        "courses": 0,
        "reviews": 0,
        "essay_topics": 0,
        "homeworks": 0,
        "essay_assignments": 0,
        "conversion_jobs": 0,
    }
    for group in StudentGroup.objects.select_for_update().filter(teacher=source).order_by("pk"):
        try:
            transfer_group_teacher(group, destination, actor)
        except Exception as exc:  # Django ValidationError/PermissionDenied carry the user-facing reason.
            raise ValidationError({"detail": f"{group.name}: {getattr(exc, 'messages', [str(exc)])[0]}"}) from exc
        moved["groups"] += 1
    # Courses first so course-scoped tests follow their course.
    moved["courses"] = Course.objects.filter(teacher=source).update(teacher=destination)
    for test in Test.objects.select_for_update().select_related("course").filter(created_by=source).order_by("pk"):
        try:
            transfer_test_ownership(test, destination, actor, reason=reason)
        except ValueError as exc:
            raise ValidationError({"detail": f"{test.title}: {exc}"}) from exc
        moved["tests"] += 1
    moved["reviews"] = EssaySubmission.objects.filter(
        status=EssaySubmission.Status.PENDING_TEACHER, assigned_reviewer=source,
    ).update(assigned_reviewer=destination)
    moved["essay_topics"] = EssayTopic.objects.filter(created_by=source).update(created_by=destination)
    moved["homeworks"] = Homework.objects.filter(created_by=source).update(created_by=destination)
    moved["essay_assignments"] = EssayAssignment.objects.filter(assigned_by=source).update(assigned_by=destination)
    moved["conversion_jobs"] = ConversionJob.objects.filter(owner=source).update(owner=destination)
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=source.pk, action="account.resources_reassigned", reason=reason,
        details={"destination_id": destination.pk, **moved},
    )
    return moved


def anonymization_review(target):
    """Explain whether personal data can be removed while history is retained."""
    owned = owned_resources(target)
    if is_system_account(target):
        code = "system_account"
    elif target.is_superuser or target.is_staff or target.role not in (User.Role.TEACHER, User.Role.STUDENT):
        code = "protected_account"
    elif target.anonymized_at:
        code = "already_anonymized"
    elif any(owned.values()):
        code = "owns_resources"
    else:
        code = "eligible"
    return {"eligible": code == "eligible", "code": code, "owned": owned, "retained": retained_records(target)}


def anonymize_account(target, actor, *, reason):
    """Remove personal data, keep academic, payment and audit history. Call with target locked."""
    from django.utils import timezone

    from apps.courses.group_service import remove_student_from_group
    from apps.notifications.models import PushSubscription, TelegramAuthToken

    review = anonymization_review(target)
    if not review["eligible"]:
        raise ValidationError({"detail": "This account cannot be anonymized.", "code": review["code"]})
    for group in target.student_groups.all():
        remove_student_from_group(group, target, actor=actor, reason="account_anonymized")
    TelegramAuthToken.objects.filter(user=target).delete()
    target.telegram_link_challenges.all().delete()
    PushSubscription.objects.filter(user=target).delete()
    profile = getattr(target, "profile", None)
    if profile is not None:
        for image in ("avatar", "center_logo"):
            field = getattr(profile, image, None)
            if field:
                field.delete(save=False)
        profile.phone = ""
        profile.bio = ""
        profile.date_of_birth = None
        profile.leaderboard_pseudonym = ""
        profile.leaderboard_opt_in = False
        profile.center_name = ""
        profile.save()
    target.first_name = ""
    target.last_name = ""
    target.email = f"anonymized-{target.pk}@deleted.invalid"
    target.telegram_chat_id = None
    target.telegram_username = None
    target.telegram_identity_verified_at = None
    target.google_id = None
    target.referral_code = None
    target.ban_reason = ""
    target.is_active = False
    target.anonymized_at = timezone.now()
    target.set_unusable_password()
    revoke_account_sessions(target)
    target.save()
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=target.pk, action="account.anonymized", reason=reason,
        details={"role": target.role, "retained": review["retained"]},
    )
    return review["retained"]


def retire_or_replace_service_account(
    target,
    actor,
    *,
    reason: str,
    replacement_email: str | None = None,
) -> dict:
    """Safely retire (and optionally replace) a service/bot account while keeping historical logs."""
    if not (actor.is_active and actor.is_superuser):
        raise PermissionDenied("Only a platform superuser can retire or replace service accounts.")
    if not is_system_account(target):
        raise ValidationError({"code": "not_service_account", "detail": "Target account is not a service/bot identity."})

    replacement_id = None
    replacement_created = False
    clean_email = (replacement_email or "").strip().lower()
    if clean_email:
        if clean_email == target.email.casefold():
            raise ValidationError({"detail": "Replacement email must differ from the retiring service account."})
        replacement, replacement_created = User.objects.get_or_create(
            email=clean_email,
            defaults={
                "first_name": target.first_name or "Arena",
                "last_name": target.last_name or "Service",
                "role": target.role,
                "is_bot": True,
                "is_active": True,
            },
        )
        if replacement_created:
            replacement.set_unusable_password()
            replacement.save(update_fields=["password"])
        elif not replacement.is_bot:
            raise ValidationError({"detail": "Replacement email belongs to a non-service user account."})
        else:
            replacement.is_active = True
            replacement.save(update_fields=["is_active"])
        replacement_id = replacement.pk

    was_active = bool(target.is_active)
    target.is_active = False
    target.set_unusable_password()
    revoke_account_sessions(target)
    target.save(update_fields=["is_active", "password", "session_version"])

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=target.pk,
        action="account.service_retired",
        reason=reason[:500],
        details={
            "email": target.email,
            "was_active": was_active,
            "replacement_user_id": replacement_id,
            "replacement_email": clean_email or None,
            "replacement_created": replacement_created,
        },
    )
    return {
        "retired_user_id": target.pk,
        "retired_email": target.email,
        "was_active": was_active,
        "replacement_user_id": replacement_id,
        "replacement_email": clean_email or None,
        "replacement_created": replacement_created,
    }
