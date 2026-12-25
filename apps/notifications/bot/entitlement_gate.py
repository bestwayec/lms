"""Unified Telegram Bot (@uz_essaygrader_bot) entitlement gating helper.

Reads from the EXACT SAME ``EntitlementService`` used by DRF permissions and
the React/TMA frontend, and replies in the user's saved language (``uz``/``ru``/``en``).
"""

from __future__ import annotations

from typing import Any

from apps.core.locale import resolve_lang
from apps.payments.entitlement_service import EntitlementService

PRO_REQUIRED_TEXT_BY_LANG: dict[str, str] = {
    "uz": (
        "Bu funksiya faqat faol PRO yoki Premium obuna egalari uchun ochiq.\n"
        "Karta orqali to'lov qiling va chek yuboring yoki vaucher kodini faollashtiring."
    ),
    "ru": (
        "Эта функция доступна только при активной подписке PRO или Premium.\n"
        "Оплатите картой и отправьте чек или активируйте ваучер."
    ),
    "en": (
        "This feature is available only with an active PRO or Premium subscription.\n"
        "Pay by card and upload a receipt, or redeem a voucher code."
    ),
}

TITUL_REQUIRED_TEXT_BY_LANG: dict[str, str] = {
    "uz": (
        "Titul / OMR funksiyasi faqat admin ruxsati bilan ochiladi.\n"
        "Ruxsat olish uchun administrator bilan bog'laning."
    ),
    "ru": (
        "Функция Титул / OMR открывается только по разрешению администратора.\n"
        "Обратитесь к администратору для получения доступа."
    ),
    "en": (
        "Titul / OMR scanning requires administrator approval.\n"
        "Please contact an administrator to request access."
    ),
}

TITUL_QUOTA_TEXT_BY_LANG: dict[str, str] = {
    "uz": "Oylik Titul skanerlash limiti tugagan. Administrator bilan bog'laning.",
    "ru": "Месячный лимит сканирования Титул исчерпан. Обратитесь к администратору.",
    "en": "Your monthly Titul scan limit has been reached. Please contact an administrator.",
}

# Backwards-compatible constants
PRO_REQUIRED_TEXT_UZ = PRO_REQUIRED_TEXT_BY_LANG["uz"]
TITUL_REQUIRED_TEXT_UZ = TITUL_REQUIRED_TEXT_BY_LANG["uz"]

SUMMARY_LABELS: dict[str, dict[str, str]] = {
    "uz": {
        "title": "Imtihon natijasi:",
        "raw": "Xom ball",
        "upsell": "Batafsil Rasch tahlili, xato savollar va AI 3 kunlik reja PRO obunada mavjud.",
        "pct": "Ball %",
        "grade": "Daraja",
        "reason": "Sabab",
        "missed": "Xato/qisman savollar",
        "plan": "3 kunlik reja:",
    },
    "ru": {
        "title": "Результат экзамена:",
        "raw": "Первичный балл",
        "upsell": "Подробный анализ Rasch, ошибки и 3-дневный план AI доступны в подписке PRO.",
        "pct": "Балл %",
        "grade": "Уровень",
        "reason": "Причина",
        "missed": "Ошибочные/частичные вопросы",
        "plan": "План на 3 дня:",
    },
    "en": {
        "title": "Exam result:",
        "raw": "Raw score",
        "upsell": "Detailed Rasch breakdown, missed items, and the 3-day AI study plan are available with PRO.",
        "pct": "Score %",
        "grade": "Grade",
        "reason": "Reason",
        "missed": "Missed/partial questions",
        "plan": "3-day study plan:",
    },
}


def bot_can_use_titul(user: Any, *, lang: str | None = None) -> tuple[bool, str]:
    """Return ``(allowed, localized_message)`` for a Telegram teacher sending Titul PDF/photo."""
    active_lang = resolve_lang(user, explicit=lang)
    if EntitlementService.can_use_titul_omr(user, check_quota=True):
        return True, ""
    if EntitlementService.can_use_titul_omr(user, check_quota=False):
        return False, TITUL_QUOTA_TEXT_BY_LANG[active_lang]
    return False, TITUL_REQUIRED_TEXT_BY_LANG[active_lang]


def bot_format_exam_summary(
    user: Any,
    *,
    raw_score: float,
    max_score: float,
    percentage: float,
    grade: str = "",
    reason: str = "",
    missed_items: list[str] | None = None,
    study_plan: list[str] | None = None,
    lang: str | None = None,
) -> str:
    """Build tier-aware exam result summary for Telegram Bot in ``uz``/``ru``/``en``."""
    active_lang = resolve_lang(user, explicit=lang)
    lbl = SUMMARY_LABELS[active_lang]
    is_pro = EntitlementService.is_pro_or_above(user)
    lines = [
        lbl["title"],
        f"{lbl['raw']}: {raw_score} / {max_score}",
    ]
    if not is_pro:
        lines.append("")
        lines.append(lbl["upsell"])
        return "\n".join(lines)

    lines.append(f"{lbl['pct']}: {round(percentage, 1)}%")
    if grade:
        lines.append(f"{lbl['grade']}: {grade}")
    if reason:
        lines.append(f"{lbl['reason']}: {reason}")
    if missed_items:
        lines.append(f"{lbl['missed']}: " + ", ".join(missed_items[:15]))
    if study_plan:
        lines.append("")
        lines.append(lbl["plan"])
        for step in study_plan[:3]:
            lines.append(f"- {step}")
    return "\n".join(lines)
