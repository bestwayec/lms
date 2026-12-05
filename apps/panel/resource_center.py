"""Platform-wide resource management for the genuine platform superadmin.

One registry describes every manageable resource: how it is listed, edited,
archived and restored, who may own it, and how its dependencies are reviewed
before permanent deletion. Deletion plans are computed with Django's own
``Collector`` so the review shows exactly the rows that the database would
remove, detach or refuse to remove.

Dependencies fall into five categories:

``removed``    ordinary dependent rows deleted together with the resource
               (sections, choices, invitations, unused assignments, logs).
``detached``   rows that stay but lose their link (``SET_NULL``).
``history``    student academic history (attempts, results, submissions,
               attendance). It is preserved: archive the resource instead, or
               anonymize the account that owns it.
``financial``  payments, invoices, subscriptions and receipts. Always retained.
``audit``      append-only audit trails. Always retained.
``identity``   user accounts other than the target. Never deleted as a side
               effect; members are detached instead.

Permanent deletion is allowed only when the plan contains ``removed`` and
non-identity ``detached`` rows. Every destructive action runs inside the
caller's transaction with the root row locked and the plan recomputed, and
writes an ``AdministrativeAuditEvent``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
from typing import Any, Callable
from urllib.parse import urlencode

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models, router
from django.db.models import Q, QuerySet
from django.db.models.deletion import Collector, ProtectedError, RestrictedError

from apps.accounts.models import AdministrativeAuditEvent

User = get_user_model()

FINANCIAL = frozenset({
    "payments.usersubscription", "payments.subscriptionusage", "payments.subscriptionoverride",
    "payments.teachersponsorship", "payments.telegramorder", "payments.paymenthistory",
    "payments.paymentrequest", "payments.paymentreceipt", "subscriptions.paymentreceipt",
    "subscriptions.fraudlog", "tuition.studenttuitionagreement", "tuition.courseinvoice",
    "tuition.coursepayment", "tuition.paymentreminderlog", "tuition.studenttuition",
})
AUDIT = frozenset({
    "accounts.administrativeauditevent", "attendance.attendanceauditlog",
    "tuition.tuitionauditlog", "payments.entitlementauditlog", "admin.logentry",
})
HISTORY = frozenset({
    "tests.testattempt", "tests.studentanswer", "tests.gapresponse", "tests.matchingresponse",
    "tests.examwrittenbridge", "tests.attemptsectionprogress", "tests.reviewcard",
    "tests.learninggoal", "results.result", "results.resultsectionscore", "results.certificate", "results.manualassessmentresult",
    "essays.essaysubmission", "essays.aievaluation", "essays.teacherreview",
    "essays.essaycriterionscore", "courses.homeworksubmission", "courses.enrollment",
    "attendance.attendancerecord", "attendance.classroomobservation",
    "speaking.speakingsubmission", "arena.arenaanswerlog", "arena.arenaplayer",
    "arena.tournamentparticipant", "games.usergamescore", "games.usergamecompletion",
    "games.userbadge", "games.userchallenge", "vocabulary.grammarattempt",
    "vocabulary.studentwordmistake", "accounts.educationalxpevent",
    "tests.rashcalibration", "tests.rashresultrevision",
    "weekly_reports.weeklystudentreport", "weekly_reports.weeklygroupreport",
    "weekly_reports.weeklyreportdelivery",
})
IDENTITY = frozenset({"accounts.user", "accounts.profile", "accounts.teacherprofile"})
BLOCKING = ("history", "financial", "audit", "identity", "protected", "guard")

MAX_BULK = 100


class ResourceError(ValueError):
    """A request the registry refuses; the message is shown to the admin."""

    def __init__(self, message: str, *, code: str = "invalid", status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class ArchiveRule:
    field: str
    archived: Any
    restored: Any
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ResourceSpec:
    key: str
    model_label: str
    title_field: str
    search_fields: tuple[str, ...]
    list_fields: tuple[str, ...] = ()
    archive: ArchiveRule | None = None
    owner_field: str | None = None
    owner_roles: tuple[str, ...] = ("teacher", "admin")
    editable: tuple[str, ...] = ()
    creatable: bool = False
    create_integer_fields: tuple[str, ...] = ()
    editor_route: str = ""
    guard: Callable[[Any], list[dict[str, Any]]] | None = None
    select_related: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()
    extra_remedies: tuple[str, ...] = ()
    superuser_only: bool = False

    @property
    def model(self) -> type[models.Model]:
        return apps.get_model(self.model_label)


# ---------------------------------------------------------------------------
# Resource-specific guards (run on top of the Collector review)
# ---------------------------------------------------------------------------
def _test_guard(test) -> list[dict[str, Any]]:
    from apps.tests.admin_test_service import check_safe_deletion

    permitted, message, _impact = check_safe_deletion(test, allow_archived=True)
    return [] if permitted else [{"code": "test_policy", "detail": message}]


def _question_guard(question) -> list[dict[str, Any]]:
    from apps.tests.models import TestAttempt

    if TestAttempt.objects.filter(test_id=question.test_id).exists():
        return [{
            "code": "assessment_locked",
            "detail": "The test already has attempts. Create a new version of the test instead of removing questions.",
        }]
    return []


def _group_guard(group):
    from apps.tests.models import TestAttempt
    from apps.tests.record_removal import related_attempts

    if related_attempts("groups", group).filter(status=TestAttempt.Status.IN_PROGRESS, voided_at__isnull=True).exists():
        return [{"code": "active_attempts", "detail": "End active attempts before deleting this classroom."}]
    return []


def _certificate_guard(certificate):
    if not certificate.result.certificate_withheld:
        return [{"code": "revoke_certificate_first", "detail": "Revoke the certificate before removing its record."}]
    return []


def _plan_guard(plan) -> list[dict[str, Any]]:
    if plan.is_active and plan.is_public:
        return [{"code": "plan_on_sale", "detail": "Deactivate the plan before deleting it."}]
    return []


def _center_guard(center) -> list[dict[str, Any]]:
    from apps.courses.models import StudentGroup

    groups = StudentGroup.objects.filter(branch__center=center).count()
    if groups:
        return [{
            "code": "center_groups",
            "detail": f"{groups} groups belong to this center's branches. Transfer or delete them first.",
        }]
    return []



def _conversion_is_active(job):
    return job.status in (job.Status.QUEUED, job.Status.RUNNING)


def _conversion_guard(job):
    if _conversion_is_active(job):
        return [{"code": "active_conversion", "detail": "Cancel this conversion job before deleting it."}]
    return []


def _cancel_conversion(job, actor, reason):
    previous = job.status
    job.status = job.Status.CANCELLED
    job.run_id = None
    job.expires_at = None
    job.save(update_fields=["status", "run_id", "expires_at", "updated_at"])
    return {"previous_status": previous}

def _subject_guard(subject) -> list[dict[str, Any]]:
    from apps.tests.models import Test

    used = Test.objects.filter(subject=subject.slug).count()
    if used:
        return [{"code": "subject_in_use", "detail": f"{used} tests use this subject. Deactivate it instead."}]
    return []


REGISTRY: dict[str, ResourceSpec] = {spec.key: spec for spec in (
    ResourceSpec(
        "groups", "courses.StudentGroup", "name", ("name", "invite_code", "teacher__email"),
        ("status", "subject", "teacher", "created_at"),
        archive=ArchiveRule("status", "archived", "active"), owner_field="teacher",
        editable=("name", "description", "max_students"), editor_route="/groups/manage/{id}",
        creatable=True, create_integer_fields=("teacher_id",),
        select_related=("teacher",), actions=("unlink_telegram", "detach_members"), guard=_group_guard,
    ),
    ResourceSpec(
        "centers", "organizations.LearningCenter", "name", ("name", "slug", "phone"),
        ("is_active", "owner", "created_at"),
        archive=ArchiveRule("is_active", False, True), owner_field="owner",
        owner_roles=("center_admin", "teacher", "admin"),
        editable=("name", "phone", "address", "student_seat_limit"), editor_route="/panel/branches",
        guard=_center_guard, select_related=("owner",), creatable=True, create_integer_fields=("owner_id",),
    ),
    ResourceSpec(
        "branches", "organizations.CenterBranch", "name", ("name", "branch_code", "region"),
        ("is_active", "center", "director", "created_at"),
        archive=ArchiveRule("is_active", False, True), owner_field="director",
        owner_roles=("center_admin", "teacher", "admin"),
        editable=("name", "region", "phone", "address"), editor_route="/panel/branches",
        select_related=("center", "director"), creatable=True, create_integer_fields=("center_id",),
    ),
    ResourceSpec(
        "courses", "courses.Course", "title", ("title", "slug", "teacher__email"),
        ("status", "subject", "teacher", "created_at"),
        archive=ArchiveRule("status", "archived", "draft"), owner_field="teacher",
        editable=("title", "description"), select_related=("teacher",), creatable=True,
        create_integer_fields=("teacher_id",),
    ),
    ResourceSpec(
        "subjects", "courses.Subject", "name", ("name", "slug"), ("is_active", "position", "created_at"),
        archive=ArchiveRule("is_active", False, True), editable=("name", "description", "position"),
        creatable=True, guard=_subject_guard,
    ),
    ResourceSpec(
        "topics", "courses.Category", "name", ("name", "slug"), ("parent",),
        editable=("name", "description"), creatable=True, select_related=("parent",),
    ),
    ResourceSpec(
        "tests", "tests.Test", "title", ("title", "created_by__email"),
        ("status", "subject", "exam_type", "created_by", "created_at"),
        owner_field="created_by", editable=("title", "description", "time_limit_minutes"),
        editor_route="/panel/tests/{id}/edit", guard=_test_guard, select_related=("created_by",),
    ),
    ResourceSpec(
        "questions", "tests.Question", "text", ("text",), ("test", "question_type", "position"),
        editor_route="/teacher/studio/{test_id}", guard=_question_guard, select_related=("test",),
    ),
    ResourceSpec(
        "exam_templates", "tests.ExamScoringProfile", "name", ("name", "version"),
        ("version", "is_active", "is_verified", "created_at"),
        editable=("name", "is_active"), archive=ArchiveRule("is_active", False, True),
    ),
    ResourceSpec(
        "assignments", "courses.Homework", "title", ("title", "group__name"),
        ("status", "content_type", "group", "due_date", "created_at"),
        archive=ArchiveRule("status", "archived", "active"), owner_field="created_by",
        editable=("title", "description"), select_related=("group", "created_by"),
    ),
    ResourceSpec(
        "essay_assignments", "essays.EssayAssignment", "instructions", ("topic__title", "group__name"),
        ("is_active", "topic", "group", "due_at", "created_at"),
        archive=ArchiveRule("is_active", False, True), owner_field="assigned_by",
        select_related=("topic", "group"),
    ),
    ResourceSpec(
        "modules", "courses.Module", "title", ("title", "course__title"), ("course", "position"),
        editable=("title", "description", "position"), select_related=("course",), creatable=True,
        create_integer_fields=("course_id",),
    ),
    ResourceSpec(
        "lessons", "courses.Lesson", "title", ("title",), ("content_type", "module", "position"),
        editable=("title", "position"), select_related=("module",), creatable=True,
        create_integer_fields=("module_id",),
    ),
    ResourceSpec(
        "essay_topics", "essays.EssayTopic", "title", ("title", "category"),
        ("subject", "rubric_type", "is_active", "created_at"),
        archive=ArchiveRule("is_active", False, True), owner_field="created_by",
        editable=("title", "description"), editor_route="/panel/topics",
    ),
    ResourceSpec(
        "speaking_topics", "speaking.SpeakingTopic", "title", ("title",), (),
        archive=None,
    ),
    ResourceSpec(
        "vocabulary_packs", "vocabulary.VocabularyPack", "title", ("title",), (),
    ),
    ResourceSpec(
        "feedback", "notifications.UserFeedback", "message", ("message", "user_name"),
        ("status", "category", "rating", "created_at"),
        archive=ArchiveRule("status", "resolved", "new", {"is_published": False}),
        editor_route="/panel/feedback",
    ),
    ResourceSpec(
        "notifications", "notifications.NotificationLog", "title", ("title", "recipient__email"),
        ("channel", "status", "notification_type", "created_at"), select_related=("recipient",),
    ),
    ResourceSpec(
        "outbox_messages", "notifications.OutboxMessage", "event", ("event", "dedup_key", "recipient__email"),
        ("status", "attempts", "next_attempt_at", "sent_at"), select_related=("recipient",),
        superuser_only=True,
    ),
    ResourceSpec(
        "telegram_members", "courses.ClassroomTelegramMember", "telegram_user_id", ("group__name",),
        ("group", "status", "user", "last_event_at"), select_related=("group", "user"),
    ),
    ResourceSpec(
        "attempts", "tests.TestAttempt", "test", ("test__title", "student__email"),
        ("student", "status", "started_at", "voided_at"), select_related=("test", "student"),
        editor_route="/panel/tests/{test_id}/attempts", extra_remedies=("void_attempt",), actions=("terminate_attempt",),
    ),
    ResourceSpec(
        "results", "results.Result", "test", ("test__title", "student__email"),
        ("student", "percentage", "grading_status", "calculated_at"), select_related=("test", "student"),
        editor_route="/panel/tests/{test_id}/attempts", extra_remedies=("void_attempt",),
    ),
    ResourceSpec(
        "certificates", "results.Certificate", "certificate_number", ("certificate_number", "test__title", "student__email"),
        ("student", "test", "status", "issued_at"), select_related=("student", "test", "result"), guard=_certificate_guard,
        actions=("revoke_certificate",),
    ),
    ResourceSpec(
        "manual_results", "results.ManualAssessmentResult", "assessment_label",
        ("assessment_label", "source", "student__email"),
        ("student", "source", "assessed_on", "score", "max_score", "criteria", "recorded_by"),
        editable=("assessed_on", "source", "score", "max_score", "criteria"), creatable=True,
        create_integer_fields=("student_id", "test_id", "profile_id"), select_related=("student", "recorded_by"),
        superuser_only=True,
    ),
    ResourceSpec(
        "rash_packages", "tests.RashExamPackage", "identifier", ("identifier", "test__title"),
        ("subject", "mode", "revision", "review_confirmed", "superseded_at"),
        editable=("distribution_confirmed", "classroom_distribution_confirmed"),
        select_related=("test",), editor_route="/panel/rash", superuser_only=True,
    ),
    ResourceSpec(
        "rash_calibrations", "tests.RashCalibration", "version", ("version", "package__identifier"),
        ("subject", "status", "model_type", "eligible_count", "synthetic", "approved_at"),
        select_related=("package",), editor_route="/panel/rash", superuser_only=True,
    ),
    ResourceSpec(
        "rash_revisions", "tests.RashResultRevision", "state", ("result__student__email", "level"),
        ("state", "scoring_tier", "score", "level", "theta", "created_at"),
        select_related=("result", "result__student"), superuser_only=True,
    ),
    ResourceSpec(
        "rash_imports", "tests.RashImportRecord", "filename", ("filename", "source_format"),
        ("mode", "status", "dry_run", "created_at"), superuser_only=True,
    ),
    ResourceSpec(
        "conversion_jobs", "tests.ConversionJob", "subject", ("subject", "mode", "owner__email"),
        ("status", "mode", "completed_sources", "total_sources", "owner", "created_at"),
        owner_field="owner", select_related=("owner",), guard=_conversion_guard, actions=("cancel_conversion",),
    ),
    ResourceSpec(
        "weekly_group_reports", "weekly_reports.WeeklyGroupReport", "period_label", ("group__name", "period_label"),
        ("group", "version", "is_current", "is_stale", "stale_reason", "generated_at"),
        select_related=("group",), superuser_only=True,
    ),
    ResourceSpec(
        "weekly_student_reports", "weekly_reports.WeeklyStudentReport", "period_label", ("student__email", "period_label"),
        ("student", "version", "is_current", "is_stale", "stale_reason", "generated_at"),
        select_related=("student",), superuser_only=True,
    ),
    ResourceSpec(
        "arena_rooms", "arena.ArenaRoom", "room_code", ("room_code", "player1__email", "player2__email"),
        ("status", "mode", "player1", "player2", "created_at"),
        select_related=("player1", "player2"), superuser_only=True,
    ),
    ResourceSpec(
        "attendance_sessions", "attendance.AttendanceSession", "title", ("title", "group__name", "teacher__email"),
        ("group", "teacher", "lesson_date", "status"),
        owner_field="teacher", select_related=("group", "teacher"), superuser_only=True,
        editable=("title", "lesson_date"), creatable=True, create_integer_fields=("group_id",),
    ),
    ResourceSpec(
        "plans", "payments.SubscriptionPlan", "name", ("name", "plan_type"),
        ("plan_type", "is_active", "is_public", "price_monthly"),
        archive=ArchiveRule("is_active", False, True, {"is_public": False}),
        editor_route="/panel/billing", guard=_plan_guard,
    ),
)}


def _unlink_telegram_available(group) -> bool:
    return bool(group.telegram_chat_id)


def _unlink_telegram(group, actor, reason: str) -> dict[str, Any]:
    from apps.courses.models import ClassroomTelegramMember

    previous = group.telegram_chat_id
    group.telegram_chat_id = None
    group.telegram_chat_title = ""
    group.save(update_fields=["telegram_chat_id", "telegram_chat_title"])
    removed, _ = ClassroomTelegramMember.objects.filter(group=group).delete()
    return {"previous_chat": previous, "presence_rows_removed": removed}


def _detach_members_available(group) -> bool:
    return group.students.exists()


def _detach_members(group, actor, reason: str) -> dict[str, Any]:
    count = group.students.count()
    group.students.clear()
    return {"detached_members": count}


def _attempt_is_active(attempt):
    return attempt.status == attempt.Status.IN_PROGRESS and not attempt.voided_at


def _terminate_attempt(attempt, actor, reason):
    from django.utils import timezone
    from apps.tests.reconciliation import reconcile_academic_change

    attempt.status = attempt.Status.CANCELLED
    attempt.voided_at = timezone.now()
    attempt.void_reason = reason
    attempt.is_passed = False
    attempt.save(update_fields=["status", "voided_at", "void_reason", "is_passed"])
    reconcile = reconcile_academic_change(
        attempt_ids=[attempt.pk],
        test_ids=[attempt.test_id],
        student_ids=[attempt.student_id],
        actor=actor,
        reason=reason,
    )
    return {"test_id": attempt.test_id, "student_id": attempt.student_id, **reconcile}


def _revoke_certificate(certificate, actor, reason):
    from django.utils import timezone

    result = certificate.result
    result.certificate_withheld = True
    result.save(update_fields=["certificate_withheld"])
    certificate.status = certificate.Status.REVOKED
    certificate.revoked_at = timezone.now()
    certificate.revoked_by = actor
    certificate.revocation_reason = reason[:500]
    certificate.save(update_fields=["status", "revoked_at", "revoked_by", "revocation_reason"])
    return {"certificate_number": certificate.certificate_number, "result_id": result.pk}


#: name -> (available(obj), run(obj, actor, reason)); every run is audited by ``run_action``.
ACTIONS: dict[str, tuple[Callable[[Any], bool], Callable[[Any, Any, str], dict[str, Any]]]] = {
    "unlink_telegram": (_unlink_telegram_available, _unlink_telegram),
    "detach_members": (_detach_members_available, _detach_members),
    "terminate_attempt": (_attempt_is_active, _terminate_attempt),
    "cancel_conversion": (_conversion_is_active, _cancel_conversion),
    "revoke_certificate": (lambda obj: obj.status != obj.Status.REVOKED, _revoke_certificate),
}
REAUTH_ACTIONS = {
    "terminate_attempt": "TERMINATE ATTEMPT",
    "cancel_conversion": "CANCEL CONVERSION",
    "revoke_certificate": "REVOKE CERTIFICATE",
    "detach_members": "DETACH MEMBERS",
}


def run_action(spec: ResourceSpec, obj, actor, name: str, *, reason: str) -> dict[str, Any]:
    if name not in spec.actions:
        raise ResourceError("Unknown action.", code="unknown_action", status=404)
    available, run = ACTIONS[name]
    if not available(obj):
        raise ResourceError("This action does not apply to the record.", code="not_applicable", status=409)
    outcome = run(obj, actor, reason)
    _audit(actor, obj, spec, name, reason, **{k: v for k, v in outcome.items() if isinstance(v, (int, str))})
    return outcome


def _available_specs() -> dict[str, ResourceSpec]:
    """Drop specs whose model or fields do not exist in this deployment."""
    result = {}
    for key, spec in REGISTRY.items():
        try:
            model = spec.model
            model._meta.get_field(spec.title_field)
        except (LookupError, Exception):  # noqa: BLE001 - optional apps/fields
            continue
        result[key] = spec
    return result


def get_spec(key: str, actor=None) -> ResourceSpec:
    spec = _available_specs().get(key)
    if spec is None:
        raise ResourceError("Unknown resource type.", code="unknown_resource", status=404)
    if spec.superuser_only and actor is not None and not actor.is_superuser:
        raise ResourceError("Platform superuser required.", code="superuser_required", status=403)
    return spec


# ---------------------------------------------------------------------------
# Listing and serialization
# ---------------------------------------------------------------------------
def _value(obj, name: str):
    value = getattr(obj, name, None)
    if isinstance(value, models.Model):
        return {"id": value.pk, "label": _label(value)}
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if name == "criteria" and isinstance(value, list):
        return "\n".join(f"{item['criterion']}: {item['score']} / {item['max_score']}" for item in value)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _label(obj) -> str:
    for attr in ("title", "name", "email", "text", "assessment_label", "certificate_number"):
        value = getattr(obj, attr, None)
        if isinstance(value, str) and value:
            return value[:120]
    return f"#{obj.pk}"


def _state(spec: ResourceSpec, obj) -> str:
    if spec.key == "tests":
        return "archived" if obj.status == "archived" else ("active" if obj.status == "published" else "draft")
    if spec.archive is None:
        return "active"
    return "archived" if getattr(obj, spec.archive.field) == spec.archive.archived else "active"


def serialize(spec: ResourceSpec, obj) -> dict[str, Any]:
    row = {
        "id": obj.pk,
        "title": str(getattr(obj, spec.title_field, "") or _label(obj))[:160],
        "state": _state(spec, obj),
        "fields": {name: _value(obj, name) for name in spec.list_fields if name != spec.owner_field},
        "editable": {name: getattr(obj, name) for name in spec.editable},
    }
    if spec.owner_field:
        owner = getattr(obj, spec.owner_field, None)
        row["owner"] = {"id": owner.pk, "label": owner.email or owner.get_full_name()} if owner else None
    if spec.editor_route:
        row["editor"] = spec.editor_route.format(id=obj.pk, test_id=getattr(obj, "test_id", ""))
    if spec.actions:
        row["actions"] = [name for name in spec.actions if ACTIONS[name][0](obj)]
    if spec.key == "manual_results":
        row["editable"]["criteria"] = "\n".join(
            f"{item['criterion']} | {item['score']} | {item['max_score']}" for item in obj.criteria
        )
    return row


def catalogue(actor=None) -> list[dict[str, Any]]:
    items = []
    for key, spec in _available_specs().items():
        if spec.superuser_only and actor is not None and not actor.is_superuser:
            continue
        model = spec.model
        items.append({
            "key": key,
            "count": model._default_manager.count(),
            "archivable": spec.archive is not None or key == "tests",
            "transferable": bool(spec.owner_field),
            "creatable": spec.creatable,
            "create_integer_fields": list(spec.create_integer_fields),
            "actions": list(spec.actions),
            "editable": list(spec.editable),
            "list_fields": list(spec.list_fields),
        })
    return items


def list_resources(spec: ResourceSpec, *, search: str = "", state: str = "", page: int = 1, size: int = 25):
    qs: QuerySet = spec.model._default_manager.select_related(*spec.select_related).order_by("-pk")
    search = (search or "").strip()[:100]
    if search:
        query = Q()
        for name in spec.search_fields:
            query |= Q(**{f"{name}__icontains": search})
        if search.isascii() and search.isdecimal() and len(search) <= 18:
            query |= Q(pk=int(search))
        qs = qs.filter(query)
    if state in ("active", "archived"):
        if spec.key == "tests":
            qs = qs.filter(status="archived") if state == "archived" else qs.exclude(status="archived")
        elif spec.archive:
            lookup = {spec.archive.field: spec.archive.archived}
            qs = qs.filter(**lookup) if state == "archived" else qs.exclude(**lookup)
    size = max(1, min(int(size or 25), 100))
    page = max(1, int(page or 1))
    total = qs.count()
    rows = [serialize(spec, obj) for obj in qs[(page - 1) * size: page * size]]
    return {"count": total, "page": page, "page_size": size, "results": rows}


def search_all(search, actor=None):
    query = (search or "").strip()[:100]
    if len(query) < 2:
        return {}
    results = {}
    for key, spec in _available_specs().items():
        if spec.superuser_only and actor is not None and not actor.is_superuser:
            continue
        page = list_resources(spec, search=query, size=3)
        if page["results"]:
            results[key] = page
    accounts = User.objects.filter(anonymized_at__isnull=True).filter(
        Q(email__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query),
    ).order_by("-pk").only("id", "email", "first_name", "last_name", "is_active")
    matches = [{
        "id": account.pk,
        "title": account.get_full_name() or account.email,
        "state": "active" if account.is_active else "archived",
        "fields": {},
        "editable": {},
        "editor": f"/panel/users?{urlencode({'q': account.email})}",
    } for account in accounts[:3]]
    if matches:
        results["accounts"] = {"count": accounts.count(), "page": 1, "page_size": 3, "results": matches}
    return results


def audit_history(spec, obj):
    return list(AdministrativeAuditEvent.objects.filter(
        subject_id=obj.pk, action__startswith="resource.", details__resource=spec.key,
    ).order_by("-created_at").values("actor_id", "action", "reason", "created_at")[:30])


# ---------------------------------------------------------------------------
# Dependency review
# ---------------------------------------------------------------------------
def _category(label: str) -> str:
    if label in FINANCIAL or label.startswith("payments.") and label != "payments.subscriptionplan":
        return "financial"
    if label in AUDIT:
        return "audit"
    if label in HISTORY:
        return "history"
    if label in IDENTITY:
        return "identity"
    return "removed"


ASSESSMENT_RESOURCES = frozenset({"tests", "groups", "attempts", "results"})
ASSIGNMENT_RESOURCES = frozenset({"tests", "groups"})
EXAM_RECORDS = frozenset({
    "tests.testattempt", "tests.studentanswer", "tests.gapresponse", "tests.matchingresponse",
    "tests.examwrittenbridge", "tests.attemptsectionprogress", "tests.reviewcard",
    "results.result", "results.resultsectionscore", "results.certificate",
})


def _fingerprint(collector, obj, side_effect_rows):
    """Hash the exact dependency identities, including links that will be detached."""
    digest = sha256(f"{obj._meta.label_lower}:{obj.pk}".encode())
    parts = [(model._meta.label_lower, sorted(item.pk for item in rows)) for model, rows in collector.data.items()]
    parts.extend((qs.model._meta.label_lower, qs.order_by("pk").values_list("pk", flat=True).iterator()) for qs in collector.fast_deletes)
    for (field, _), batches in collector.field_updates.items():
        for batch in batches:
            ids = batch.order_by("pk").values_list("pk", flat=True).iterator() if isinstance(batch, QuerySet) else sorted(row.pk for row in batch)
            parts.append((f"{field.model._meta.label_lower}.{field.name}", ids))
    parts.extend((name, rows.order_by("pk").values_list("pk", flat=True).iterator()) for name, rows in side_effect_rows.items())
    for model, ids in sorted(parts, key=lambda part: part[0]):
        digest.update(f"|{model}".encode())
        for pk in ids:
            digest.update(f":{pk}".encode())
    return digest.hexdigest()


def _side_effect_rows(spec, obj):
    from apps.tests.record_removal import related_attempts, side_effects

    return side_effects(related_attempts(spec.key, obj))


def _reviewed_assignments(spec, obj):
    if spec.key == "tests":
        return obj.homework_assignments.all()
    return obj.homeworks.all()


def _exam_guards(spec, obj, *, assignments):
    from apps.courses.models import Homework
    from apps.tests.models import Test, TestAttempt
    from apps.tests.record_removal import related_attempts

    if related_attempts(spec.key, obj).filter(status=TestAttempt.Status.IN_PROGRESS, voided_at__isnull=True).exists():
        return [{"code": "active_attempts", "detail": "End active attempts before removing assessment records."}]
    if spec.key == "tests":
        if obj.status == Test.Status.PUBLISHED:
            return [{"code": "published_test", "detail": "Unpublish the test before removing assessment records."}]
        if not assignments and (obj.assigned_group_id or obj.homework_assignments.exists()):
            return [{"code": "assigned_test", "detail": "Resolve the classroom and homework assignments before removing this test."}]
        if assignments and obj.homework_assignments.exclude(content_type=Homework.ContentType.TEST).exists():
            return [{"code": "mixed_assignment", "detail": "Unlink assignments that use this test alongside other material before deletion."}]
    if spec.key == "groups" and not assignments:
        return [{"code": "group_assignments_required", "detail": "Select assignment removal to review the classroom's academic records."}]
    if assignments:
        homework = _reviewed_assignments(spec, obj)
        attempts = related_attempts(spec.key, obj)
        if TestAttempt.objects.filter(classroom_assignment__in=homework).exclude(pk__in=attempts.values("pk")).exists():
            return [{"code": "cross_linked_assignment", "detail": "This homework also links to an attempt outside the selected records."}]
        if spec.key == "groups":
            if homework.exclude(content_type=Homework.ContentType.TEST).filter(submissions__isnull=False).exists():
                return [{"code": "mixed_assignment", "detail": "This classroom has submitted non-test work that must be kept."}]
            if attempts.filter(classroom_group_id__isnull=False).exclude(classroom_group_id=obj.pk).exists():
                return [{"code": "cross_linked_assignment", "detail": "This classroom also links to attempts assigned to another classroom."}]
            if attempts.filter(classroom_assignment_id__isnull=False).exclude(classroom_assignment__group_id=obj.pk).exists():
                return [{"code": "cross_linked_assignment", "detail": "This classroom also links to attempts assigned to another classroom."}]
    return []


def _samples(objs, limit=5) -> list[dict[str, Any]]:
    return [{"id": obj.pk, "label": _label(obj)} for obj in list(objs)[:limit]]


def _count(batch) -> int:
    if isinstance(batch, QuerySet):
        return batch.count()
    try:
        return len(batch)
    except TypeError:
        return 0


def build_deletion_plan(spec: ResourceSpec, obj, *, exam_records=False, assignments=False) -> tuple[Collector | None, dict[str, Any]]:
    """Return the collector (when deletion is allowed) and the reviewed plan."""
    exam_records = bool(exam_records and spec.key in ASSESSMENT_RESOURCES)
    assignments = bool(exam_records and assignments and spec.key in ASSIGNMENT_RESOURCES)
    selected_models = EXAM_RECORDS
    if assignments:
        selected_models |= {"courses.homework", "courses.homeworksubmission"}
    root_label = spec.model._meta.label_lower
    collector = Collector(using=router.db_for_write(spec.model, instance=obj))
    groups: dict[tuple[str, str], dict[str, Any]] = {}

    def add(category: str, model, count: int, samples=()):
        if count <= 0:
            return
        label = model._meta.label_lower
        links = bool(model._meta.auto_created)  # many-to-many link rows (e.g. group membership)
        entry = groups.setdefault((category, label), {
            "category": category, "model": label, "links": links,
            "name": str(model._meta.verbose_name_plural), "count": 0, "samples": [],
        })
        entry["count"] += count
        if not links:
            entry["samples"] = (entry["samples"] + list(samples))[:5]

    collected = True
    try:
        collector.collect([obj])
        if assignments and spec.key == "tests":
            collector.collect(_reviewed_assignments(spec, obj))
        if assignments and spec.key == "groups":
            from apps.tests.record_removal import related_attempts

            collector.collect(related_attempts(spec.key, obj))
    except (ProtectedError, RestrictedError) as exc:
        collected = False
        blocked = list(exc.protected_objects if isinstance(exc, ProtectedError) else exc.restricted_objects)
        by_model: dict[Any, list] = {}
        for item in blocked:
            by_model.setdefault(type(item), []).append(item)
        for model, items in by_model.items():
            category = _category(model._meta.label_lower)
            add("protected" if category == "removed" else category, model, len(items), _samples(items))

    if collected:
        for model, instances in collector.data.items():
            items = [i for i in instances if not (model._meta.label_lower == root_label and i.pk == obj.pk)]
            label = model._meta.label_lower
            add("selected" if exam_records and label in selected_models else _category(label), model, len(items), _samples(items))
        for qs in collector.fast_deletes:
            count = qs.count()
            label = qs.model._meta.label_lower
            add("selected" if exam_records and label in selected_models else _category(label), qs.model, count, _samples(qs[:5]) if count else ())
        for (fld, _value_), batches in collector.field_updates.items():
            label = fld.model._meta.label_lower
            if label == "token_blacklist.outstandingtoken":
                continue
            if assignments:
                deleted = {row.pk for row in collector.data.get(fld.model, ())}
                fast = [rows.values("pk") for rows in collector.fast_deletes if rows.model == fld.model]
                surviving = 0
                for batch in batches:
                    queryset = batch if isinstance(batch, QuerySet) else fld.model._base_manager.filter(pk__in=[row.pk for row in batch])
                    queryset = queryset.exclude(pk__in=deleted)
                    for ids in fast:
                        queryset = queryset.exclude(pk__in=ids)
                    surviving += queryset.count()
                count = surviving
            else:
                count = sum(_count(batch) for batch in batches)
            category = _category(label)
            add("detached" if category in ("removed", "identity", "history") else category, fld.model, count)
        if assignments and spec.key == "tests" and obj.assigned_group_id:
            add("detached", type(obj.assigned_group), 1, _samples([obj.assigned_group]))

    blockers = [g for g in groups.values() if g["category"] in BLOCKING]
    guards = _exam_guards(spec, obj, assignments=assignments) if exam_records else (spec.guard(obj) if spec.guard else [])
    if spec.key == "results" and not exam_records:
        guards.append({"code": "result_requires_review", "detail": "Select examination records to review the removal and its effects."})
    for item in guards:
        blockers.append({"category": "guard", "model": root_label, "name": item["code"], "count": 1,
                         "samples": [], "detail": item["detail"]})

    categories = {g["category"] for g in blockers}
    remedies = []
    if spec.archive is not None or spec.key == "tests":
        remedies.append("archive")
    if spec.owner_field:
        remedies.append("transfer")
    if "history" in categories:
        remedies.append("preserve_history")
    if "identity" in categories:
        remedies.append("detach_members")
    remedies.extend(spec.extra_remedies)

    eligible = collected and not blockers
    plan = {
        "resource": spec.key,
        "id": obj.pk,
        "title": _label(obj),
        "state": _state(spec, obj),
        "eligible": eligible,
        "confirmation": f"DELETE {spec.key} {obj.pk}",
        "dependencies": sorted(groups.values(), key=lambda g: (g["category"], g["model"])),
        "blockers": blockers,
        "remedies": remedies,
        "retention": sorted(categories & {"financial", "audit", "history"}),
        "exam_records": exam_records,
        "can_select_exam_records": spec.key in ASSESSMENT_RESOURCES,
        "remove_assignments": assignments,
        "can_remove_assignments": exam_records and spec.key in ASSIGNMENT_RESOURCES,
    }
    if exam_records and eligible:
        effects = _side_effect_rows(spec, obj)
        plan["effects"] = {name: queryset.count() for name, queryset in effects.items()}
        plan["review_token"] = signing.dumps({
            "graph": _fingerprint(collector, obj, effects),
            "assignments": assignments,
            "assigned_group": obj.assigned_group_id if assignments and spec.key == "tests" else None,
        }, salt="reviewed-assessment-removal")
    return (collector if eligible else None), plan


# ---------------------------------------------------------------------------
# Mutations. Callers wrap these in ``transaction.atomic`` and lock the row.
# ---------------------------------------------------------------------------
def _audit(actor, obj, spec: ResourceSpec, action: str, reason: str, **details):
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=obj.pk, action=f"resource.{action}"[:40], reason=reason[:500],
        details={"resource": spec.key, "title": _label(obj), **details},
    )


def lock(spec: ResourceSpec, pk: int):
    if spec.key == "results":
        attempt_id = spec.model._default_manager.filter(pk=pk).values_list("attempt_id", flat=True).first()
        if attempt_id:
            list(apps.get_model("tests.TestAttempt").objects.select_for_update().filter(pk=attempt_id).values_list("pk", flat=True))
    if spec.key == "certificates":
        result_id = spec.model._default_manager.filter(pk=pk).values_list("result_id", flat=True).first()
        list(apps.get_model("results.Result").all_objects.select_for_update().filter(pk=result_id).values_list("pk", flat=True))
    obj = spec.model._default_manager.select_for_update().filter(pk=pk).first()
    if obj is None:
        raise ResourceError("Resource not found.", code="not_found", status=404)
    return obj


def set_archived(spec: ResourceSpec, obj, actor, *, archived: bool, reason: str):
    if spec.key == "tests":
        from apps.tests.admin_test_service import archive_test, restore_test

        (archive_test if archived else restore_test)(obj, actor)
    elif spec.archive is None:
        raise ResourceError("This resource cannot be archived.", code="not_archivable")
    else:
        rule = spec.archive
        setattr(obj, rule.field, rule.archived if archived else rule.restored)
        update_fields = [rule.field]
        if archived:
            for name, value in rule.extra.items():
                setattr(obj, name, value)
                update_fields.append(name)
        if any(f.name == "updated_at" for f in obj._meta.concrete_fields):
            update_fields.append("updated_at")
        obj.save(update_fields=update_fields)
    _audit(actor, obj, spec, "archive" if archived else "restore", reason)
    return obj


def _coerce(model, name: str, raw):
    fld = model._meta.get_field(name)
    if isinstance(fld, (models.CharField, models.TextField)):
        if not isinstance(raw, str):
            raise ResourceError(f"{name}: text expected.")
        value = raw.strip()
        if not value and not fld.blank:
            raise ResourceError(f"{name}: required.")
        return value
    if isinstance(fld, (models.IntegerField,)):
        if type(raw) is not int or raw < 0 or raw > 2**31 - 1:
            raise ResourceError(f"{name}: whole number expected.")
        return raw
    if isinstance(fld, models.BooleanField):
        if not isinstance(raw, bool):
            raise ResourceError(f"{name}: true or false expected.")
        return raw
    if name == "criteria" and model._meta.label_lower == "results.manualassessmentresult":
        return _manual_criteria(raw)
    if isinstance(fld, (models.DateField, models.DecimalField)):
        if not isinstance(raw, str) or not 1 <= len(raw) <= 24:
            raise ResourceError(f"{name}: invalid value.")
        try:
            return fld.clean(raw, None)
        except DjangoValidationError as exc:
            raise ResourceError(f"{name}: {exc.messages[0]}") from exc
    raise ResourceError(f"{name}: not editable.")


def _manual_criteria(raw):
    from rest_framework import serializers

    if isinstance(raw, str) and len(raw) <= 5000:
        pieces = [line.split("|") for line in raw.splitlines() if line.strip()]
        if any(len(line) != 3 for line in pieces):
            raise ResourceError("Use one criterion per line with its earned score and maximum.")
        raw = [dict(zip(("criterion", "score", "max_score"), line, strict=True)) for line in pieces]
    if not isinstance(raw, list) or len(raw) > 20:
        raise ResourceError("Enter up to 20 assessment criteria.")

    class Criterion(serializers.Serializer):
        criterion = serializers.CharField(max_length=120)
        score = serializers.DecimalField(max_digits=9, decimal_places=2, min_value=Decimal("0"))
        max_score = serializers.DecimalField(max_digits=9, decimal_places=2, min_value=Decimal("0.01"))

    criteria = Criterion(data=raw, many=True)
    if not criteria.is_valid() or any(entry["score"] > entry["max_score"] for entry in criteria.validated_data):
        raise ResourceError("Enter valid scores and a positive maximum for each criterion.")
    if len({entry["criterion"].casefold() for entry in criteria.validated_data}) != len(raw):
        raise ResourceError("Criterion names must be unique.")
    return criteria.data


def _manual_provenance(actor, data):
    from apps.tests.models import ExamScoringProfile, Test

    ids = {name: data.get(name) for name in ("student_id", "test_id", "profile_id")}
    if any(value not in (None, "") and (type(value) is not int or not 0 < value < 2**63) for value in ids.values()):
        raise ResourceError("Use valid assessment and student IDs.")
    student = User.objects.filter(pk=ids["student_id"] or None, role=User.Role.STUDENT,
                                  anonymized_at__isnull=True, is_bot=False).first()
    test = Test.objects.filter(pk=ids["test_id"] or None).first()
    profile_id = ids["profile_id"] or (test.scoring_profile_id if test else None)
    profile = ExamScoringProfile.objects.filter(pk=profile_id).first()
    if not student or (ids["test_id"] and not test) or (profile_id and not profile) or not (test or profile):
        raise ResourceError("Choose a student and an existing examination or assessment profile.")
    if test and test.scoring_profile_id and profile_id != test.scoring_profile_id:
        raise ResourceError("Choose the examination's linked assessment profile.")
    title = test.title if test else f"{profile.name} · {profile.version}"
    return {"student": student, "test": test, "profile": profile, "assessment_label": title[:255], "recorded_by": actor}


def update_fields(spec: ResourceSpec, obj, actor, data: dict[str, Any], *, reason: str):
    if not isinstance(data, dict):
        raise ResourceError("Provide the fields as an object.")
    changes = {}
    for name, raw in data.items():
        if name not in spec.editable:
            raise ResourceError(f"{name}: not editable.")
        value = _coerce(spec.model, name, raw)
        if getattr(obj, name) != value:
            changes[name] = (getattr(obj, name), value)
            setattr(obj, name, value)
    if not changes:
        return obj
    if spec.key == "attendance_sessions":
        if obj.status != obj.Status.DRAFT:
            raise ResourceError("Only draft attendance sessions can be edited.", code="attendance_closed", status=409)
        if "lesson_date" in changes:
            from apps.courses.models import StudentGroup

            group = StudentGroup.objects.select_for_update().get(pk=obj.group_id)
            if group.attendance_sessions.filter(lesson_date=obj.lesson_date, start_time=obj.start_time).exclude(pk=obj.pk).exists():
                raise ResourceError("An attendance session already uses this classroom and time.", code="attendance_exists", status=409)
    try:
        obj.full_clean(exclude=None if spec.key == "manual_results" else [f.name for f in obj._meta.fields if f.name not in changes])
    except DjangoValidationError as exc:
        raise ResourceError("; ".join(f"{k}: {' '.join(v)}" for k, v in exc.message_dict.items())) from exc
    obj.save()
    if spec.key == "manual_results":
        from apps.tests.reconciliation import reconcile_academic_change

        reconcile_academic_change(
            student_ids=[obj.student_id],
            test_ids=[obj.test_id] if obj.test_id else None,
            actor=actor,
            reason=reason,
        )
    _audit(actor, obj, spec, "edit", reason, changes={k: [str(a)[:200], str(b)[:200]] for k, (a, b) in changes.items()})
    return obj


def _creation_parent(model, raw_id, **filters):
    if type(raw_id) is not int or not 0 < raw_id < 2**63:
        return None
    return model._default_manager.select_for_update().filter(pk=raw_id, **filters).first()


def create(spec: ResourceSpec, actor, data: dict[str, Any], *, reason: str):
    if not spec.creatable:
        raise ResourceError("Use the dedicated editor to create this resource.", code="not_creatable")
    if not isinstance(data, dict):
        raise ResourceError("Provide the fields as an object.")
    values = {name: _coerce(spec.model, name, raw) for name, raw in data.items() if name in spec.editable}
    if spec.key == "attendance_sessions":
        from apps.attendance.services import create_session
        from apps.courses.models import StudentGroup

        group = _creation_parent(StudentGroup, data.get("group_id"), teacher__is_active=True, status=StudentGroup.Status.ACTIVE)
        if group is None or "lesson_date" not in values:
            raise ResourceError("Choose an active classroom and provide a lesson date.")
        try:
            spec.model._meta.get_field("title").clean(values.get("title", ""), None)
        except DjangoValidationError as exc:
            raise ResourceError(f"title: {exc.messages[0]}") from exc
        obj, created = create_session(group=group, teacher=group.teacher, actor=actor, **values)
        if not created:
            raise ResourceError("An attendance session already uses this classroom and time.", code="attendance_exists", status=409)
        _audit(actor, obj, spec, "create", reason)
        return obj
    if spec.key == "manual_results":
        values.update(_manual_provenance(actor, data))
    if spec.key in {"groups", "courses"}:
        teacher = _creation_parent(User, data.get("teacher_id"), role=User.Role.TEACHER, is_active=True,
                                   anonymized_at__isnull=True, is_bot=False)
        if teacher is None:
            raise ResourceError("Choose an active teacher by ID.")
        values["teacher"] = teacher
        if spec.key == "groups":
            values["branch_id"] = teacher.branch_id
    if spec.key == "centers":
        owner = _creation_parent(User, data.get("owner_id"), role__in=spec.owner_roles,
                                 is_active=True, anonymized_at__isnull=True, is_bot=False)
        if owner is None:
            raise ResourceError("Choose an active center owner by ID.")
        values["owner"] = owner
    if spec.key in {"branches", "modules", "lessons"}:
        from apps.courses.models import Course, Module
        from apps.organizations.models import LearningCenter

        field, model = {"branches": ("center", LearningCenter), "modules": ("course", Course),
                        "lessons": ("module", Module)}[spec.key]
        parent = _creation_parent(model, data.get(f"{field}_id"))
        if parent is None:
            raise ResourceError(f"Choose an existing {field} by ID.")
        values[field] = parent
    obj = spec.model(**values)
    if spec.key == "topics" and data.get("parent_id"):
        parent_id = data.get("parent_id")
        parent = _creation_parent(spec.model, parent_id)
        if parent is None:
            raise ResourceError("parent_id: unknown topic.")
        obj.parent = parent
    if hasattr(obj, "slug") and not getattr(obj, "slug", ""):
        from django.utils.text import slugify

        obj.slug = slugify(getattr(obj, spec.title_field, ""))[:150]
    try:
        obj.full_clean()
    except DjangoValidationError as exc:
        raise ResourceError("; ".join(f"{k}: {' '.join(v)}" for k, v in exc.message_dict.items())) from exc
    obj.save()
    if spec.key == "manual_results":
        from apps.tests.reconciliation import reconcile_academic_change

        reconcile_academic_change(
            student_ids=[obj.student_id],
            test_ids=[obj.test_id] if obj.test_id else None,
            actor=actor,
            reason=reason,
        )
    _audit(actor, obj, spec, "create", reason)
    return obj


def eligible_owners(spec: ResourceSpec, obj, search: str = "") -> QuerySet:
    qs = User.objects.filter(is_active=True, role__in=spec.owner_roles)
    center_id = _center_id(obj)
    if center_id is not None:
        qs = qs.filter(Q(learning_center_id=center_id) | Q(role="admin") | Q(is_superuser=True))
    if search:
        qs = qs.filter(Q(email__icontains=search) | Q(first_name__icontains=search) | Q(last_name__icontains=search))
    return qs.order_by("email")


def _center_id(obj):
    branch = getattr(obj, "branch", None)
    if branch is not None:
        return branch.center_id
    if obj._meta.label_lower == "organizations.centerbranch":
        return obj.center_id
    return None


def transfer(spec: ResourceSpec, obj, actor, new_owner_id: int, *, reason: str):
    if not spec.owner_field:
        raise ResourceError("This resource has no owner.", code="not_transferable")
    if spec.key == "tests":
        from apps.tests.admin_test_service import transfer_test_ownership

        new_owner = User.objects.select_for_update().filter(pk=new_owner_id).first()
        if new_owner is None:
            raise ResourceError("Unknown user.", code="not_found", status=404)
        try:
            return transfer_test_ownership(obj, new_owner, actor, reason=reason)
        except ValueError as exc:
            raise ResourceError(str(exc), code="transfer_rejected", status=409) from exc
    new_owner = eligible_owners(spec, obj).select_for_update().filter(pk=new_owner_id).first()
    if new_owner is None:
        raise ResourceError("Choose an active eligible owner from the same center.", code="transfer_rejected", status=409)
    previous = getattr(obj, f"{spec.owner_field}_id")
    if previous == new_owner.pk:
        return obj
    setattr(obj, spec.owner_field, new_owner)
    obj.save()
    _audit(actor, obj, spec, "transfer", reason, previous_owner=previous, new_owner=new_owner.pk)
    return obj


def delete(spec: ResourceSpec, obj, actor, *, reason: str, exam_records=False, assignments=False, review_token="") -> dict[str, Any]:
    if exam_records and spec.key not in ASSESSMENT_RESOURCES:
        raise ResourceError("Assessment review does not apply to this resource.")
    if (exam_records or spec.key == "certificates") and not actor.is_superuser:
        raise ResourceError("Platform superuser required.", status=403, code="superuser_required")
    if exam_records and spec.key in ASSESSMENT_RESOURCES:
        from apps.tests.record_removal import related_attempts

        if assignments and spec.key in ASSIGNMENT_RESOURCES:
            list(_reviewed_assignments(spec, obj).order_by("pk").select_for_update().values_list("pk", flat=True))
        attempts = related_attempts(spec.key, obj).order_by("pk")
        list(attempts.select_for_update(of=("self",)).values_list("pk", flat=True))
    collector, plan = build_deletion_plan(spec, obj, exam_records=exam_records, assignments=assignments)
    if collector is None:
        raise ResourceError("The dependency review does not permit deletion.", code="blocked", status=409)
    if exam_records:
        from apps.tests.record_removal import discard_derived_outcomes

        try:
            reviewed = signing.loads(review_token, salt="reviewed-assessment-removal", max_age=900)
        except (signing.BadSignature, TypeError, ValueError):
            reviewed = None
        if not reviewed or reviewed != signing.loads(plan["review_token"], salt="reviewed-assessment-removal"):
            raise ResourceError("The dependency review changed or expired. Review it again.", code="review_changed", status=409)
        discard_derived_outcomes(attempts, reason)
    elif spec.key == "tests":
        from apps.tests.admin_test_service import delete_test_content

        permitted, message, _impact = delete_test_content(obj, actor, reason=reason, allow_archived=True)
        if not permitted:
            raise ResourceError(message, code="blocked", status=409)
        return plan
    manual_scope = (obj.student_id, obj.test_id) if spec.key == "manual_results" else None
    counts = {d["model"]: d["count"] for d in plan["dependencies"]}
    _audit(actor, obj, spec, "permanent_delete", reason, dependencies=counts, effects=plan.get("effects", {}))
    collector.delete()
    if manual_scope is not None:
        from apps.tests.reconciliation import reconcile_academic_change

        sid, tid = manual_scope
        reconcile_academic_change(
            student_ids=[sid],
            test_ids=[tid] if tid else None,
            actor=actor,
            reason=reason,
        )
    plan.pop("review_token", None)
    return plan


def validate_ids(raw) -> list[int]:
    if not isinstance(raw, list) or not raw or len(raw) > MAX_BULK:
        raise ResourceError(f"Select between 1 and {MAX_BULK} items.")
    ids = []
    for value in raw:
        if type(value) is not int or not 0 < value < 2**63:
            raise ResourceError("Invalid identifier.")
        ids.append(value)
    return sorted(set(ids))


def bulk_phrase(spec: ResourceSpec, ids: list[int]) -> str:
    return f"DELETE {len(ids)} {spec.key}"


def bulk_review(spec: ResourceSpec, ids: list[int], *, exam_records=False, assignments=False) -> dict[str, Any]:
    assignments = bool(exam_records and assignments and spec.key in ASSIGNMENT_RESOURCES)
    items = []
    for obj in spec.model._default_manager.filter(pk__in=ids).order_by("pk"):
        _collector, plan = build_deletion_plan(spec, obj, exam_records=exam_records, assignments=assignments)
        items.append({"id": obj.pk, "title": plan["title"], "state": plan["state"], "eligible": plan["eligible"],
                      "review_token": plan.get("review_token"),
                      "dependencies": plan["dependencies"],
                      "effects": plan.get("effects", {}),
                      "blockers": [{"category": b["category"], "name": b["name"], "count": b["count"],
                                    "detail": b.get("detail", "")} for b in plan["blockers"]]})
    eligible = [i["id"] for i in items if i["eligible"]]
    return {
        "resource": spec.key, "selected": len(ids), "found": len(items), "eligible": eligible,
        "retained": [i for i in items if not i["eligible"]],
        "confirmation": bulk_phrase(spec, ids),
        "exam_records": exam_records,
        "remove_assignments": assignments,
        "review_tokens": {item["id"]: item["review_token"] for item in items if item["review_token"]},
        "reviews": items if exam_records else [],
    }


def bulk_delete(spec: ResourceSpec, ids: list[int], actor, *, reason: str, archived_only: bool,
                exam_records=False, assignments=False, review_tokens=None) -> dict[str, Any]:
    if exam_records:
        if not actor.is_superuser or spec.key not in {"attempts", "results", *ASSIGNMENT_RESOURCES}:
            raise ResourceError("Platform superuser required for bulk assessment removal.", status=403)
        if not isinstance(review_tokens, dict) or set(review_tokens) != set(map(str, ids)):
            raise ResourceError("Review every eligible item before confirming.", code="review_changed", status=409)
        queryset = spec.model._default_manager.filter(pk__in=ids).order_by("pk")
        if spec.key == "results":
            attempt_ids = list(queryset.values_list("attempt_id", flat=True))
            list(apps.get_model("tests.TestAttempt").objects.select_for_update().filter(pk__in=attempt_ids).order_by("pk").values_list("pk", flat=True))
        queryset = queryset.select_for_update()
        records = list(queryset)
        if len(records) != len(ids):
            raise ResourceError("The selected records changed. Review them again.", code="review_changed", status=409)
        for obj in records:
            delete(spec, obj, actor, reason=reason, exam_records=True, assignments=assignments,
                   review_token=review_tokens[str(obj.pk)])
        return {"deleted": len(ids), "deleted_ids": ids, "retained": []}
    deleted, retained = [], []
    for obj in spec.model._default_manager.select_for_update().filter(pk__in=ids).order_by("pk"):
        if archived_only and _state(spec, obj) != "archived":
            retained.append({"id": obj.pk, "reason": "not_archived"})
            continue
        pk = obj.pk
        try:
            delete(spec, obj, actor, reason=reason)
        except ResourceError as exc:
            retained.append({"id": pk, "reason": exc.code})
            continue
        deleted.append(pk)
    return {"deleted": len(deleted), "deleted_ids": deleted, "retained": retained}


def bulk_action(
    spec: ResourceSpec,
    ids: list[int],
    actor,
    *,
    action: str,
    reason: str,
    owner_id: int | None = None,
) -> dict[str, Any]:
    """Perform audited bulk archive, restore, or ownership transfer across selected IDs."""
    if action not in ("archive", "restore", "transfer"):
        raise ResourceError("Bulk action must be 'archive', 'restore', or 'transfer'.")
    if action == "transfer":
        if not spec.owner_field:
            raise ResourceError("This resource has no owner.", code="not_transferable")
        if owner_id is None:
            raise ResourceError("Choose the new owner.")
    elif spec.archive is None and spec.key != "tests":
        raise ResourceError("This resource cannot be archived.", code="not_archivable")

    succeeded: list[int] = []
    skipped: list[dict[str, Any]] = []
    for obj in spec.model._default_manager.select_for_update().filter(pk__in=ids).order_by("pk"):
        try:
            if action in ("archive", "restore"):
                set_archived(spec, obj, actor, archived=(action == "archive"), reason=reason)
            else:
                transfer(spec, obj, actor, owner_id, reason=reason)
            succeeded.append(obj.pk)
        except ResourceError as exc:
            skipped.append({"id": obj.pk, "reason": exc.code, "detail": str(exc)})
    return {"action": action, "count": len(succeeded), "succeeded_ids": succeeded, "skipped": skipped}
