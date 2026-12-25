"""Lightweight 3-language locale resolver (``uz`` | ``ru`` | ``en``).

Priority:
  1. Explicit ``lang`` argument (if valid)
  2. Request ``Accept-Language`` header (first supported subtag)
  3. Authenticated user's saved ``language`` attribute
  4. Default fallback: ``"uz"``
"""

from __future__ import annotations

from typing import Any

SUPPORTED_LANGS: tuple[str, ...] = ("uz", "ru", "en")
DEFAULT_LANG = "uz"


def normalize_lang(raw: Any) -> str | None:
    """Extract canonical ``uz`` | ``ru`` | ``en`` from a locale string or header."""
    if not raw or not isinstance(raw, str):
        return None
    for part in raw.split(","):
        tag = part.split(";", 1)[0].strip().lower()
        primary = tag.split("-", 1)[0].split("_", 1)[0]
        if primary in SUPPORTED_LANGS:
            return primary
    return None


def resolve_lang(request_or_user: Any = None, *, explicit: str | None = None) -> str:
    """Resolve active platform language from an explicit value, DRF Request, or User."""
    if explicit:
        hit = normalize_lang(explicit)
        if hit:
            return hit

    if request_or_user is None:
        return DEFAULT_LANG

    # DRF / Django request object
    headers = getattr(request_or_user, "headers", None)
    if headers is not None:
        hit = normalize_lang(headers.get("Accept-Language"))
        if hit:
            return hit
    meta = getattr(request_or_user, "META", None)
    if isinstance(meta, dict):
        hit = normalize_lang(meta.get("HTTP_ACCEPT_LANGUAGE"))
        if hit:
            return hit

    user = getattr(request_or_user, "user", request_or_user)
    user_lang = getattr(user, "language", None)
    hit = normalize_lang(user_lang)
    if hit:
        return hit

    return DEFAULT_LANG
