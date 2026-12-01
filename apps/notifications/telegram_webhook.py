"""Idempotent Telegram webhook configuration for deployments.

``ensure_webhook`` decides, configures and verifies in one call and returns a
status the deployment reports:

* ``skipped_disabled``  — no bot token: Telegram integration is off.
* ``skipped_polling``   — ``TELEGRAM_WEBHOOK_MODE`` is false; the ``bot`` service
                          polls and a webhook would stop it from receiving updates.
* ``already_correct``   — URL and update types already match; nothing is changed.
* ``configured``        — ``setWebhook`` was called and ``getWebhookInfo`` confirms it.
* ``failed``            — configuration or verification did not succeed.

Rules: pending updates are kept (``drop_pending_updates`` is never true), the
update types already registered are preserved and the membership types are
added, every request has a timeout and transient failures are retried a
bounded number of times. Messages never contain the bot token or the secret.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable

REQUIRED_UPDATES = ("message", "callback_query", "inline_query", "my_chat_member", "chat_member")
TIMEOUT_SECONDS = 10.0
ATTEMPTS = 3
BACKOFF_SECONDS = 2.0


@dataclass
class WebhookOutcome:
    status: str
    detail: str = ""
    allowed_updates: list[str] = field(default_factory=list)
    pending_update_count: int | None = None

    @property
    def ok(self) -> bool:
        return self.status != "failed"

    def line(self) -> str:
        """One machine-readable line for deployment logs (no secrets)."""
        parts = [f"TELEGRAM_WEBHOOK_STATUS={self.status}"]
        if self.allowed_updates:
            parts.append("allowed_updates=" + ",".join(self.allowed_updates))
        if self.pending_update_count is not None:
            parts.append(f"pending_updates={self.pending_update_count}")
        if self.detail:
            parts.append(f"detail={self.detail}")
        return " ".join(parts)


class TelegramApiError(Exception):
    """A Telegram API call failed. ``retryable`` marks timeouts, 429 and 5xx."""

    def __init__(self, message: str, *, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


def redact(text: str, *secrets: str) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return text


def _http_call(token: str, method: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    import httpx

    url = f"https://api.telegram.org/bot{token}/{method}"
    try:
        response = httpx.post(url, json=payload or {}, timeout=TIMEOUT_SECONDS)
    except httpx.TimeoutException as exc:
        raise TelegramApiError(f"{method} timed out", retryable=True) from exc
    except httpx.HTTPError as exc:
        raise TelegramApiError(f"{method} network error ({type(exc).__name__})", retryable=True) from exc
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code == 429 or response.status_code >= 500:
        raise TelegramApiError(f"{method} HTTP {response.status_code}", retryable=True)
    if not data.get("ok"):
        description = str(data.get("description") or f"HTTP {response.status_code}")[:200]
        raise TelegramApiError(f"{method} rejected: {description}", retryable=False)
    return data.get("result") or {}


Caller = Callable[[str, dict[str, Any] | None], dict[str, Any]]


def _with_retries(call: Caller, method: str, payload=None, *, sleep=time.sleep) -> dict[str, Any]:
    last: TelegramApiError | None = None
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return call(method, payload)
        except TelegramApiError as exc:
            last = exc
            if not exc.retryable or attempt == ATTEMPTS:
                break
            sleep(BACKOFF_SECONDS * attempt)
    assert last is not None
    raise last


def webhook_url(domain: str) -> str:
    from django.urls import reverse

    domain = (domain or "").strip().removeprefix("https://").removeprefix("http://").strip("/")
    return f"https://{domain}{reverse('notifications:telegram-webhook')}"


def ensure_webhook(*, domain: str, settings_obj=None, call: Caller | None = None, sleep=time.sleep) -> WebhookOutcome:
    from django.conf import settings as django_settings

    cfg = settings_obj or django_settings
    token = getattr(cfg, "TELEGRAM_BOT_TOKEN", "") or ""
    secret = getattr(cfg, "TELEGRAM_WEBHOOK_SECRET", "") or ""
    if not token:
        return WebhookOutcome("skipped_disabled", "TELEGRAM_BOT_TOKEN is not set")
    if not getattr(cfg, "TELEGRAM_WEBHOOK_MODE", False):
        return WebhookOutcome("skipped_polling", "TELEGRAM_WEBHOOK_MODE is false; the bot service polls")
    if not secret:
        return WebhookOutcome("failed", "TELEGRAM_WEBHOOK_SECRET is required in webhook mode")
    if not domain:
        return WebhookOutcome("failed", "deployment domain is missing")

    def api(method, payload=None):
        return (call or (lambda m, p: _http_call(token, m, p)))(method, payload)

    expected = webhook_url(domain)
    try:
        info = _with_retries(api, "getWebhookInfo", sleep=sleep)
        current_updates = list(info.get("allowed_updates") or [])
        wanted = list(dict.fromkeys([*current_updates, *REQUIRED_UPDATES]))
        if info.get("url") == expected and set(REQUIRED_UPDATES) <= set(current_updates):
            return WebhookOutcome("already_correct", allowed_updates=current_updates,
                                  pending_update_count=info.get("pending_update_count"))
        _with_retries(api, "setWebhook", {
            "url": expected,
            "secret_token": secret,
            "allowed_updates": wanted,
            "drop_pending_updates": False,
        }, sleep=sleep)
        verified = _with_retries(api, "getWebhookInfo", sleep=sleep)
    except TelegramApiError as exc:
        return WebhookOutcome("failed", redact(str(exc), token, secret))
    got = list(verified.get("allowed_updates") or [])
    if verified.get("url") != expected or not set(REQUIRED_UPDATES) <= set(got):
        missing = sorted(set(REQUIRED_UPDATES) - set(got))
        detail = "verification mismatch" + (f"; missing {','.join(missing)}" if missing else "; unexpected URL")
        return WebhookOutcome("failed", detail, allowed_updates=got,
                              pending_update_count=verified.get("pending_update_count"))
    return WebhookOutcome("configured", allowed_updates=got, pending_update_count=verified.get("pending_update_count"))
