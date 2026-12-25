"""Fail-safe 3-language (uz/ru/en) Telegram exam result notification helper.

Called after ``sync_attempt_to_unified_result`` / ``sync_essay_to_unified_result``.
Strictly best-effort: never raises, skips cleanly when Telegram token or chat ID
is absent, respects user notification opt-out, and deduplicates per result.
"""

from __future__ import annotations

import json
import logging
import sys
import urllib.request
from typing import Any

from django.conf import settings
from django.core.cache import cache

from apps.core.locale import resolve_lang

logger = logging.getLogger(__name__)

_SUBJECT_LABELS: dict[str, dict[str, str]] = {
    "ona_tili": {"uz": "Ona tili va adabiyot", "ru": "Родной язык и литература", "en": "Uzbek Language & Literature"},
    "ingliz_tili": {"uz": "Ingliz tili", "ru": "Английский язык", "en": "English"},
    "biologiya": {"uz": "Biologiya", "ru": "Биология", "en": "Biology"},
    "kimyo": {"uz": "Kimyo", "ru": "Химия", "en": "Chemistry"},
    "huquq": {"uz": "Huquqshunoslik", "ru": "Правоведение", "en": "Law"},
    "matematika": {"uz": "Matematika", "ru": "Математика", "en": "Mathematics"},
    "tarix": {"uz": "Tarix", "ru": "История", "en": "History"},
    "fizika": {"uz": "Fizika", "ru": "Физика", "en": "Physics"},
}


def _subject_label(subject_code: str, lang: str) -> str:
    row = _SUBJECT_LABELS.get((subject_code or "").lower())
    if row:
        return row.get(lang, row["uz"])
    return subject_code or "—"


_LABELS: dict[str, dict[str, str]] = {
    "uz": {
        "heading": "📊 Yangi imtihon natijasi",
        "subject": "Fan",
        "score": "Ball",
        "rasch": "Rasch T-ball",
        "grade": "Daraja",
        "accuracy": "Aniqlik",
        "open": "Natijani ko'rish",
    },
    "ru": {
        "heading": "📊 Новый результат экзамена",
        "subject": "Предмет",
        "score": "Балл",
        "rasch": "T-балл Rasch",
        "grade": "Уровень",
        "accuracy": "Точность",
        "open": "Открыть результат",
    },
    "en": {
        "heading": "📊 New exam result",
        "subject": "Subject",
        "score": "Score",
        "rasch": "Rasch T-score",
        "grade": "Grade",
        "accuracy": "Accuracy",
        "open": "View result",
    },
}


def format_exam_result_telegram_message(unified_result: Any, *, lang: str | None = None) -> str:
    """Build concise localized HTML result card for Telegram."""
    user = unified_result.user
    active_lang = resolve_lang(user, explicit=lang)
    lbl = _LABELS.get(active_lang, _LABELS["uz"])
    subj_name = _subject_label(unified_result.subject_code, active_lang)
    site_url = (getattr(settings, "FRONTEND_URL", "") or getattr(settings, "SITE_URL", "https://grandec.uz")).rstrip("/")

    lines = [
        f"<b>{lbl['heading']}</b>",
        f"{lbl['subject']}: {subj_name}",
        f"{unified_result.title}",
        f"{lbl['score']}: <b>{unified_result.raw_score} / {unified_result.max_score}</b> ({unified_result.score_pct}%)",
    ]
    if unified_result.t_score_75 is not None:
        lines.append(f"{lbl['rasch']}: <b>{unified_result.t_score_75} / 75</b>")
    if unified_result.grade_label:
        lines.append(f"{lbl['grade']}: <b>{unified_result.grade_label}</b>")
    if unified_result.accuracy_pct is not None:
        lines.append(f"{lbl['accuracy']}: {unified_result.accuracy_pct}%")
    lines.append(f'<a href="{site_url}/results">{lbl["open"]} → grandec.uz</a>')
    return "\n".join(lines)


def _user_allows_telegram_result_push(unified_result: Any) -> bool:
    user = unified_result.user
    if not user or not getattr(user, "is_active", False):
        return False
    if not getattr(user, "telegram_chat_id", None):
        return False
    try:
        from apps.attendance.models import NotificationPreference

        pref = NotificationPreference.objects.filter(user_id=user.pk).first()
        if pref is not None:
            if not getattr(pref, "telegram_enabled", True):
                return False
            if getattr(unified_result, "source_mode", "") == "essay":
                if not getattr(pref, "essay_graded_alerts", True):
                    return False
            elif not getattr(pref, "test_result_alerts", True):
                return False
    except Exception:
        pass
    return True


def _post_telegram_message(bot_token: str, chat_id: int, text: str) -> bool:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    body = json.dumps(
        {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=3) as resp:  # nosec B310
        return 200 <= getattr(resp, "status", 0) < 300


def notify_user_exam_result_via_telegram(unified_result: Any, *, force_in_test: bool = False) -> bool:
    """Send a best-effort Telegram result card for a graded ``UnifiedExamResult``."""
    try:
        if unified_result is None or getattr(unified_result, "status", "") != "GRADED":
            return False
        if not force_in_test and ("pytest" in sys.modules or getattr(settings, "TESTING", False)):
            return False
        if getattr(settings, "DISABLE_TELEGRAM_NOTIFICATIONS", False):
            return False

        bot_token = (getattr(settings, "TELEGRAM_BOT_TOKEN", "") or "").strip()
        if not bot_token:
            return False

        user = unified_result.user
        if not _user_allows_telegram_result_push(unified_result):
            return False

        dedup_key = f"tg-eco-result:{unified_result.source_key}:{user.pk}"
        if not cache.add(dedup_key, 1, timeout=86400 * 30):
            return False

        message = format_exam_result_telegram_message(unified_result)
        return _post_telegram_message(bot_token, int(user.telegram_chat_id), message)
    except Exception:
        logger.debug("Fail-safe Telegram exam result push skipped", exc_info=True)
        return False
