from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.notifications.rash_cards import enqueue_group_summary


class Command(BaseCommand):
    help = "Queue aggregate RASH outcomes for the originating classroom's verified Telegram group."

    def add_arguments(self, parser):
        parser.add_argument("assignment", type=int)
        parser.add_argument("--teacher", required=True, type=int)

    def handle(self, *args, **options):
        teacher = get_user_model().objects.filter(pk=options["teacher"], is_active=True, role="teacher").first()
        if teacher is None:
            raise CommandError("Select the active classroom teacher.")
        try:
            row = enqueue_group_summary(options["assignment"], teacher)
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write("Queued aggregate summary." if row else "Summary was already queued.")
