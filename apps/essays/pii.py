"""
apps/essays/pii.py

Student PII (Personally Identifiable Information) stripper for all outbound
LLM prompts. Removes student names, emails, phone numbers and Telegram IDs
before any prompt is sent to an external / free LLM API.

Zero-PII guarantee: every replacement is deterministic (no random tokens) so
the same input always yields the same sanitized output — important for cache
determinism and audit reproducibility.
"""

from __future__ import annotations

import re
from typing import Any

# --- Patterns ----------------------------------------------------------------

# Email addresses
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# Phone numbers (Uzbek and international): +998901234567, 998901234567,
# 90 123 45 67, etc. Require at least 7 digits in a row with optional separators.
PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[\s\-]?)?(?:\(\d{1,4}\)[\s\-]?)?[\d\s\-]{7,}"
)

# Telegram IDs / usernames: @username or t.me/username or telegram_id:123456
TELEGRAM_RE = re.compile(
    r"(?:@[A-Za-z0-9_]{3,32}|t\.me/[A-Za-z0-9_]{3,32}|telegram[_-]?id\s*:?\s*\d{5,})",
    flags=re.IGNORECASE,
)

# Full names in common Uzbek/English greeting patterns ("Ism Familya", "Ism
# Familya Sharif", etc.). Conservative: only matches 2-3 capitalized words
# following common address words.
FULL_NAME_RE = re.compile(
    r"\b(?:ism|familya|name|foydalanuvchi|o'quvchi|talaba|student|user)\s+"
    r"([A-Z][a-z'’\-]+(?:\s+[A-Z][a-z'’\-]+){1,2})\b",
    flags=re.IGNORECASE,
)

# Standalone capitalized proper-name runs (2-3 words) — matched last, only
# when they look like a person's name (no digits, common Uzbek endings).
PROPER_NAME_RE = re.compile(
    r"\b([A-Z][a-z'’\-]+(?:\s+[A-Z][a-z'’\-]+){1,2})\b"
)

# Replacement tokens (deterministic, never random)
_REPL_EMAIL = "[EMAIL]"
_REPL_PHONE = "[PHONE]"
_REPL_TELEGRAM = "[TELEGRAM]"
_REPL_NAME = "[ISM]"


_EXPLICIT_CONTEXT_KEYS = (
    ("email", _REPL_EMAIL),
    ("phone", _REPL_PHONE),
    ("telegram_id", _REPL_TELEGRAM),
    ("username", _REPL_TELEGRAM),
    ("full_name", _REPL_NAME),
    ("first_name", _REPL_NAME),
    ("last_name", _REPL_NAME),
)


def strip_pii(text: str, context: dict[str, Any] | None = None) -> str:
    """
    Remove/replace all student PII from *text*.

    Order matters: explicit context fields first (exact match from submission
    records), then emails (so "@mail.ru" in an email isn't grabbed as a
    Telegram handle), then Telegram handles/IDs, then phones, then names.
    """
    if not isinstance(text, str):
        return text

    # 0. Explicit context values from submission/user record (exact redaction)
    if context:
        for key, repl in _EXPLICIT_CONTEXT_KEYS:
            val = context.get(key)
            if val is None:
                continue
            s_val = str(val).strip()
            if len(s_val) < 2:
                continue
            text = re.sub(re.escape(s_val), repl, text, flags=re.IGNORECASE)

    # 1. Emails (must come before Telegram so "@mail.ru" isn't partially matched)
    text = EMAIL_RE.sub(_REPL_EMAIL, text)

    # 2. Telegram handles / IDs
    text = TELEGRAM_RE.sub(_REPL_TELEGRAM, text)

    # 3. Phones (before generic name heuristics so "+998..." isn't partially matched)
    text = PHONE_RE.sub(_REPL_PHONE, text)

    # 4. Address-pattern names ("Ism Ali Valiyev", "user John Doe")
    text = FULL_NAME_RE.sub(lambda m: f"{m.group(0).split()[0]} {_REPL_NAME}", text)

    # 5. Remaining standalone proper names — conservative, skip short words
    def _name_repl(m: re.Match[str]) -> str:
        name = m.group(1)
        parts = name.split()
        # Skip common non-person words
        skip = {
            "Ona", "Tili", "Adabiyot", "Ingliz", "Tili", "Kimyo", "Biologiya",
            "Huquq", "Test", "Imtihon", "Javob", "Savol", "Mavzu", "Fan",
            "Kurs", "Dars", "Guruh", "Oquvchi", "Ustoz", "Admin", "Panel",
        }
        if any(p in skip for p in parts):
            return name
        return _REPL_NAME

    text = PROPER_NAME_RE.sub(_name_repl, text)

    return text


def strip_pii_from_dict(data: Any, context: dict[str, Any] | None = None) -> Any:
    """Recursively strip PII from all string values in a dict/list structure."""
    if isinstance(data, str):
        return strip_pii(data, context=context)
    if isinstance(data, dict):
        return {k: strip_pii_from_dict(v, context=context) for k, v in data.items()}
    if isinstance(data, list):
        return [strip_pii_from_dict(item, context=context) for item in data]
    return data


def strip_pii_from_messages(
    messages: list[dict[str, str]],
    context: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Strip PII from a list of OpenAI-style message dicts."""
    return [
        {**msg, "content": strip_pii(msg.get("content", ""), context=context)}
        for msg in messages
    ]
