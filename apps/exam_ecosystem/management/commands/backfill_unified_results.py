"""Idempotent backfill command for UnifiedExamResult (dry-run by default)."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from apps.essays.models import EssaySubmission
from apps.exam_ecosystem.profiles import ensure_default_subject_profiles
from apps.exam_ecosystem.services import (
    sync_attempt_to_unified_result,
    sync_essay_to_unified_result,
)
from apps.tests.models import TestAttempt


class Command(BaseCommand):
    help = "Backfill SubjectExamProfile defaults and UnifiedExamResult rows (dry-run by default)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write changes to the database. Without this flag, runs in dry-run mode.",
        )

    def handle(self, *args, **options):
        apply_changes = bool(options.get("apply"))
        attempts_qs = TestAttempt.objects.filter(
            is_preview=False,
            voided_at__isnull=True,
        ).exclude(status=TestAttempt.Status.IN_PROGRESS)
        essays_qs = EssaySubmission.objects.exclude(status=EssaySubmission.Status.DRAFT)

        attempt_count = attempts_qs.count()
        essay_count = essays_qs.count()

        if not apply_changes:
            self.stdout.write(
                self.style.WARNING(
                    f"[DRY-RUN] Would seed SubjectExamProfile defaults and sync "
                    f"{attempt_count} attempts + {essay_count} essays into UnifiedExamResult. "
                    f"Re-run with --apply to commit."
                )
            )
            return

        created_profiles = ensure_default_subject_profiles()
        synced_attempts = 0
        for attempt in attempts_qs.select_related("student", "student__learning_center", "test", "test__course").iterator(chunk_size=200):
            if sync_attempt_to_unified_result(attempt) is not None:
                synced_attempts += 1

        synced_essays = 0
        for sub in essays_qs.select_related("student", "student__learning_center", "topic").iterator(chunk_size=200):
            if sync_essay_to_unified_result(sub) is not None:
                synced_essays += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Done: seeded {created_profiles} SubjectExamProfile rows; "
                f"synced {synced_attempts} attempts and {synced_essays} essays."
            )
        )
