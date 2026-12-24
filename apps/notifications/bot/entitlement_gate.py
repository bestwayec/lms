"""Unified Telegram Bot (@uz_essaygrader_bot) entitlement gating helper.

Reads from the EXACT SAME ``EntitlementService`` used by DRF permissions and
the React/TMA frontend so no Telegram handler can ever bypass Pro/Premium or
Admin-granted Titul/OMR rules.
"""

from __future__ import annotations

from typing import Any

from apps.payments.entitlement_service import EntitlementService

PRO_REQUIRED_TEXT_UZ = (
    "Bu funksiya faqat faol PRO yoki Premium obuna egalari uchun ochiq.\n"
    "Karta orqali to'lov qiling va chek yuboring yoki vaucher kodini faollashtiring."
)

TITUL_REQUIRED_TEXT_UZ = (
    "Titul / OMR funksiyasi faqat admin ruxsati bilan ochiladi.\n"
    "Ruxsat olish uchun administrator bilan bog'laning."
)


def bot_can_use_titul(user: Any) -> tuple[bool, str]:
    """Return ``(allowed, message_uz)`` for a Telegram teacher sending Titul PDF/photo."""
    if EntitlementService.can_use_titul_omr(user, check_quota=True):
        return True, ""
    if EntitlementService.can_use_titul_omr(user, check_quota=False):
        return False, "Oylik Titul skanerlash limiti tugagan. Administrator bilan bog'laning."
    return False, TITUL_REQUIRED_TEXT_UZ


def bot_format_exam_summary(user: Any, *, raw_score: float, max_score: float, percentage: float, grade: str = "", reason: str = "", missed_items: list[str] | None = None, study_plan: list[str] | None = None) -> str:
    """Build tier-aware Uzbek exam result summary for Telegram Bot.

    - Free users see raw score + Pro upgrade hint (NO Rasch breakdown or AI plan).
    - Pro/Premium/Staff/Admin see ball %, aniqlik %, Rasch grade + reason,
      missed questions, and AI 3-day study plan.
    """
    is_pro = EntitlementService.is_pro_or_above(user)
    lines = [
        "Imtihon natijasi:",
        f"Xom ball: {raw_score} / {max_score}",
    ]
    if not is_pro:
        lines.append("")
        lines.append("Batafsil Rasch tahlili, xato savollar va AI 3 kunlik reja PRO obunada mavjud.")
        return "\n".join(lines)

    lines.append(f"Ball %: {round(percentage, 1)}%")
    if grade:
        lines.append(f"Daraja: {grade}")
    if reason:
        lines.append(f"Sabab: {reason}")
    if missed_items:
        lines.append("Xato/qisman savollar: " + ", ".join(missed_items[:15]))
    if study_plan:
        lines.append("")
        lines.append("3 kunlik reja:")
        for step in study_plan[:3]:
            lines.append(f"- {step}")
    return "\n".join(lines)
