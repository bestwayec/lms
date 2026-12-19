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
    require_review_token: bool = False
    manager_name: str = "_default_manager"

    @property
    def model(self) -> type[models.Model]:
        return apps.get_model(self.model_label)

    @property
    def manager(self):
        return getattr(self.model, self.manager_name)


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


def _exam_profile_guard(profile) -> list[dict[str, Any]]:
    if profile.is_active and profile.is_verified:
        return [{"code": "verified_active_profile", "detail": "Deactivate this verified scoring profile before deleting it."}]
    return []


def _calibration_guard(cal) -> list[dict[str, Any]]:
    if cal.status == cal.Status.APPROVED:
        return [{
            "code": "approved_calibration",
            "detail": "Approved calibrations are immutable. Supersede or reject unused drafts before deletion.",
        }]
    return []


def _weekly_report_guard(report) -> list[dict[str, Any]]:
    if report.is_current and report.status == "sent" and not report.is_stale:
        return [{
            "code": "active_sent_report",
            "detail": "Current sent reports are retained until superseded or marked stale.",
        }]
    return []


def _arena_room_guard(room) -> list[dict[str, Any]]:
    if room.status == room.Status.STARTED:
        return [{"code": "active_arena_room", "detail": "Wait for the active Arena match to finish before deleting this room."}]
    return []


def _arena_question_guard(question) -> list[dict[str, Any]]:
    if question.room.status == question.room.Status.STARTED:
        return [{"code": "active_arena_room", "detail": "Cannot modify or delete questions while an Arena match is live."}]
    return []


def _tournament_guard(tournament) -> list[dict[str, Any]]:
    if tournament.status == tournament.Status.LIVE:
        return [{"code": "active_tournament", "detail": "Cannot delete a live tournament while participants are competing."}]
    return []


def _student_answer_guard(answer) -> list[dict[str, Any]]:
    from apps.tests.models import TestAttempt

    attempt = answer.attempt
    if attempt.status == TestAttempt.Status.IN_PROGRESS and attempt.voided_at is None:
        return [{"code": "active_attempts", "detail": "Terminate active attempts before removing student answers."}]
    if attempt.voided_at is None:
        return [{"code": "attempt_not_voided", "detail": "Void the linked attempt before permanently removing individual answers."}]
    return []


def _essay_submission_guard(submission) -> list[dict[str, Any]]:
    from apps.tests.models import ExamWrittenBridge, TestAttempt

    if ExamWrittenBridge.objects.filter(
        essay_submission_id=submission.pk,
        attempt__status=TestAttempt.Status.IN_PROGRESS,
        attempt__voided_at__isnull=True,
    ).exists():
        return [{"code": "active_exam_essay", "detail": "Terminate the active in-progress exam before removing this essay submission."}]
    return []


def _homework_submission_guard(submission) -> list[dict[str, Any]]:
    from apps.tests.models import TestAttempt

    if (
        submission.test_attempt_id
        and submission.test_attempt.status == TestAttempt.Status.IN_PROGRESS
        and submission.test_attempt.voided_at is None
    ):
        return [{"code": "active_attempts", "detail": "Terminate the active exam attempt linked to this homework submission first."}]
    return []


def _attendance_record_guard(record) -> list[dict[str, Any]]:
    if record.session.status != record.session.Status.DRAFT:
        return [{"code": "attendance_closed", "detail": "Finalized attendance records are retained; only draft records can be deleted."}]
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
        "enrollments", "courses.Enrollment", "student", ("student__email", "course__title"),
        ("student", "course", "is_completed", "enrolled_at"),
        select_related=("student", "course"),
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
        "questions", "tests.Question", "text", ("text",), ("test", "question_type", "position", "points"),
        editable=("text", "explanation", "points"),
        editor_route="/teacher/studio/{test_id}", guard=_question_guard, select_related=("test",),
    ),
    ResourceSpec(
        "exam_templates", "tests.ExamScoringProfile", "name", ("name", "version"),
        ("version", "is_active", "is_verified", "certificate_min_percentage", "created_at"),
        editable=("name", "version", "is_active", "is_verified", "certificate_min_percentage"),
        creatable=True, archive=ArchiveRule("is_active", False, True), guard=_exam_profile_guard,
    ),
    ResourceSpec(
        "assignments", "courses.Homework", "title", ("title", "group__name"),
        ("status", "content_type", "group", "due_date", "created_at"),
        archive=ArchiveRule("status", "archived", "active"), owner_field="created_by",
        editable=("title", "description", "content_type", "due_date"), creatable=True,
        create_integer_fields=("group_id", "test_id"), select_related=("group", "created_by"),
    ),
    ResourceSpec(
        "homework_submissions", "courses.HomeworkSubmission", "status", ("homework__title", "student__email"),
        ("homework", "student", "status", "score", "max_score", "is_completed", "updated_at"),
        editable=("status", "score", "max_score", "score_display"),
        select_related=("homework", "student", "test_attempt"), guard=_homework_submission_guard,
        superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "essay_assignments", "essays.EssayAssignment", "instructions", ("topic__title", "group__name"),
        ("is_active", "topic", "group", "due_at", "created_at"),
        archive=ArchiveRule("is_active", False, True), owner_field="assigned_by",
        editable=("instructions", "due_at", "is_active"), creatable=True,
        create_integer_fields=("topic_id", "group_id"), select_related=("topic", "group"),
    ),
    ResourceSpec(
        "essay_submissions", "essays.EssaySubmission", "status", ("topic__title", "student__email"),
        ("topic", "student", "status", "word_count", "created_at"),
        editable=("status",), select_related=("topic", "student"),
        guard=_essay_submission_guard, superuser_only=True, require_review_token=True,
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
        editable=("title", "description", "subject", "category", "rubric_type", "is_active"),
        creatable=True, editor_route="/panel/topics",
    ),
    ResourceSpec(
        "speaking_topics", "speaking.SpeakingTopic", "title", ("title", "prompt"),
        ("subject", "part", "difficulty"),
        editable=("title", "part", "prompt", "difficulty"), creatable=True, archive=None,
    ),
    ResourceSpec(
        "vocabulary_packs", "vocabulary.VocabularyPack", "title", ("title", "subject"),
        ("subject", "word_count", "teacher", "group", "created_at"),
        owner_field="teacher", editable=("title", "subject", "raw_words_text", "word_count"),
        creatable=True, create_integer_fields=("teacher_id", "group_id"),
        select_related=("teacher", "group"),
    ),
    ResourceSpec(
        "grammar_categories", "vocabulary.GrammarCategory", "title", ("title", "slug", "cefr_level"),
        ("slug", "cefr_level", "sort_order"),
        editable=("title", "cefr_level", "description", "formula", "sort_order"),
        creatable=True, superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "grammar_exercises", "vocabulary.GrammarExercise", "prompt", ("prompt", "category__title"),
        ("category", "cefr_level", "correct_answer", "sort_order"),
        editable=("prompt", "options", "correct_answer", "explanation", "cefr_level", "sort_order"),
        creatable=True, create_integer_fields=("category_id",),
        select_related=("category",), superuser_only=True, require_review_token=True,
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
        ("group", "status", "user", "last_event_at"), editable=("status",), select_related=("group", "user"),
    ),
    ResourceSpec(
        "telegram_destinations", "attendance.GroupNotificationDestination", "title", ("title", "group__name"),
        ("group", "chat_id", "destination_type", "is_enabled", "is_approved"),
        editable=("title", "chat_id", "destination_type", "is_enabled", "is_approved"),
        creatable=True, create_integer_fields=("group_id",),
        select_related=("group",), superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "attempts", "tests.TestAttempt", "test", ("test__title", "student__email"),
        ("student", "status", "started_at", "voided_at"), select_related=("test", "student"),
        editor_route="/panel/tests/{test_id}/attempts", extra_remedies=("void_attempt",), actions=("terminate_attempt",),
    ),
    ResourceSpec(
        "student_answers", "tests.StudentAnswer", "text_answer", ("question__text", "attempt__student__email"),
        ("attempt", "question", "is_correct", "answered_at"),
        editable=("is_correct", "text_answer"),
        select_related=("attempt", "question"), guard=_student_answer_guard,
        superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "results", "results.Result", "test", ("test__title", "student__email"),
        ("student", "percentage", "grading_status", "calculated_at"), select_related=("test", "student"),
        editor_route="/panel/results", extra_remedies=("void_attempt",), manager_name="all_objects",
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
        select_related=("package",), editor_route="/panel/rash", guard=_calibration_guard,
        superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "rash_revisions", "tests.RashResultRevision", "state", ("result__student__email", "level"),
        ("state", "scoring_tier", "score", "level", "theta", "created_at"),
        select_related=("result", "result__student"), superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "rash_imports", "tests.RashImportRecord", "filename", ("filename", "source_format"),
        ("mode", "status", "dry_run", "created_at"), superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "conversion_jobs", "tests.ConversionJob", "subject", ("subject", "mode", "owner__email"),
        ("status", "mode", "completed_sources", "total_sources", "owner", "created_at"),
        owner_field="owner", select_related=("owner",), guard=_conversion_guard, actions=("cancel_conversion",),
    ),
    ResourceSpec(
        "weekly_group_reports", "weekly_reports.WeeklyGroupReport", "period_label", ("group__name", "period_label"),
        ("group", "version", "is_current", "is_stale", "stale_reason", "status", "generated_at"),
        select_related=("group",), guard=_weekly_report_guard, superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "weekly_student_reports", "weekly_reports.WeeklyStudentReport", "period_label", ("student__email", "period_label"),
        ("student", "version", "is_current", "is_stale", "stale_reason", "status", "generated_at"),
        select_related=("student",), guard=_weekly_report_guard, superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "arena_rooms", "arena.ArenaRoom", "room_code", ("room_code", "player1__email", "player2__email"),
        ("status", "mode", "player1", "player2", "created_at"),
        select_related=("player1", "player2"), guard=_arena_room_guard, superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "arena_questions", "arena.ArenaQuestion", "question_text", ("question_text", "room__room_code"),
        ("room", "position", "points", "correct_answer"),
        editable=("question_text", "option_a", "option_b", "option_c", "option_d", "correct_answer", "position", "points"),
        creatable=True, create_integer_fields=("room_id",),
        select_related=("room",), guard=_arena_question_guard, superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "tournaments", "arena.Tournament", "title", ("title", "test__title"),
        ("test", "status", "scheduled_at", "duration_minutes"),
        editable=("title", "description", "scheduled_at", "duration_minutes", "status"),
        creatable=True, create_integer_fields=("test_id",),
        select_related=("test",), guard=_tournament_guard, superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "attendance_sessions", "attendance.AttendanceSession", "title", ("title", "group__name", "teacher__email"),
        ("group", "teacher", "lesson_date", "status"),
        owner_field="teacher", select_related=("group", "teacher"), superuser_only=True,
        editable=("title", "lesson_date"), creatable=True, create_integer_fields=("group_id",),
    ),
    ResourceSpec(
        "attendance_records", "attendance.AttendanceRecord", "status", ("student__email", "session__title"),
        ("session", "student", "status", "late_minutes", "note", "marked_at"),
        editable=("status", "late_minutes", "note"), creatable=True,
        create_integer_fields=("session_id", "student_id"),
        select_related=("session", "student"), guard=_attendance_record_guard,
        superuser_only=True, require_review_token=True,
    ),
    ResourceSpec(
        "plans", "payments.SubscriptionPlan", "name", ("name", "plan_type"),
        ("plan_type", "is_active", "is_public", "price_monthly"),
        archive=ArchiveRule("is_active", False, True, {"is_public": False}),
        editor_route="/panel/billing", guard=_plan_guard,
    ),
    ResourceSpec(
        "subscriptions", "payments.UserSubscription", "user", ("user__email", "plan__name", "payment_reference"),
        ("user", "plan", "status", "purchase_source", "started_at", "expires_at"),
        select_related=("user", "plan"), editor_route="/panel/subscriptions",
        superuser_only=True,
    ),
    ResourceSpec(
        "subscription_overrides", "payments.SubscriptionOverride", "user", ("user__email", "reason"),
        ("user", "is_active", "expires_at", "created_at"),
        select_related=("user",), editor_route="/panel/subscriptions",
        superuser_only=True,
    ),
    ResourceSpec(
        "sponsorships", "payments.TeacherSponsorship", "student", ("student__email", "group__name", "note"),
        ("student", "group", "is_active", "expires_at", "created_at"),
        select_related=("student", "group"), editor_route="/panel/subscriptions",
        superuser_only=True,
    ),
    ResourceSpec(
        "payment_receipts", "payments.PaymentReceipt", "reference_code", ("reference_code", "user__email", "plan"),
        ("user", "plan", "amount", "status", "source", "created_at"),
        select_related=("user",), editor_route="/panel/subscriptions",
        superuser_only=True,
    ),
    ResourceSpec(
        "payment_requests", "payments.PaymentRequest", "user", ("user__email", "plan__name", "admin_note"),
        ("user", "plan", "amount", "status", "created_at"),
        select_related=("user", "plan"), editor_route="/panel/subscriptions",
        superuser_only=True,
    ),
    ResourceSpec(
        "payment_history", "payments.PaymentHistory", "payment_id", ("payment_id", "user__email", "payment_method"),
        ("user", "plan", "amount", "currency", "payment_method", "status", "created_at"),
        select_related=("user", "plan"), editor_route="/panel/subscriptions",
        superuser_only=True,
    ),
    ResourceSpec(
        "vouchers", "payments.PromoVoucher", "code_suffix", ("code_suffix", "batch_id", "plan__name"),
        ("plan", "duration_days", "batch_id", "status", "expires_at", "redeemed_by"),
        select_related=("plan", "redeemed_by"), editor_route="/panel/subscriptions",
        superuser_only=True,
    ),
    ResourceSpec(
        "entitlement_logs", "payments.EntitlementAuditLog", "action", ("action", "student__email"),
        ("actor", "student", "action", "created_at"),
        select_related=("actor", "student"), editor_route="/panel/subscriptions",
        superuser_only=True,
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
    for attr in ("title", "name", "email", "text", "assessment_label", "certificate_number", "reference_code", "code_suffix", "payment_id"):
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
        items.append({
            "key": key,
            "count": spec.manager.count(),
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
    qs: QuerySet = spec.manager.select_related(*spec.select_related).order_by("-pk")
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
CASCADE_EXTRA_MODELS: dict[str, frozenset[str]] = {
    "weekly_group_reports": frozenset({"weekly_reports.weeklyreportdelivery"}),
    "weekly_student_reports": frozenset({"weekly_reports.weeklyreportdelivery"}),
    "tournaments": frozenset({"arena.tournamentparticipant"}),
    "essay_submissions": frozenset({
        "essays.aievaluation", "essays.teacherreview", "essays.essaycriterionscore",
    }),
    "homework_submissions": frozenset(),
    "student_answers": frozenset({"tests.gapresponse", "tests.matchingresponse"}),
}
REASSIGN_SUPPORTED = frozenset({"centers", "branches", "courses", "modules", "topics", "grammar_categories"})
DETACH_SUPPORTED = frozenset({"groups", "tests", "branches", "topics", "lessons"})
VALID_DEPENDENCY_MODES = frozenset({"default", "detach", "reassign", "cascade"})
REVIEW_TOKEN_SALT_ASSESSMENT = "reviewed-assessment-removal"
REVIEW_TOKEN_SALT_RESOURCE = "reviewed-resource-deletion"


def _supported_modes(spec: ResourceSpec) -> list[str]:
    modes = ["default"]
    if spec.key in DETACH_SUPPORTED:
        modes.append("detach")
    if spec.key in REASSIGN_SUPPORTED:
        modes.append("reassign")
    if "cascade" not in modes:
        modes.append("cascade")
    return modes


def _validate_reassign_target(spec: ResourceSpec, obj, reassign_to_id: int | None):
    if spec.key not in REASSIGN_SUPPORTED:
        raise ResourceError("Reassignment mode is not supported for this resource.", code="invalid_mode")
    if type(reassign_to_id) is not int or not 0 < reassign_to_id < 2**63:
        raise ResourceError("Choose a valid target record ID for reassignment.", code="missing_reassign_target")
    if reassign_to_id == obj.pk:
        raise ResourceError("Choose a different target record for reassignment.", code="invalid_reassign_target")
    target = spec.model._default_manager.filter(pk=reassign_to_id).first()
    if target is None:
        raise ResourceError("Reassignment target was not found.", code="reassign_target_not_found", status=404)
    if spec.key == "branches":
        if target.center_id != obj.center_id:
            raise ResourceError("Branches can only be reassigned within the same learning center.", code="cross_center_reassign", status=409)
        if not target.is_active:
            raise ResourceError("Choose an active destination branch.", code="inactive_target", status=409)
    elif spec.key == "centers":
        if not target.is_active:
            raise ResourceError("Choose an active destination learning center.", code="inactive_target", status=409)
    elif spec.key == "topics":
        cursor = target
        while cursor is not None:
            if cursor.pk == obj.pk:
                raise ResourceError("Cannot reassign a topic to one of its own descendants.", code="cycle_reassign", status=409)
            cursor = cursor.parent
    return target


def _apply_reassign(spec: ResourceSpec, obj, target) -> list[tuple[str, type[models.Model], list[int]]]:
    """Reassign ordinary child academic links from obj to target. Returns (category, model, ids)."""
    moved: list[tuple[str, type[models.Model], list[int]]] = []
    if spec.key == "centers":
        from apps.organizations.models import CenterBranch

        b_ids = list(CenterBranch.objects.filter(center=obj).order_by("pk").values_list("pk", flat=True))
        if b_ids:
            CenterBranch.objects.filter(pk__in=b_ids).update(center=target)
            moved.append(("reassigned", CenterBranch, b_ids))
        u_ids = list(User.objects.filter(learning_center=obj).order_by("pk").values_list("pk", flat=True))
        if u_ids:
            User.objects.filter(pk__in=u_ids).update(learning_center=target)
            moved.append(("reassigned", User, u_ids))
    elif spec.key == "branches":
        from apps.courses.models import StudentGroup

        g_ids = list(StudentGroup.objects.filter(branch=obj).order_by("pk").values_list("pk", flat=True))
        if g_ids:
            StudentGroup.objects.filter(pk__in=g_ids).update(branch=target)
            moved.append(("reassigned", StudentGroup, g_ids))
        u_ids = list(User.objects.filter(branch=obj).order_by("pk").values_list("pk", flat=True))
        if u_ids:
            User.objects.filter(pk__in=u_ids).update(branch=target)
            moved.append(("reassigned", User, u_ids))
    elif spec.key == "courses":
        from apps.courses.models import Module
        from apps.tests.models import Test

        m_ids = list(Module.objects.filter(course=obj).order_by("pk").values_list("pk", flat=True))
        if m_ids:
            Module.objects.filter(pk__in=m_ids).update(course=target)
            moved.append(("reassigned", Module, m_ids))
        t_ids = list(Test.objects.filter(course=obj).order_by("pk").values_list("pk", flat=True))
        if t_ids:
            Test.objects.filter(pk__in=t_ids).update(course=target)
            moved.append(("reassigned", Test, t_ids))
    elif spec.key == "modules":
        from apps.courses.models import Lesson
        from apps.tests.models import Test

        l_ids = list(Lesson.objects.filter(module=obj).order_by("pk").values_list("pk", flat=True))
        if l_ids:
            Lesson.objects.filter(pk__in=l_ids).update(module=target)
            moved.append(("reassigned", Lesson, l_ids))
        t_ids = list(Test.objects.filter(module=obj).order_by("pk").values_list("pk", flat=True))
        if t_ids:
            Test.objects.filter(pk__in=t_ids).update(module=target)
            moved.append(("reassigned", Test, t_ids))
    elif spec.key == "topics":
        from apps.courses.models import Category, Course

        c_ids = list(Category.objects.filter(parent=obj).order_by("pk").values_list("pk", flat=True))
        if c_ids:
            Category.objects.filter(pk__in=c_ids).update(parent=target)
            moved.append(("reassigned", Category, c_ids))
        course_ids = list(Course.objects.filter(category=obj).order_by("pk").values_list("pk", flat=True))
        if course_ids:
            Course.objects.filter(pk__in=course_ids).update(category=target)
            moved.append(("reassigned", Course, course_ids))
    elif spec.key == "grammar_categories":
        from apps.vocabulary.models import GrammarExercise

        e_ids = list(GrammarExercise.objects.filter(category=obj).order_by("pk").values_list("pk", flat=True))
        if e_ids:
            GrammarExercise.objects.filter(pk__in=e_ids).update(category=target)
            moved.append(("reassigned", GrammarExercise, e_ids))
    return moved


def _apply_detach(spec: ResourceSpec, obj) -> list[tuple[str, type[models.Model], list[int]]]:
    """Detach ordinary nullable/M2M links from obj before deletion. Returns (category, model, ids)."""
    detached: list[tuple[str, type[models.Model], list[int]]] = []
    if spec.key == "groups":
        from apps.courses.models import ClassroomTelegramMember
        from apps.tests.models import Test
        from apps.vocabulary.models import VocabularyPack

        member_ids = list(obj.students.order_by("pk").values_list("pk", flat=True))
        if member_ids:
            obj.students.clear()
            detached.append(("detached", User, member_ids))
        tg_ids = list(ClassroomTelegramMember.objects.filter(group=obj).order_by("pk").values_list("pk", flat=True))
        if tg_ids or obj.telegram_chat_id:
            ClassroomTelegramMember.objects.filter(pk__in=tg_ids).delete()
            obj.telegram_chat_id = None
            obj.telegram_chat_title = ""
            obj.save(update_fields=["telegram_chat_id", "telegram_chat_title"])
            if tg_ids:
                detached.append(("detached", ClassroomTelegramMember, tg_ids))
        t_ids = list(Test.objects.filter(assigned_group=obj).order_by("pk").values_list("pk", flat=True))
        if t_ids:
            Test.objects.filter(pk__in=t_ids).update(assigned_group=None)
            detached.append(("detached", Test, t_ids))
        vp_ids = list(VocabularyPack.objects.filter(group=obj).order_by("pk").values_list("pk", flat=True))
        if vp_ids:
            VocabularyPack.objects.filter(pk__in=vp_ids).update(group=None)
            detached.append(("detached", VocabularyPack, vp_ids))
    elif spec.key == "tests":
        from apps.courses.models import Homework

        if obj.assigned_group_id:
            group_cls = type(obj.assigned_group)
            gid = obj.assigned_group_id
            obj.assigned_group = None
            obj.save(update_fields=["assigned_group"])
            detached.append(("detached", group_cls, [gid]))
        hw_ids = list(
            Homework.objects.filter(test=obj, submissions__isnull=True)
            .order_by("pk")
            .values_list("pk", flat=True)
            .distinct()
        )
        if hw_ids:
            Homework.objects.filter(pk__in=hw_ids).update(test=None)
            detached.append(("detached", Homework, hw_ids))
    elif spec.key == "branches":
        from apps.courses.models import StudentGroup

        g_ids = list(StudentGroup.objects.filter(branch=obj).order_by("pk").values_list("pk", flat=True))
        if g_ids:
            StudentGroup.objects.filter(pk__in=g_ids).update(branch=None)
            detached.append(("detached", StudentGroup, g_ids))
        u_ids = list(User.objects.filter(branch=obj).order_by("pk").values_list("pk", flat=True))
        if u_ids:
            User.objects.filter(pk__in=u_ids).update(branch=None)
            detached.append(("detached", User, u_ids))
    elif spec.key == "topics":
        from apps.courses.models import Category, Course

        c_ids = list(Category.objects.filter(parent=obj).order_by("pk").values_list("pk", flat=True))
        if c_ids:
            Category.objects.filter(pk__in=c_ids).update(parent=None)
            detached.append(("detached", Category, c_ids))
        course_ids = list(Course.objects.filter(category=obj).order_by("pk").values_list("pk", flat=True))
        if course_ids:
            Course.objects.filter(pk__in=course_ids).update(category=None)
            detached.append(("detached", Course, course_ids))
    elif spec.key == "lessons":
        from apps.courses.models import Homework

        hw_ids = list(Homework.objects.filter(lesson=obj).order_by("pk").values_list("pk", flat=True))
        if hw_ids:
            Homework.objects.filter(pk__in=hw_ids).update(lesson=None)
            detached.append(("detached", Homework, hw_ids))
    return detached


def _clear_test_protections(test_ids: list[int]) -> None:
    if not test_ids:
        return
    from apps.results.models import Certificate, RashCertificateHistory, Result
    from apps.tests.models import (
        RashCalibration,
        RashEditorialDecision,
        RashExamPackage,
        RashResultRevision,
        TestAttempt,
    )

    result_ids = list(Result.all_objects.filter(test_id__in=test_ids).values_list("pk", flat=True))
    Certificate.objects.filter(
        Q(result_id__in=result_ids)
        | Q(rash_revision__result_id__in=result_ids)
        | Q(rash_revision__calibration__package__test_id__in=test_ids)
    ).delete()
    RashCertificateHistory.objects.filter(
        Q(revision__result_id__in=result_ids)
        | Q(revision__calibration__package__test_id__in=test_ids)
    ).delete()
    RashResultRevision.objects.filter(
        Q(result_id__in=result_ids)
        | Q(calibration__package__test_id__in=test_ids)
    ).delete()
    RashEditorialDecision.objects.filter(package__test_id__in=test_ids).delete()
    RashCalibration.objects.filter(package__test_id__in=test_ids).delete()
    RashExamPackage.objects.filter(
        Q(test_id__in=test_ids) | Q(supersedes__test_id__in=test_ids)
    ).update(supersedes=None)
    RashExamPackage.objects.filter(test_id__in=test_ids).delete()
    TestAttempt.objects.filter(test_id__in=test_ids, status=TestAttempt.Status.IN_PROGRESS).update(
        status=TestAttempt.Status.TIMEOUT
    )


def _apply_cascade_prepare(spec: ResourceSpec, obj) -> list[tuple[str, type[models.Model], list[int]]]:
    """Detach M2M/FK links and clear PROTECT blockers before superuser cascade deletion."""
    ops: list[tuple[str, type[models.Model], list[int]]] = []
    if spec.key == "tests":
        from apps.courses.models import Homework

        _clear_test_protections([obj.pk])
        if obj.assigned_group_id:
            gid = obj.assigned_group_id
            obj.assigned_group = None
            obj.save(update_fields=["assigned_group"])
            ops.append(("detached", type(obj), [gid]))
        hw_ids = list(Homework.objects.filter(test=obj).order_by("pk").values_list("pk", flat=True))
        if hw_ids:
            Homework.objects.filter(pk__in=hw_ids).update(test=None)
            ops.append(("detached", Homework, hw_ids))
    elif spec.key == "groups":
        from apps.courses.models import ClassroomTelegramMember, Homework
        from apps.results.models import Certificate, RashCertificateHistory, Result
        from apps.tests.models import RashResultRevision, Test, TestAttempt
        from apps.tests.record_removal import related_attempts
        from apps.vocabulary.models import VocabularyPack

        attempts = related_attempts("groups", obj)
        attempt_ids = list(attempts.values_list("pk", flat=True))
        if attempt_ids:
            attempts.filter(status=TestAttempt.Status.IN_PROGRESS).update(status=TestAttempt.Status.TIMEOUT)
            res_ids = list(Result.all_objects.filter(attempt_id__in=attempt_ids).values_list("pk", flat=True))
            if res_ids:
                Certificate.objects.filter(Q(result_id__in=res_ids) | Q(rash_revision__result_id__in=res_ids)).delete()
                RashCertificateHistory.objects.filter(revision__result_id__in=res_ids).delete()
                RashResultRevision.objects.filter(result_id__in=res_ids).delete()
        member_ids = list(obj.students.order_by("pk").values_list("pk", flat=True))
        if member_ids:
            obj.students.clear()
            ops.append(("detached", User, member_ids))
        tg_ids = list(ClassroomTelegramMember.objects.filter(group=obj).order_by("pk").values_list("pk", flat=True))
        if tg_ids or obj.telegram_chat_id:
            ClassroomTelegramMember.objects.filter(pk__in=tg_ids).delete()
            obj.telegram_chat_id = None
            obj.telegram_chat_title = ""
            obj.save(update_fields=["telegram_chat_id", "telegram_chat_title"])
            if tg_ids:
                ops.append(("detached", ClassroomTelegramMember, tg_ids))
        t_ids = list(Test.objects.filter(assigned_group=obj).order_by("pk").values_list("pk", flat=True))
        if t_ids:
            Test.objects.filter(pk__in=t_ids).update(assigned_group=None)
            ops.append(("detached", Test, t_ids))
        vp_ids = list(VocabularyPack.objects.filter(group=obj).order_by("pk").values_list("pk", flat=True))
        if vp_ids:
            VocabularyPack.objects.filter(pk__in=vp_ids).update(group=None)
            ops.append(("detached", VocabularyPack, vp_ids))
        hw_ids = list(Homework.objects.filter(group=obj).order_by("pk").values_list("pk", flat=True))
        if hw_ids:
            ops.append(("selected", Homework, hw_ids))
    elif spec.key == "attempts":
        from apps.results.models import Certificate, RashCertificateHistory, Result
        from apps.tests.models import RashResultRevision, TestAttempt

        if obj.status == TestAttempt.Status.IN_PROGRESS:
            obj.status = TestAttempt.Status.TIMEOUT
            obj.save(update_fields=["status"])
        res_ids = list(Result.all_objects.filter(attempt=obj).values_list("pk", flat=True))
        if res_ids:
            Certificate.objects.filter(Q(result_id__in=res_ids) | Q(rash_revision__result_id__in=res_ids)).delete()
            RashCertificateHistory.objects.filter(revision__result_id__in=res_ids).delete()
            RashResultRevision.objects.filter(result_id__in=res_ids).delete()
    elif spec.key == "results":
        from apps.results.models import Certificate, RashCertificateHistory
        from apps.tests.models import RashResultRevision

        Certificate.objects.filter(result=obj).delete()
        RashCertificateHistory.objects.filter(revision__result=obj).delete()
        RashResultRevision.objects.filter(result=obj).delete()
    elif spec.key == "branches":
        from apps.courses.models import StudentGroup

        g_ids = list(StudentGroup.objects.filter(branch=obj).order_by("pk").values_list("pk", flat=True))
        if g_ids:
            StudentGroup.objects.filter(pk__in=g_ids).update(branch=None)
            ops.append(("detached", StudentGroup, g_ids))
        u_ids = list(User.objects.filter(branch=obj).order_by("pk").values_list("pk", flat=True))
        if u_ids:
            User.objects.filter(pk__in=u_ids).update(branch=None)
            ops.append(("detached", User, u_ids))
    elif spec.key == "centers":
        from apps.courses.models import StudentGroup
        from apps.organizations.models import CenterBranch

        u_center_ids = list(User.objects.filter(learning_center=obj).order_by("pk").values_list("pk", flat=True))
        if u_center_ids:
            User.objects.filter(pk__in=u_center_ids).update(learning_center=None)
            ops.append(("detached", User, u_center_ids))
        u_branch_ids = list(User.objects.filter(branch__center=obj).order_by("pk").values_list("pk", flat=True))
        if u_branch_ids:
            User.objects.filter(pk__in=u_branch_ids).update(branch=None)
            ops.append(("detached", User, u_branch_ids))
        g_ids = list(StudentGroup.objects.filter(branch__center=obj).order_by("pk").values_list("pk", flat=True))
        if g_ids:
            StudentGroup.objects.filter(pk__in=g_ids).update(branch=None)
            ops.append(("detached", StudentGroup, g_ids))
        b_ids = list(CenterBranch.objects.filter(center=obj).order_by("pk").values_list("pk", flat=True))
        if b_ids:
            CenterBranch.objects.filter(pk__in=b_ids).delete()
            ops.append(("selected", CenterBranch, b_ids))
    elif spec.key == "courses":
        from apps.courses.models import Homework
        from apps.tests.models import Test

        t_ids = list(Test.objects.filter(course=obj).values_list("pk", flat=True))
        _clear_test_protections(t_ids)
        hw_ids = list(Homework.objects.filter(test_id__in=t_ids).values_list("pk", flat=True)) if t_ids else []
        if hw_ids:
            Homework.objects.filter(pk__in=hw_ids).update(test=None)
    elif spec.key in ("topics", "lessons"):
        ops.extend(_apply_detach(spec, obj))
    return ops


def _fingerprint(collector, obj, side_effect_rows, extra_ops=()):
    """Hash the exact dependency identities, including links that will be detached or reassigned."""
    digest = sha256(f"{obj._meta.label_lower}:{obj.pk}".encode())
    parts = [(model._meta.label_lower, sorted(item.pk for item in rows)) for model, rows in collector.data.items()]
    parts.extend((qs.model._meta.label_lower, qs.order_by("pk").values_list("pk", flat=True).iterator()) for qs in collector.fast_deletes)
    for (field, _), batches in collector.field_updates.items():
        for batch in batches:
            ids = batch.order_by("pk").values_list("pk", flat=True).iterator() if isinstance(batch, QuerySet) else sorted(row.pk for row in batch)
            parts.append((f"{field.model._meta.label_lower}.{field.name}", ids))
    parts.extend((name, rows.order_by("pk").values_list("pk", flat=True).iterator()) for name, rows in side_effect_rows.items())
    for op_cat, model, ids in extra_ops:
        parts.append((f"{op_cat}:{model._meta.label_lower}", sorted(ids)))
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


def _build_impact_summary(dependencies: list[dict[str, Any]], blockers: list[dict[str, Any]]) -> dict[str, Any]:
    removed_count = sum(d["count"] for d in dependencies if d["category"] == "removed")
    detached_count = sum(d["count"] for d in dependencies if d["category"] == "detached")
    reassigned_count = sum(d["count"] for d in dependencies if d["category"] == "reassigned")
    selected_count = sum(d["count"] for d in dependencies if d["category"] == "selected")
    blocked_count = sum(b["count"] for b in blockers)
    by_model: dict[str, int] = {}
    for dep in dependencies:
        by_model[dep["model"]] = by_model.get(dep["model"], 0) + dep["count"]
    return {
        "affected_total": 1 + removed_count + detached_count + reassigned_count + selected_count,
        "removed_count": removed_count,
        "detached_count": detached_count,
        "reassigned_count": reassigned_count,
        "selected_count": selected_count,
        "blocked_count": blocked_count,
        "by_model": by_model,
    }


def _collect_plan(
    spec: ResourceSpec,
    obj,
    *,
    exam_records: bool,
    assignments: bool,
    dependency_mode: str,
    reassign_to_id: int | None,
    extra_ops: list[tuple[str, type[models.Model], list[int]]],
) -> tuple[Collector | None, dict[str, Any]]:
    selected_models: set[str] = set()
    if exam_records:
        selected_models |= set(EXAM_RECORDS)
        if assignments:
            selected_models |= {"courses.homework", "courses.homeworksubmission"}
    if dependency_mode == "cascade" and spec.key in CASCADE_EXTRA_MODELS:
        selected_models |= set(CASCADE_EXTRA_MODELS[spec.key])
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

    for op_cat, model, ids in extra_ops:
        add(op_cat, model, len(ids))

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
            cat = _category(label)
            # FINANCIAL, AUDIT, IDENTITY are NEVER downgraded automatically.
            # In superuser cascade mode, non-financial/non-audit HISTORY rows
            # (reports, enrollments, attempts, results, submissions, certificates) become selected.
            if cat not in ("financial", "audit", "identity") and (
                label in selected_models or (dependency_mode == "cascade" and cat == "history")
            ):
                cat = "selected"
            add(cat, model, len(items), _samples(items))
        for qs in collector.fast_deletes:
            count = qs.count()
            label = qs.model._meta.label_lower
            cat = _category(label)
            if cat not in ("financial", "audit", "identity") and (
                label in selected_models or (dependency_mode == "cascade" and cat == "history")
            ):
                cat = "selected"
            add(cat, qs.model, count, _samples(qs[:5]) if count else ())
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
            if category in ("removed", "identity", "history") or (
                label == "attendance.attendanceauditlog" and fld.name == "record"
            ):
                add("detached", fld.model, count)
            else:
                add(category, fld.model, count)
        if assignments and spec.key == "tests" and obj.assigned_group_id:
            add("detached", type(obj.assigned_group), 1, _samples([obj.assigned_group]))

    blockers = [g for g in groups.values() if g["category"] in BLOCKING]
    if dependency_mode == "cascade":
        guards = []
    else:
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
    if spec.key in REASSIGN_SUPPORTED and blockers:
        remedies.append("reassign_dependencies")
    if spec.key in DETACH_SUPPORTED and blockers:
        remedies.append("detach_dependencies")
    remedies.extend(spec.extra_remedies)

    eligible = collected and not blockers
    dependencies = sorted(groups.values(), key=lambda g: (g["category"], g["model"]))
    effects = _side_effect_rows(spec, obj) if (exam_records and eligible) else {}
    graph_digest = _fingerprint(collector, obj, effects, extra_ops=extra_ops) if collected else ""
    plan = {
        "resource": spec.key,
        "id": obj.pk,
        "title": _label(obj),
        "state": _state(spec, obj),
        "eligible": eligible,
        "confirmation": f"DELETE {spec.key} {obj.pk}",
        "dependencies": dependencies,
        "blockers": blockers,
        "remedies": remedies,
        "retention": sorted(categories & {"financial", "audit", "history"}),
        "exam_records": exam_records,
        "can_select_exam_records": spec.key in ASSESSMENT_RESOURCES,
        "remove_assignments": assignments,
        "can_remove_assignments": exam_records and spec.key in ASSIGNMENT_RESOURCES,
        "dependency_mode": dependency_mode,
        "reassign_to_id": reassign_to_id if dependency_mode == "reassign" else None,
        "supported_modes": _supported_modes(spec),
        "impact_summary": _build_impact_summary(dependencies, blockers),
        "impact_digest": graph_digest,
    }
    if exam_records and eligible:
        plan["effects"] = {name: queryset.count() for name, queryset in effects.items()}
        plan["review_token"] = signing.dumps({
            "graph": graph_digest,
            "assignments": assignments,
            "assigned_group": obj.assigned_group_id if assignments and spec.key == "tests" else None,
            "dependency_mode": dependency_mode,
            "reassign_to_id": reassign_to_id if dependency_mode == "reassign" else None,
        }, salt=REVIEW_TOKEN_SALT_ASSESSMENT)
    elif eligible:
        plan["review_token"] = signing.dumps({
            "resource": spec.key,
            "id": obj.pk,
            "graph": graph_digest,
            "dependency_mode": dependency_mode,
            "reassign_to_id": reassign_to_id if dependency_mode == "reassign" else None,
        }, salt=REVIEW_TOKEN_SALT_RESOURCE)
    return (collector if eligible else None), plan


def build_deletion_plan(
    spec: ResourceSpec,
    obj,
    *,
    exam_records=False,
    assignments=False,
    dependency_mode: str = "default",
    reassign_to_id: int | None = None,
) -> tuple[Collector | None, dict[str, Any]]:
    """Return the collector (when deletion is allowed) and the reviewed plan without mutating the DB."""
    from django.db import transaction

    mode = (dependency_mode or "default").strip().lower()
    if mode not in VALID_DEPENDENCY_MODES:
        raise ResourceError("Unsupported dependency_mode. Use default, detach, reassign, or cascade.", code="invalid_mode")
    if mode == "cascade":
        if spec.key in ASSESSMENT_RESOURCES:
            exam_records = True
        if spec.key in ASSIGNMENT_RESOURCES:
            assignments = True
    exam_records = bool(exam_records and spec.key in ASSESSMENT_RESOURCES)
    assignments = bool(exam_records and assignments and spec.key in ASSIGNMENT_RESOURCES)

    if mode == "cascade":
        with transaction.atomic():
            extra_ops = _apply_cascade_prepare(spec, obj)
            collector, plan = _collect_plan(
                spec,
                obj,
                exam_records=exam_records,
                assignments=assignments,
                dependency_mode=mode,
                reassign_to_id=None,
                extra_ops=extra_ops,
            )
            transaction.set_rollback(True)
        return collector, plan

    if mode == "reassign":
        target = _validate_reassign_target(spec, obj, reassign_to_id)
        with transaction.atomic():
            extra_ops = _apply_reassign(spec, obj, target)
            collector, plan = _collect_plan(
                spec,
                obj,
                exam_records=exam_records,
                assignments=assignments,
                dependency_mode=mode,
                reassign_to_id=target.pk,
                extra_ops=extra_ops,
            )
            transaction.set_rollback(True)
        return collector, plan

    if mode == "detach":
        if spec.key not in DETACH_SUPPORTED:
            raise ResourceError("Detachment mode is not supported for this resource.", code="invalid_mode")
        with transaction.atomic():
            extra_ops = _apply_detach(spec, obj)
            collector, plan = _collect_plan(
                spec,
                obj,
                exam_records=exam_records,
                assignments=assignments,
                dependency_mode=mode,
                reassign_to_id=None,
                extra_ops=extra_ops,
            )
            transaction.set_rollback(True)
        return collector, plan

    return _collect_plan(
        spec,
        obj,
        exam_records=exam_records,
        assignments=assignments,
        dependency_mode=mode,
        reassign_to_id=None,
        extra_ops=[],
    )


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
        attempt_id = spec.manager.filter(pk=pk).values_list("attempt_id", flat=True).first()
        if attempt_id:
            list(apps.get_model("tests.TestAttempt").objects.select_for_update().filter(pk=attempt_id).values_list("pk", flat=True))
    if spec.key == "student_answers":
        attempt_id = spec.manager.filter(pk=pk).values_list("attempt_id", flat=True).first()
        if attempt_id:
            list(apps.get_model("tests.TestAttempt").objects.select_for_update().filter(pk=attempt_id).values_list("pk", flat=True))
    if spec.key == "certificates":
        result_id = spec.manager.filter(pk=pk).values_list("result_id", flat=True).first()
        list(apps.get_model("results.Result").all_objects.select_for_update().filter(pk=result_id).values_list("pk", flat=True))
    obj = spec.manager.select_for_update(of=("self",)).filter(pk=pk).order_by().first()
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
    if raw is None and fld.null:
        return None
    if isinstance(fld, (models.CharField, models.TextField)):
        if not isinstance(raw, str):
            raise ResourceError(f"{name}: text expected.")
        value = raw.strip()
        if not value and not fld.blank:
            raise ResourceError(f"{name}: required.")
        return value
    if isinstance(fld, models.BigIntegerField):
        if type(raw) is not int or not -(2**63) <= raw <= 2**63 - 1:
            raise ResourceError(f"{name}: 64-bit integer expected.")
        return raw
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
    if name == "options" and model._meta.label_lower == "vocabulary.grammarexercise":
        if not isinstance(raw, list) or not 1 <= len(raw) <= 10 or any(not isinstance(x, str) or not x.strip() for x in raw):
            raise ResourceError("options: provide 1 to 10 non-empty text choices.")
        return [x.strip()[:255] for x in raw]
    if isinstance(fld, models.DateTimeField):
        if not isinstance(raw, str) or not 1 <= len(raw) <= 40:
            raise ResourceError(f"{name}: ISO datetime expected.")
        from django.utils.dateparse import parse_datetime
        from django.utils import timezone

        parsed = parse_datetime(raw)
        if parsed is None:
            raise ResourceError(f"{name}: invalid datetime.")
        if timezone.is_naive(parsed):
            parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
        return parsed
    if isinstance(fld, (models.DateField, models.DecimalField)):
        if isinstance(raw, (int, float)) and isinstance(fld, models.DecimalField):
            raw = str(raw)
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


def _recalculate_result_for_answer(answer, actor, reason: str) -> dict[str, Any]:
    """Recompute Result totals after an administrative StudentAnswer grade correction."""
    from apps.results.models import Result
    from apps.tests.models import StudentAnswer
    from apps.tests.reconciliation import reconcile_academic_change

    attempt = answer.attempt
    result = Result.all_objects.select_for_update().filter(attempt=attempt).first()
    if result is not None:
        answers = list(
            StudentAnswer.objects.filter(attempt=attempt).select_related("question")
        )
        total_questions = attempt.test.questions.count()
        correct = sum(1 for a in answers if a.is_correct is True)
        wrong = sum(1 for a in answers if a.is_correct is False)
        unanswered = max(0, total_questions - correct - wrong)
        score = sum((Decimal(a.question.points) for a in answers if a.is_correct is True), Decimal("0"))
        max_score = sum(
            (Decimal(pts) for pts in attempt.test.questions.values_list("points", flat=True)),
            Decimal("0"),
        )
        pct = ((score / max_score) * Decimal("100")).quantize(Decimal("0.01")) if max_score > 0 else Decimal("0.00")
        result.correct_answers = correct
        result.wrong_answers = wrong
        result.unanswered = unanswered
        result.score = score
        result.max_score = max_score
        result.percentage = pct
        result.is_passed = pct >= Decimal(attempt.test.pass_percentage)
        result.save(
            update_fields=[
                "correct_answers", "wrong_answers", "unanswered",
                "score", "max_score", "percentage", "is_passed",
            ]
        )
    return reconcile_academic_change(
        attempt_ids=[attempt.pk],
        test_ids=[attempt.test_id],
        student_ids=[attempt.student_id],
        actor=actor,
        reason=reason,
    )


def update_fields(spec: ResourceSpec, obj, actor, data: dict[str, Any], *, reason: str):
    if not isinstance(data, dict):
        raise ResourceError("Provide the fields as an object.")
    if spec.key == "questions" and _question_guard(obj):
        raise ResourceError("Questions cannot be edited after attempts exist. Use answer-key correction instead.", code="assessment_locked", status=409)
    if spec.key == "exam_templates" and "is_verified" in data and not actor.is_superuser:
        raise ResourceError("Platform superuser required to change profile verification.", code="superuser_required", status=403)
    if spec.key == "student_answers":
        from apps.tests.models import TestAttempt

        if obj.attempt.status == TestAttempt.Status.IN_PROGRESS and obj.attempt.voided_at is None:
            raise ResourceError("Cannot correct answers on an in-progress exam attempt.", code="active_attempts", status=409)
        if obj.attempt.voided_at is not None:
            raise ResourceError("Cannot correct answers on a voided attempt.", code="attempt_voided", status=409)
    if spec.key == "arena_questions" and _arena_question_guard(obj):
        raise ResourceError("Cannot edit questions during a live Arena match.", code="active_arena_room", status=409)
    if spec.key == "essay_submissions" and "status" in data:
        new_status = _coerce(spec.model, "status", data["status"])
        allowed = obj.STATUS_TRANSITIONS.get(obj.status, frozenset())
        if new_status != obj.status and new_status not in allowed:
            raise ResourceError(f"Invalid essay status transition from {obj.status} to {new_status}.", code="invalid_transition", status=409)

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
    elif spec.key == "student_answers":
        _recalculate_result_for_answer(obj, actor, reason)
    elif spec.key == "homework_submissions":
        from apps.tests.reconciliation import reconcile_academic_change

        reconcile_academic_change(
            student_ids=[obj.student_id],
            group_ids=[obj.homework.group_id] if obj.homework.group_id else None,
            actor=actor,
            reason=reason,
        )
    elif spec.key == "attendance_records":
        from apps.attendance.models import AttendanceAuditLog
        from apps.tests.reconciliation import reconcile_academic_change

        for field_name, (old_val, new_val) in changes.items():
            AttendanceAuditLog.objects.create(
                session=obj.session,
                record=obj,
                student=obj.student,
                actor=actor,
                field=field_name[:32],
                old_value=str(old_val)[:200],
                new_value=str(new_val)[:200],
                reason=reason[:200],
            )
        reconcile_academic_change(
            student_ids=[obj.student_id],
            group_ids=[obj.session.group_id],
            actor=actor,
            reason=reason,
        )

    _audit(actor, obj, spec, "edit", reason, changes={k: [str(a)[:200], str(b)[:200]] for k, (a, b) in changes.items()})
    return obj


def _creation_parent(model, raw_id, **filters):
    if type(raw_id) is not int or not 0 < raw_id < 2**63:
        return None
    return model._default_manager.select_for_update(of=("self",)).filter(pk=raw_id, **filters).order_by().first()


def create(spec: ResourceSpec, actor, data: dict[str, Any], *, reason: str):
    if not spec.creatable:
        raise ResourceError("Use the dedicated editor to create this resource.", code="not_creatable")
    if not isinstance(data, dict):
        raise ResourceError("Provide the fields as an object.")
    values = {name: _coerce(spec.model, name, raw) for name, raw in data.items() if name in spec.editable}
    if spec.key == "exam_templates" and values.get("is_verified") and not actor.is_superuser:
        raise ResourceError("Platform superuser required to create a verified scoring profile.", code="superuser_required", status=403)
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
    if spec.key == "attendance_records":
        from apps.attendance.models import AttendanceSession

        session = _creation_parent(AttendanceSession, data.get("session_id"))
        student = _creation_parent(User, data.get("student_id"), role=User.Role.STUDENT, anonymized_at__isnull=True)
        if session is None or student is None:
            raise ResourceError("Choose an existing attendance session and student by ID.")
        if session.status != AttendanceSession.Status.DRAFT:
            raise ResourceError("Records can only be added directly to draft attendance sessions.", code="attendance_closed", status=409)
        values["session"] = session
        values["student"] = student
        values["marked_by"] = actor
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
    if spec.key == "vocabulary_packs":
        from apps.courses.models import StudentGroup

        teacher_id = data.get("teacher_id")
        if teacher_id is not None:
            teacher = _creation_parent(User, teacher_id, is_active=True, anonymized_at__isnull=True, is_bot=False)
            if teacher is None:
                raise ResourceError("Choose an active owner teacher by ID.")
            values["teacher"] = teacher
        else:
            values["teacher"] = actor
        if data.get("group_id") is not None:
            group = _creation_parent(StudentGroup, data.get("group_id"))
            if group is None:
                raise ResourceError("Choose an existing group by ID.")
            values["group"] = group
    if spec.key == "assignments":
        from apps.courses.models import StudentGroup
        from apps.tests.models import Test

        group = _creation_parent(StudentGroup, data.get("group_id"))
        if group is None:
            raise ResourceError("Choose an existing group by ID.")
        values["group"] = group
        values["created_by"] = actor
        if data.get("test_id") is not None:
            test = _creation_parent(Test, data.get("test_id"))
            if test is None:
                raise ResourceError("Choose an existing test by ID.")
            values["test"] = test
        if "due_date" not in values:
            from datetime import timedelta
            from django.utils import timezone

            values["due_date"] = timezone.now() + timedelta(days=7)
    if spec.key == "essay_topics":
        values["created_by"] = actor
    if spec.key == "essay_assignments":
        from apps.courses.models import StudentGroup
        from apps.essays.models import EssayTopic

        topic = _creation_parent(EssayTopic, data.get("topic_id"))
        group = _creation_parent(StudentGroup, data.get("group_id"))
        if topic is None or group is None:
            raise ResourceError("Choose an existing essay topic and group by ID.")
        values["topic"] = topic
        values["group"] = group
        values["assigned_by"] = actor
    if spec.key == "telegram_destinations":
        from apps.courses.models import StudentGroup
        from django.utils import timezone

        if data.get("group_id") is not None:
            group = _creation_parent(StudentGroup, data.get("group_id"))
            if group is None:
                raise ResourceError("Choose an existing group by ID.")
            values["group"] = group
        if values.get("is_approved"):
            values["approved_by"] = actor
            values["approved_at"] = timezone.now()
    if spec.key == "grammar_exercises":
        from apps.vocabulary.models import GrammarCategory

        cat = _creation_parent(GrammarCategory, data.get("category_id"))
        if cat is None:
            raise ResourceError("Choose an existing grammar category by ID.")
        values["category"] = cat
    if spec.key == "arena_questions":
        from apps.arena.models import ArenaRoom

        room = _creation_parent(ArenaRoom, data.get("room_id"))
        if room is None:
            raise ResourceError("Choose an existing Arena room by ID.")
        if room.status == ArenaRoom.Status.STARTED:
            raise ResourceError("Cannot add questions to an active Arena match.", code="active_arena_room", status=409)
        values["room"] = room
    if spec.key == "tournaments":
        from apps.tests.models import Test

        test = _creation_parent(Test, data.get("test_id"))
        if test is None:
            raise ResourceError("Choose an existing test by ID.")
        values["test"] = test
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


def _verify_review_token(review_token: str, plan: dict[str, Any], *, exam_records: bool) -> None:
    salt = REVIEW_TOKEN_SALT_ASSESSMENT if exam_records else REVIEW_TOKEN_SALT_RESOURCE
    expected_token = plan.get("review_token")
    if not expected_token or not isinstance(review_token, str) or not review_token:
        raise ResourceError("A fresh impact preview token is required. Review dependencies first.", code="review_changed", status=409)
    try:
        reviewed = signing.loads(review_token, salt=salt, max_age=900)
        expected = signing.loads(expected_token, salt=salt)
    except (signing.BadSignature, TypeError, ValueError):
        reviewed = None
        expected = None
    if not reviewed or reviewed != expected:
        raise ResourceError("The dependency review changed or expired. Review it again.", code="review_changed", status=409)


def delete(
    spec: ResourceSpec,
    obj,
    actor,
    *,
    reason: str,
    exam_records=False,
    assignments=False,
    review_token: str | None = None,
    dependency_mode: str = "default",
    reassign_to_id: int | None = None,
    strict_review: bool = False,
    purge_finance_and_audit: bool = False,
) -> dict[str, Any]:
    if purge_finance_and_audit and not actor.is_superuser:
        raise ResourceError("Platform superuser required to purge finance and audit records.", status=403, code="superuser_required")
    mode = (dependency_mode or "default").strip().lower()
    if mode not in VALID_DEPENDENCY_MODES:
        raise ResourceError("Unsupported dependency_mode. Use default, detach, reassign, or cascade.", code="invalid_mode")
    if mode == "cascade":
        if spec.key in ASSESSMENT_RESOURCES:
            exam_records = True
        if spec.key in ASSIGNMENT_RESOURCES:
            assignments = True
    if exam_records and spec.key not in ASSESSMENT_RESOURCES:
        raise ResourceError("Assessment review does not apply to this resource.")
    if (exam_records or mode == "cascade" or spec.key == "certificates") and not actor.is_superuser:
        raise ResourceError("Platform superuser required.", status=403, code="superuser_required")
    if exam_records and spec.key in ASSESSMENT_RESOURCES:
        from apps.tests.record_removal import related_attempts

        if assignments and spec.key in ASSIGNMENT_RESOURCES:
            list(_reviewed_assignments(spec, obj).order_by("pk").select_for_update().values_list("pk", flat=True))
        attempts = related_attempts(spec.key, obj).order_by("pk")
        list(attempts.select_for_update(of=("self",)).values_list("pk", flat=True))

    preview_collector, plan = build_deletion_plan(
        spec,
        obj,
        exam_records=exam_records,
        assignments=assignments,
        dependency_mode=mode,
        reassign_to_id=reassign_to_id,
    )
    if preview_collector is None:
        raise ResourceError("The dependency review does not permit deletion.", code="blocked", status=409)

    must_verify = bool(
        exam_records
        or mode != "default"
        or spec.require_review_token
        or strict_review
        or review_token is not None
    )
    if must_verify:
        _verify_review_token(review_token or "", plan, exam_records=exam_records)

    # Apply reviewed dependency mutation (reassign / detach / cascade prepare / exam outcome discard) inside caller's atomic transaction.
    extra_ops: list[tuple[str, type[models.Model], list[int]]] = []
    if mode == "reassign":
        target = _validate_reassign_target(spec, obj, reassign_to_id)
        target = spec.model._default_manager.select_for_update(of=("self",)).get(pk=target.pk)
        extra_ops = _apply_reassign(spec, obj, target)
    elif mode == "detach":
        extra_ops = _apply_detach(spec, obj)
    elif mode == "cascade":
        extra_ops = _apply_cascade_prepare(spec, obj)

    if exam_records:
        from apps.tests.record_removal import discard_derived_outcomes

        discard_derived_outcomes(attempts, reason)
    elif spec.key == "tests" and mode == "default":
        from apps.tests.admin_test_service import delete_test_content

        permitted, message, _impact = delete_test_content(obj, actor, reason=reason, allow_archived=True)
        if not permitted:
            raise ResourceError(message, code="blocked", status=409)
        plan.pop("review_token", None)
        return plan

    # Re-collect on live post-reassign/post-detach/post-cascade state so collector.delete() operates on exact locked rows.
    if mode in ("reassign", "detach", "cascade"):
        collector, live_plan = _collect_plan(
            spec,
            obj,
            exam_records=exam_records,
            assignments=assignments,
            dependency_mode=mode,
            reassign_to_id=reassign_to_id,
            extra_ops=extra_ops,
        )
        if collector is None:
            raise ResourceError("The dependency review does not permit deletion.", code="blocked", status=409)
        plan = live_plan
    else:
        collector = preview_collector

    reconcile_scope: dict[str, Any] | None = None
    if spec.key == "manual_results":
        reconcile_scope = {"student_ids": [obj.student_id], "test_ids": [obj.test_id] if obj.test_id else None}
    elif spec.key == "homework_submissions":
        reconcile_scope = {
            "student_ids": [obj.student_id],
            "group_ids": [obj.homework.group_id] if obj.homework.group_id else None,
        }
    elif spec.key == "student_answers":
        reconcile_scope = {
            "attempt_ids": [obj.attempt_id],
            "test_ids": [obj.attempt.test_id],
            "student_ids": [obj.attempt.student_id],
        }

    counts = {d["model"]: d["count"] for d in plan["dependencies"]}
    if spec.key == "payment_receipts" and getattr(obj, "receipt_image", None):
        from apps.accounts.services.admin_accounts import _safe_delete_field_file

        _safe_delete_field_file(obj.receipt_image)

    if purge_finance_and_audit:
        from apps.accounts.models import AdministrativeAuditEvent
        from apps.accounts.services.admin_accounts import _purge_audit_events_by_ids

        audit_ids = list(
            AdministrativeAuditEvent.objects.filter(
                action__startswith=f"resource.{spec.key}.",
                details__resource_id=obj.pk,
            ).values_list("pk", flat=True)
        )
        _purge_audit_events_by_ids(audit_ids)
    else:
        _audit(
            actor,
            obj,
            spec,
            "permanent_delete",
            reason,
            dependencies=counts,
            effects=plan.get("effects", {}),
            dependency_mode=mode,
            reassign_to_id=reassign_to_id if mode == "reassign" else None,
            reauthenticated=True,
        )
    collector.delete()
    if reconcile_scope is not None:
        from apps.tests.reconciliation import reconcile_academic_change

        reconcile_academic_change(actor=actor, reason=reason, **reconcile_scope)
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


def bulk_review(
    spec: ResourceSpec,
    ids: list[int],
    *,
    exam_records=False,
    assignments=False,
    dependency_mode: str = "default",
    reassign_to_id: int | None = None,
) -> dict[str, Any]:
    mode = (dependency_mode or "default").strip().lower()
    if mode == "cascade" and spec.key in ASSESSMENT_RESOURCES:
        exam_records = True
    assignments = bool(exam_records and assignments and spec.key in ASSIGNMENT_RESOURCES)
    items = []
    for obj in spec.manager.filter(pk__in=ids).order_by("pk"):
        _collector, plan = build_deletion_plan(
            spec,
            obj,
            exam_records=exam_records,
            assignments=assignments,
            dependency_mode=mode,
            reassign_to_id=reassign_to_id,
        )
        items.append({
            "id": obj.pk,
            "title": plan["title"],
            "state": plan["state"],
            "eligible": plan["eligible"],
            "review_token": plan.get("review_token"),
            "impact_summary": plan["impact_summary"],
            "impact_digest": plan["impact_digest"],
            "dependencies": plan["dependencies"],
            "effects": plan.get("effects", {}),
            "blockers": [{"category": b["category"], "name": b["name"], "count": b["count"],
                          "detail": b.get("detail", "")} for b in plan["blockers"]],
        })
    eligible = [i["id"] for i in items if i["eligible"]]
    return {
        "resource": spec.key,
        "selected": len(ids),
        "found": len(items),
        "eligible": eligible,
        "retained": [i for i in items if not i["eligible"]],
        "confirmation": bulk_phrase(spec, ids),
        "exam_records": exam_records,
        "remove_assignments": assignments,
        "dependency_mode": mode,
        "review_tokens": {item["id"]: item["review_token"] for item in items if item["review_token"]},
        "reviews": items,
    }


def bulk_delete(
    spec: ResourceSpec,
    ids: list[int],
    actor,
    *,
    reason: str,
    archived_only: bool,
    exam_records=False,
    assignments=False,
    review_tokens=None,
    dependency_mode: str = "default",
    reassign_to_id: int | None = None,
    purge_finance_and_audit: bool = False,
) -> dict[str, Any]:
    if purge_finance_and_audit and not actor.is_superuser:
        raise ResourceError("Platform superuser required to purge finance and audit records.", status=403, code="superuser_required")
    mode = (dependency_mode or "default").strip().lower()
    if mode == "cascade":
        if spec.key in ASSESSMENT_RESOURCES:
            exam_records = True
        if spec.key in ASSIGNMENT_RESOURCES:
            assignments = True
    strict_batch = bool(exam_records or mode != "default" or spec.require_review_token or review_tokens is not None)
    if exam_records or mode == "cascade":
        if not actor.is_superuser:
            raise ResourceError("Platform superuser required for bulk cascading removal.", status=403)
    if exam_records and spec.key not in {"attempts", "results", *ASSIGNMENT_RESOURCES}:
        raise ResourceError("Platform superuser required for bulk assessment removal.", status=403)

    if strict_batch:
        if not isinstance(review_tokens, dict):
            raise ResourceError("Review every eligible item before confirming.", code="review_changed", status=409)
        normalized_tokens = {str(k): v for k, v in review_tokens.items()}
        if set(normalized_tokens) != set(map(str, ids)):
            raise ResourceError("Review every eligible item before confirming.", code="review_changed", status=409)
        queryset = spec.manager.filter(pk__in=ids).order_by("pk")
        if spec.key == "results":
            attempt_ids = list(queryset.values_list("attempt_id", flat=True))
            list(apps.get_model("tests.TestAttempt").objects.select_for_update().filter(pk__in=attempt_ids).order_by("pk").values_list("pk", flat=True))
        queryset = queryset.select_for_update(of=("self",))
        records = list(queryset)
        if len(records) != len(ids):
            raise ResourceError("The selected records changed. Review them again.", code="review_changed", status=409)
        for obj in records:
            delete(
                spec,
                obj,
                actor,
                reason=reason,
                exam_records=exam_records,
                assignments=assignments,
                review_token=normalized_tokens[str(obj.pk)],
                dependency_mode=mode,
                reassign_to_id=reassign_to_id,
                strict_review=True,
                purge_finance_and_audit=purge_finance_and_audit,
            )
        return {"deleted": len(ids), "deleted_ids": ids, "retained": []}

    deleted, retained = [], []
    for obj in spec.manager.select_for_update(of=("self",)).filter(pk__in=ids).order_by("pk"):
        if archived_only and _state(spec, obj) != "archived":
            retained.append({"id": obj.pk, "reason": "not_archived"})
            continue
        pk = obj.pk
        try:
            delete(spec, obj, actor, reason=reason, purge_finance_and_audit=purge_finance_and_audit)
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
    for obj in spec.model._default_manager.select_for_update(of=("self",)).filter(pk__in=ids).order_by("pk"):
        try:
            if action in ("archive", "restore"):
                set_archived(spec, obj, actor, archived=(action == "archive"), reason=reason)
            else:
                transfer(spec, obj, actor, owner_id, reason=reason)
            succeeded.append(obj.pk)
        except ResourceError as exc:
            skipped.append({"id": obj.pk, "reason": exc.code, "detail": str(exc)})
    return {"action": action, "count": len(succeeded), "succeeded_ids": succeeded, "skipped": skipped}
