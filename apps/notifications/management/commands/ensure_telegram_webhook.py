"""Configure and verify the Telegram webhook after a deployment (idempotent).

    python manage.py ensure_telegram_webhook --domain grandec.uz

Prints one ``TELEGRAM_WEBHOOK_STATUS=...`` line. Exit code 0 for configured,
already correct or an intentional skip (integration disabled, polling mode);
exit code 3 when configuration or verification failed. Never prints the bot
token or the webhook secret and never drops pending updates.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from apps.notifications.telegram_webhook import ensure_webhook

FAILED_EXIT = 3


class Command(BaseCommand):
    help = "Ensure the Telegram webhook (incl. chat_member updates) matches this deployment."

    def add_arguments(self, parser):
        parser.add_argument("--domain", default="", help="Public domain of this deployment, e.g. grandec.uz")

    def handle(self, *args, **options):
        import os

        domain = options["domain"] or os.environ.get("DEPLOY_DOMAIN", "")
        outcome = ensure_webhook(domain=domain)
        self.stdout.write(outcome.line())
        if not outcome.ok:
            raise SystemExit(FAILED_EXIT)
