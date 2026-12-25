"""DRF permission classes backed by ``EntitlementService``.

Always return structured JSON 403 bodies with localized messages (``uz``/``ru``/``en``)
and explicit upgrade/approval codes so Web, TMA, and Bot share the same contract.
"""

from __future__ import annotations

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission

from apps.core.locale import resolve_lang
from apps.payments.entitlement_service import EntitlementService

PRO_MESSAGES: dict[str, str] = {
    "uz": (
        "Bu funksiya faqat faol PRO yoki Premium obuna egalari uchun ochiq. "
        "Obunani faollashtirib, barcha imkoniyatlardan foydalaning."
    ),
    "ru": (
        "Эта функция доступна только при активной подписке PRO или Premium. "
        "Активируйте подписку, чтобы открыть все возможности."
    ),
    "en": (
        "This feature is available only with an active PRO or Premium subscription. "
        "Upgrade your plan to unlock full access."
    ),
}

TITUL_MESSAGES: dict[str, str] = {
    "uz": (
        "Bu funksiya faqat admin ruxsati berilgan ustozlar uchun ochiq. "
        "Ruxsat olish uchun administrator bilan bog'laning."
    ),
    "ru": (
        "Эта функция доступна только преподавателям с одобрением администратора. "
        "Обратитесь к администратору для получения доступа."
    ),
    "en": (
        "This feature is available only to teachers approved by an administrator. "
        "Please contact an administrator to request access."
    ),
}


class RequiresProOrPremium(BasePermission):
    """Allow only active Pro/Premium subscribers and Staff/Admin."""

    def has_permission(self, request, view) -> bool:
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        if EntitlementService.is_pro_or_above(user):
            return True
        lang = resolve_lang(request)
        raise PermissionDenied(
            detail={
                "code": "PRO_REQUIRED",
                "lang": lang,
                "message": PRO_MESSAGES[lang],
                "detail": PRO_MESSAGES[lang],
                "message_uz": PRO_MESSAGES["uz"],
                "message_ru": PRO_MESSAGES["ru"],
                "message_en": PRO_MESSAGES["en"],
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
        lang = resolve_lang(request)
        raise PermissionDenied(
            detail={
                "code": "TITUL_ADMIN_APPROVAL_REQUIRED",
                "lang": lang,
                "message": TITUL_MESSAGES[lang],
                "detail": TITUL_MESSAGES[lang],
                "message_uz": TITUL_MESSAGES["uz"],
                "message_ru": TITUL_MESSAGES["ru"],
                "message_en": TITUL_MESSAGES["en"],
                "upgrade_url": "/profile?tab=billing",
            }
        )
