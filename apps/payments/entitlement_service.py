"""
apps/payments/entitlement_service.py

High-level capability resolver built on top of the canonical
``apps/payments/entitlements.py`` quota engine and ``TeacherFeatureGrant``.

Single source of truth for Web API, DRF permissions, Telegram Bot, and UI:
  - tier: "free" | "pro" | "premium" | "staff" | "admin"
  - can_access_bmb_mocks: Pro/Premium or Staff/Admin
  - can_access_rasch_details: Pro/Premium or Staff/Admin (Free sees raw score only)
  - can_access_ai_analysis: Pro/Premium or Staff/Admin
  - can_access_ai_essays: Pro/Premium or Staff/Admin (configurable free demo quota)
  - can_access_error_practice: Pro/Premium or Staff/Admin
  - can_use_titul_omr: ONLY Admin OR Teacher with active, unexpired, Admin-granted
    ``TeacherFeatureGrant(feature="titul_omr")`` within optional monthly quota.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.accounts.models import TeacherFeatureGrant
from apps.payments.entitlements import get_active_subscription, get_effective_entitlement

ALL_SUBJECTS = ("uzbek", "english", "chemistry", "biology", "law", "math", "physics", "history")


class EntitlementService:
    """Unified capability resolver across Web, API, and Telegram Bot."""

    @classmethod
    def resolve_tier(cls, user: Any) -> str:
        if not user or not getattr(user, "is_authenticated", False):
            return "free"
        if getattr(user, "is_superuser", False) or is_platform_admin(user):
            return "admin"
        role = getattr(user, "role", "student")
        if role == "teacher":
            return "staff"
        sub = get_active_subscription(user)
        if sub and sub.plan:
            pt = str(getattr(sub.plan, "plan_type", "") or "").lower()
            if pt == "premium":
                return "premium"
            if pt in ("pro", "starter"):
                return "pro"
        ent = get_effective_entitlement(user)
        plan_code = str(getattr(ent, "plan_code", "") or "").lower()
        if plan_code == "premium":
            return "premium"
        if plan_code == "pro":
            return "pro"
        if getattr(ent, "source", "default") in ("override", "sponsored"):
            return "pro"
        return "free"

    @classmethod
    def is_pro_or_above(cls, user: Any) -> bool:
        return cls.resolve_tier(user) in ("pro", "premium", "staff", "admin")

    @classmethod
    def get_titul_grant(cls, user: Any) -> TeacherFeatureGrant | None:
        if not user or not getattr(user, "is_authenticated", False):
            return None
        return (
            TeacherFeatureGrant.objects.filter(
                teacher=user,
                feature=TeacherFeatureGrant.Feature.TITUL_OMR,
            )
            .first()
        )

    @classmethod
    def can_use_titul_omr(cls, user: Any, *, check_quota: bool = False) -> bool:
        if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_active", False):
            return False
        if getattr(user, "is_superuser", False) or is_platform_admin(user):
            return True
        if getattr(user, "role", None) != "teacher":
            return False
        grant = cls.get_titul_grant(user)
        if grant is None:
            return False
        return grant.is_effective(timezone.now(), check_quota=check_quota)

    @classmethod
    def get_capabilities(cls, user: Any) -> dict[str, Any]:
        tier = cls.resolve_tier(user)
        is_admin = tier == "admin"
        is_pro_plus = tier in ("pro", "premium", "staff", "admin")
        free_ai_essay_demo = int(getattr(settings, "FREE_DEMO_AI_ESSAY_QUOTA", 0) or 0)

        grant = cls.get_titul_grant(user) if (user and getattr(user, "is_authenticated", False)) else None
        titul_allowed = cls.can_use_titul_omr(user, check_quota=False)
        titul_quota_ok = cls.can_use_titul_omr(user, check_quota=True)

        allowed_subjects = list(ALL_SUBJECTS)
        if grant and grant.allowed_subjects and not is_admin:
            allowed_subjects = [str(s) for s in grant.allowed_subjects]

        return {
            "tier": tier,
            "can_access_bmb_mocks": is_pro_plus,
            "can_access_rasch_details": is_pro_plus,
            "can_access_ai_analysis": is_pro_plus,
            "can_access_ai_essays": is_pro_plus or free_ai_essay_demo > 0,
            "can_access_error_practice": is_pro_plus,
            "can_use_titul_omr": titul_allowed,
            "can_scan_titul_now": titul_quota_ok,
            "titul_monthly_scan_limit": grant.monthly_scan_limit if grant else None,
            "titul_scans_used": grant.effective_scans_used() if grant else 0,
            "titul_expires_at": grant.expires_at.isoformat() if (grant and grant.expires_at) else None,
            "allowed_subjects": allowed_subjects,
        }
