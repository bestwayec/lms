"""Export first completed practice responses without direct learner identifiers."""

import hashlib
import hmac
import json
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.tests.models import RashExamPackage, StudentAnswer, TestAttempt
from apps.tests.rash_calibration import objective_questions


class Command(BaseCommand):
    help = "Export pseudonymized first-attempt item outcomes for one reviewed RASH practice package."

    def add_arguments(self, parser):
        parser.add_argument("package", type=int)
        parser.add_argument("destination")
        parser.add_argument("--key-file", required=True, help="Private file containing a cohort-specific HMAC key.")

    def handle(self, *args, **options):
        package = RashExamPackage.objects.filter(pk=options["package"], mode=RashExamPackage.Mode.PRACTICE).first()
        if not package or not package.is_released:
            raise CommandError("Select an editorially approved, released practice package.")
        try:
            path = Path(options["key_file"])
            if not 32 <= path.stat().st_size <= 4096:
                raise CommandError("The private key file must contain 32–4,096 bytes.")
            secret = path.read_bytes()
        except OSError as exc:
            raise CommandError(str(exc)) from None
        fields = {q.pk: q.config["rash_label"] for q in objective_questions(package)}
        if len(fields) != 49:
            raise CommandError("The practice package must contain all 49 objective fields.")

        attempts = TestAttempt.objects.filter(
            test_id=package.test_id, is_preview=False, voided_at__isnull=True,
            status__in=(TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT), result__isnull=False,
        ).order_by("student_id", "completed_at", "pk").values_list("student_id", "pk").iterator(chunk_size=1000)
        first_attempts = {}
        for student_id, attempt_id in attempts:
            first_attempts.setdefault(student_id, attempt_id)
            if len(first_attempts) > 10000:
                raise CommandError("Select a cohort of at most 10,000 first attempts before exporting.")
        outcomes = {}
        for attempt_id, field_id, correct in StudentAnswer.objects.filter(
            attempt_id__in=first_attempts.values(), question_id__in=fields,
        ).values_list("attempt_id", "question_id", "is_correct").iterator(chunk_size=1000):
            outcomes.setdefault(attempt_id, {})[fields[field_id]] = correct is True
        rows = []
        for student_id, attempt_id in first_attempts.items():
            alias = hmac.new(secret, f"{package.manifest_digest}:{student_id}".encode(), hashlib.sha256).hexdigest()
            rows.append({"alias": alias, "items": {field: outcomes.get(attempt_id, {}).get(field, False) for field in fields.values()}})
        rows.sort(key=lambda row: row["alias"])

        try:
            fd = os.open(options["destination"], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"manifest_sha256": package.manifest_digest, "synthetic": False, "observations": rows}, handle)
        except OSError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f"{len(rows)} first-attempt observations exported to the requested private file.")
