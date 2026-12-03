"""Safely convert a legacy Uzbek Test into a new draft RASH Test + RashExamPackage."""

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User
from apps.tests.models import RashExamPackage, Test
from apps.tests.rash_architecture import UzbekRashModeError, convert_legacy_uzbek_test_to_rash


class Command(BaseCommand):
    help = "Non-destructively convert a legacy Uzbek test into a RASH draft package (dry-run by default)."

    def add_arguments(self, parser):
        parser.add_argument("test_id", type=int)
        parser.add_argument("--actor", type=int, required=True)
        parser.add_argument("--mode", choices=[RashExamPackage.Mode.PRACTICE, RashExamPackage.Mode.FULL], default=RashExamPackage.Mode.PRACTICE)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--essay-title", default="")
        parser.add_argument("--essay-prompt", default="")

    def handle(self, *args, **options):
        test = Test.objects.filter(pk=options["test_id"]).first()
        if test is None:
            raise CommandError(f"Test #{options['test_id']} not found.")
        actor = User.objects.filter(pk=options["actor"], is_active=True).first()
        if actor is None:
            raise CommandError(f"Active actor #{options['actor']} not found.")
        try:
            report = convert_legacy_uzbek_test_to_rash(
                test,
                actor,
                mode=options["mode"],
                dry_run=not options["apply"],
                essay_title=options["essay_title"],
                essay_prompt=options["essay_prompt"],
            )
        except UzbekRashModeError as exc:
            raise CommandError(str(exc)) from exc
        if report["dry_run"]:
            self.stdout.write(
                f"DRY-RUN legacy test #{report['legacy_test_id']}: {report['objective_fields']} objective fields, "
                f"{report['legacy_attempts_preserved']} historical attempts preserved, {len(report['issues'])} issues."
            )
        else:
            self.stdout.write(
                f"CREATED RASH draft test #{report['new_test_id']} (package #{report['package_id']}, "
                f"revision={report['revision']}); legacy test #{report['legacy_test_id']} untouched."
            )
