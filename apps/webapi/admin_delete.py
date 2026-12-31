"""Superadmin / Admin Safe Force-Delete Cascade Service (Stage 2).

Eliminates all `ProtectedError` / `RestrictedError` 400/500 blockers when an
Admin or Superadmin deletes any platform entity via `?force=true`, including all
PR #187/#188/#189 tables (`TeacherTestAccessCode`, `TeacherTestAccessRedemption`,
`ErrorNotebookEntry`, `QuestionExplanationCache`, `NationalMockEvent`,
`NationalMockRegistration`, `ExamResultCertificate`).

Security & Audit Invariants:
- Strict RBAC: ONLY active Superusers or `role in ("admin", "superadmin")` are
  allowed. Students, Teachers, and Center Admins receive `403 FORBIDDEN`.
- Self-deletion guard: `actor.id == target_user.id` is strictly blocked with
  `400 CANNOT_DELETE_SELF`.
- Atomicity: Every cascade runs inside `transaction.atomic()`.
- Zero PII / Zero Secrets in audit logs: records only actor_id, target model/id,
  and per-table cascade counts.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import AdministrativeAuditEvent

logger = logging.getLogger(__name__)
User = get_user_model()


class AdminDeleteError(Exception):
    """Typed domain error raised by the admin force-delete service."""

    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def is_force_delete_admin(user: Any) -> bool:
    """Only active Superadmin / Platform Admin (`is_superuser` or `role == admin`)."""
    if user is None or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    role = str(getattr(user, "role", "") or "").strip().lower()
    return role in ("admin", "superadmin")


def is_force_requested(request: Request) -> bool:
    """True when `?force=true` / `?force=1` or JSON body `{"force": true}` is set."""
    q_val = str(request.query_params.get("force") or "").strip().lower()
    if q_val in ("1", "true", "yes"):
        return True
    data = request.data if isinstance(getattr(request, "data", None), dict) else {}
    b_val = data.get("force")
    if isinstance(b_val, bool):
        return b_val
    return str(b_val or "").strip().lower() in ("1", "true", "yes")


def _record_deleted(counts: dict[str, int], model_key: str, raw_result: tuple[int, dict[str, int]] | int) -> None:
    if isinstance(raw_result, tuple):
        _total, per_model = raw_result
        for label, cnt in (per_model or {}).items():
            if cnt:
                short = label.split(".")[-1].lower()
                counts[short] += int(cnt)
    elif isinstance(raw_result, int) and raw_result > 0:
        counts[model_key] += raw_result


def _safe_delete_qs(counts: dict[str, int], model_key: str, qs) -> None:
    if qs.exists():
        _record_deleted(counts, model_key, qs.delete())


def _safe_delete_user_media(target) -> None:
    from apps.accounts.services.admin_accounts import _safe_delete_field_file
    from apps.essays.models import EssayTopic, TeacherReview
    from apps.payments.models import PaymentReceipt

    for review in TeacherReview.objects.filter(submission__student=target).only("id", "voice_feedback"):
        if review.voice_feedback:
            _safe_delete_field_file(review.voice_feedback)
    for topic in EssayTopic.objects.filter(created_by=target).only("id", "stimulus_image"):
        if topic.stimulus_image:
            _safe_delete_field_file(topic.stimulus_image)
    for receipt in PaymentReceipt.objects.filter(user=target).only("id", "receipt_image"):
        if receipt.receipt_image:
            _safe_delete_field_file(receipt.receipt_image)


def _delete_rash_for_tests(counts: dict[str, int], test_ids: list[int], result_ids: list[int]) -> None:
    from apps.results.models import Certificate, RashCertificateHistory, Result
    from apps.tests.models import (
        RashCalibration,
        RashEditorialDecision,
        RashExamPackage,
        RashResultRevision,
    )

    all_result_ids = set(result_ids)
    if test_ids:
        all_result_ids.update(Result.all_objects.filter(test_id__in=test_ids).values_list("pk", flat=True))

    cert_q = Q()
    hist_q = Q()
    rev_q = Q()
    if all_result_ids:
        cert_q |= Q(result_id__in=all_result_ids) | Q(rash_revision__result_id__in=all_result_ids)
        hist_q |= Q(revision__result_id__in=all_result_ids)
        rev_q |= Q(result_id__in=all_result_ids)
    if test_ids:
        cert_q |= Q(rash_revision__calibration__package__test_id__in=test_ids)
        hist_q |= Q(revision__calibration__package__test_id__in=test_ids)
        rev_q |= Q(calibration__package__test_id__in=test_ids)

    if cert_q:
        _safe_delete_qs(counts, "certificate", Certificate.objects.filter(cert_q))
    if hist_q:
        _safe_delete_qs(counts, "rashcertificatehistory", RashCertificateHistory.objects.filter(hist_q))
    if rev_q:
        _safe_delete_qs(counts, "rashresultrevision", RashResultRevision.objects.filter(rev_q))

    if test_ids:
        _safe_delete_qs(counts, "rasheditorialdecision", RashEditorialDecision.objects.filter(package__test_id__in=test_ids))
        _safe_delete_qs(counts, "rashcalibration", RashCalibration.objects.filter(package__test_id__in=test_ids))
        RashExamPackage.objects.filter(
            Q(test_id__in=test_ids) | Q(supersedes__test_id__in=test_ids)
        ).update(supersedes=None)
        _safe_delete_qs(counts, "rashexampackage", RashExamPackage.objects.filter(test_id__in=test_ids))


def _force_delete_test(test, counts: dict[str, int]) -> None:
    from apps.courses.models import Homework
    from apps.payments.models import SubscriptionUsage
    from apps.results.models import Result
    from apps.tests.models import (
        ErrorNotebookEntry,
        ExamResultCertificate,
        NationalMockEvent,
        NationalMockRegistration,
        QuestionExplanationCache,
        StudentAnswer,
        TeacherTestAccessCode,
        TeacherTestAccessRedemption,
        TestAttempt,
    )

    test_id = test.pk
    attempt_ids = list(TestAttempt.objects.filter(test_id=test_id).values_list("pk", flat=True))
    result_ids = list(Result.all_objects.filter(test_id=test_id).values_list("pk", flat=True))

    # PR #189 tables: QR Certificates, National Mock Registrations & Events, AI Explain Cache
    _safe_delete_qs(
        counts,
        "examresultcertificate",
        ExamResultCertificate.objects.filter(
            Q(national_mock_event__test_id=test_id)
            | Q(attempt_id__in=attempt_ids)
            | Q(result_id__in=result_ids)
        ),
    )
    _safe_delete_qs(
        counts,
        "nationalmockregistration",
        NationalMockRegistration.objects.filter(
            Q(event__test_id=test_id) | Q(attempt_id__in=attempt_ids)
        ),
    )
    _safe_delete_qs(counts, "nationalmockevent", NationalMockEvent.objects.filter(test_id=test_id))
    _safe_delete_qs(
        counts,
        "questionexplanationcache",
        QuestionExplanationCache.objects.filter(question__test_id=test_id),
    )

    # PR #188 table: ErrorNotebookEntry
    _safe_delete_qs(
        counts,
        "errornotebookentry",
        ErrorNotebookEntry.objects.filter(
            Q(source_test_id=test_id) | Q(question__test_id=test_id) | Q(last_attempt_id__in=attempt_ids)
        ),
    )

    # PR #187 tables: TeacherTestAccessRedemption & TeacherTestAccessCode
    _safe_delete_qs(
        counts,
        "teachertestaccessredemption",
        TeacherTestAccessRedemption.objects.filter(access_code__test_id=test_id),
    )
    _safe_delete_qs(counts, "teachertestaccesscode", TeacherTestAccessCode.objects.filter(test_id=test_id))

    # RASH PROTECTED relations
    _delete_rash_for_tests(counts, [test_id], result_ids)

    # Detach SubscriptionUsage referencing attempts before deleting attempts
    if attempt_ids:
        SubscriptionUsage.objects.filter(test_attempt_id__in=attempt_ids).update(test_attempt=None)
        _safe_delete_qs(counts, "studentanswer", StudentAnswer.objects.filter(attempt_id__in=attempt_ids))
    _safe_delete_qs(counts, "result", Result.all_objects.filter(test_id=test_id))
    _safe_delete_qs(counts, "testattempt", TestAttempt.objects.filter(test_id=test_id))
    _safe_delete_qs(counts, "homework", Homework.objects.filter(test_id=test_id))

    # Finally delete the Test itself (cascades Questions, Choices, Matching, Sections, Passages)
    _record_deleted(counts, "test", test.delete())


def _force_delete_user(target, actor, counts: dict[str, int]) -> None:
    from apps.accounts.services.admin_accounts import revoke_account_sessions
    from apps.courses.models import ClassroomTelegramMember, Course, Homework, StudentGroup
    from apps.essays.models import EssaySubmission, EssayTopic, TeacherReview
    from apps.organizations.models import CenterBranch, LearningCenter
    from apps.payments.models import (
        EntitlementAuditLog,
        PaymentHistory,
        PaymentReceipt,
        PaymentRequest,
        PromoVoucher,
        SubscriptionOverride,
        SubscriptionUsage,
        TeacherSponsorship,
        TelegramOrder,
        UserSubscription,
    )
    from apps.results.models import Result
    from apps.tests.models import (
        ErrorNotebookEntry,
        ExamResultCertificate,
        NationalMockEvent,
        NationalMockRegistration,
        QuestionExplanationCache,
        RashCalibration,
        RashEditorialDecision,
        RashExamPackage,
        RashImportRecord,
        StudentAnswer,
        TeacherTestAccessCode,
        TeacherTestAccessRedemption,
        Test,
        TestAttempt,
    )

    if actor.pk == target.pk:
        raise AdminDeleteError(
            "CANNOT_DELETE_SELF",
            "O'zingizning hisobingizni o'chira olmaysiz.",
            status_code=400,
        )

    revoke_account_sessions(target)
    _safe_delete_user_media(target)

    # Transfer center ownership / clear branch director safely
    LearningCenter.objects.filter(owner=target).update(owner=actor)
    CenterBranch.objects.filter(director=target).update(director=None)

    # Clear group memberships & discover owned tests/groups
    target.student_groups.clear()
    owned_test_ids = list(
        Test.objects.filter(Q(created_by=target) | Q(course__teacher=target)).values_list("pk", flat=True)
    )
    owned_group_ids = list(StudentGroup.objects.filter(teacher=target).values_list("pk", flat=True))
    attempt_ids = list(
        TestAttempt.objects.filter(Q(student=target) | Q(test_id__in=owned_test_ids)).values_list("pk", flat=True)
    )
    result_ids = list(
        Result.all_objects.filter(Q(student=target) | Q(test_id__in=owned_test_ids)).values_list("pk", flat=True)
    )

    # PR #189 tables
    _safe_delete_qs(
        counts,
        "examresultcertificate",
        ExamResultCertificate.objects.filter(
            Q(user=target)
            | Q(attempt_id__in=attempt_ids)
            | Q(result_id__in=result_ids)
            | Q(national_mock_event__created_by=target)
            | Q(national_mock_event__test_id__in=owned_test_ids)
        ),
    )
    _safe_delete_qs(
        counts,
        "nationalmockregistration",
        NationalMockRegistration.objects.filter(
            Q(user=target)
            | Q(attempt_id__in=attempt_ids)
            | Q(event__created_by=target)
            | Q(event__test_id__in=owned_test_ids)
        ),
    )
    _safe_delete_qs(
        counts,
        "nationalmockevent",
        NationalMockEvent.objects.filter(Q(created_by=target) | Q(test_id__in=owned_test_ids)),
    )
    if owned_test_ids:
        _safe_delete_qs(
            counts,
            "questionexplanationcache",
            QuestionExplanationCache.objects.filter(question__test_id__in=owned_test_ids),
        )

    # PR #188 table
    _safe_delete_qs(
        counts,
        "errornotebookentry",
        ErrorNotebookEntry.objects.filter(
            Q(user=target) | Q(source_test_id__in=owned_test_ids) | Q(last_attempt_id__in=attempt_ids)
        ),
    )

    # PR #187 tables
    _safe_delete_qs(
        counts,
        "teachertestaccessredemption",
        TeacherTestAccessRedemption.objects.filter(
            Q(student=target)
            | Q(access_code__teacher=target)
            | Q(access_code__test_id__in=owned_test_ids)
        ),
    )
    _safe_delete_qs(
        counts,
        "teachertestaccesscode",
        TeacherTestAccessCode.objects.filter(Q(teacher=target) | Q(test_id__in=owned_test_ids)),
    )

    # RASH PROTECTED relations
    _delete_rash_for_tests(counts, owned_test_ids, result_ids)
    _safe_delete_qs(counts, "rasheditorialdecision", RashEditorialDecision.objects.filter(reviewer=target))
    RashCalibration.objects.filter(approved_by=target).update(approved_by=None)
    _safe_delete_qs(counts, "rashimportrecord", RashImportRecord.objects.filter(actor=target))
    RashExamPackage.objects.filter(rubric_approved_by=target).update(rubric_approved_by=None)

    # Attempts, answers, results, homeworks, groups, tests, courses
    if attempt_ids:
        SubscriptionUsage.objects.filter(test_attempt_id__in=attempt_ids).update(test_attempt=None)
        _safe_delete_qs(counts, "studentanswer", StudentAnswer.objects.filter(attempt_id__in=attempt_ids))
    _safe_delete_qs(counts, "result", Result.all_objects.filter(pk__in=result_ids))
    _safe_delete_qs(counts, "testattempt", TestAttempt.objects.filter(pk__in=attempt_ids))
    _safe_delete_qs(
        counts,
        "classroomtelegrammember",
        ClassroomTelegramMember.objects.filter(Q(user=target) | Q(group_id__in=owned_group_ids)),
    )
    _safe_delete_qs(
        counts,
        "homework",
        Homework.objects.filter(
            Q(created_by=target)
            | Q(student=target)
            | Q(group_id__in=owned_group_ids)
            | Q(test_id__in=owned_test_ids)
        ),
    )
    if owned_test_ids:
        _safe_delete_qs(counts, "test", Test.objects.filter(pk__in=owned_test_ids))
    if owned_group_ids:
        Test.objects.filter(assigned_group_id__in=owned_group_ids).update(assigned_group=None)
        _safe_delete_qs(counts, "studentgroup", StudentGroup.objects.filter(pk__in=owned_group_ids))
    _safe_delete_qs(counts, "course", Course.objects.filter(teacher=target))

    # Essays
    sub_ids = list(EssaySubmission.objects.filter(student=target).values_list("pk", flat=True))
    if sub_ids:
        SubscriptionUsage.objects.filter(submission_id__in=sub_ids).update(submission=None)
        _safe_delete_qs(counts, "teacherreview", TeacherReview.objects.filter(submission_id__in=sub_ids))
        _safe_delete_qs(counts, "essaysubmission", EssaySubmission.objects.filter(pk__in=sub_ids))
    TeacherReview.objects.filter(teacher=target).delete()
    EssayTopic.objects.filter(created_by=target).update(created_by=None)

    # Payments / Subscriptions
    _safe_delete_qs(counts, "subscriptionusage", SubscriptionUsage.objects.filter(user=target))
    _safe_delete_qs(counts, "paymentreceipt", PaymentReceipt.objects.filter(user=target))
    PaymentReceipt.objects.filter(reviewed_by=target).update(reviewed_by=None)
    _safe_delete_qs(counts, "paymentrequest", PaymentRequest.objects.filter(user=target))
    PaymentRequest.objects.filter(reviewed_by=target).update(reviewed_by=None)
    _safe_delete_qs(counts, "paymenthistory", PaymentHistory.objects.filter(user=target))
    _safe_delete_qs(counts, "telegramorder", TelegramOrder.objects.filter(user=target))
    PromoVoucher.objects.filter(redeemed_by=target).update(redeemed_by=None)
    PromoVoucher.objects.filter(created_by=target).update(created_by=None)
    _safe_delete_qs(counts, "teachersponsorship", TeacherSponsorship.objects.filter(student=target))
    TeacherSponsorship.objects.filter(approved_by=target).update(approved_by=None)
    _safe_delete_qs(counts, "subscriptionoverride", SubscriptionOverride.objects.filter(user=target))
    SubscriptionOverride.objects.filter(granted_by=target).update(granted_by=None)
    _safe_delete_qs(counts, "usersubscription", UserSubscription.objects.filter(user=target))
    _safe_delete_qs(counts, "entitlementauditlog", EntitlementAuditLog.objects.filter(student=target))
    EntitlementAuditLog.objects.filter(actor=target).update(actor=None)

    # Tuition PROTECT cleanup if app exists
    try:
        from apps.tuition.models import CourseBillingPolicy, TuitionCharge

        TuitionCharge.objects.filter(policy__course__teacher=target).update(policy=None)
        CourseBillingPolicy.objects.filter(course__teacher=target).delete()
    except Exception:
        pass

    _record_deleted(counts, "user", target.delete())


def _force_delete_question(question, counts: dict[str, int]) -> None:
    from apps.tests.models import ErrorNotebookEntry, QuestionExplanationCache, StudentAnswer

    _safe_delete_qs(counts, "errornotebookentry", ErrorNotebookEntry.objects.filter(question=question))
    _safe_delete_qs(counts, "questionexplanationcache", QuestionExplanationCache.objects.filter(question=question))
    _safe_delete_qs(counts, "studentanswer", StudentAnswer.objects.filter(question=question))
    _record_deleted(counts, "question", question.delete())


def _force_delete_attempt(attempt, counts: dict[str, int]) -> None:
    from apps.payments.models import SubscriptionUsage
    from apps.results.models import Result
    from apps.tests.models import (
        ErrorNotebookEntry,
        ExamResultCertificate,
        NationalMockRegistration,
        StudentAnswer,
    )

    result_ids = list(Result.all_objects.filter(attempt=attempt).values_list("pk", flat=True))
    _safe_delete_qs(
        counts,
        "examresultcertificate",
        ExamResultCertificate.objects.filter(Q(attempt=attempt) | Q(result_id__in=result_ids)),
    )
    NationalMockRegistration.objects.filter(attempt=attempt).update(attempt=None)
    ErrorNotebookEntry.objects.filter(last_attempt=attempt).update(last_attempt=None)
    SubscriptionUsage.objects.filter(test_attempt=attempt).update(test_attempt=None)
    _delete_rash_for_tests(counts, [], result_ids)
    _safe_delete_qs(counts, "studentanswer", StudentAnswer.objects.filter(attempt=attempt))
    _safe_delete_qs(counts, "result", Result.all_objects.filter(attempt=attempt))
    _record_deleted(counts, "testattempt", attempt.delete())


def _force_delete_result(result, counts: dict[str, int]) -> None:
    from apps.tests.models import ExamResultCertificate

    _safe_delete_qs(counts, "examresultcertificate", ExamResultCertificate.objects.filter(result=result))
    _delete_rash_for_tests(counts, [], [result.pk])
    _record_deleted(counts, "result", result.delete())


def _force_delete_group(group, counts: dict[str, int]) -> None:
    from apps.courses.models import ClassroomTelegramMember, Homework
    from apps.payments.models import TeacherSponsorship
    from apps.tests.models import Test

    Test.objects.filter(assigned_group=group).update(assigned_group=None)
    _safe_delete_qs(counts, "homework", Homework.objects.filter(group=group))
    _safe_delete_qs(counts, "classroomtelegrammember", ClassroomTelegramMember.objects.filter(group=group))
    _safe_delete_qs(counts, "teachersponsorship", TeacherSponsorship.objects.filter(group=group))
    group.students.clear()
    _record_deleted(counts, "studentgroup", group.delete())


def _force_delete_essay_topic(topic, counts: dict[str, int]) -> None:
    from apps.essays.models import EssaySubmission, TeacherReview
    from apps.payments.models import SubscriptionUsage

    sub_ids = list(EssaySubmission.objects.filter(topic=topic).values_list("pk", flat=True))
    if sub_ids:
        SubscriptionUsage.objects.filter(submission_id__in=sub_ids).update(submission=None)
        _safe_delete_qs(counts, "teacherreview", TeacherReview.objects.filter(submission_id__in=sub_ids))
        _safe_delete_qs(counts, "essaysubmission", EssaySubmission.objects.filter(pk__in=sub_ids))
    _record_deleted(counts, "essaytopic", topic.delete())


def _force_delete_essay_submission(sub, counts: dict[str, int]) -> None:
    from apps.essays.models import TeacherReview
    from apps.payments.models import SubscriptionUsage

    SubscriptionUsage.objects.filter(submission=sub).update(submission=None)
    _safe_delete_qs(counts, "teacherreview", TeacherReview.objects.filter(submission=sub))
    _record_deleted(counts, "essaysubmission", sub.delete())


def _force_delete_access_code(code_obj, counts: dict[str, int]) -> None:
    from apps.tests.models import TeacherTestAccessRedemption

    _safe_delete_qs(
        counts,
        "teachertestaccessredemption",
        TeacherTestAccessRedemption.objects.filter(access_code=code_obj),
    )
    _record_deleted(counts, "teachertestaccesscode", code_obj.delete())


def _force_delete_subscription(sub, counts: dict[str, int]) -> None:
    user = sub.user
    _record_deleted(counts, "usersubscription", sub.delete())
    if hasattr(user, "profile") and user.profile:
        user.profile.plan = "free"
        user.profile.save(update_fields=["plan"])


def _force_delete_national_mock(event, counts: dict[str, int]) -> None:
    from apps.tests.models import ExamResultCertificate, NationalMockRegistration

    _safe_delete_qs(
        counts,
        "examresultcertificate",
        ExamResultCertificate.objects.filter(national_mock_event=event),
    )
    _safe_delete_qs(
        counts,
        "nationalmockregistration",
        NationalMockRegistration.objects.filter(event=event),
    )
    _record_deleted(counts, "nationalmockevent", event.delete())


def _force_delete_plan(plan, counts: dict[str, int]) -> None:
    from apps.payments.models import (
        PaymentReceipt,
        PaymentRequest,
        PromoVoucher,
        TelegramOrder,
        UserSubscription,
    )

    _safe_delete_qs(counts, "usersubscription", UserSubscription.objects.filter(plan=plan))
    _safe_delete_qs(counts, "paymentreceipt", PaymentReceipt.objects.filter(plan=plan))
    _safe_delete_qs(counts, "paymentrequest", PaymentRequest.objects.filter(plan=plan))
    _safe_delete_qs(counts, "telegramorder", TelegramOrder.objects.filter(plan=plan))
    _safe_delete_qs(counts, "promovoucher", PromoVoucher.objects.filter(plan=plan))
    _record_deleted(counts, "subscriptionplan", plan.delete())


ENTITY_ALIASES: dict[str, str] = {
    "test": "test",
    "tests": "test",
    "question": "question",
    "questions": "question",
    "attempt": "attempt",
    "attempts": "attempt",
    "result": "result",
    "results": "result",
    "user": "user",
    "users": "user",
    "group": "group",
    "groups": "group",
    "essay_topic": "essay_topic",
    "essay-topic": "essay_topic",
    "topics": "essay_topic",
    "topic": "essay_topic",
    "essay_submission": "essay_submission",
    "essay-submission": "essay_submission",
    "essays": "essay_submission",
    "essay": "essay_submission",
    "access_code": "access_code",
    "access-code": "access_code",
    "access_codes": "access_code",
    "subscription": "subscription",
    "subscriptions": "subscription",
    "plan": "plan",
    "plans": "plan",
    "error_notebook": "error_notebook",
    "error-notebook": "error_notebook",
    "ai_explain_cache": "ai_explain_cache",
    "ai-explain-cache": "ai_explain_cache",
    "national_mock": "national_mock",
    "national-mock": "national_mock",
    "national_mocks": "national_mock",
    "national-mocks": "national_mock",
    "national_mock_registration": "national_mock_registration",
    "national-mock-registration": "national_mock_registration",
    "certificate": "certificate",
    "certificates": "certificate",
    "receipt": "receipt",
    "receipts": "receipt",
    "voucher": "voucher",
    "vouchers": "voucher",
}


def _resolve_model(canonical: str):
    from apps.courses.models import StudentGroup
    from apps.essays.models import EssaySubmission, EssayTopic
    from apps.payments.models import (
        PaymentReceipt,
        PromoVoucher,
        SubscriptionPlan,
        UserSubscription,
    )
    from apps.results.models import Result
    from apps.tests.models import (
        ErrorNotebookEntry,
        ExamResultCertificate,
        NationalMockEvent,
        NationalMockRegistration,
        Question,
        QuestionExplanationCache,
        TeacherTestAccessCode,
        Test,
        TestAttempt,
    )

    mapping = {
        "test": (Test, Test.objects),
        "question": (Question, Question.objects),
        "attempt": (TestAttempt, TestAttempt.objects),
        "result": (Result, Result.all_objects),
        "user": (User, User.objects),
        "group": (StudentGroup, StudentGroup.objects),
        "essay_topic": (EssayTopic, EssayTopic.objects),
        "essay_submission": (EssaySubmission, EssaySubmission.objects),
        "access_code": (TeacherTestAccessCode, TeacherTestAccessCode.objects),
        "subscription": (UserSubscription, UserSubscription.objects),
        "plan": (SubscriptionPlan, SubscriptionPlan.objects),
        "error_notebook": (ErrorNotebookEntry, ErrorNotebookEntry.objects),
        "ai_explain_cache": (QuestionExplanationCache, QuestionExplanationCache.objects),
        "national_mock": (NationalMockEvent, NationalMockEvent.objects),
        "national_mock_registration": (NationalMockRegistration, NationalMockRegistration.objects),
        "certificate": (ExamResultCertificate, ExamResultCertificate.objects),
        "receipt": (PaymentReceipt, PaymentReceipt.objects),
        "voucher": (PromoVoucher, PromoVoucher.objects),
    }
    return mapping[canonical]


def force_delete_entity(
    entity_type: str,
    pk: int,
    *,
    actor: Any,
    reason: str = "",
) -> dict[str, Any]:
    """Atomically force-delete ANY supported entity and its dependent rows in FK-safe order."""
    if not is_force_delete_admin(actor):
        raise AdminDeleteError(
            "FORBIDDEN",
            "Faqat Superadmin yoki Platforma Administratori majburiy o'chirishni bajara oladi.",
            status_code=403,
        )

    canonical = ENTITY_ALIASES.get(str(entity_type or "").strip().lower())
    if not canonical:
        raise AdminDeleteError(
            "UNSUPPORTED_ENTITY",
            f"Qo'llab-quvvatlanmaydigan obyekt turi: {entity_type}",
            status_code=400,
        )

    model_cls, manager = _resolve_model(canonical)
    counts: dict[str, int] = defaultdict(int)

    with transaction.atomic():
        obj = manager.select_for_update().filter(pk=pk).first()
        if obj is None:
            raise AdminDeleteError(
                "NOT_FOUND",
                "Obyekt topilmadi.",
                status_code=404,
            )

        if canonical == "user":
            _force_delete_user(obj, actor, counts)
        elif canonical == "test":
            _force_delete_test(obj, counts)
        elif canonical == "question":
            _force_delete_question(obj, counts)
        elif canonical == "attempt":
            _force_delete_attempt(obj, counts)
        elif canonical == "result":
            _force_delete_result(obj, counts)
        elif canonical == "group":
            _force_delete_group(obj, counts)
        elif canonical == "essay_topic":
            _force_delete_essay_topic(obj, counts)
        elif canonical == "essay_submission":
            _force_delete_essay_submission(obj, counts)
        elif canonical == "access_code":
            _force_delete_access_code(obj, counts)
        elif canonical == "subscription":
            _force_delete_subscription(obj, counts)
        elif canonical == "national_mock":
            _force_delete_national_mock(obj, counts)
        elif canonical == "plan":
            _force_delete_plan(obj, counts)
        else:
            _record_deleted(counts, canonical, obj.delete())

        cascade_counts = dict(counts)
        safe_reason = (reason or f"Admin force-delete {canonical}#{pk}").strip()[:500]
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk,
            subject_id=pk,
            action=f"admin.force_delete.{canonical}",
            reason=safe_reason,
            details={
                "model": model_cls._meta.label_lower,
                "object_id": pk,
                "cascade_deleted": cascade_counts,
            },
        )
        logger.info(
            "admin_force_delete actor=%s model=%s id=%s counts=%s",
            actor.pk,
            model_cls._meta.label_lower,
            pk,
            cascade_counts,
        )

    return {
        "deleted": True,
        "entity": canonical,
        "id": pk,
        "cascade_deleted": cascade_counts,
    }


def _error_response(exc: AdminDeleteError) -> Response:
    return Response(
        {"detail": exc.message, "error": exc.message, "code": exc.code},
        status=exc.status_code,
    )


@api_view(["DELETE", "POST"])
@permission_classes([IsAuthenticated])
def admin_force_delete_view(request: Request, entity_type: str, pk: int) -> Response:
    """DELETE/POST /api/v1/panel/force-delete/<entity_type>/<pk>/?force=true"""
    if not is_force_delete_admin(request.user):
        return Response(
            {
                "detail": "Faqat Superadmin yoki Platforma Administratori ruxsatga ega.",
                "code": "FORBIDDEN",
            },
            status=status.HTTP_403_FORBIDDEN,
        )
    if not is_force_requested(request):
        return Response(
            {
                "detail": "Majburiy kaskad o'chirish uchun ?force=true talab qilinadi.",
                "code": "FORCE_REQUIRED",
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    reason = ""
    if isinstance(request.data, dict):
        reason = str(request.data.get("reason") or "")
    try:
        payload = force_delete_entity(entity_type, pk, actor=request.user, reason=reason)
    except AdminDeleteError as exc:
        return _error_response(exc)
    return Response(payload, status=status.HTTP_200_OK)
