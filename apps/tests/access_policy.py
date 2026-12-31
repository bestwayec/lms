"""
Unified Test Access Policy Service (GRANDEC NEXT 6.0).

One authoritative service that resolves whether a given user may view,
start, resume, or submit a test, what entitlement tier applies, whether
commercial test quota must be charged, and the exact reason code.

Access Source Types:
- 'classroom': Active group member or individual assignment (bypasses PRO requirement, 0 commercial quota)
- 'subscription': Paid PRO or Premium subscriber
- 'public': Free public access (subject to commercial free test quota)
- 'author': The teacher who authored the test or teaches the course
- 'admin': Platform administrator / superuser

Audience Modes:
- GROUP_ONLY: Only assigned students through teacher group or individual assignment
- GROUP_AND_SUBSCRIBERS: Assigned students (free) OR paid subscribers (PRO/Premium)
- SUBSCRIBERS_ONLY: Only PRO/Premium subscribers
- PUBLIC_FREE: Open to all users
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.accounts.access import is_platform_admin


@dataclass(frozen=True)
class TestAccessDecision:
    """The structured authoritative decision for a test access request."""

    allowed: bool
    reason_code: str
    reason: str
    access_source: str
    assignment: Any | None = None
    group: Any | None = None
    is_classroom_entitlement: bool = False
    consumes_quota: bool = False
    available_attempts: int | None = None
    deadline: datetime | None = None
    is_paid_catalog: bool = False
    quota: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "access_reason": self.reason_code,
            "group_access": self.access_source == "classroom",
            "remaining_quota": (self.quota or {}).get("remaining"),
            "resume_allowed": self.reason_code == "ALLOWED_RESUME",
            "reason_code": self.reason_code,
            "reason": self.reason,
            "access_source": self.access_source,
            "assignment_id": getattr(self.assignment, "id", None),
            "group_id": getattr(self.group, "id", None),
            "group_name": getattr(self.group, "name", "") if self.group else "",
            "is_classroom_entitlement": self.is_classroom_entitlement,
            "consumes_quota": self.consumes_quota,
            "available_attempts": self.available_attempts,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "is_paid_catalog": self.is_paid_catalog,
        }


def normalize_audience_mode(test: Any) -> str:
    """Derive effective audience_mode, preserving backward compatibility with access_type."""
    access_type = getattr(test, "access_type", "")
    mode = getattr(test, "audience_mode", "")
    if getattr(test, "exam_type", "") == "national_cert" and getattr(test, "rash_package", None):
        return "GROUP_AND_SUBSCRIBERS"

    if access_type == "STUDENTS_ONLY":
        return "GROUP_ONLY"
    if access_type == "PRO_ONLY" and mode not in ("GROUP_AND_SUBSCRIBERS", "SUBSCRIBERS_ONLY"):
        if getattr(test, "assigned_group_id", None):
            return "GROUP_AND_SUBSCRIBERS"
        return "SUBSCRIBERS_ONLY"

    if mode in ("GROUP_ONLY", "GROUP_AND_SUBSCRIBERS", "SUBSCRIBERS_ONLY", "PUBLIC_FREE"):
        if mode == "GROUP_ONLY" and access_type == "PUBLIC" and not getattr(test, "created_by_id", None) and not getattr(test, "assigned_group_id", None):
            return "PUBLIC_FREE"
        return mode

    if access_type == "PUBLIC":
        return "PUBLIC_FREE"

    return "GROUP_ONLY"


def premium_test_subjects(user: Any) -> tuple[str, ...] | None:
    """An empty tuple denies paid tests. None grants access across subjects."""
    from apps.payments.entitlements import SOURCE_SPONSORED, get_effective_entitlement

    if not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
        return ()
    if is_platform_admin(user) or getattr(user, "role", "") == "teacher":
        return None

    entitlement = get_effective_entitlement(user)
    subscription = entitlement.subscription
    if subscription and subscription.plan_id and subscription.plan.plan_type != "free":
        # Subscriptions predating subject configuration retain their all-subject access.
        subjects = (subscription.entitlement_snapshot or {}).get("premium_test_subjects", [])
        return tuple(subjects) or None
    if entitlement.source == SOURCE_SPONSORED:
        return tuple(entitlement.plan.premium_test_subjects if entitlement.plan else ()) or None
    return ()


def test_access_payload(user, test) -> dict[str, Any]:
    """Purchase and continuation metadata for the detail and access APIs."""
    from apps.payments.entitlements import get_active_subscription
    from apps.payments.models import SubscriptionPlan
    from apps.tests.access_codes import TEACHER_TESTS_MONTHLY_PRICE_UZS
    from apps.tests.models import TestAttempt

    active = (
        TestAttempt.objects.filter(
            test=test, student=user, status=TestAttempt.Status.IN_PROGRESS,
            trial_part__isnull=True,
        ).first()
        if test.is_active and getattr(user, "is_authenticated", False)
        else None
    )
    resumable = bool(active and not active.is_time_expired)
    decision = resolve_test_access(user, test, action="resume" if resumable else "start")
    upgrade = decision.reason_code in ("DENIED_QUOTA_EXCEEDED", "DENIED_SUBSCRIPTION_REQUIRED")
    options = []
    if upgrade:
        plans = SubscriptionPlan.objects.filter(is_active=True, is_public=True).exclude(
            plan_type__in=[SubscriptionPlan.PlanType.FREE, SubscriptionPlan.PlanType.TEACHER_SPONSORED],
        )
        for plan in plans:
            if plan.premium_test_subjects and test.subject not in plan.premium_test_subjects:
                continue
            if plan.price_monthly > 0:
                options.append({
                    "id": plan.pk,
                    "code": plan.plan_type,
                    "name": plan.name,
                    "price_uzs": plan.price_uzs,
                })
    subscription = get_active_subscription(user)
    expires_at = subscription.expires_at if subscription else None
    return {
        **decision.to_dict(),
        "has_access": decision.allowed,
        "subscription_price_uzs": TEACHER_TESTS_MONTHLY_PRICE_UZS,
        "can_redeem_teacher_code": True,
        "resume_allowed": resumable,
        "required_plan": "paid" if upgrade else None,
        "subscription_expiry": expires_at.isoformat() if expires_at else None,
        "available_purchase_options": options,
    }


def resolve_test_access(
    user: Any,
    test: Any,
    assignment: Any = None,
    action: str = "start",
) -> TestAccessDecision:
    """
    Authoritative test access resolver.

    Parameters:
    - user: UserModel instance or AnonymousUser or None
    - test: Test instance
    - assignment: Optional Homework instance (if already resolved)
    - action: 'view' | 'start' | 'resume' | 'submit'
    """
    from apps.courses.models import Homework, StudentGroup
    from apps.subscriptions.services.quota import QuotaService
    from apps.tests.models import Test, TestAttempt

    # 1. Anonymous / unauthenticated checks
    if user is None or not getattr(user, "is_authenticated", False):
        mode = normalize_audience_mode(test)
        if action == "view" and mode == "PUBLIC_FREE" and getattr(test, "is_active", True) and getattr(test, "status", "") == "published":
            return TestAccessDecision(
                allowed=True,
                reason_code="ALLOWED_PUBLIC_VIEW",
                reason="Ommaviy test tavsifi ko'rish uchun ochiq.",
                access_source="public",
                is_paid_catalog=False,
            )
        return TestAccessDecision(
            allowed=False,
            reason_code="DENIED_UNAUTHENTICATED",
            reason="Test topshirish uchun avval tizimga kiring.",
            access_source="unknown",
            is_paid_catalog=(mode in ("GROUP_AND_SUBSCRIBERS", "SUBSCRIBERS_ONLY")),
        )

    # 2. Administrator & Superuser Immunity. A center admin is an administrator
    #    only of tests that belong to their own center (never platform-wide).
    if (
        is_platform_admin(user)
        or getattr(user, "is_superuser", False)
        or getattr(user, "role", "") == "admin"
        or (getattr(user, "role", "") == "center_admin" and test_in_user_centers(test, user))
    ):
        return TestAccessDecision(
            allowed=True,
            reason_code="ALLOWED_ADMIN",
            reason="Platforma administratori uchun barcha testlar ochiq.",
            access_source="admin",
            is_classroom_entitlement=True,
            consumes_quota=False,
            is_paid_catalog=False,
        )

    # 3. Author / Course Teacher
    is_author = (
        getattr(test, "created_by_id", None) == user.id
        or getattr(getattr(test, "course", None), "teacher_id", None) == user.id
    )
    if is_author:
        return TestAccessDecision(
            allowed=True,
            reason_code="ALLOWED_AUTHOR",
            reason="Test muallifi yoki kurs ustozi.",
            access_source="author",
            is_classroom_entitlement=True,
            consumes_quota=False,
            is_paid_catalog=False,
        )

    # 4. Another Teacher Check (Private tests cannot be accessed by other teachers)
    user_role = getattr(user, "role", "student")
    mode = normalize_audience_mode(test)
    if user_role == "teacher":
        # Another teacher's *private* (group-only) test stays closed; public
        # tests may be previewed (attempts of teachers are previews, no quota).
        if mode == "GROUP_ONLY":
            return TestAccessDecision(
                allowed=False,
                reason_code="DENIED_TEACHER_PRIVATE",
                reason="Boshqa ustozning shaxsiy testiga kirish taqiqlangan.",
                access_source="unknown",
                is_paid_catalog=False,
            )

    # 5. Active and Publication Status Check (for regular users)
    if test.exam_type == Test.ExamType.NATIONAL_CERT:
        from apps.tests.rash_policy import package_for

        package = package_for(test)
        if package and not package.is_released:
            return TestAccessDecision(
                allowed=False, reason_code="DENIED_UNPUBLISHED",
                reason="Imtihon tahririyat tekshiruvida.",
                access_source="unknown", is_paid_catalog=True,
            )
    if not getattr(test, "is_active", True) or getattr(test, "status", "") in ("draft", "archived"):
        return TestAccessDecision(
            allowed=False,
            reason_code="DENIED_UNPUBLISHED",
            reason="Ushbu test hozirda faol emas yoki qoralama holatida.",
            access_source="unknown",
            is_paid_catalog=False,
        )

    # 5a. Scheduled Availability Check (Opening date & Deadline on Test)
    now = timezone.now()
    test_from = getattr(test, "available_from", None)
    if test_from and now < test_from and action in ("start", "new"):
        return TestAccessDecision(
            allowed=False,
            reason_code="DENIED_NOT_YET_OPEN",
            reason=f"Test hali ochilmagan. Boshlanish vaqti: {test_from.strftime('%d.%m.%Y %H:%M')}",
            access_source="unknown",
            is_paid_catalog=False,
        )

    test_until = getattr(test, "available_until", None)
    if test_until and now > test_until and action in ("start", "new"):
        return TestAccessDecision(
            allowed=False,
            reason_code="DENIED_DEADLINE_EXPIRED",
            reason="Test topshirish muddati tugagan.",
            access_source="unknown",
            is_paid_catalog=False,
            deadline=test_until,
        )

    # 6. Active In-Progress Attempt Check
    active_attempt = TestAttempt.objects.filter(
        test=test,
        student=user,
        status=TestAttempt.Status.IN_PROGRESS,
    ).first()

    if active_attempt is not None:
        if active_attempt.is_time_expired:
            # Expired attempt will be finalized, but does not grant instant resume
            pass
        elif action in ("resume", "view", "submit"):
            return TestAccessDecision(
                allowed=True,
                reason_code="ALLOWED_RESUME",
                reason="Boshlangan test urinishini davom ettirish.",
                access_source=getattr(active_attempt, "access_source", "classroom"),
                is_classroom_entitlement=getattr(active_attempt, "is_classroom_entitlement", True),
                consumes_quota=False,
                assignment=active_attempt.classroom_assignment,
                group=active_attempt.classroom_group,
                is_paid_catalog=False,
            )

    # 7. Classroom Assignment Check
    # Look for active Homework assigned to user or user's active groups
    hw = assignment
    if hw is not None and not Homework.objects.filter(
        Homework.recipient_q(user), pk=hw.pk, test=test,
    ).exists():
        return TestAccessDecision(
            allowed=False,
            reason_code="DENIED_ASSIGNMENT_RECIPIENT",
            reason="Ushbu vazifa sizga biriktirilmagan.",
            access_source="unknown",
        )
    if hw is None:
        # Prefer an active assignment: a cancelled one for another group must
        # not hide a live assignment for the student's current group.
        hw = (
            Homework.objects.filter(Homework.recipient_q(user), test=test)
            .select_related("group")
            .order_by(
                # ACTIVE first, then newest
                models.Case(
                    models.When(status=Homework.Status.ACTIVE, then=0),
                    default=1,
                    output_field=models.IntegerField(),
                ),
                "-created_at",
            )
            .first()
        )

    # Also check legacy direct assigned_group (only when group is active)
    assigned_group = getattr(test, "assigned_group", None)
    has_legacy_group = bool(
        assigned_group
        and getattr(assigned_group, "status", StudentGroup.Status.ACTIVE) == StudentGroup.Status.ACTIVE
        and assigned_group.students.filter(id=user.id).exists()
    )

    if hw is not None or has_legacy_group:
        target_group = getattr(hw, "group", None) or assigned_group

        # Check if homework was explicitly cancelled
        if hw is not None and hw.status != Homework.Status.ACTIVE:
            return TestAccessDecision(
                allowed=False,
                reason_code="DENIED_CANCELLED",
                reason="Ushbu vazifa bekor qilingan.",
                access_source="classroom",
                assignment=hw,
                group=target_group,
                is_classroom_entitlement=True,
                consumes_quota=False,
            )

        # Check start date for new attempts
        hw_start = getattr(hw, "start_date", None)
        if hw_start and now < hw_start and action in ("start", "new"):
            return TestAccessDecision(
                allowed=False,
                reason_code="DENIED_NOT_YET_OPEN",
                reason=f"Vazifa hali ochilmagan. Boshlanish vaqti: {hw_start.strftime('%d.%m.%Y %H:%M')}",
                access_source="classroom",
                assignment=hw,
                group=target_group,
                is_classroom_entitlement=True,
                consumes_quota=False,
            )

        # Check deadline for new attempts
        now = timezone.now()
        due_date = getattr(hw, "due_date", None)
        if due_date and now > due_date and action in ("start", "new"):
            return TestAccessDecision(
                allowed=False,
                reason_code="DENIED_DEADLINE_EXPIRED",
                reason="Vazifani topshirish muddati tugagan.",
                access_source="classroom",
                assignment=hw,
                group=target_group,
                is_classroom_entitlement=True,
                consumes_quota=False,
                deadline=due_date,
            )

        # Check max attempts
        max_attempts = getattr(hw, "max_attempts", None) or getattr(test, "max_attempts", 0)
        completed_count = TestAttempt.objects.filter(
            test=test,
            student=user,
            status__in=[TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT],
        ).count()

        if max_attempts and max_attempts > 0 and completed_count >= max_attempts and action in ("start", "new"):
            return TestAccessDecision(
                allowed=False,
                reason_code="DENIED_MAX_ATTEMPTS",
                reason=f"Test uchun maksimal urinishlar soni ({max_attempts}) tugadi.",
                access_source="classroom",
                assignment=hw,
                group=target_group,
                is_classroom_entitlement=True,
                consumes_quota=False,
                available_attempts=0,
                deadline=due_date,
            )

        # ALL CLASSROOM CHECKS PASSED: Free classroom entitlement!
        return TestAccessDecision(
            allowed=True,
            reason_code="ALLOWED_CLASSROOM_ASSIGNMENT",
            reason="Ustoz guruhi vazifasi bo'yicha ruxsat berildi (alohida PRO talab qilinmaydi).",
            access_source="classroom",
            assignment=hw,
            group=target_group,
            is_classroom_entitlement=True,
            consumes_quota=False,
            available_attempts=max(0, max_attempts - completed_count) if max_attempts else None,
            deadline=due_date,
            is_paid_catalog=bool(mode in ("GROUP_AND_SUBSCRIBERS", "SUBSCRIBERS_ONLY")),
        )

    # 7b. Teacher-issued Free Access Code check (specific test OR all tests by author)
    from apps.tests.access_codes import user_has_teacher_code_access

    if user_has_teacher_code_access(user, test):
        return TestAccessDecision(
            allowed=True,
            reason_code="ALLOWED_TEACHER_ACCESS_CODE",
            reason="Ustoz bergan bepul kirish kodi orqali ochildi.",
            access_source="teacher_code",
            is_classroom_entitlement=True,
            consumes_quota=False,
            is_paid_catalog=bool(mode in ("GROUP_AND_SUBSCRIBERS", "SUBSCRIBERS_ONLY")),
        )

    # 8. User is NOT in an assigned group for this test. Evaluate based on audience_mode:
    if mode == "GROUP_ONLY":
        return TestAccessDecision(
            allowed=False,
            reason_code="DENIED_GROUP_ONLY",
            reason="Ushbu test faqat o'qituvchining biriktirilgan guruhi o'quvchilari uchun mo'ljallangan.",
            access_source="unknown",
            is_paid_catalog=False,
        )

    if mode in ("GROUP_AND_SUBSCRIBERS", "SUBSCRIBERS_ONLY"):
        subjects = premium_test_subjects(user)
        if subjects is None or test.subject in subjects:
            quota = None
            if action in ("start", "new"):
                can_start, quota_message, quota = QuotaService.check_test_quota(user)
                if not can_start:
                    return TestAccessDecision(
                        allowed=False,
                        reason_code="DENIED_QUOTA_EXCEEDED",
                        reason=quota_message,
                        access_source="subscription",
                        quota=quota,
                        is_paid_catalog=True,
                    )
            return TestAccessDecision(
                allowed=True,
                reason_code="ALLOWED_SUBSCRIBER",
                reason="PRO / Premium obuna orqali ruxsat berildi.",
                access_source="subscription",
                is_classroom_entitlement=False,
                consumes_quota=(action in ("start", "new")),
                quota=quota,
                is_paid_catalog=True,
            )
        else:
            return TestAccessDecision(
                allowed=False,
                reason_code="DENIED_SUBSCRIPTION_REQUIRED",
                reason="Ushbu testdan foydalanish uchun PRO yoki Premium obuna talab qilinadi.",
                access_source="unknown",
                is_paid_catalog=True,
            )

    if mode == "PUBLIC_FREE":
        if user_role == "teacher":
            return TestAccessDecision(
                allowed=True,
                reason_code="ALLOWED_TEACHER_PREVIEW",
                reason="Ustoz uchun ko'rib chiqish (statistikaga kirmaydi).",
                access_source="public",
                consumes_quota=False,
                is_paid_catalog=False,
            )
        if action == "resume":
            return TestAccessDecision(
                allowed=True,
                reason_code="ALLOWED_RESUME",
                reason="Boshlangan testni davom ettirish.",
                access_source="public",
                is_classroom_entitlement=False,
                consumes_quota=False,
                is_paid_catalog=False,
            )

        # Explicitly marked free / demo test by staff: always open for students
        if getattr(test, "is_free", False):
            return TestAccessDecision(
                allowed=True,
                reason_code="ALLOWED_PUBLIC",
                reason="Bepul demo test barcha o'quvchilar uchun ochiq.",
                access_source="public",
                is_classroom_entitlement=False,
                consumes_quota=False,
                is_paid_catalog=False,
            )

        # Full tests (full_mock / national_cert) default to paid unless explicitly marked is_free=True
        is_full_test = getattr(test, "assessment_category", "") in (
            Test.AssessmentCategory.FULL_MOCK,
            Test.AssessmentCategory.NATIONAL_CERT,
        )
        if is_full_test:
            subjects = premium_test_subjects(user)
            if subjects is None or test.subject in subjects:
                return TestAccessDecision(
                    allowed=True,
                    reason_code="ALLOWED_SUBSCRIBER",
                    reason="PRO / Premium obuna orqali ruxsat berildi.",
                    access_source="subscription",
                    is_classroom_entitlement=False,
                    consumes_quota=False,
                    is_paid_catalog=True,
                )
            return TestAccessDecision(
                allowed=False,
                reason_code="DENIED_SUBSCRIPTION_REQUIRED",
                reason="To'liq testdan foydalanish uchun Pro/Premium obuna yoki ustoz bepul kirish kodi talab qilinadi.",
                access_source="unknown",
                is_paid_catalog=True,
            )

        can_start, quota_message, quota = QuotaService.check_test_quota(user, test_id=test.pk)
        if can_start:
            return TestAccessDecision(
                allowed=True,
                reason_code="ALLOWED_PUBLIC",
                reason="Ommaviy bepul test.",
                access_source="public",
                quota=quota,
                is_classroom_entitlement=False,
                consumes_quota=True,
                is_paid_catalog=False,
            )
        else:
            free_locked = quota.get("tier") == "free" and quota.get("limit") == 0
            return TestAccessDecision(
                allowed=False,
                reason_code="DENIED_SUBSCRIPTION_REQUIRED" if free_locked else "DENIED_QUOTA_EXCEEDED",
                reason=quota_message,
                access_source="public",
                quota=quota,
                consumes_quota=True,
                is_paid_catalog=free_locked,
            )

    return TestAccessDecision(
        allowed=False,
        reason_code="DENIED_UNKNOWN_POLICY",
        reason="Testga kirish siyosati aniqlanmadi.",
        access_source="unknown",
        is_paid_catalog=False,
    )


# ---------------------------------------------------------------------------
# Tenant scope
# ---------------------------------------------------------------------------


def user_center_ids(user: Any) -> set[int]:
    """Learning centers a user administers or belongs to."""
    from apps.organizations.models import LearningCenter

    ids: set[int] = set()
    if getattr(user, "learning_center_id", None):
        ids.add(user.learning_center_id)
    branch = getattr(user, "branch", None)
    if branch is not None and getattr(branch, "center_id", None):
        ids.add(branch.center_id)
    if getattr(user, "pk", None):
        ids.update(LearningCenter.objects.filter(owner_id=user.pk).values_list("id", flat=True))
    return ids


def test_center_ids(test: Any) -> set[int]:
    """Centers a test belongs to: its author's / course teacher's / assigned group's center."""
    ids: set[int] = set()
    for person in (getattr(test, "created_by", None), getattr(getattr(test, "course", None), "teacher", None)):
        if person is None:
            continue
        if getattr(person, "learning_center_id", None):
            ids.add(person.learning_center_id)
        branch = getattr(person, "branch", None)
        if branch is not None and getattr(branch, "center_id", None):
            ids.add(branch.center_id)
    group = getattr(test, "assigned_group", None)
    if group is not None and getattr(group, "branch", None) is not None and group.branch.center_id:
        ids.add(group.branch.center_id)
    return ids


def test_in_user_centers(test: Any, user: Any) -> bool:
    mine = user_center_ids(user)
    return bool(mine) and bool(mine & test_center_ids(test))


def effective_audience_q() -> dict[str, Q]:
    """Query form of :func:`normalize_audience_mode` (keep the two in step).

    Returns Q objects selecting tests whose *effective* audience is each mode.
    """
    students_only = Q(access_type="STUDENTS_ONLY")
    legacy_pro = Q(access_type="PRO_ONLY") & ~Q(audience_mode__in=["GROUP_AND_SUBSCRIBERS", "SUBSCRIBERS_ONLY"])
    orphan_public = Q(audience_mode="GROUP_ONLY", access_type="PUBLIC", created_by__isnull=True, assigned_group__isnull=True)
    rest = ~students_only & ~legacy_pro
    return {
        "GROUP_ONLY": students_only | (rest & Q(audience_mode="GROUP_ONLY") & ~orphan_public),
        "GROUP_AND_SUBSCRIBERS": ~students_only
        & ((legacy_pro & Q(assigned_group__isnull=False)) | (rest & Q(audience_mode="GROUP_AND_SUBSCRIBERS"))),
        "SUBSCRIBERS_ONLY": ~students_only
        & ((legacy_pro & Q(assigned_group__isnull=True)) | (rest & Q(audience_mode="SUBSCRIBERS_ONLY"))),
        "PUBLIC_FREE": rest & (Q(audience_mode="PUBLIC_FREE") | orphan_public),
    }
