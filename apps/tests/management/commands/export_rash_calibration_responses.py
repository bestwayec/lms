"""Export first completed practice responses without direct learner identifiers."""

import hashlib
import hmac
import json
import os
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.tests.models import RashExamPackage
from apps.tests.rash_calibration import build_eligible_cohort, objective_questions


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
        fields_count = objective_questions(package).count()
        strict_49 = (package.profile_key or "") == "ms_uzbek" or (
            (package.subject or "uzbek") == "uzbek" and package.source_origin == RashExamPackage.SourceOrigin.MANIFEST
        )
        if strict_49 and fields_count != 49:
            raise CommandError("The practice package must contain all 49 objective fields.")
        if fields_count < 2:
            raise CommandError("The practice package must contain at least 2 objective fields.")

        rows, _stats = build_eligible_cohort(package.pk, hmac_secret=secret, limit=10000)
        if len(rows) > 10000:
            raise CommandError("Select a cohort of at most 10,000 first attempts before exporting.")

        try:
            fd = os.open(options["destination"], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"manifest_sha256": package.manifest_digest, "synthetic": False, "observations": rows}, handle)
        except OSError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f"{len(rows)} first-attempt observations exported to the requested private file.")
