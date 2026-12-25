"""Logging filters and helpers preventing credential leakage in container logs."""

from __future__ import annotations

import logging
import re

# Matches Telegram Bot API URLs such as:
#   https://api.telegram.org/bot123456789:AAH...secret.../getUpdates
_TG_BOT_TOKEN_RE = re.compile(r"(/bot)(\d+:[A-Za-z0-9_-]{8,})(/?)")


def redact_telegram_bot_token(text: str) -> str:
    """Mask Telegram bot tokens in arbitrary log text."""
    if not text or "/bot" not in text:
        return text
    return _TG_BOT_TOKEN_RE.sub(r"\1[REDACTED]\3", text)


class TelegramBotTokenRedactionFilter(logging.Filter):
    """Logging filter that redacts Telegram bot token URLs from messages and args."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if isinstance(record.msg, str) and "/bot" in record.msg:
                record.msg = redact_telegram_bot_token(record.msg)
            if record.args:
                if isinstance(record.args, tuple):
                    record.args = tuple(
                        redact_telegram_bot_token(a) if isinstance(a, str) else a
                        for a in record.args
                    )
                elif isinstance(record.args, dict):
                    record.args = {
                        k: redact_telegram_bot_token(v) if isinstance(v, str) else v
                        for k, v in record.args.items()
                    }
        except Exception:
            # Never break logging pipeline on unexpected objects
            pass
        return True


def configure_telegram_http_logging() -> None:
    """Ensure httpx/httpcore loggers never dump Bot API URLs at INFO level."""
    token_filter = TelegramBotTokenRedactionFilter()
    for logger_name in ("httpx", "httpcore"):
        lg = logging.getLogger(logger_name)
        lg.setLevel(logging.WARNING)
        if not any(isinstance(f, TelegramBotTokenRedactionFilter) for f in lg.filters):
            lg.addFilter(token_filter)
