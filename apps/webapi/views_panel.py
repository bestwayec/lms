"""Panel JSON API — same queries/rules as apps/panel/views.py, JSON in/out."""

from __future__ import annotations

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent, Profile, User
from apps.accounts.services.admin_accounts import (
    account_dependency_report,
    account_removal_digest,
    account_removal_review,
    account_removal_review_token,
    anonymization_review,
    anonymize_account,
    lock_account_mutation,
    lock_account_mutations,
    owned_resources,
    reassign_teacher_resources,
    record_account_change,
    revoke_account_sessions,
    verify_account_removal_review_token,
)
from apps.essays.ai_router import AIRouterService
from apps.essays.models import AIConfig, AICallLog, EssaySubmission, EssayTopic
from apps.organizations.models import CenterBranch, LearningCenter
from apps.payments.models import EntitlementAuditLog, PaymentHistory, PaymentReceipt, PaymentRequest, SubscriptionPlan, UserSubscription
from apps.tests.admin_test_service import (
    annotate_test_metrics,
    apply_studio_tests_visibility_transition,
    build_test_management_plan,
    archive_test,
    audit_public_studio_tests,
    calculate_test_stats,
    check_safe_deletion,
    delete_test_content,
    duplicate_test,
    execute_bulk_action,
    get_scoped_tests_queryset,
    log_test_audit,
    preview_bulk_action,
    remove_unused_assignments,
    restore_test,
    transfer_test_ownership,
    unpublish_test,
)
from apps.tests.content_integrity import ContentLocked, assert_content_editable, assert_settings_editable
from apps.tests.models import (
    Choice,
    GapBlank,
    MatchingOption,
    MatchingPair,
    MatchingPrompt,
    Question,
    Test,
    TestAttempt,
)

from .permissions import (
    IsPanelAdmin,
    IsPanelAdminOrEssayCreator,
    IsTeacherOrAdmin,
)
from .serializers import (
    EssayTopicSerializer,
    PaymentHistorySerializer,
    PaymentReceiptSerializer,
    QuestionAdminSerializer,
    TestAdminSerializer,
    UserAdminSerializer,
)


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def dashboard_view(request):
    tests = Test.objects.aggregate(
        total=Count("id"),
        published=Count("id", filter=Q(status=Test.Status.PUBLISHED)),
        draft=Count("id", filter=Q(status=Test.Status.DRAFT)),
        archived=Count("id", filter=Q(status=Test.Status.ARCHIVED)),
    )
    users = User.objects.aggregate(
        total=Count("id"),
        active=Count("id", filter=Q(is_active=True)),
        blocked=Count("id", filter=Q(is_active=False)),
    )
    role_counts = dict(
        User.objects.filter(is_active=True)
        .values_list("role")
        .annotate(c=Count("id"))
        .values_list("role", "c")
    )
    role_counts_all = dict(
        User.objects.values_list("role").annotate(c=Count("id")).values_list("role", "c")
    )
    today = timezone.localdate()
    now = timezone.now()
    attempts = TestAttempt.objects.filter(is_preview=False, voided_at__isnull=True).aggregate(
        total=Count("id"),
        today=Count("id", filter=Q(started_at__date=today)),
    )
    essays = EssaySubmission.objects.aggregate(
        total=Count("id"),
        # Semantics split (v0.48.0): "pending_ai" = still being AI-graded
        # (worker queue health signal), "awaiting_review" = PENDING_TEACHER
        # only (matches the teacher queue definition — avoids the
        # "admin 21 pending vs empty teacher queue" confusion).
        pending_ai=Count("id", filter=Q(status=EssaySubmission.Status.PENDING)),
        awaiting_review=Count(
            "id",
            filter=Q(status=EssaySubmission.Status.PENDING_TEACHER),
        ),
    )
    payments = PaymentRequest.objects.aggregate(
        pending=Count("id", filter=Q(status=PaymentRequest.Status.PENDING)),
    )
    recent_tests = (
        Test.objects.select_related("course")
        .annotate(q_count=Count("questions", distinct=True))
        .order_by("-created_at")[:5]
    )
    recent_topics = EssayTopic.objects.order_by("-created_at")[:5]

    # -- Cohort & Audience Segmentation (Smart Onboarding analytics) -----------
    onboarded_qs = Profile.objects.filter(onboarding_completed=True)
    total_onboarded = onboarded_qs.count()

    nat_count = onboarded_qs.filter(exam_target="national_certificate").count()
    att_count = onboarded_qs.filter(exam_target="attestation").count()
    und_count = onboarded_qs.filter(exam_target="undecided").count()

    nat_pct = round((nat_count / max(total_onboarded, 1)) * 100, 1)
    att_pct = round((att_count / max(total_onboarded, 1)) * 100, 1)
    und_pct = round((und_count / max(total_onboarded, 1)) * 100, 1)

    avg_placement = onboarded_qs.filter(placement_score__isnull=False).aggregate(
        avg=Avg("placement_score")
    )["avg"]
    avg_score = round(float(avg_placement), 2) if avg_placement is not None else 0.0

    timeline_1m = onboarded_qs.filter(target_timeline_months=1).count()
    timeline_3m = onboarded_qs.filter(target_timeline_months=3).count()
    timeline_6m = onboarded_qs.filter(target_timeline_months=6).count()

    cohort_analytics = {
        "total_onboarded": total_onboarded,
        "segmentation": {
            "national_certificate": {
                "count": nat_count,
                "percentage": nat_pct,
                "label": "Milliy sertifikat",
            },
            "attestation": {
                "count": att_count,
                "percentage": att_pct,
                "label": "Attestatsiya 2026",
            },
            "undecided": {
                "count": und_count,
                "percentage": und_pct,
                "label": "Noma'lum",
            },
        },
        "avg_placement_score": avg_score,
        "timeline_breakdown": {
            "months_1": {"count": timeline_1m, "label": "1 oylik (shoshilinch)"},
            "months_3": {"count": timeline_3m, "label": "3 oylik (standart)"},
            "months_6": {"count": timeline_6m, "label": "6 oylik (uzoq muddatli)"},
        },
    }

    subject_breakdown = _dashboard_subject_breakdown()

    return Response(
        {
            "tests": tests,
            "questions": Question.objects.count(),
            "essay_topics": EssayTopic.objects.count(),
            "users": users,
            "new_users_today": User.objects.filter(date_joined__date=today).count(),
            "attempts": attempts,
            "essays": essays,
            "pending_payments": payments["pending"],
            "active_subscriptions": UserSubscription.objects.filter(
                status=UserSubscription.Status.ACTIVE,
                expires_at__gt=now,
            ).count(),
            "role_breakdown": [
                {"key": key, "count": role_counts.get(key, 0)}
                for key in ("student", "teacher", "parent", "admin")
            ],
            "role_breakdown_scope": "active",
            "role_breakdown_all": [
                {"key": key, "count": role_counts_all.get(key, 0)}
                for key in ("student", "teacher", "parent", "admin")
            ],
            "subject_breakdown": subject_breakdown,
            "recent_tests": TestAdminSerializer(recent_tests, many=True).data,
            "recent_topics": EssayTopicSerializer(recent_topics, many=True).data,
            "cohort_analytics": cohort_analytics,
        }
    )


DASHBOARD_SUBJECTS = ("uzbek", "chemistry", "biology", "law", "english")


def _dashboard_subject_breakdown() -> list[dict]:
    """Per-subject slice (all 5 subjects are equal): learners, exam targets, groups, tests, attempts."""
    from apps.courses.models import StudentGroup
    from apps.tests.rash_architecture import assessment_subject_filter

    exam_target_keys = [key for key, _ in Profile.ExamTarget.choices]
    all_attempts = TestAttempt.objects.filter(is_preview=False, voided_at__isnull=True)
    rows: list[dict] = []
    for subj in DASHBOARD_SUBJECTS:
        profiles = Profile.objects.filter(active_subject=subj)
        target_counts = dict(
            profiles.values_list("exam_target").annotate(c=Count("id")).values_list("exam_target", "c")
        )
        tests_qs = Test.objects.filter(assessment_subject_filter(subj))
        groups_qs = StudentGroup.objects.filter(subject=subj, status=StudentGroup.Status.ACTIVE)
        rows.append(
            {
                "subject": subj,
                "students": profiles.count(),
                "onboarded": profiles.filter(onboarding_completed=True).count(),
                "exam_targets": [
                    {"key": key, "count": target_counts.get(key, 0)} for key in exam_target_keys
                ],
                "groups": groups_qs.count(),
                "tests": tests_qs.count(),
                "published_tests": tests_qs.filter(status=Test.Status.PUBLISHED).count(),
                "attempts": all_attempts.filter(assessment_subject_filter(subj, "test__")).count(),
            }
        )
    return rows


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def cohort_analytics_view(request):
    """GET /api/v1/panel/analytics/cohorts/"""
    onboarded_qs = Profile.objects.filter(onboarding_completed=True)
    total_onboarded = onboarded_qs.count()

    nat_count = onboarded_qs.filter(exam_target="national_certificate").count()
    att_count = onboarded_qs.filter(exam_target="attestation").count()
    und_count = onboarded_qs.filter(exam_target="undecided").count()

    nat_pct = round((nat_count / max(total_onboarded, 1)) * 100, 1)
    att_pct = round((att_count / max(total_onboarded, 1)) * 100, 1)
    und_pct = round((und_count / max(total_onboarded, 1)) * 100, 1)

    avg_placement = onboarded_qs.filter(placement_score__isnull=False).aggregate(
        avg=Avg("placement_score")
    )["avg"]
    avg_score = round(float(avg_placement), 2) if avg_placement is not None else 0.0

    timeline_1m = onboarded_qs.filter(target_timeline_months=1).count()
    timeline_3m = onboarded_qs.filter(target_timeline_months=3).count()
    timeline_6m = onboarded_qs.filter(target_timeline_months=6).count()

    return Response(
        {
            "total_onboarded": total_onboarded,
            "segmentation": {
                "national_certificate": {
                    "count": nat_count,
                    "percentage": nat_pct,
                    "label": "Milliy sertifikat",
                },
                "attestation": {
                    "count": att_count,
                    "percentage": att_pct,
                    "label": "Attestatsiya 2026",
                },
                "undecided": {
                    "count": und_count,
                    "percentage": und_pct,
                    "label": "Noma'lum",
                },
            },
            "avg_placement_score": avg_score,
            "timeline_breakdown": {
                "months_1": {"count": timeline_1m, "label": "1 oylik (shoshilinch)"},
                "months_3": {"count": timeline_3m, "label": "3 oylik (standart)"},
                "months_6": {"count": timeline_6m, "label": "6 oylik (uzoq muddatli)"},
            },
        }
    )


# ---------------------------------------------------------------------------
# Tests — Admin Test Control Center 4.0
# ---------------------------------------------------------------------------
def _test_course_in_scope(user, course):
    if is_platform_admin(user) or course.teacher_id == user.pk:
        return True
    if user.role != "center_admin":
        return False

    from apps.tests.access_policy import user_center_ids

    return bool(user_center_ids(user) & user_center_ids(course.teacher))


def _test_scope_error(serializer, user, instance=None):
    course = serializer.validated_data.get("course")
    module = serializer.validated_data.get("module", instance.module if instance else None)
    if course is not None and not _test_course_in_scope(user, course):
        return Response({"code": "course_out_of_scope"}, status=403)
    effective_course = course or (instance.course if instance else None)
    if module is not None and (effective_course is None or module.course_id != effective_course.pk):
        return Response({"code": "module_course_mismatch"}, status=400)
    return None


@api_view(["GET", "POST"])
@permission_classes([IsTeacherOrAdmin])
def tests_view(request):
    if request.method == "POST":
        from apps.tests.rash_architecture import UzbekRashModeError, resolve_uzbek_rash_mode

        ser = TestAdminSerializer(data=request.data)
        if not ser.is_valid():
            return Response(ser.errors, status=400)
        try:
            resolved_exam_type, resolved_category, _ = resolve_uzbek_rash_mode(
                ser.validated_data.get("subject"),
                exam_type=request.data.get("exam_type"),
                assessment_category=ser.validated_data.get("assessment_category"),
                rash_mode=request.data.get("rash_mode"),
            )
        except UzbekRashModeError as exc:
            return Response({"code": exc.code, "detail": str(exc)}, status=400)
        failure = _test_scope_error(ser, request.user)
        if failure is not None:
            return failure
        save_kwargs = {"created_by": request.user}
        if (ser.validated_data.get("subject") or "").strip().lower() == "uzbek":
            save_kwargs["exam_type"] = resolved_exam_type
            save_kwargs["assessment_category"] = resolved_category
        test = ser.save(**save_kwargs)
        return Response(TestAdminSerializer(test).data, status=201)

    base_qs = get_scoped_tests_queryset(request.user).select_related("course", "created_by")
    stats = calculate_test_stats(base_qs)

    qs = base_qs
    q = (request.GET.get("q") or "").strip()
    status = (request.GET.get("status") or "").strip()
    subject = (request.GET.get("subject") or "").strip()
    creator_id = request.GET.get("creator_id")
    center_id = request.GET.get("center_id")
    audience = (request.GET.get("audience") or "").strip().upper()

    if q:
        qs = qs.filter(
            Q(title__icontains=q)
            | Q(description__icontains=q)
            | Q(subject__icontains=q)
            | Q(created_by__first_name__icontains=q)
            | Q(created_by__last_name__icontains=q)
            | Q(created_by__email__icontains=q)
        )

    if status == "published":
        qs = qs.filter(status="published", is_active=True)
    elif status == "draft":
        qs = qs.filter(status="draft")
    elif status == "archived":
        qs = qs.filter(status="archived")
    elif status == "inactive":
        qs = qs.filter(is_active=False)
    elif status and status in {c[0] for c in Test.Status.choices}:
        qs = qs.filter(status=status)

    if subject:
        qs = qs.filter(subject__iexact=subject)

    if creator_id:
        try:
            qs = qs.filter(created_by_id=int(creator_id))
        except (ValueError, TypeError):
            pass

    if center_id and is_platform_admin(request.user):
        try:
            qs = qs.filter(created_by__learning_center_id=int(center_id))
        except (ValueError, TypeError):
            pass

    if audience:
        from apps.tests.access_policy import effective_audience_q

        audience_filter = effective_audience_q().get(audience)
        if audience_filter is None:
            return Response({"code": "invalid_audience"}, status=400)
        qs = qs.filter(audience_filter)

    qs = annotate_test_metrics(qs)
    total_filtered = qs.count()

    try:
        page = max(1, int(request.GET.get("page", 1)))
    except (ValueError, TypeError):
        page = 1
    try:
        page_size = min(100, max(5, int(request.GET.get("page_size", 25))))
    except (ValueError, TypeError):
        page_size = 25

    offset = (page - 1) * page_size
    tests = list(qs.order_by("-created_at", "-id")[offset : offset + page_size])
    total_pages = (total_filtered + page_size - 1) // page_size if total_filtered else 1

    return Response(
        {
            "results": TestAdminSerializer(tests, many=True).data,
            "authors": list(
                User.objects.filter(pk__in=base_qs.order_by().values("created_by_id"))
                .order_by("first_name", "last_name", "pk").values("id", "first_name", "last_name", "email")
            ),
            "statuses": [
                {"value": "", "label": "Barchasi"},
                {"value": "published", "label": "E'lon qilingan"},
                {"value": "draft", "label": "Qoralama"},
                {"value": "archived", "label": "Arxivlangan"},
                {"value": "inactive", "label": "Nofaol"},
            ],
            "stats": stats,
            "total": total_filtered,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }
    )


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsTeacherOrAdmin])
def test_detail_view(request, test_id: int):
    test = get_object_or_404(Test.objects.select_related("course", "created_by"), id=test_id)
    scoped_qs = get_scoped_tests_queryset(request.user)
    if not scoped_qs.filter(id=test.id).exists():
        return Response({"detail": "Sizda ushbu testni boshqarish huquqi yo'q."}, status=403)

    if request.method == "DELETE":
        from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin, is_force_requested

        if is_force_requested(request):
            if not is_force_delete_admin(request.user):
                return Response(
                    {"detail": "Faqat Superadmin yoki Platforma Administratori majburiy o'chira oladi.", "code": "FORBIDDEN"},
                    status=403,
                )
            reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
            try:
                return Response(force_delete_entity("test", test_id, actor=request.user, reason=reason), status=200)
            except AdminDeleteError as exc:
                return Response({"detail": exc.message, "code": exc.code}, status=exc.status_code)

        with transaction.atomic():
            test = get_object_or_404(Test.objects.select_for_update(), id=test_id)
            if not scoped_qs.filter(id=test.id).exists():
                return Response({"detail": "Sizda ushbu testni boshqarish huquqi yo'q."}, status=403)
            is_safe, reason, details = delete_test_content(test, request.user)
            if not is_safe:
                return Response({"detail": reason, "can_archive": True, "details": details}, status=409)
        return Response(status=204)

    ser = TestAdminSerializer(
        test,
        data=request.data if request.method == "PATCH" else None,
        partial=(request.method == "PATCH"),
    )
    if request.method == "PATCH":
        if not ser.is_valid():
            return Response(ser.errors, status=400)
        failure = _test_scope_error(ser, request.user, test)
        if failure is not None:
            return failure
        changed = [field for field, value in ser.validated_data.items() if getattr(test, field, None) != value]
        try:
            assert_settings_editable(test, changed)
        except ContentLocked as exc:
            return Response(exc.payload(), status=409)
        ser.save()
    return Response(
        TestAdminSerializer(test).data if request.method == "GET" else ser.data
    )


class PermanentDeletionThrottle(UserRateThrottle):
    scope = "permanent-deletion-reauth"
    rate = "5/min"

    def allow_request(self, request, view):
        if request.method == "GET":
            return True
        user = getattr(request, "user", None)
        if user and getattr(user, "is_authenticated", False) and getattr(user, "is_active", False) and getattr(user, "is_superuser", False):
            return True
        return super().allow_request(request, view)


def _deletion_credentials(request, phrase):
    reason = request.data.get("reason")
    confirmation = request.data.get("confirmation")
    password = request.data.get("password")
    if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 500:
        raise ValidationError({"detail": "O'chirish sababi 10–500 belgidan iborat bo'lishi kerak."})
    if confirmation != phrase:
        raise ValidationError({"detail": "Tasdiqlash matni noto'g'ri."})
    if not isinstance(password, str) or not password or len(password) > 4096:
        raise ValidationError({"detail": "Joriy parolni kiriting."})
    return reason.strip(), password


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def test_permanent_delete_view(request, test_id: int):
    force = (request.query_params.get("force") == "1" or request.data.get("force") is True) and request.user.is_superuser
    if request.method == "GET":
        test = get_object_or_404(Test, pk=test_id)
        if force:
            from apps.panel import resource_center as rc

            spec = rc.get_spec("tests", request.user)
            _collector, plan = rc.build_deletion_plan(spec, test, exam_records=True, assignments=True, dependency_mode="cascade")
            return Response({
                "eligible": plan["eligible"],
                "detail": "",
                "impact": plan.get("impact_summary", {}),
                "review_token": plan.get("review_token"),
                "plan": plan,
            })
        permitted, message, impact = check_safe_deletion(test, allow_archived=True)
        return Response({"eligible": permitted, "detail": message, "impact": impact})

    reason, password = _deletion_credentials(request, f"DELETE {test_id}")

    with transaction.atomic():
        actor = get_object_or_404(User.objects.select_for_update(), pk=request.user.pk)
        if not is_platform_admin(actor) or not actor.check_password(password):
            return Response({"detail": "Joriy parol bilan tasdiqlash talab qilinadi."}, status=403)
        test = get_object_or_404(Test.objects.select_for_update(), pk=test_id)
        if force and actor.is_superuser:
            from apps.panel import resource_center as rc

            spec = rc.get_spec("tests", actor)
            try:
                rc.delete(
                    spec,
                    test,
                    actor,
                    reason=reason,
                    exam_records=True,
                    assignments=True,
                    review_token=request.data.get("review_token"),
                    dependency_mode="cascade",
                )
            except rc.ResourceError as exc:
                return Response({"detail": str(exc)}, status=exc.status)
            return Response(status=204)
        permitted, message, impact = delete_test_content(test, actor, reason=reason, allow_archived=True)
        if not permitted:
            return Response({"detail": message, "impact": impact}, status=409)
    return Response(status=204)


def _admin_reason(request):
    reason = request.data.get("reason")
    if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 500:
        raise ValidationError({"detail": "Ma'muriy sabab 10–500 belgidan iborat bo'lishi kerak."})
    return reason.strip()


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def test_management_view(request, test_id: int):
    """Dependency review and the lifecycle options a platform admin may use."""
    test = get_object_or_404(Test.objects.select_related("created_by", "course"), pk=test_id)
    return Response(build_test_management_plan(test))


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def test_transfer_owner_view(request, test_id: int):
    reason = _admin_reason(request)
    owner_id = request.data.get("owner_id")
    if type(owner_id) is not int or not 0 < owner_id < 2**63:
        return Response({"detail": "Yangi egani tanlang."}, status=400)
    with transaction.atomic():
        test = get_object_or_404(Test.objects.select_for_update(), pk=test_id)
        new_owner = get_object_or_404(User.objects.select_for_update(), pk=owner_id)
        try:
            transfer_test_ownership(test, new_owner, request.user, reason=reason)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
    return Response(build_test_management_plan(test))


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def test_remove_assignments_view(request, test_id: int):
    reason, password = _deletion_credentials(request, f"REMOVE ASSIGNMENTS {test_id}")
    with transaction.atomic():
        actor = get_object_or_404(User.objects.select_for_update(), pk=request.user.pk)
        if not is_platform_admin(actor) or not actor.check_password(password):
            return Response({"detail": "Joriy parol bilan tasdiqlash talab qilinadi."}, status=403)
        test = get_object_or_404(Test.objects.select_for_update(), pk=test_id)
        try:
            outcome = remove_unused_assignments(test, actor, reason=reason)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
    return Response({"outcome": outcome, "plan": build_test_management_plan(test)})


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def user_permanent_delete_view(request, user_id: int):
    from apps.accounts.services.admin_accounts import force_delete_account

    raw_purge = request.query_params.get("purge_finance_and_audit") if request.method == "GET" else request.data.get("purge_finance_and_audit")
    purge_finance_and_audit = raw_purge in (True, "1", "true", "True")
    if purge_finance_and_audit and not request.user.is_superuser:
        return Response(
            {"detail": "Only a platform superuser can purge finance and audit records.", "code": "superuser_required"},
            status=403,
        )
    force = (
        request.query_params.get("force") == "1"
        or request.data.get("force") is True
        or purge_finance_and_audit
    ) and request.user.is_superuser
    if request.method == "GET":
        target = get_object_or_404(User, pk=user_id)
        collector, impact, code = account_removal_review(target, actor=request.user, force=force)
        payload = {
            "eligible": collector is not None,
            "impact": impact,
            "code": code,
            "force": force,
            "purge_finance_and_audit": purge_finance_and_audit,
            "impact_digest": account_removal_digest(target, impact, code, force=force),
            **account_dependency_report(target, code=code),
        }
        if collector is not None:
            payload["review_token"] = account_removal_review_token(target, impact, code, force=force)
        return Response(payload)

    reason, password = _deletion_credentials(request, f"DELETE ACCOUNT {user_id}")
    with transaction.atomic():
        actor, target = lock_account_mutation(request.user.pk, user_id)
        if not actor.check_password(password):
            return Response({"detail": "Joriy parol bilan tasdiqlash talab qilinadi."}, status=403)
        collector, impact, code = account_removal_review(target, actor=actor, force=force)
        if collector is None:
            return Response({
                "detail": "Resolve the account dependencies before deleting it.", "code": code, "impact": impact,
                **account_dependency_report(target, code=code),
            }, status=409)
        is_privileged = target.is_superuser or target.is_staff or target.role == User.Role.ADMIN
        must_check_token = (
            is_privileged
            or force
            or "review_token" in request.data
            or request.data.get("require_review_token") is True
        )
        if must_check_token and not verify_account_removal_review_token(
            request.data.get("review_token") or "", target, impact, code, force=force
        ):
            return Response(
                {"detail": "The account impact preview changed or expired. Review it again.", "code": "review_changed"},
                status=409,
            )
        if force:
            force_delete_account(
                target,
                actor=actor,
                reason=reason,
                impact=impact,
                purge_finance_and_audit=purge_finance_and_audit,
            )
        else:
            revoke_account_sessions(target)
            AdministrativeAuditEvent.objects.create(
                actor_id=actor.pk, subject_id=target.pk, action="account.permanent_delete", reason=reason,
                details={"role": target.role, "reauthenticated": True, **impact},
            )
            collector.delete()
    return Response(status=204)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def user_lifecycle_view(request):
    """Archive/restore or revoke sessions for a confirmed set of eligible accounts."""
    ids = request.data.get("ids")
    action = request.data.get("action")
    if action not in ("archive", "restore", "revoke_sessions"):
        raise ValidationError({"detail": "Choose an account action."})
    if not isinstance(ids, list) or not 1 <= len(ids) <= 25 or any(
        type(account_id) is not int or not 0 < account_id < 2**63 for account_id in ids
    ) or len(set(ids)) != len(ids):
        raise ValidationError({"detail": "Select up to 25 distinct accounts."})
    if len(ids) > 1 and not request.user.is_superuser:
        return Response({"detail": "Bulk account actions require a platform superuser."}, status=403)
    phrase = f"{action.replace('_', ' ').upper()} {','.join(map(str, sorted(ids)))}"
    reason, password = _deletion_credentials(request, phrase)
    with transaction.atomic():
        actor, targets = lock_account_mutations(request.user.pk, sorted(ids))
        if not actor.check_password(password):
            return Response({"detail": "Confirm with your current password."}, status=403)
        for target in targets:
            if target.anonymized_at or target.is_staff or target.is_superuser or target.role not in (
                User.Role.TEACHER, User.Role.STUDENT,
            ):
                raise ValidationError({"detail": f"Account {target.pk} is protected."})
            if action != "revoke_sessions":
                target.is_active = action == "restore"
            if action != "restore":
                revoke_account_sessions(target)
            target.save(update_fields=["is_active", "session_version"])
            AdministrativeAuditEvent.objects.create(
                actor_id=actor.pk, subject_id=target.pk, action=f"account.{action}", reason=reason,
            )
    return Response({"updated": len(targets)})


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def test_status_view(request, test_id: int):
    test = get_object_or_404(Test, id=test_id)
    scoped_qs = get_scoped_tests_queryset(request.user)
    if not scoped_qs.filter(id=test.id).exists():
        return Response({"detail": "Sizda ushbu testni o'zgartirish huquqi yo'q."}, status=403)

    new_status = str(request.data.get("status", "")).strip()
    if new_status not in {c[0] for c in Test.Status.choices}:
        return Response({"detail": "Invalid status."}, status=400)

    # Guard: block publishing if question_count == 0 or missing answer keys.
    if new_status == Test.Status.PUBLISHED:
        from apps.tests.access import TestAccessService

        publish_ok = TestAccessService.can_publish(test)
        if not publish_ok.allowed:
            return Response(
                {"detail": publish_ok.banner or "Testni e'lon bo'lovolmaydi."},
                status=400,
            )

    test.status = new_status
    test.save()  # keeps is_active in sync (same as HTML view)
    if new_status == Test.Status.PUBLISHED and test.assigned_group_id:
        from apps.notifications.tasks_stage3a import _safe_enqueue, notify_test_published_assigned_task

        tid = test.pk
        gid = test.assigned_group_id
        transaction.on_commit(lambda: _safe_enqueue(notify_test_published_assigned_task, tid, gid))
    return Response(TestAdminSerializer(test).data)


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def test_duplicate_view(request, test_id: int):
    test = get_object_or_404(Test, id=test_id)
    scoped_qs = get_scoped_tests_queryset(request.user)
    if not scoped_qs.filter(id=test.id).exists():
        return Response({"detail": "Sizda ushbu testni nusxalash huquqi yo'q."}, status=403)

    try:
        cloned = duplicate_test(test, request.user)
    except ContentLocked as exc:
        return Response(exc.payload(), status=409)
    return Response(TestAdminSerializer(cloned).data, status=201)


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def test_archive_view(request, test_id: int):
    test = get_object_or_404(Test, id=test_id)
    scoped_qs = get_scoped_tests_queryset(request.user)
    if not scoped_qs.filter(id=test.id).exists():
        return Response({"detail": "Sizda ushbu testni arxivlash huquqi yo'q."}, status=403)

    archived = archive_test(test, request.user)
    return Response(TestAdminSerializer(archived).data)


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def test_restore_view(request, test_id: int):
    test = get_object_or_404(Test, id=test_id)
    scoped_qs = get_scoped_tests_queryset(request.user)
    if not scoped_qs.filter(id=test.id).exists():
        return Response({"detail": "Sizda ushbu testni tiklash huquqi yo'q."}, status=403)

    restored = restore_test(test, request.user)
    return Response(TestAdminSerializer(restored).data)


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def test_unpublish_view(request, test_id: int):
    test = get_object_or_404(Test, id=test_id)
    scoped_qs = get_scoped_tests_queryset(request.user)
    if not scoped_qs.filter(id=test.id).exists():
        return Response({"detail": "Sizda ushbu testni tahrirlash huquqi yo'q."}, status=403)

    unpublished = unpublish_test(test, request.user)
    return Response(TestAdminSerializer(unpublished).data)


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def test_bulk_preview_view(request):
    test_ids = request.data.get("test_ids") or []
    action = str(request.data.get("action", "")).strip()
    if not isinstance(test_ids, list) or not action:
        return Response({"detail": "test_ids va action parametrlari talab qilinadi."}, status=400)

    preview = preview_bulk_action(test_ids, action, request.user)
    return Response(preview)


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def test_bulk_view(request):
    test_ids = request.data.get("test_ids") or []
    action = str(request.data.get("action", "")).strip()
    if not isinstance(test_ids, list) or not action:
        return Response({"detail": "test_ids va action parametrlari talab qilinadi."}, status=400)

    try:
        result = execute_bulk_action(test_ids, action, request.user)
        return Response(result)
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=400)


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def tests_visibility_audit_view(request):
    """Admin audit of public tests with proposed GROUP_ONLY transition."""
    audit_list = audit_public_studio_tests(request.user)
    return Response({
        "status": "success",
        "total_public_tests": len(audit_list),
        "tests": audit_list,
    })


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def tests_visibility_audit_apply_view(request):
    """Safely apply proposed visibility changes (e.g. GROUP_ONLY) to selected tests."""
    test_ids = request.data.get("test_ids") or []
    target_mode = str(request.data.get("target_mode", "GROUP_ONLY")).strip()
    if not isinstance(test_ids, list) or not test_ids:
        return Response({"detail": "test_ids ro'yxati talab qilinadi."}, status=400)
    if target_mode not in ("GROUP_ONLY", "GROUP_AND_SUBSCRIBERS", "SUBSCRIBERS_ONLY", "PUBLIC_FREE"):
        return Response({"detail": "Noto'g'ri target_mode."}, status=400)

    result = apply_studio_tests_visibility_transition(request.user, test_ids, target_mode=target_mode)
    return Response(result)


# ---------------------------------------------------------------------------
# Questions (nested choices, mirrors question_add/edit views)
# ---------------------------------------------------------------------------
def _save_choices(question: Question, choices: list | None) -> None:
    if choices is None:
        return
    question.choices.all().delete()
    for i, c in enumerate(choices):
        Choice.objects.create(
            question=question,
            text=str(c.get("text", "")).strip(),
            is_correct=bool(c.get("is_correct", False)),
            position=int(c.get("position", i) or 0),
        )


def _save_gaps(question: Question, gaps: list | None) -> None:
    """Replace gap blanks. Shape: [{position: int, answers: [str, ...]}]."""
    if gaps is None:
        return
    question.gap_blanks.all().delete()
    for g in gaps:
        try:
            pos = int(g.get("position", 0))
        except (TypeError, ValueError):
            continue
        for answer in g.get("answers", []) or []:
            text = str(answer or "").strip()[:200]
            if text:
                GapBlank.objects.create(
                    question=question,
                    position=pos,
                    answer_text=text,
                )


def _save_matching(question: Question, payload: dict | None) -> None:
    """Replace matching data. Prompts/options by position; pairs link them.

    Shape: {prompts: [{text, position}], options: [{text, position}],
            pairs: [{prompt_position, option_position}]}.
    """
    if payload is None:
        return
    MatchingPair.objects.filter(prompt__question=question).delete()
    question.matching_prompts.all().delete()
    question.matching_options.all().delete()
    prompts = {}
    for i, p in enumerate(payload.get("prompts", []) or []):
        text = str(p.get("text", "")).strip()
        if not text:
            continue
        try:
            pos = int(p.get("position", i))
        except (TypeError, ValueError):
            pos = i
        prompts[pos] = MatchingPrompt.objects.create(
            question=question,
            text=text,
            position=pos,
        )
    options = {}
    for i, o in enumerate(payload.get("options", []) or []):
        text = str(o.get("text", "")).strip()
        if not text:
            continue
        try:
            pos = int(o.get("position", i))
        except (TypeError, ValueError):
            pos = i
        options[pos] = MatchingOption.objects.create(
            question=question,
            text=text,
            position=pos,
        )
    for pair in payload.get("pairs", []) or []:
        try:
            prompt = prompts[int(pair.get("prompt_position"))]
            option = options[int(pair.get("option_position"))]
        except (TypeError, ValueError, KeyError):
            continue
        MatchingPair.objects.create(prompt=prompt, correct_option=option)


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def questions_view(request, test_id: int):
    test = get_object_or_404(Test, id=test_id)
    if request.method == "POST":
        try:
            assert_content_editable(test)
        except ContentLocked as exc:
            return Response(exc.payload(), status=409)
        ser = QuestionAdminSerializer(data={**request.data, "test": test.id})
        if not ser.is_valid():
            return Response(ser.errors, status=400)
        is_text = (
            ser.validated_data.get("question_type") == Question.QuestionType.TEXT_MATCH
        )
        question = ser.save()
        if question.position == 0:
            question.position = test.questions.count()
            question.save(update_fields=["position"])
        if is_text:
            question.choices.all().delete()
        else:
            _save_choices(question, request.data.get("choices"))
        _save_gaps(question, request.data.get("gaps"))
        if isinstance(request.data.get("matching"), dict):
            _save_matching(question, request.data.get("matching"))
        return Response(QuestionAdminSerializer(question).data, status=201)
    questions = test.questions.prefetch_related("choices").order_by("position")
    try:
        assert_content_editable(test)
        lock = None
    except ContentLocked as exc:
        lock = {"code": exc.code, "attempts": exc.state}
    return Response(
        {
            "test": TestAdminSerializer(test).data,
            "results": QuestionAdminSerializer(questions, many=True).data,
            "content_lock": lock,
        }
    )


@api_view(["PATCH", "DELETE"])
@permission_classes([IsPanelAdmin])
def question_detail_view(request, test_id: int, question_id: int):
    question = get_object_or_404(Question.objects.select_related("test"), id=question_id, test_id=test_id)
    if request.method == "DELETE":
        from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin, is_force_requested

        if is_force_requested(request):
            if not is_force_delete_admin(request.user):
                return Response({"detail": "Faqat administrator majburiy o'chira oladi.", "code": "FORBIDDEN"}, status=403)
            reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
            try:
                return Response(force_delete_entity("question", question_id, actor=request.user, reason=reason), status=200)
            except AdminDeleteError as exc:
                return Response({"detail": exc.message, "code": exc.code}, status=exc.status_code)
    try:
        assert_content_editable(question.test)
    except ContentLocked as exc:
        return Response(exc.payload(), status=409)
    if request.method == "DELETE":
        question.delete()
        return Response(status=204)
    ser = QuestionAdminSerializer(question, data=request.data, partial=True)
    if not ser.is_valid():
        return Response(ser.errors, status=400)
    saved = ser.save()
    if saved.question_type == Question.QuestionType.TEXT_MATCH:
        saved.choices.all().delete()
    elif "choices" in request.data:
        _save_choices(saved, request.data.get("choices"))
    if "gaps" in request.data:
        _save_gaps(saved, request.data.get("gaps"))
    if isinstance(request.data.get("matching"), dict):
        _save_matching(saved, request.data.get("matching"))
    return Response(QuestionAdminSerializer(saved).data)


# ---------------------------------------------------------------------------
# Exam sections & reading passages (Milliy Sertifikat content)
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def sections_view(request, test_id: int):
    from .serializers import ExamSectionSerializer

    test = get_object_or_404(Test, id=test_id)
    if request.method == "POST":
        try:
            assert_content_editable(test)
        except ContentLocked as exc:
            return Response(exc.payload(), status=409)
        ser = ExamSectionSerializer(data={**request.data, "test": test.id})
        if not ser.is_valid():
            return Response(ser.errors, status=400)
        section = ser.save()
        return Response(ExamSectionSerializer(section).data, status=201)
    sections = test.sections.order_by("order")
    return Response({"results": ExamSectionSerializer(sections, many=True).data})


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def passages_view(request, test_id: int):
    from .serializers import ReadingPassageSerializer

    test = get_object_or_404(Test, id=test_id)
    if request.method == "POST":
        try:
            assert_content_editable(test)
        except ContentLocked as exc:
            return Response(exc.payload(), status=409)
        ser = ReadingPassageSerializer(data={**request.data, "test": test.id})
        if not ser.is_valid():
            return Response(ser.errors, status=400)
        passage = ser.save()
        return Response(ReadingPassageSerializer(passage).data, status=201)
    passages = test.passages.order_by("order")
    return Response({"results": ReadingPassageSerializer(passages, many=True).data})


# ---------------------------------------------------------------------------
# Essay topics
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([IsPanelAdminOrEssayCreator])
def topics_view(request):
    if request.method == "POST":
        ser = EssayTopicSerializer(data=request.data)
        if not ser.is_valid():
            return Response(ser.errors, status=400)
        ser.save(created_by=request.user)
        return Response(ser.data, status=201)
    qs = EssayTopic.objects.select_related("created_by")
    q = (request.GET.get("q") or "").strip()
    category = (request.GET.get("category") or "").strip()
    if q:
        qs = qs.filter(title__icontains=q)
    if category in {c[0] for c in EssayTopic.Category.choices}:
        qs = qs.filter(category=category)
    return Response(
        {
            "results": EssayTopicSerializer(
                qs.order_by("-created_at")[:100], many=True
            ).data,
            "categories": [
                {"value": v, "label": l} for v, l in EssayTopic.Category.choices
            ],
        }
    )


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsPanelAdminOrEssayCreator])
def topic_detail_view(request, topic_id: int):
    topic = get_object_or_404(EssayTopic, id=topic_id)
    if request.method == "DELETE":
        from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin, is_force_requested

        if is_force_requested(request):
            if not is_force_delete_admin(request.user):
                return Response({"detail": "Faqat administrator majburiy o'chira oladi.", "code": "FORBIDDEN"}, status=403)
            reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
            try:
                return Response(force_delete_entity("essay_topic", topic_id, actor=request.user, reason=reason), status=200)
            except AdminDeleteError as exc:
                return Response({"detail": exc.message, "code": exc.code}, status=exc.status_code)
        topic.delete()
        return Response(status=204)
    if request.method == "PATCH":
        ser = EssayTopicSerializer(topic, data=request.data, partial=True)
        if not ser.is_valid():
            return Response(ser.errors, status=400)
        ser.save()
        return Response(ser.data)
    return Response(EssayTopicSerializer(topic).data)


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def billing_plans_view(request):
    from apps.payments.billing_admin import list_plans

    subjects = [{"value": v, "label": str(label)} for v, label in Test._meta.get_field("subject").choices]
    return Response({"results": list_plans(), "subjects": subjects})


@api_view(["PATCH"])
@permission_classes([IsPanelAdmin])
def billing_plan_detail_view(request, plan_id: int):
    from apps.payments.billing_admin import BillingError, plan_payload, update_plan

    reason = _admin_reason(request)
    get_object_or_404(SubscriptionPlan, pk=plan_id)
    try:
        plan = update_plan(plan_id, request.data, request.user, reason=reason)
    except BillingError as exc:
        return Response({"detail": str(exc)}, status=400)
    except DjangoValidationError as exc:
        return Response({"detail": "; ".join(exc.messages)}, status=400)
    return Response(plan_payload(plan))


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def billing_payments_view(request):
    from apps.payments.billing_admin import payment_history

    page = request.GET.get("page", "1")
    return Response(payment_history(
        status=request.GET.get("status") or "", method=request.GET.get("method") or "",
        query=request.GET.get("q") or "", page=int(page) if page.isdecimal() and len(page) < 6 else 1,
    ))


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def billing_refund_view(request, payment_id: int):
    from apps.payments.billing_admin import BillingError, record_refund

    reason, password = _deletion_credentials(request, f"REFUND {payment_id}")
    if not request.user.check_password(password):
        return Response({"detail": "Joriy parol bilan tasdiqlash talab qilinadi."}, status=403)
    get_object_or_404(PaymentHistory, pk=payment_id)
    try:
        outcome = record_refund(payment_id, request.user, reason=reason, revoke=request.data.get("revoke") is True)
    except BillingError as exc:
        return Response({"detail": str(exc)}, status=409)
    return Response(outcome)


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def billing_receipts_view(request):
    """GET /api/v1/panel/billing/receipts/ — superadmin list of ALL UZS receipts.

    Returns receipts newest-first with optional ``status`` (pending/approved/rejected)
    and ``q`` (user email/name or reference code) filters. Serialized with
    ``PaymentReceiptSerializer`` which exposes the authenticated private-media
    receipt image URL (never a bare /media/ URL).
    """
    from apps.payments.access import is_superadmin

    if not is_superadmin(request.user):
        return Response(
            {"detail": "Faqat superadmin to'lov cheklarini ko'ra oladi."},
            status=403,
        )

    qs = (
        PaymentReceipt.objects.select_related("user")
        .order_by("-created_at")
    )
    status_filter = (request.query_params.get("status") or "").strip().lower()
    if status_filter:
        if status_filter not in PaymentReceipt.Status.values:
            return Response({"detail": "Noma'lum holat filtri."}, status=400)
        qs = qs.filter(status=status_filter)
    query = (request.query_params.get("q") or "").strip()
    if query:
        qs = qs.filter(
            Q(user__email__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(reference_code__icontains=query)
        )

    def _int_param(name: str, default: int) -> int:
        try:
            return int(request.query_params.get(name) or default)
        except (TypeError, ValueError):
            return default

    page = max(1, _int_param("page", 1))
    page_size = max(1, min(_int_param("page_size", 50), 200))
    start = (page - 1) * page_size
    end = start + page_size
    total = qs.count()
    results = PaymentReceiptSerializer(qs[start:end], many=True).data

    return Response(
        {
            "results": results,
            "page": page,
            "page_size": page_size,
            "total": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        }
    )


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def test_attempts_admin_view(request, test_id: int):
    """Real attempts of one test with their counted or voided result, newest first."""
    from apps.results.models import Result

    test = get_object_or_404(Test, pk=test_id)
    attempts = TestAttempt.objects.filter(test=test, is_preview=False).select_related("student").order_by("-started_at")
    status = request.GET.get("status")
    if status == "voided":
        attempts = attempts.filter(voided_at__isnull=False)
    elif status in {c for c, _ in TestAttempt.Status.choices}:
        attempts = attempts.filter(status=status, voided_at__isnull=True)
    q = (request.GET.get("q") or "").strip()
    if q:
        attempts = attempts.filter(Q(student__email__icontains=q) | Q(student__first_name__icontains=q)
                                   | Q(student__last_name__icontains=q))
    from django.core.paginator import Paginator

    page = Paginator(attempts, 25).get_page(request.GET.get("page", 1))
    results = {r.attempt_id: r for r in Result.all_objects.filter(attempt__in=list(page.object_list))}
    return Response({
        "test": {"id": test.pk, "title": test.title},
        "results": [{
            "id": a.pk, "status": a.status, "started_at": a.started_at, "completed_at": a.completed_at,
            "voided_at": a.voided_at,
            "student": {"id": a.student_id, "name": a.student.get_full_name() or a.student.email, "email": a.student.email},
            "score": str(results[a.pk].score) if a.pk in results else None,
            "max_score": str(results[a.pk].max_score) if a.pk in results else None,
            "percentage": str(results[a.pk].percentage) if a.pk in results else None,
            "grading_status": results[a.pk].grading_status if a.pk in results else None,
        } for a in page.object_list],
        "page": page.number, "total_pages": page.paginator.num_pages, "total": page.paginator.count,
    })


@api_view(["GET", "POST", "DELETE"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def attempt_admin_view(request, attempt_id: int):
    """GET review; POST {action: void|regrade, reason, confirmation, password}; DELETE ?force=true."""
    from apps.tests.attempt_admin_service import AttemptAdminError, attempt_review, regrade_attempt, void_attempt

    if request.method == "DELETE":
        from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin, is_force_requested

        if not is_force_delete_admin(request.user):
            return Response({"detail": "Faqat administrator urinishni o'chira oladi.", "code": "FORBIDDEN"}, status=403)
        if not is_force_requested(request):
            return Response({"detail": "Majburiy o'chirish uchun ?force=true talab qilinadi.", "code": "FORCE_REQUIRED"}, status=400)
        reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
        try:
            return Response(force_delete_entity("attempt", attempt_id, actor=request.user, reason=reason), status=200)
        except AdminDeleteError as exc:
            return Response({"detail": exc.message, "code": exc.code}, status=exc.status_code)

    attempt = get_object_or_404(TestAttempt.objects.select_related("test", "student"), pk=attempt_id)
    if request.method == "GET":
        return Response(attempt_review(attempt))
    action = request.data.get("action")
    if action not in ("void", "regrade"):
        return Response({"detail": "Unknown action."}, status=400)
    reason, password = _deletion_credentials(request, f"{action.upper()} {attempt_id}")
    if not request.user.check_password(password):
        return Response({"detail": "Joriy parol bilan tasdiqlash talab qilinadi."}, status=403)
    try:
        outcome = (void_attempt if action == "void" else regrade_attempt)(
            attempt_id, request.user, reason=reason, notify=request.data.get("notify", True) is not False,
        )
    except AttemptAdminError as exc:
        return Response({"detail": exc.detail, "code": exc.code}, status=409)
    attempt.refresh_from_db()
    return Response({"outcome": outcome, "review": attempt_review(attempt)})


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def question_key_correction_view(request, test_id: int, question_id: int):
    """Correct a wrong answer key in place and regrade every finished attempt."""
    from apps.tests.attempt_admin_service import AttemptAdminError, correct_answer_key

    get_object_or_404(Question, pk=question_id, test_id=test_id)
    reason, password = _deletion_credentials(request, f"CORRECT KEY {question_id}")
    if not request.user.check_password(password):
        return Response({"detail": "Joriy parol bilan tasdiqlash talab qilinadi."}, status=403)
    choice_ids = request.data.get("correct_choice_ids")
    if choice_ids is not None and (not isinstance(choice_ids, list) or not all(type(i) is int for i in choice_ids)):
        return Response({"detail": "correct_choice_ids must be a list of IDs."}, status=400)
    try:
        outcome = correct_answer_key(
            question_id, request.user, reason=reason, correct_choice_ids=choice_ids,
            correct_text=request.data.get("correct_text"), notify=request.data.get("notify", True) is not False,
        )
    except AttemptAdminError as exc:
        return Response({"detail": exc.detail, "code": exc.code}, status=409)
    return Response(outcome)


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def user_anonymize_view(request, user_id: int):
    """Remove personal data but keep attempts, results, submissions, payments and audit history."""
    if request.method == "GET":
        return Response(anonymization_review(get_object_or_404(User, pk=user_id)))
    reason, password = _deletion_credentials(request, f"ANONYMIZE {user_id}")
    with transaction.atomic():
        actor, target = lock_account_mutation(request.user.pk, user_id)
        if not actor.check_password(password):
            return Response({"detail": "Joriy parol bilan tasdiqlash talab qilinadi."}, status=403)
        retained = anonymize_account(target, actor, reason=reason)
    return Response({"retained": retained, "user": UserAdminSerializer(target).data})


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def user_reassign_resources_view(request, user_id: int):
    """Hand a teacher's classrooms, tests and courses to another active teacher."""
    if request.method == "GET":
        source = get_object_or_404(User, pk=user_id)
        center_id = source.learning_center_id or (source.branch.center_id if source.branch_id else None)
        candidates = User.objects.filter(role=User.Role.TEACHER, is_active=True, anonymized_at__isnull=True).exclude(
            pk=source.pk,
        )
        if center_id:
            candidates = candidates.filter(
                Q(learning_center_id=center_id) | Q(branch__center_id=center_id)
                | Q(learning_center__isnull=True, branch__isnull=True)
            )
        return Response({
            "owned": owned_resources(source),
            "candidates": [
                {"id": u.pk, "name": u.get_full_name() or u.email, "email": u.email}
                for u in candidates.order_by("first_name", "last_name", "email")[:200]
            ],
        })
    reason = _admin_reason(request)
    destination_id = request.data.get("destination_id")
    if type(destination_id) is not int or not 0 < destination_id < 2**63:
        return Response({"detail": "Choose the receiving teacher."}, status=400)
    with transaction.atomic():
        actor, source = lock_account_mutation(request.user.pk, user_id)
        destination = get_object_or_404(User.objects.select_for_update(), pk=destination_id)
        moved = reassign_teacher_resources(source, destination, actor, reason=reason)
    return Response({"moved": moved, "owned": owned_resources(source)})


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def users_view(request):
    if request.method == "POST":
        data = request.data if isinstance(request.data, dict) else {}
        reason = _admin_reason(request)
        email = str(data.get("email") or "").strip().lower()
        password = str(data.get("password") or "")
        role = str(data.get("role") or User.Role.STUDENT).strip().lower()
        first_name = str(data.get("first_name") or "").strip()[:150]
        last_name = str(data.get("last_name") or "").strip()[:150]
        phone = str(data.get("phone") or "").strip()[:30]
        make_staff = data.get("is_staff") is True
        make_superuser = data.get("is_superuser") is True

        if not email or "@" not in email or len(email) > 254:
            return Response({"detail": "Enter a valid email address."}, status=400)
        if len(password) < 8 or len(password) > 4096:
            return Response({"detail": "Password must be at least 8 characters."}, status=400)
        if role not in User.Role.values:
            return Response({"detail": "Invalid role."}, status=400)
        if (role == User.Role.ADMIN or make_staff or make_superuser) and not request.user.is_superuser:
            return Response(
                {"detail": "Only a platform superuser can create administrator accounts.", "code": "superuser_required"},
                status=403,
            )
        if User.objects.filter(email__iexact=email).exists():
            return Response({"detail": "An account with this email already exists."}, status=409)

        with transaction.atomic():
            if make_superuser:
                user = User.objects.create_superuser(
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    role=User.Role.ADMIN,
                )
            else:
                user = User.objects.create_user(
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    role=role,
                    is_staff=make_staff or role == User.Role.ADMIN,
                    can_create_test=bool(data.get("can_create_test", role == User.Role.TEACHER)),
                    can_create_essay_topic=bool(data.get("can_create_essay_topic", role == User.Role.TEACHER)),
                    is_active=data.get("is_active", True) is not False,
                )
            branch_id = data.get("branch_id")
            if branch_id is not None and not isinstance(branch_id, bool):
                try:
                    branch_obj = CenterBranch.objects.get(pk=int(branch_id))
                    user.branch = branch_obj
                    if branch_obj.center_id:
                        user.learning_center_id = branch_obj.center_id
                    user.save(update_fields=["branch", "learning_center"])
                except (ValueError, TypeError, CenterBranch.DoesNotExist):
                    return Response({"detail": "Branch not found."}, status=404)
            center_id_raw = data.get("learning_center_id")
            if center_id_raw is not None and not isinstance(center_id_raw, bool) and user.learning_center_id is None:
                try:
                    center_obj = LearningCenter.objects.get(pk=int(center_id_raw))
                    user.learning_center = center_obj
                    user.save(update_fields=["learning_center"])
                except (ValueError, TypeError, LearningCenter.DoesNotExist):
                    return Response({"detail": "Learning center not found."}, status=404)
            if phone:
                profile, _ = Profile.objects.get_or_create(user=user)
                profile.phone = phone
                profile.save(update_fields=["phone"])
            group_id = data.get("group_id")
            if group_id is not None and not isinstance(group_id, bool) and role == User.Role.STUDENT:
                from apps.courses.models import StudentGroup

                try:
                    grp = StudentGroup.objects.get(pk=int(group_id))
                    grp.students.add(user)
                except (ValueError, TypeError, StudentGroup.DoesNotExist):
                    return Response({"detail": "Group not found."}, status=404)
            plan_type_raw = str(data.get("plan_type") or "").strip().lower()
            if plan_type_raw and plan_type_raw != "free":
                from apps.payments.subscriptions import grant_subscription

                plan_obj = SubscriptionPlan.objects.filter(plan_type=plan_type_raw, is_active=True).first()
                if not plan_obj:
                    return Response({"detail": f"'{plan_type_raw}' plan not found."}, status=400)
                days_raw = data.get("days", 30)
                if isinstance(days_raw, bool):
                    return Response({"detail": "Duration must be an integer."}, status=400)
                try:
                    days_val = int(days_raw) if days_raw is not None else 30
                except (TypeError, ValueError):
                    return Response({"detail": "Duration must be between 1 and 3650 days."}, status=400)
                if data.get("no_expiry") is True and request.user.is_superuser:
                    days_val = 3650
                if not 1 <= days_val <= 3650:
                    return Response({"detail": "Duration must be between 1 and 3650 days."}, status=400)
                sub = grant_subscription(
                    user=user,
                    plan=plan_obj,
                    days=days_val,
                    kind="admin",
                    source=UserSubscription.Source.ADMIN,
                    payment_method="admin_grant",
                    grant_source="admin_panel",
                    actor=request.user,
                    reason=reason,
                )
                if data.get("no_expiry") is True and request.user.is_superuser:
                    sub.expires_at = None
                    sub.save(update_fields=["expires_at"])
                profile, _ = Profile.objects.get_or_create(user=user)
                profile.plan = sub.plan.plan_type
                profile.save(update_fields=["plan"])
            AdministrativeAuditEvent.objects.create(
                actor_id=request.user.pk,
                subject_id=user.pk,
                action="account.created",
                reason=reason,
                details={"role": user.role, "is_staff": user.is_staff, "is_superuser": user.is_superuser},
            )
        return Response(UserAdminSerializer(user).data, status=201)

    qs = User.objects.select_related("subscription__plan", "branch", "learning_center", "teacher_profile")
    q = (request.GET.get("q") or "").strip()
    role = (request.GET.get("role") or "").strip()
    status = (request.GET.get("status") or "").strip()
    joined = (request.GET.get("joined") or "").strip()
    plan = (request.GET.get("plan") or "").strip().lower()
    qs = qs.filter(anonymized_at__isnull=status != "anonymized")
    active_subscription = Q(subscription__status=UserSubscription.Status.ACTIVE) & (
        Q(subscription__expires_at__isnull=True) | Q(subscription__expires_at__gt=timezone.now())
    )
    if plan in {SubscriptionPlan.PlanType.PRO, SubscriptionPlan.PlanType.PREMIUM}:
        qs = qs.filter(active_subscription, subscription__plan__plan_type=plan)
    elif plan == "free":
        qs = qs.exclude(active_subscription & ~Q(subscription__plan__plan_type="free"))
    center_id = request.GET.get("center")
    if center_id and center_id.isdecimal() and len(center_id) <= 15:
        qs = qs.filter(Q(learning_center_id=int(center_id)) | Q(branch__center_id=int(center_id)))
    subject = request.GET.get("subject")
    if subject in {value for value, _ in Profile._meta.get_field("active_subject").choices}:
        qs = qs.filter(profile__active_subject=subject)
    if q:
        qs = qs.filter(
            Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(email__icontains=q)
        )
    if role in {c[0] for c in User.Role.choices}:
        qs = qs.filter(role=role)
    if status == "active":
        qs = qs.filter(is_active=True)
    elif status == "blocked":
        qs = qs.filter(is_active=False)
    if (request.GET.get("hide_bots") or "") == "1":
        from apps.arena.services import _get_bot_email

        bot_email = _get_bot_email()
        qs = qs.exclude(email__iexact=bot_email).exclude(email__icontains="bot@")
    elif (request.GET.get("only_bots") or "") == "1":
        from apps.arena.services import _get_bot_email

        bot_email = _get_bot_email()
        qs = qs.filter(Q(email__iexact=bot_email) | Q(email__icontains="bot@"))
    if joined == "today":
        qs = qs.filter(date_joined__date=timezone.localdate())
    elif joined == "7d":
        qs = qs.filter(date_joined__gte=timezone.now() - timezone.timedelta(days=7))
    elif joined == "30d":
        qs = qs.filter(date_joined__gte=timezone.now() - timezone.timedelta(days=30))
    from django.core.paginator import Paginator

    page = Paginator(qs.order_by("-date_joined", "-pk"), 25).get_page(request.GET.get("page", 1))
    return Response(
        {
            "results": UserAdminSerializer(
                page.object_list, many=True
            ).data,
            "roles": [{"value": v, "label": l} for v, l in User.Role.choices],
            "centers": list(LearningCenter.objects.order_by("name", "pk").values("id", "name")),
            "page": page.number,
            "total_pages": page.paginator.num_pages,
            "total": page.paginator.count,
        }
    )


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsPanelAdmin])
@transaction.atomic
def user_details_view(request, user_id: int):
    if request.method == "DELETE":
        from apps.webapi.admin_delete import AdminDeleteError, force_delete_entity, is_force_delete_admin, is_force_requested

        if not is_force_delete_admin(request.user):
            return Response(
                {"detail": "Faqat Superadmin yoki Platforma Administratori foydalanuvchini o'chira oladi.", "code": "FORBIDDEN"},
                status=403,
            )
        if not is_force_requested(request):
            return Response(
                {"detail": "Majburiy o'chirish uchun ?force=true talab qilinadi.", "code": "FORCE_REQUIRED"},
                status=400,
            )
        reason = str(request.data.get("reason") or "") if isinstance(request.data, dict) else ""
        try:
            return Response(force_delete_entity("user", user_id, actor=request.user, reason=reason), status=200)
        except AdminDeleteError as exc:
            return Response({"detail": exc.message, "code": exc.code}, status=exc.status_code)

    if request.method == "GET":
        target = get_object_or_404(
            User.objects.select_related("subscription__plan", "branch", "learning_center", "teacher_profile"),
            pk=user_id,
        )
        audit = list(
            AdministrativeAuditEvent.objects.filter(subject_id=target.pk)
            .order_by("-created_at")
            .values("actor_id", "action", "reason", "created_at")[:30]
        )
        return Response({**UserAdminSerializer(target).data, "audit": audit})
    new_role = request.data.get("role")
    if new_role is not None and new_role not in User.Role.values:
        return Response({"detail": "Invalid role."}, status=400)
    actor, target = lock_account_mutation(request.user.pk, user_id, new_role=new_role)
    fields = ("first_name", "last_name")
    edits = {field: request.data[field] for field in fields if field in request.data}
    if any(not isinstance(value, str) or len(value.strip()) > 150 for value in edits.values()):
        return Response({"detail": "Names must be text and may contain up to 150 characters."}, status=400)

    update_fields = []
    for field, value in edits.items():
        setattr(target, field, value.strip())
        update_fields.append(field)

    if actor.is_superuser:
        if "email" in request.data:
            new_email = str(request.data.get("email") or "").strip().lower()
            if not new_email or "@" not in new_email or len(new_email) > 254:
                return Response({"detail": "Enter a valid email address."}, status=400)
            if User.objects.filter(email__iexact=new_email).exclude(pk=target.pk).exists():
                return Response({"detail": "An account with this email already exists."}, status=409)
            if new_email != target.email:
                target.email = new_email
                update_fields.append("email")
        if "is_active" in request.data:
            new_active = request.data.get("is_active")
            if not isinstance(new_active, bool):
                return Response({"detail": "is_active must be a boolean."}, status=400)
            if target.pk == actor.pk and not new_active:
                return Response({"detail": "You cannot deactivate your own account."}, status=400)
            if target.is_superuser and target.is_active and not new_active:
                if not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=target.pk).exists():
                    return Response({"detail": "The last active platform superuser must be kept."}, status=400)
            if new_active != target.is_active:
                target.is_active = new_active
                update_fields.append("is_active")
                if not new_active:
                    revoke_account_sessions(target)
                    update_fields.append("session_version")
        for flag in ("can_create_test", "can_create_essay_topic"):
            if flag in request.data:
                if not isinstance(request.data[flag], bool):
                    return Response({"detail": f"{flag} must be a boolean."}, status=400)
                setattr(target, flag, request.data[flag])
                update_fields.append(flag)
        if "branch_id" in request.data:
            raw_bid = request.data.get("branch_id")
            if raw_bid in (None, ""):
                target.branch = None
                update_fields.append("branch")
            elif isinstance(raw_bid, bool):
                return Response({"detail": "Invalid branch_id."}, status=400)
            else:
                try:
                    branch_obj = CenterBranch.objects.get(pk=int(raw_bid))
                except (ValueError, TypeError, CenterBranch.DoesNotExist):
                    return Response({"detail": "Branch not found."}, status=404)
                target.branch = branch_obj
                update_fields.append("branch")
                if branch_obj.center_id:
                    target.learning_center_id = branch_obj.center_id
                    update_fields.append("learning_center")
        if "learning_center_id" in request.data and "branch_id" not in request.data:
            raw_cid = request.data.get("learning_center_id")
            if raw_cid in (None, ""):
                target.learning_center = None
                update_fields.append("learning_center")
            elif isinstance(raw_cid, bool):
                return Response({"detail": "Invalid learning_center_id."}, status=400)
            else:
                try:
                    center_obj = LearningCenter.objects.get(pk=int(raw_cid))
                except (ValueError, TypeError, LearningCenter.DoesNotExist):
                    return Response({"detail": "Learning center not found."}, status=404)
                target.learning_center = center_obj
                update_fields.append("learning_center")
        if "password" in request.data and request.data.get("password"):
            new_pw = str(request.data.get("password"))
            if len(new_pw) < 8 or len(new_pw) > 4096:
                return Response({"detail": "Password must be at least 8 characters."}, status=400)
            target.set_password(new_pw)
            revoke_account_sessions(target)
            update_fields.extend(["password", "session_version"])

    phone_updated = False
    if "phone" in request.data:
        phone_val = str(request.data.get("phone") or "").strip()[:30]
        profile, _ = Profile.objects.get_or_create(user=target)
        profile.phone = phone_val
        profile.save(update_fields=["phone"])
        phone_updated = True

    if new_role is not None and new_role != target.role:
        record_account_change(actor, target, "account.role_changed", previous=target.role, role=new_role)
        target.role = new_role
        revoke_account_sessions(target)
        update_fields.extend(("role", "session_version"))

    if not update_fields and not phone_updated and new_role is None:
        return Response({"detail": "No changes provided."}, status=400)
    if update_fields:
        target.save(update_fields=list(dict.fromkeys(update_fields)))
    if edits or phone_updated or update_fields:
        record_account_change(actor, target, "account.profile_updated", fields=sorted(set(update_fields + (["phone"] if phone_updated else []))))
    return Response(UserAdminSerializer(target).data)


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
@transaction.atomic
def student_classroom_transfer_view(request, user_id: int):
    from apps.courses.group_service import add_student_to_group, remove_student_from_group
    from apps.courses.models import StudentGroup

    locked = {}
    reason = ""
    if request.method == "POST":
        source_id, destination_id = request.data.get("source_id"), request.data.get("destination_id")
        reason = request.data.get("reason")
        if any(type(pk) is not int or not 0 < pk < 2**63 for pk in (source_id, destination_id)) or source_id == destination_id:
            return Response({"detail": "Select two different classrooms."}, status=400)
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 500:
            return Response({"detail": "Enter an administrative reason, up to 500 characters."}, status=400)
        locked = {group.pk: group for group in StudentGroup.objects.select_for_update().filter(
            pk__in=(source_id, destination_id),
        ).order_by("pk")}

    accounts = User.objects.select_for_update() if request.method == "POST" else User.objects.all()
    student = get_object_or_404(accounts, pk=user_id, role=User.Role.STUDENT, is_active=True)
    if student.is_superuser or student.is_staff:
        return Response({"detail": "Protected account."}, status=403)
    center_id = student.learning_center_id or (student.branch.center_id if student.branch_id else None)
    groups = StudentGroup.objects.filter(
        Q(branch__isnull=False, branch__center_id=center_id)
        | Q(branch__isnull=True, teacher__learning_center_id=center_id),
    )
    destinations = groups.filter(status=StudentGroup.Status.ACTIVE).exclude(students=student)
    memberships = student.student_groups.all()
    if request.method == "GET":
        return Response({"memberships": list(memberships.order_by("name").values("id", "name")),
                         "destinations": list(destinations.order_by("name").values("id", "name"))})

    if source_id not in locked or not memberships.filter(pk=source_id).exists():
        return Response({"detail": "The student is no longer in the source classroom."}, status=409)
    if destination_id not in locked or not destinations.filter(pk=destination_id).exists():
        return Response({"detail": "The destination classroom is unavailable."}, status=409)
    try:
        add_student_to_group(locked[destination_id], student, actor=request.user, reason="administrative_transfer")
    except ValueError as exc:
        return Response({"detail": str(exc)}, status=409)
    remove_student_from_group(locked[source_id], student, actor=request.user, reason="administrative_transfer")
    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk, subject_id=student.pk, action="account.classroom_transferred", reason=reason.strip(),
        details={"source_id": source_id, "destination_id": destination_id},
    )
    return Response(status=204)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@transaction.atomic
def user_disconnect_telegram_view(request, user_id: int):
    from apps.notifications.models import TelegramAuthToken

    reason = request.data.get("reason")
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 500:
        return Response({"detail": "Enter an administrative reason, up to 500 characters."}, status=400)
    actor, target = lock_account_mutation(request.user.pk, user_id)
    if not target.telegram_chat_id:
        return Response(UserAdminSerializer(target).data)
    if not (target.has_usable_password() or target.google_id):
        return Response({"detail": "The account needs another sign-in method before removing Telegram."}, status=409)
    TelegramAuthToken.objects.filter(user=target, consumed_at__isnull=True).update(consumed_at=timezone.now())
    target.telegram_link_challenges.all().delete()
    target.telegram_chat_id = None
    target.telegram_username = None
    target.telegram_identity_verified_at = None
    revoke_account_sessions(target)
    target.save(update_fields=["telegram_chat_id", "telegram_username", "telegram_identity_verified_at", "session_version"])
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=target.pk, action="account.telegram_disconnected", reason=reason.strip(),
    )
    return Response(UserAdminSerializer(target).data)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@transaction.atomic
def user_role_view(request, user_id: int):
    new_role = str(request.data.get("role", "")).strip()
    if new_role not in {c[0] for c in User.Role.choices}:
        return Response({"detail": "Invalid role."}, status=400)
    actor, target = lock_account_mutation(request.user.pk, user_id, new_role=new_role)
    if target.role == new_role:
        return Response(UserAdminSerializer(target).data)
    previous = target.role
    target.role = new_role
    revoke_account_sessions(target)
    target.save(update_fields=["role", "session_version"])
    record_account_change(actor, target, "account.role_changed", previous=previous, role=new_role)
    return Response(UserAdminSerializer(target).data)


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@transaction.atomic
def user_block_view(request, user_id: int):
    actor, target = lock_account_mutation(request.user.pk, user_id)
    active = request.data.get("active", not target.is_active)
    if not isinstance(active, bool):
        return Response({"detail": "Active must be true or false."}, status=400)
    if active and target.anonymized_at:
        return Response({"detail": "An anonymized account cannot be restored."}, status=409)
    if active == target.is_active:
        return Response(UserAdminSerializer(target).data)
    target.is_active = active
    if not active:
        revoke_account_sessions(target)
    target.save(update_fields=["is_active", "session_version"])
    record_account_change(actor, target, "account.reactivated" if active else "account.blocked")
    return Response(UserAdminSerializer(target).data)

@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@transaction.atomic
def user_grant_subscription_view(request, user_id: int):
    """
    POST /api/v1/panel/users/<user_id>/grant-subscription/
    Admin har qanday o'quvchi yoki o'qituvchiga bepul PRO / Premium obuna taqdim etishi mumkin.
    Payload:
      {
        "plan_type": "pro" | "premium" | "starter",
        "days": 30 | 90 | 180 | 365,
        "reason": "Admin direct grant"
      }
    """
    target = get_object_or_404(User.objects.select_for_update(), id=user_id)
    plan_type = str(request.data.get("plan_type", "pro")).lower().strip()
    no_expiry = request.data.get("no_expiry") is True and request.user.is_superuser
    expires_at_raw = request.data.get("expires_at")
    custom_expires_at = None
    if expires_at_raw:
        from django.utils.dateparse import parse_date, parse_datetime

        parsed_dt = parse_datetime(str(expires_at_raw))
        if parsed_dt is None:
            parsed_d = parse_date(str(expires_at_raw))
            if parsed_d is not None:
                parsed_dt = timezone.make_aware(timezone.datetime(parsed_d.year, parsed_d.month, parsed_d.day, 23, 59, 59))
        if parsed_dt is None:
            return Response({"detail": "Invalid expires_at date/datetime."}, status=400)
        if timezone.is_naive(parsed_dt):
            parsed_dt = timezone.make_aware(parsed_dt)
        custom_expires_at = parsed_dt
        delta_days = max(1, (parsed_dt - timezone.now()).days + 1)
        days = min(3650, delta_days)
    elif no_expiry:
        days = 3650
    else:
        raw_days = request.data.get("days", 30)
        if isinstance(raw_days, bool):
            return Response({"detail": "Duration must be between 1 and 3650 days."}, status=400)
        try:
            days = int(raw_days)
        except (TypeError, ValueError):
            return Response({"detail": "Duration must be between 1 and 3650 days."}, status=400)
        if not 1 <= days <= 3650:
            return Response({"detail": "Duration must be between 1 and 3650 days."}, status=400)

    reason = str(request.data.get("reason", "Admin direct grant")).strip()
    if not 1 <= len(reason) <= 500:
        return Response({"detail": "Enter an administrative reason, up to 500 characters."}, status=400)
    request_id = request.data.get("request_id")
    if request_id is not None:
        from uuid import UUID

        try:
            request_id = str(UUID(request_id))
        except (AttributeError, TypeError, ValueError):
            return Response({"detail": "Invalid request identifier."}, status=400)
        prior = AdministrativeAuditEvent.objects.filter(
            actor_id=request.user.pk, subject_id=target.pk, action="account.subscription_granted",
            details__request_id=request_id,
        ).first()
        if prior is not None:
            if prior.details["plan"] != plan_type or prior.details["days"] != days or prior.reason != reason:
                return Response({"detail": "This request identifier was used with different information."}, status=409)
            return Response({"status": "success", "message": "This subscription grant was already recorded.", "user": UserAdminSerializer(target).data})

    from apps.payments.subscriptions import grant_subscription

    plan = SubscriptionPlan.objects.filter(plan_type=plan_type, is_active=True).first()
    if not plan:
        return Response({"detail": f"'{plan_type}' obuna rejasi topilmadi."}, status=400)

    sub = grant_subscription(
        user=target,
        plan=plan,
        days=days,
        kind="admin",
        source=UserSubscription.Source.ADMIN,
        payment_method="admin_grant",
        grant_source="admin_panel",
        actor=request.user,
        reason=reason,
    )
    if no_expiry:
        sub.expires_at = None
        sub.save(update_fields=["expires_at"])
    elif custom_expires_at is not None:
        sub.expires_at = custom_expires_at
        sub.save(update_fields=["expires_at"])

    if hasattr(target, "profile") and target.profile:
        target.profile.plan = sub.plan.plan_type
        target.profile.save(update_fields=["plan"])
    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk, subject_id=target.pk, action="account.subscription_granted", reason=reason,
        details={"plan": plan_type, "days": days, "request_id": request_id},
    )

    display_name = target.get_full_name() or target.email or f"Foydalanuvchi #{target.id}"
    return Response(
        {
            "status": "success",
            "message": f"{display_name} ga {days} kunlik {plan.name or plan_type.upper()} obunasi muvaffaqiyatli berildi.",
            "user_id": target.id,
            "plan_type": sub.plan.plan_type,
            "plan_name": sub.plan.name,
            "days": days,
            "expires_at": sub.expires_at.strftime("%Y-%m-%d %H:%M") if sub.expires_at else None,
            "no_expiry": sub.expires_at is None,
            "is_active": sub.is_active,
            "user": UserAdminSerializer(target).data,
        }
    )


@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
@transaction.atomic
def user_subscription_view(request, user_id: int):
    from apps.payments.subscriptions import revoke_subscription

    users = User.objects.select_for_update() if request.method == "POST" else User.objects.all()
    target = get_object_or_404(users, pk=user_id)
    if request.method == "POST":
        reason = request.data.get("reason")
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 500:
            return Response({"detail": "Enter an administrative reason, up to 500 characters."}, status=400)
        revoke_subscription(target, actor=request.user, reason=reason.strip())
        return Response(UserAdminSerializer(target).data)
    history = EntitlementAuditLog.objects.filter(student=target, action__in=(
        EntitlementAuditLog.Action.ACTIVATE_SUBSCRIPTION,
        EntitlementAuditLog.Action.REVOKE_SUBSCRIPTION,
        EntitlementAuditLog.Action.EXPIRE_SUBSCRIPTION,
    )).order_by("-created_at", "-pk")
    payments = PaymentHistory.objects.filter(user=target, status__in=(
        PaymentHistory.PaymentStatus.COMPLETED, PaymentHistory.PaymentStatus.REFUNDED,
    )).select_related("plan").order_by("-created_at", "-pk")
    return Response({"history": list(history.values("action", "created_at", "details")[:40]),
                     "verified_payments": PaymentHistorySerializer(payments[:40], many=True).data})


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def admin_teacher_create_view(request):
    """POST /api/v1/panel/teachers/create/ or /api/v1/admin/teachers/create/

    Administrator tomonidan yangi o'qituvchi akkauntini xavfsiz yaratish.
    Ochiq ro'yxatdan o'tishda o'qituvchi roli tanlash taqiqlangan; o'qituvchilar
    faqat admin tomonidan shu endpoint orqali yaratiladi.
    """
    data = request.data or {}
    email = str(data.get("email") or "").strip().lower()
    password = str(data.get("password") or "").strip()
    first_name = str(data.get("first_name") or "").strip()
    last_name = str(data.get("last_name") or "").strip()
    phone = str(data.get("phone") or "").strip()
    can_create_test = bool(data.get("can_create_test", True))
    can_create_essay_topic = bool(data.get("can_create_essay_topic", True))

    if not email:
        return Response({"error": "Email kiritilishi shart."}, status=400)
    if not password or len(password) < 8:
        return Response(
            {"error": "Parol kamida 8 ta belgidan iborat bo'lishi kerak."}, status=400
        )

    if User.objects.filter(email__iexact=email).exists():
        return Response(
            {"error": "Bu email bilan foydalanuvchi allaqachon mavjud."}, status=400
        )

    teacher = User.objects.create_user(
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        role=User.Role.TEACHER,
        can_create_test=can_create_test,
        can_create_essay_topic=can_create_essay_topic,
        is_active=True,
    )

    if phone:
        profile, _ = Profile.objects.get_or_create(user=teacher)
        profile.phone = phone
        profile.save(update_fields=["phone"])

    branch_id = data.get("branch_id")
    if branch_id is not None and not isinstance(branch_id, bool):
        branch_obj = CenterBranch.objects.filter(pk=int(branch_id)).first() if str(branch_id).isdigit() else None
        if branch_obj is not None:
            teacher.branch = branch_obj
            if branch_obj.center_id:
                teacher.learning_center_id = branch_obj.center_id
            teacher.save(update_fields=["branch", "learning_center"])

    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk,
        subject_id=teacher.pk,
        action="account.created",
        reason=str(data.get("reason") or "Teacher created by admin")[:500],
        details={"role": teacher.role},
    )

    return Response(
        {
            "id": teacher.id,
            "email": teacher.email,
            "first_name": teacher.first_name,
            "last_name": teacher.last_name,
            "role": teacher.role,
            "branch_id": teacher.branch_id,
            "can_create_test": teacher.can_create_test,
            "can_create_essay_topic": teacher.can_create_essay_topic,
            "message": "O'qituvchi muvaffaqiyatli yaratildi.",
        },
        status=201,
    )


# ---------------------------------------------------------------------------
# Panel: Groups & Teacher Assignment
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([IsPanelAdmin])
def panel_groups_view(request):
    """GET /api/v1/panel/groups/ — List groups for admin.
    POST /api/v1/panel/groups/ — Create group with teacher & auto invite_code.
    """
    from apps.courses.models import StudentGroup
    import secrets

    if request.method == "POST":
        data = request.data or {}
        name = str(data.get("name") or "").strip()
        if not name:
            return Response({"error": "Guruh nomi kiritilishi shart."}, status=400)

        subject = str(data.get("subject") or "uzbek").strip().lower()
        if subject not in ("uzbek", "english", "biology", "chemistry", "law"):
            subject = "uzbek"

        teacher_id = data.get("teacher_id")
        if not teacher_id:
            return Response({"error": "Ustoz tanlanishi shart."}, status=400)

        teacher = get_object_or_404(User, id=teacher_id)
        monthly_fee_raw = data.get("monthly_fee", 400000)
        try:
            monthly_fee = max(0, int(monthly_fee_raw))
        except (ValueError, TypeError):
            monthly_fee = 400000

        invite_code = f"GR-{secrets.token_hex(3).upper()}"
        while StudentGroup.objects.filter(invite_code=invite_code).exists():
            invite_code = f"GR-{secrets.token_hex(3).upper()}"

        group = StudentGroup.objects.create(
            name=name,
            subject=subject,
            teacher=teacher,
            invite_code=invite_code,
            monthly_fee=monthly_fee,
        )

        return Response(
            {
                "id": group.id,
                "name": group.name,
                "subject": group.subject,
                "subject_display": group.get_subject_display(),
                "teacher_id": teacher.id,
                "teacher_name": teacher.get_full_name() or teacher.email,
                "teacher_email": teacher.email,
                "student_count": 0,
                "invite_code": group.invite_code,
                "monthly_fee": group.monthly_fee,
                "created_at": group.created_at,
                "message": f"'{group.name}' guruhi muvaffaqiyatli ochildi! Taklif kodi: #{group.invite_code}",
            },
            status=201,
        )

    # GET — exclude archived groups by default unless include_archived=1
    include_archived = request.GET.get("include_archived") == "1"
    groups_qs = (
        StudentGroup.objects.select_related("teacher", "branch")
        .prefetch_related("students")
        .order_by("-created_at")
    )
    if not include_archived:
        groups_qs = groups_qs.filter(status=StudentGroup.Status.ACTIVE)
    results = []
    for g in groups_qs:
        results.append(
            {
                "id": g.id,
                "name": g.name,
                "subject": g.subject,
                "subject_display": g.get_subject_display(),
                "status": g.status,
                "is_active": g.is_active,
                "teacher_id": g.teacher_id,
                "teacher_name": g.teacher.get_full_name() or g.teacher.email,
                "teacher_email": g.teacher.email,
                "branch_id": g.branch_id,
                "branch_name": g.branch.name if g.branch else None,
                "student_count": g.students.count(),
                "invite_code": g.invite_code or f"GR-{g.id:03d}",
                "monthly_fee": getattr(g, "monthly_fee", 400000),
                "created_at": g.created_at,
            }
        )
    return Response({"results": results})


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def panel_teachers_view(request):
    """GET /api/v1/panel/teachers/ — List active teachers for group assignment."""
    teachers = User.objects.filter(
        Q(role="teacher") | Q(role="admin") | Q(is_superuser=True),
        is_active=True,
    ).order_by("first_name", "last_name", "email")
    return Response(
        {
            "results": [
                {
                    "id": u.id,
                    "full_name": u.get_full_name() or u.email,
                    "email": u.email,
                    "role": u.role,
                }
                for u in teachers
            ]
        }
    )


# ---------------------------------------------------------------------------
# Panel: Attendance Monitoring & Excel Export
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def panel_attendance_overview_view(request):
    """GET /api/v1/panel/attendance/ — Live attendance stats across all groups."""
    from apps.attendance.models import AttendanceRecord, AttendanceSession
    from apps.courses.models import StudentGroup

    groups = (
        StudentGroup.objects.filter(status=StudentGroup.Status.ACTIVE)
        .select_related("teacher")
        .prefetch_related("students")
        .order_by("-created_at")
    )
    results = []
    for g in groups:
        sessions = (
            AttendanceSession.objects.filter(group=g)
            .prefetch_related("records")
            .order_by("-lesson_date", "-id")
        )
        total_sessions = sessions.count()
        rec_agg = AttendanceRecord.objects.filter(session__group=g).aggregate(
            present=Count("id", filter=Q(status="present")),
            late=Count("id", filter=Q(status="late")),
            absent=Count("id", filter=Q(status="absent")),
        )
        present = rec_agg["present"] or 0
        late = rec_agg["late"] or 0
        absent = rec_agg["absent"] or 0
        total_records = present + late + absent
        rate = (
            round((present + late * 0.5) / max(total_records, 1) * 100, 1)
            if total_records > 0
            else 100.0
        )

        recent_sessions = []
        for s in sessions[:3]:
            s_records = list(s.records.all())
            recent_sessions.append(
                {
                    "id": s.id,
                    "lesson_date": s.lesson_date.strftime("%d.%m.%Y"),
                    "status": s.status,
                    "present": sum(1 for r in s_records if r.status == "present"),
                    "late": sum(1 for r in s_records if r.status == "late"),
                    "absent": sum(1 for r in s_records if r.status == "absent"),
                }
            )

        results.append(
            {
                "group_id": g.id,
                "group_name": g.name,
                "subject": g.subject,
                "subject_display": g.get_subject_display(),
                "teacher_name": g.teacher.get_full_name() or g.teacher.email,
                "student_count": g.students.count(),
                "total_sessions": total_sessions,
                "present_count": present,
                "late_count": late,
                "absent_count": absent,
                "attendance_rate": rate,
                "recent_sessions": recent_sessions,
            }
        )
    return Response({"results": results})


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def panel_attendance_export_view(request):
    """GET /api/v1/panel/attendance/export/ — Export monthly attendance report to Excel."""
    import io
    from django.http import HttpResponse
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    from apps.core.spreadsheet import safe_row
    from apps.attendance.models import AttendanceRecord, AttendanceSession
    from apps.courses.models import StudentGroup

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Davomat Hisoboti"

    ws.merge_cells("A1:J1")
    today_str = timezone.localdate().strftime("%d.%m.%Y")
    ws["A1"] = f"GRAND EDUCATION — BARCHA GURUHLAR DAVOMAT HISOBOTI ({today_str})"
    ws["A1"].font = Font(name="Arial", size=13, bold=True, color="FFFFFF")
    ws["A1"].fill = PatternFill(
        start_color="0F172A", end_color="0F172A", fill_type="solid"
    )
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 36

    headers = [
        "№",
        "Guruh nomi",
        "Fan",
        "Ustoz",
        "O'quvchilar soni",
        "Darslar soni",
        "Kelganlar",
        "Kech qolganlar",
        "Kelmaganlar",
        "Davomat ko'rsatkichi",
    ]
    ws.append(headers)
    ws.row_dimensions[2].height = 24
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=2, column=col_idx)
        cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill(
            start_color="1E293B", end_color="1E293B", fill_type="solid"
        )
        cell.alignment = Alignment(horizontal="center", vertical="center")

    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    groups = (
        StudentGroup.objects.filter(status=StudentGroup.Status.ACTIVE)
        .select_related("teacher")
        .prefetch_related("students")
        .order_by("name")
    )
    for idx, g in enumerate(groups, 1):
        sessions = AttendanceSession.objects.filter(group=g)
        tot_s = sessions.count()
        rec_agg = AttendanceRecord.objects.filter(session__group=g).aggregate(
            p_cnt=Count("id", filter=Q(status="present")),
            l_cnt=Count("id", filter=Q(status="late")),
            a_cnt=Count("id", filter=Q(status="absent")),
        )
        p_cnt = rec_agg["p_cnt"] or 0
        l_cnt = rec_agg["l_cnt"] or 0
        a_cnt = rec_agg["a_cnt"] or 0
        tot_r = p_cnt + l_cnt + a_cnt
        pct = (
            round((p_cnt + l_cnt * 0.5) / max(tot_r, 1) * 100, 1)
            if tot_r > 0
            else 100.0
        )

        row = [
            idx,
            g.name,
            "Ingliz tili (IELTS)" if g.subject == "english" else "Ona tili va adabiyot",
            g.teacher.get_full_name() or g.teacher.email,
            g.students.count(),
            tot_s,
            p_cnt,
            l_cnt,
            a_cnt,
            f"{pct}%",
        ]
        ws.append(safe_row(row))
        curr_row = ws.max_row
        ws.row_dimensions[curr_row].height = 20
        for c_idx in range(1, 11):
            c = ws.cell(row=curr_row, column=c_idx)
            c.border = thin_border
            c.alignment = Alignment(
                horizontal="left" if c_idx in (2, 4) else "center",
                vertical="center",
            )

    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    response = HttpResponse(
        buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    filename = f"grandec_davomat_{timezone.localdate().strftime('%Y_%m_%d')}.xlsx"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@transaction.atomic
def allocate_teacher_quota_view(request, teacher_id):
    """
    Superadmin ustoz hisobiga PRO yoki PREMIUM litsenziyalar kvotasini yuklaydi.
    POST /api/v1/panel/teachers/<id>/allocate-quota/
    """
    from apps.accounts.models import TeacherProfile
    from uuid import UUID

    teacher = get_object_or_404(User.objects.select_for_update(), id=teacher_id, role=User.Role.TEACHER, is_active=True)
    quota_type = str(request.data.get("quota_type", "pro")).lower()
    reason = request.data.get("reason", "Platform license allocation")
    keys = ("amount", "pro_quota", "premium_quota")
    try:
        amount, pro_quota, premium_quota = (int(request.data.get(key, 0)) for key in keys)
        request_id = request.data.get("request_id")
        request_id = str(UUID(request_id)) if request_id is not None else None
    except (AttributeError, TypeError, ValueError):
        return Response({"detail": "Enter a whole-number quota and a valid request identifier."}, status=400)
    if quota_type not in {"pro", "premium"} or any(not 0 <= value <= 100000 for value in (amount, pro_quota, premium_quota)):
        return Response({"detail": "Choose a supported plan and a quota from 0 to 100,000."}, status=400)
    if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 500:
        return Response({"detail": "Enter an administrative reason, up to 500 characters."}, status=400)
    pro_quota += amount if quota_type == "pro" else 0
    premium_quota += amount if quota_type == "premium" else 0
    if not pro_quota and not premium_quota:
        return Response({"detail": "Allocate at least one license."}, status=400)

    profile, _ = TeacherProfile.objects.select_for_update().get_or_create(teacher=teacher)
    change = {"request_id": request_id, "pro_quota": pro_quota, "premium_quota": premium_quota}
    prior = AdministrativeAuditEvent.objects.filter(
        actor_id=request.user.pk, subject_id=teacher.pk, action="account.teacher_quota_allocated",
        details__request_id=request_id,
    ).first() if request_id is not None else None
    if prior is not None and (prior.details != change or prior.reason != reason.strip()):
        return Response({"detail": "This request identifier was used with different information."}, status=409)
    if prior is None:
        profile.pro_quota_balance += pro_quota
        profile.premium_quota_balance += premium_quota
        profile.save(update_fields=["pro_quota_balance", "premium_quota_balance"])
        AdministrativeAuditEvent.objects.create(
            actor_id=request.user.pk, subject_id=teacher.pk, action="account.teacher_quota_allocated",
            reason=reason.strip(), details=change,
        )
    return Response(
        {
            "status": "success",
            "message": f"Ustoz {teacher.get_full_name()} hisobiga kvota muvaffaqiyatli biriktirildi.",
            "teacher_id": teacher.id,
            "teacher_name": teacher.get_full_name(),
            "pro_quota_balance": profile.pro_quota_balance,
            "premium_quota_balance": profile.premium_quota_balance,
        }
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def activate_student_quota_view(request, group_id=None, student_id=None):
    """
    Ustoz o'z guruhidagi o'quvchiga kvotadan 30 kunlik PRO yoki PREMIUM obuna biriktiradi.
    POST /api/v1/courses/groups/<group_id>/students/<student_id>/activate-quota/
    """
    from apps.courses.models import StudentGroup
    from apps.payments.models import (
        SubscriptionPlan,
        UserSubscription,
        TeacherSponsorship,
    )
    from apps.accounts.models import TeacherProfile
    from uuid import UUID

    g_id = group_id or request.data.get("group_id")
    s_id = student_id or request.data.get("student_id")
    plan_type = str(request.data.get("plan_type", "pro")).lower()
    if plan_type not in {"pro", "premium"}:
        return Response({"detail": "Choose PRO or Premium."}, status=400)
    request_id = request.data.get("request_id")
    if request_id is not None:
        try:
            request_id = str(UUID(request_id))
        except (AttributeError, TypeError, ValueError):
            return Response({"detail": "Invalid request identifier."}, status=400)

    group = get_object_or_404(StudentGroup, id=g_id)
    student = get_object_or_404(User, id=s_id)

    # Ruxsat tekshiruvi: faqat guruh egasi (ustoz) yoki admin
    if (
        group.teacher != request.user
        and not is_platform_admin(request.user)
    ):
        return Response(
            {"error": "Faqat guruh ustozi talabaga kvota biriktira oladi."}, status=403
        )
    if not group.students.filter(id=student.id).exists():
        return Response({"error": "Bu o'quvchi guruhda emas."}, status=400)

    from django.db import transaction

    now = timezone.now()
    expires_at = now + timezone.timedelta(days=30)

    with transaction.atomic():
        # Race-condition oldini olish: select_for_update() bilan qulflash
        teacher_prof, _ = TeacherProfile.objects.select_for_update().get_or_create(
            teacher=group.teacher
        )

        if request_id:
            existing = AdministrativeAuditEvent.objects.filter(
                subject_id=student.pk, action="account.teacher_quota_granted",
                details__request_id=request_id, details__teacher_id=group.teacher_id,
            ).first()
            if existing:
                if existing.details["plan"] != plan_type or existing.details["group_id"] != group.pk:
                    return Response({"detail": "This request identifier was used with different information."}, status=409)
                return Response({"status": "success", "message": "This license grant was already recorded.",
                                 "expires_at": existing.details["expires_at"]})

        if plan_type == "premium":
            if teacher_prof.premium_quota_balance <= 0:
                return Response(
                    {
                        "error": "Sizda PREMIUM kvota qolmagan. Iltimos, administratorga murojaat qiling."
                    },
                    status=400,
                )
            teacher_prof.premium_quota_balance -= 1
        else:
            plan_type = "pro"
            if teacher_prof.pro_quota_balance <= 0:
                return Response(
                    {
                        "error": "Sizda PRO kvota qolmagan. Iltimos, administratorga murojaat qiling."
                    },
                    status=400,
                )
            teacher_prof.pro_quota_balance -= 1

        plan_obj = SubscriptionPlan.objects.filter(plan_type=plan_type, is_active=True).first()
        if plan_obj is None:
            return Response({"error": "The requested plan is unavailable."}, status=400)
        teacher_prof.save(update_fields=["pro_quota_balance", "premium_quota_balance"])

        # UserSubscription aktivlashtirish
        from apps.payments.subscriptions import grant_subscription

        sub = grant_subscription(
            user=student,
            plan=plan_obj,
            days=30,
            kind="teacher_quota",
            source=UserSubscription.Source.TEACHER_SPONSORED,
            payment_method="teacher_quota",
            grant_source=f"teacher_quota:group:{group.id}",
            actor=request.user,
            reason=f"Ustoz kvotasi ({plan_type}) — guruh #{group.id}",
        )
        expires_at = sub.expires_at

        # Profil tarifini yangilash
        if hasattr(student, "profile"):
            student.profile.plan = sub.plan.plan_type
            student.profile.save(update_fields=["plan"])

        # Ustoz homiyligi
        TeacherSponsorship.objects.update_or_create(
            student=student,
            group=group,
            defaults={
                "is_active": True,
                "approved_by": group.teacher,
                "expires_at": expires_at,
            },
        )
        AdministrativeAuditEvent.objects.create(
            actor_id=request.user.pk, subject_id=student.pk, action="account.teacher_quota_granted",
            details={"request_id": request_id, "plan": plan_type, "group_id": group.pk,
                     "teacher_id": group.teacher_id, "expires_at": expires_at.isoformat()},
        )

    return Response(
        {
            "status": "success",
            "message": f"{student.get_full_name()} uchun 30 kunlik {plan_type.upper()} obuna muvaffaqiyatli faollashtirildi.",
            "student_id": student.id,
            "plan": plan_type,
            "expires_at": expires_at.strftime("%Y-%m-%d"),
            "pro_quota_balance": teacher_prof.pro_quota_balance,
            "premium_quota_balance": teacher_prof.premium_quota_balance,
        }
    )


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def panel_ai_metrics_view(request):
    """GET /api/v1/panel/ai-metrics/ — Admin AI Cost Control & circuit breaker telemetry."""
    from apps.core.ai_gateway import get_ai_gateway_health

    return Response(get_ai_gateway_health())


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def panel_analytics_reconcile_view(request):
    """POST /api/v1/panel/analytics/reconcile/ — Superadmin idempotent academic reconciliation."""
    if not request.user.is_superuser:
        return Response({"detail": "Platform superuser required.", "code": "superuser_required"}, status=403)
    data = request.data if isinstance(request.data, dict) else {}
    reason = str(data.get("reason") or "Superadmin manual analytics reconciliation").strip()
    if len(reason) < 8:
        return Response({"detail": "Enter a concise reason (8+ chars)."}, status=400)
    from apps.tests.models import Test
    from apps.tests.reconciliation import reconcile_academic_change

    test_ids = data.get("test_ids")
    attempt_ids = data.get("attempt_ids")
    student_ids = data.get("student_ids")
    group_ids = data.get("group_ids")
    if test_ids is None and attempt_ids is None and student_ids is None and group_ids is None:
        test_ids = list(Test.objects.values_list("pk", flat=True)[:500])

    with transaction.atomic():
        counts = reconcile_academic_change(
            attempt_ids=attempt_ids,
            test_ids=test_ids,
            student_ids=student_ids,
            group_ids=group_ids,
            actor=request.user,
            reason=reason,
        )
        AdministrativeAuditEvent.objects.create(
            actor_id=request.user.pk,
            subject_id=0,
            action="analytics.reconciled",
            reason=reason[:500],
            details=counts,
        )
    return Response({"reconciled": True, **counts})


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
@throttle_classes([PermanentDeletionThrottle])
def user_retire_service_account_view(request, user_id: int):
    """POST /api/v1/panel/users/<id>/retire-service-account/ — Superuser Arena/service identity rotation."""
    from apps.accounts.services.admin_accounts import retire_or_replace_service_account

    if not request.user.is_superuser:
        return Response({"detail": "Platform superuser required.", "code": "superuser_required"}, status=403)
    reason, password = _deletion_credentials(request, f"RETIRE SERVICE {user_id}")
    with transaction.atomic():
        actor = User.objects.select_for_update().filter(pk=request.user.pk, is_superuser=True, is_active=True).first()
        if actor is None or not actor.check_password(password):
            return Response({"detail": "Joriy parol bilan tasdiqlash talab qilinadi."}, status=403)
        target = get_object_or_404(User.objects.select_for_update(), pk=user_id)
        outcome = retire_or_replace_service_account(
            target,
            actor,
            reason=reason,
            replacement_email=request.data.get("replacement_email"),
        )
    return Response(outcome)


# ---------------------------------------------------------------------------
# Panel: AI Config & Test Connection
# ---------------------------------------------------------------------------


@api_view(["GET", "PATCH"])
@permission_classes([IsPanelAdmin])
def panel_ai_config_view(request):
    """
    GET /api/v1/panel/ai-config/ — Admin-editable AI configuration.
    PATCH /api/v1/panel/ai-config/ — Update AI config (model slugs, timeout, limit).

    DB values override .env. Read env fallback when DB field is empty.
    """
    config = AIConfig.get_solo()
    key_configured = bool(str(getattr(settings, "OPENROUTER_API_KEY", "") or "").strip())

    if request.method == "GET":
        return Response(
            {
                "id": config.id,
                "key_configured": key_configured,
                "ai_text_primary": config.ai_text_primary,
                "ai_essay_primary": config.ai_essay_primary,
                "ai_vision_ocr": config.ai_vision_ocr,
                "ai_fallback_models": config.ai_fallback_models,
                "ai_timeout_seconds": config.ai_timeout_seconds,
                "ai_daily_limit": config.ai_daily_limit,
                "text_primary_effective": config.text_primary,
                "essay_primary_effective": config.essay_primary,
                "vision_ocr_effective": config.vision_ocr,
                "fallback_models_effective": config.fallback_models,
                "timeout_seconds_effective": config.timeout_seconds,
                "daily_limit_effective": config.daily_limit,
                "updated_at": config.updated_at,
            }
        )

    # PATCH
    data = request.data if isinstance(request.data, dict) else {}
    updatable = (
        "ai_text_primary",
        "ai_essay_primary",
        "ai_vision_ocr",
        "ai_fallback_models",
        "ai_timeout_seconds",
        "ai_daily_limit",
    )
    changed = {}
    for field in updatable:
        if field in data:
            value = data[field]
            if field == "ai_fallback_models":
                if not isinstance(value, list):
                    return Response(
                        {"detail": "ai_fallback_models must be a list of model slugs."},
                        status=400,
                    )
                value = [str(m).strip() for m in value if str(m).strip()]
            elif field in ("ai_timeout_seconds", "ai_daily_limit"):
                try:
                    value = int(value)
                    if value < 0:
                        raise ValueError
                except (TypeError, ValueError):
                    return Response(
                        {"detail": f"{field} must be a non-negative integer."},
                        status=400,
                    )
            setattr(config, field, value)
            changed[field] = value

    if not changed:
        return Response({"detail": "No updatable fields provided."}, status=400)

    config.updated_by = request.user
    config.save(update_fields=list(changed.keys()) + ["updated_by"])

    AdministrativeAuditEvent.objects.create(
        actor_id=request.user.pk,
        subject_id=0,
        action="ai_config.updated",
        reason="Admin updated AI router configuration",
        details=changed,
    )

    return Response(
        {
            "detail": "AI konfiguratsiyasi yangilandi.",
            "key_configured": key_configured,
            "changed": changed,
            "text_primary_effective": config.text_primary,
            "essay_primary_effective": config.essay_primary,
            "vision_ocr_effective": config.vision_ocr,
            "fallback_models_effective": config.fallback_models,
            "timeout_seconds_effective": config.timeout_seconds,
        }
    )


_AI_DIAG_MESSAGES: dict[str, str] = {
    "MISSING_API_KEY": "OPENROUTER_API_KEY sozlanmagan (.env.prod faylida kalit yo'q).",
    "INVALID_API_KEY": "OpenRouter API kaliti noto'g'ri yoki bekor qilingan (HTTP 401).",
    "INSUFFICIENT_CREDITS": "OpenRouter hisobida balans/kredit yetarli emas (HTTP 402).",
    "RATE_LIMITED": "OpenRouter so'rov limiti to'ldi (HTTP 429). Zaxira modelni tekshiring yoki biroz kuting.",
    "MODEL_TIMEOUT": "AI modeli belgilangan vaqtda (12s) javob bermadi.",
    "NO_MODEL": "Birorta ham AI modeli tanlanmagan.",
    "UPSTREAM_ERROR": "OpenRouter provayderi xatolik qaytardi.",
}


@api_view(["POST"])
@permission_classes([IsPanelAdmin])
def panel_ai_test_connection_view(request):
    """
    POST /api/v1/panel/ai-config/test-connection/ — Fast, bounded, zero-PII diagnostic
    probe of the configured OpenRouter model (max_tokens=16, 12s timeout).

    Always returns structured HTTP 200 JSON so admin UI renders exact diagnostic codes
    instead of generic HTTP 502/504 gateway banners. Never leaks API keys.
    """
    config = AIConfig.get_solo()
    data = request.data if isinstance(request.data, dict) else {}
    task_type = str(data.get("task_type", "text_generation")).strip()
    if task_type not in dict(AICallLog.TaskType.choices):
        task_type = "text_generation"

    key_configured = bool(str(getattr(settings, "OPENROUTER_API_KEY", "") or "").strip())
    if task_type == "essay_grading":
        primary_model = config.essay_primary
    elif task_type == "vision_ocr":
        primary_model = config.vision_ocr
    else:
        primary_model = config.text_primary
    fallback_models = list(config.fallback_models or [])

    router = AIRouterService(task_type=task_type, config=config, timeout_override=12.0)
    try:
        result = router.chat(
            messages=[
                {"role": "user", "content": "Reply with OK"},
            ],
            max_tokens=16,
            temperature=0,
            use_cache_control=False,
        )
    except Exception as exc:
        safe_err = AIRouterService._sanitize_error_text(str(exc))
        router._log_call(
            task_type=task_type,
            model_used=primary_model,
            fallback_used=False,
            fallback_model="",
            latency_ms=0,
            status_code=None,
            error_code="UPSTREAM_ERROR",
            prompt_tokens=0,
            completion_tokens=0,
        )
        return Response(
            {
                "ok": False,
                "key_configured": key_configured,
                "model": primary_model,
                "model_used": primary_model,
                "fallback_models": fallback_models,
                "fallback_used": False,
                "provider_status_code": None,
                "status_code": None,
                "latency_ms": 0,
                "error_code": "UPSTREAM_ERROR",
                "message": _AI_DIAG_MESSAGES["UPSTREAM_ERROR"],
                "detail": safe_err or _AI_DIAG_MESSAGES["UPSTREAM_ERROR"],
            },
            status=200,
        )
    finally:
        router.close()

    if result.success:
        ok_msg = "Ulanish muvaffaqiyatli."
        return Response(
            {
                "ok": True,
                "key_configured": key_configured,
                "model": primary_model or result.model_used,
                "model_used": result.model_used,
                "fallback_models": fallback_models,
                "fallback_used": result.fallback_used,
                "provider_status_code": result.status_code or 200,
                "status_code": result.status_code or 200,
                "latency_ms": result.latency_ms,
                "prompt_tokens": result.prompt_tokens,
                "completion_tokens": result.completion_tokens,
                "error_code": "",
                "message": ok_msg,
                "detail": ok_msg,
            },
            status=200,
        )

    err_code = result.diagnostic_code or result.error_code or "UPSTREAM_ERROR"
    if err_code == "NO_MODEL" and not key_configured:
        err_code = "MISSING_API_KEY"
    diag_msg = _AI_DIAG_MESSAGES.get(err_code, _AI_DIAG_MESSAGES["UPSTREAM_ERROR"])
    return Response(
        {
            "ok": False,
            "key_configured": key_configured,
            "model": primary_model or result.model_used,
            "model_used": result.model_used or primary_model,
            "fallback_models": fallback_models,
            "fallback_used": result.fallback_used,
            "provider_status_code": result.status_code,
            "status_code": result.status_code,
            "latency_ms": result.latency_ms,
            "error_code": err_code,
            "attempt_count": result.attempt_count,
            "message": diag_msg,
            "detail": diag_msg,
        },
        status=200,
    )


@api_view(["GET"])
@permission_classes([IsPanelAdmin])
def panel_ai_call_logs_view(request):
    """
    GET /api/v1/panel/ai-call-logs/ — Recent AI call audit logs (zero PII).
    Query params: limit (default 50), task_type, status.
    """
    try:
        limit = min(200, max(1, int(request.GET.get("limit", 50))))
    except (TypeError, ValueError):
        limit = 50

    qs = AICallLog.objects.all()
    task_type = request.GET.get("task_type")
    if task_type:
        qs = qs.filter(task_type=task_type)
    status_param = request.GET.get("status")
    if status_param:
        qs = qs.filter(status=status_param)

    total_count = qs.count()
    logs = list(qs.order_by("-created_at")[:limit])
    return Response(
        {
            "results": [
                {
                    "id": log.id,
                    "created_at": log.created_at,
                    "task_type": log.task_type,
                    "model_used": log.model_used,
                    "fallback_used": log.fallback_used,
                    "fallback_model": log.fallback_model,
                    "latency_ms": log.latency_ms,
                    "status": log.status,
                    "error_code": log.error_code,
                    "prompt_tokens": log.prompt_tokens,
                    "completion_tokens": log.completion_tokens,
                    "total_tokens": log.total_tokens,
                }
                for log in logs
            ],
            "count": len(logs),
            "total_count": total_count,
        }
    )
