"""DRF permission classes backed by ``EntitlementService``.

Always return structured JSON 403 bodies with Uzbek user-facing messages and
explicit upgrade/approval codes so Web, TMA, and Bot share the same contract.
"""

from __future__ import annotations

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from apps.payments.entitlement_service import EntitlementService


class RequiresProOrPremium(BasePermission):
    """Allow only active Pro/Premium subscribers and Staff/Admin."""

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if EntitlementService.is_pro_or_above(user):
            return True
        raise PermissionDenied(
            detail={
                "code": "PRO_REQUIRED",
                "message_uz": (
                    "Bu funksiya faqat faol PRO yoki Premium obuna egalari uchun ochiq. "
                    "Obunani faollashtirib, barcha imkoniyatlardan foydalaning."
                ),
                "upgrade_url": "/profile?tab=billing",
            }
        )


class RequiresTitulPermission(BasePermission):
    """Allow ONLY Platform Admin OR Teacher with active Admin-granted ``titul_omr``."""

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if EntitlementService.can_use_titul_omr(user, check_quota=False):
            return True
        raise PermissionDenied(
            detail={
                "code": "TITUL_ADMIN_APPROVAL_REQUIRED",
                "message_uz": (
                    "Bu funksiya faqat admin ruxsati berilgan ustozlar uchun ochiq. "
                    "Ruxsat olish uchun administrator bilan bog'laning."
                ),
                "upgrade_url": "/profile?tab=billing",
            }
        )
