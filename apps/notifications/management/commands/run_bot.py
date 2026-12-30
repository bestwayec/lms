"""
Management command: run_bot

Starts the Telegram bot with long polling.

Usage:
    python manage.py run_bot
    python manage.py run_bot --webhook --domain your-domain.com
"""

from __future__ import annotations

import logging
import re

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

logger = logging.getLogger(__name__)

_TOKEN_VALUE_RE = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{16,}")
_BOT_URL_RE = re.compile(r"/bot[^/\s]+/")


def _iter_exception_chain(err: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    seen: set[int] = set()
    cur: BaseException | None = err
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        chain.append(cur)
        cur = cur.__cause__ or cur.__context__
    return chain


def _has_exception_named(err: BaseException, name: str) -> bool:
    return any(type(exc).__name__ == name for exc in _iter_exception_chain(err))


def _redact_text(text: str) -> str:
    configured = str(getattr(settings, "TELEGRAM_BOT_TOKEN", "") or "").strip()
    if configured:
        text = text.replace(configured, "[REDACTED_TOKEN]")
    text = _BOT_URL_RE.sub("/bot[REDACTED]/", text)
    text = _TOKEN_VALUE_RE.sub("[REDACTED_TOKEN]", text)
    return text


def sanitize_bot_error(err: BaseException | str) -> str:
    """Strip any Telegram bot token substring (including chained causes) before logging or raising."""
    if isinstance(err, BaseException):
        parts: list[str] = []
        for exc in _iter_exception_chain(err):
            cleaned = _redact_text(str(exc)).strip()
            if cleaned and cleaned not in parts:
                parts.append(cleaned)
        return " | ".join(parts) if parts else type(err).__name__
    return _redact_text(str(err))


class Command(BaseCommand):
    help = "Telegram bot'ni ishga tushirish (polling yoki webhook)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--webhook",
            action="store_true",
            help="Webhook rejimida ishga tushirish (production uchun)",
        )
        parser.add_argument(
            "--domain",
            type=str,
            default="",
            help="Webhook domeni (masalan: example.com)",
        )
        parser.add_argument(
            "--port",
            type=int,
            default=8443,
            help="Webhook port (default: 8443)",
        )

    def handle(self, *args, **options):
        token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")

        if not token:
            self.stdout.write(
                self.style.WARNING(
                    "TELEGRAM_BOT_TOKEN sozlanmagan! Bot nofaol holatda kutmoqda (kutish rejimi)..."
                )
            )
            import time

            while True:
                time.sleep(3600)

        self.stdout.write(self.style.SUCCESS("Bot token topildi: [CONFIGURED]"))

        # Prevent httpx/httpcore from logging Telegram Bot API URLs containing tokens.
        from apps.core.logging_filters import configure_telegram_http_logging

        configure_telegram_http_logging()

        try:
            from telegram.ext import ApplicationBuilder

            from apps.notifications.bot.handlers import post_init, setup_handlers

            # Build application with extended timeouts
            app = (
                ApplicationBuilder()
                .token(token)
                .post_init(post_init)
                .connect_timeout(30)
                .read_timeout(30)
                .build()
            )

            # Register handlers
            setup_handlers(app)

            if options["webhook"]:
                self._run_webhook(app, options)
            else:
                self._run_polling(app)

        except KeyboardInterrupt:
            self.stdout.write(self.style.WARNING("\nBot to'xtatildi."))
        except Exception as e:
            if _has_exception_named(e, "InvalidToken"):
                raise CommandError(
                    "Bot ishga tushmadi: TELEGRAM_BOT_TOKEN Telegram API tomonidan rad etildi (InvalidToken)."
                ) from None
            raise CommandError(f"Bot ishga tushmadi: {sanitize_bot_error(e)}") from None

    def _run_polling(self, app):
        """Run bot with long polling (development)."""
        bot_username = (
            getattr(settings, "TELEGRAM_BOT_NAME", "")
            or "grandec_uz_bot"
        ).strip().lstrip("@")
        self.stdout.write(self.style.SUCCESS("Bot polling rejimda ishga tushdi..."))
        self.stdout.write(self.style.SUCCESS("To'xtatish uchun: Ctrl+C"))
        self.stdout.write(self.style.SUCCESS(f"Bot: @{bot_username}"))

        app.run_polling(
            drop_pending_updates=False,
            allowed_updates=[
                "message",
                "callback_query",
                "inline_query",
                "my_chat_member",
                "chat_member",
            ],
        )

    def _run_webhook(self, app, options):
        """Run bot with webhook (production)."""
        domain = options["domain"]
        port = options["port"]

        if not domain:
            raise CommandError("Webhook rejimda --domain kerak!")

        webhook_url = f"https://{domain}/telegram/webhook/"
        secret_token = getattr(settings, "TELEGRAM_WEBHOOK_SECRET", "")
        if not secret_token:
            raise CommandError(
                "Webhook rejimida TELEGRAM_WEBHOOK_SECRET sozlanishi shart."
            )

        self.stdout.write(self.style.SUCCESS(f"Webhook URL: {webhook_url}"))
        self.stdout.write(self.style.SUCCESS(f"Port: {port}"))

        kwargs = dict(
            listen="0.0.0.0",  # nosec B104
            port=port,
            url_path="telegram/webhook/",
            webhook_url=webhook_url,
            drop_pending_updates=True,
        )
        kwargs["secret_token"] = secret_token

        app.run_webhook(**kwargs)
