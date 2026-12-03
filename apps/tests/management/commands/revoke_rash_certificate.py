from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.certificates.services.rash import revoke_rash_certificate


class Command(BaseCommand):
    help = "Revoke a GRANDEC mock certificate and retain its public verification record."

    def add_arguments(self, parser):
        parser.add_argument("number")
        parser.add_argument("--actor", required=True, type=int)
        parser.add_argument("--reason", required=True)

    def handle(self, *args, **options):
        actor = get_user_model().objects.filter(pk=options["actor"], is_active=True, is_superuser=True).first()
        if not actor:
            raise CommandError("Select an active superuser.")
        try:
            cert = revoke_rash_certificate(options["number"], actor, options["reason"])
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f"{cert.certificate_number}: {cert.status}")
