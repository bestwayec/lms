from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.tests.models import RashExamPackage
from apps.tests.rash_calibration import approve_calibration, read_calibration, store_calibration


class Command(BaseCommand):
    help = "Validate and optionally store a versioned private RASH calibration dataset."

    def add_arguments(self, parser):
        parser.add_argument("package", type=int)
        parser.add_argument("dataset")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--approve", action="store_true")
        parser.add_argument("--actor", type=int)
        parser.add_argument("--reason", default="")

    def handle(self, *args, **options):
        package = RashExamPackage.objects.filter(pk=options["package"]).first()
        if package is None:
            raise CommandError("RASH package not found.")
        if options["approve"] and not options["apply"]:
            raise CommandError("Use --apply with --approve.")
        actor = None
        if options["approve"]:
            actor = get_user_model().objects.filter(pk=options["actor"], is_superuser=True, is_active=True).first()
            if not actor or not 12 <= len(options["reason"].strip()) <= 500:
                raise CommandError("Select an active superuser and provide an approval evidence reference.")
        try:
            data = read_calibration(options["dataset"], package)
            if options["apply"]:
                calibration = store_calibration(package.pk, data)
                if actor:
                    approve_calibration(calibration.pk, actor, options["reason"])
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(
            f"{data['version']} · {data['eligible_count']} observations · "
            f"{len(data['diagnostics']['warnings'])} item-variation warnings · synthetic={data['synthetic']}"
        )
