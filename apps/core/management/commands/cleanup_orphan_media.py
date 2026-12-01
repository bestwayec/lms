"""Report (default) or delete orphan media files. See docs/NEXT_9_2_FILE_CLEANUP_GUIDE.md.

    python manage.py cleanup_orphan_media                      # dry run report
    python manage.py cleanup_orphan_media --delete --confirm "DELETE ORPHAN MEDIA" --actor-email owner@...
"""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from apps.core.media_cleanup import DEFAULT_LIMIT, DEFAULT_MIN_AGE_DAYS, scan

CONFIRMATION = "DELETE ORPHAN MEDIA"


class Command(BaseCommand):
    help = "Report or (with explicit confirmation) delete media files no record references."

    def add_arguments(self, parser):
        parser.add_argument("--min-age-days", type=int, default=DEFAULT_MIN_AGE_DAYS)
        parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
        parser.add_argument("--delete", action="store_true", help="Actually delete eligible files.")
        parser.add_argument("--confirm", default="", help=f'Must equal "{CONFIRMATION}" together with --delete.')
        parser.add_argument("--actor-email", default="", help="Platform admin recorded in the audit event.")

    def handle(self, *args, **options):
        if options["min_age_days"] < 1:
            raise CommandError("--min-age-days must be at least 1.")
        if not 1 <= options["limit"] <= 5000:
            raise CommandError("--limit must be between 1 and 5000.")
        actor_id = 0
        if options["delete"]:
            if options["confirm"] != CONFIRMATION:
                raise CommandError(f'Deletion requires --confirm "{CONFIRMATION}".')
            from apps.accounts.access import is_platform_admin
            from apps.accounts.models import User

            actor = User.objects.filter(email__iexact=options["actor_email"]).first()
            if actor is None or not is_platform_admin(actor):
                raise CommandError("--actor-email must name an active platform admin.")
            actor_id = actor.pk
        report = scan(min_age_days=options["min_age_days"], limit=options["limit"],
                      dry_run=not options["delete"], actor_id=actor_id)
        self.stdout.write(json.dumps(report.summary(), ensure_ascii=False, indent=2))
