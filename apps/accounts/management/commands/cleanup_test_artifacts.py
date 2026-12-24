"""
Management command: cleanup_test_artifacts

Safely identifies (and optionally archives) obvious test/QA artifacts in the
database without deleting real student data:
  - Test users matching known QA placeholders (e.g. ``tg_6988246393@grandec.uz``)
  - Test records titled ``if test`` / ``if testi`` (case-insensitive exact match)
  - Orphaned essay submissions with no linked ``EssayTopic`` and empty/tiny text

Safety rules:
  * Strictly read-only (``--dry-run``) by default.
  * Refuses any database write unless BOTH ``--apply`` AND ``--confirm-backup``
    are explicitly supplied.
  * Prefers archiving (``status="archived"`` / ``is_active=False``) over hard
    deletion so every action is reversible.
"""

from __future__ import annotations

from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.essays.models import EssaySubmission
from apps.tests.models import Test

SUSPICIOUS_EMAILS = (
    "tg_6988246393@grandec.uz",
)
SUSPICIOUS_TEST_TITLES = (
    "if test",
    "if testi",
)


class Command(BaseCommand):
    help = "Detect (and optionally archive) test/QA junk records safely."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Read-only report (default behavior when --apply is not set).",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            default=False,
            help="Archive matching records. Requires --confirm-backup.",
        )
        parser.add_argument(
            "--confirm-backup",
            action="store_true",
            default=False,
            help="Confirm that a recent database backup (pg_dump) exists before writing.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        apply_changes: bool = bool(options.get("apply"))
        confirm_backup: bool = bool(options.get("confirm_backup"))

        if apply_changes and not confirm_backup:
            raise CommandError(
                "Refusing to modify database: --apply requires --confirm-backup."
            )

        users_qs = User.objects.filter(email__in=SUSPICIOUS_EMAILS, is_active=True)
        tests_qs = Test.objects.filter(
            title__iregex=r"^(if test|if testi)$",
        ).exclude(status=Test.Status.ARCHIVED)
        orphan_essays_qs = EssaySubmission.objects.filter(topic__isnull=True)

        user_ids = list(users_qs.values_list("id", flat=True))
        test_ids = list(tests_qs.values_list("id", flat=True))
        orphan_essay_ids = [
            e.id
            for e in orphan_essays_qs.only("id", "essay_text")
            if len((e.essay_text or "").split()) <= 5
        ]

        mode = "APPLY" if apply_changes else "DRY-RUN"
        self.stdout.write(f"=== cleanup_test_artifacts [{mode}] ===")
        self.stdout.write(f"Suspicious active users ({len(user_ids)}): {user_ids}")
        self.stdout.write(f"Suspicious non-archived tests ({len(test_ids)}): {test_ids}")
        self.stdout.write(
            f"Orphaned tiny essays (no topic, <=5 words) ({len(orphan_essay_ids)}): {orphan_essay_ids}"
        )

        if not apply_changes:
            self.stdout.write(
                self.style.WARNING(
                    "Dry-run complete. No database changes were made. "
                    "Pass --apply --confirm-backup to archive matching users/tests."
                )
            )
            return

        with transaction.atomic():
            deactivated_users = User.objects.filter(id__in=user_ids).update(is_active=False)
            archived_tests = Test.objects.filter(id__in=test_ids).update(
                status=Test.Status.ARCHIVED,
                is_active=False,
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Applied safely: deactivated_users={deactivated_users}, "
                f"archived_tests={archived_tests}, "
                f"orphan_essays_reported_only={len(orphan_essay_ids)}"
            )
        )
