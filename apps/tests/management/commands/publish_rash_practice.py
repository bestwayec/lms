from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.tests.models import RashExamPackage, Test


class Command(BaseCommand):
    help = "Publish an editorially approved RASH package. Full mocks require an explicit provisional release."

    def add_arguments(self, parser):
        parser.add_argument("identifier")
        parser.add_argument("--manifest-sha256", required=True)
        parser.add_argument("--actor", required=True, type=int)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--provisional-full", action="store_true")

    @transaction.atomic
    def handle(self, *args, **options):
        reason = options["reason"].strip()
        if not 10 <= len(reason) <= 500:
            raise CommandError("Provide a reason of 10 to 500 characters.")
        actor = get_user_model().objects.filter(pk=options["actor"], is_superuser=True, is_active=True).first()
        if not actor:
            raise CommandError("Record the active superadmin approving publication.")
        full = options["provisional_full"]
        mode = RashExamPackage.Mode.FULL if full else RashExamPackage.Mode.PRACTICE
        package = RashExamPackage.objects.select_for_update().filter(identifier=options["identifier"], mode=mode).first()
        if not package and not full and RashExamPackage.objects.filter(
            identifier=options["identifier"], mode=RashExamPackage.Mode.FULL,
        ).exists():
            raise CommandError("Full mocks require --provisional-full while the scoring calibration is pending.")
        if not package or package.manifest_digest != options["manifest_sha256"]:
            raise CommandError("The approved manifest fingerprint does not match this package.")
        test = Test.objects.select_for_update().get(pk=package.test_id)
        if not package.is_ready:
            raise CommandError("Editorial validation and distribution rights must both be confirmed.")
        if test.status == Test.Status.PUBLISHED and package.is_released:
            self.stdout.write(f"Already published {package.identifier}.")
            return
        if test.status != Test.Status.DRAFT or test.questions.count() != (50 if full else 49) or test.subject != "uzbek" or test.exam_type != Test.ExamType.NATIONAL_CERT:
            raise CommandError("The package must be a complete unpublished Uzbek National Certificate draft.")
        test.status = Test.Status.PUBLISHED
        test.save(update_fields=["status", "is_active"])
        package.published_at = timezone.now()
        package.save(update_fields=["published_at"])
        AdministrativeAuditEvent.objects.create(
            actor_id=actor.pk, subject_id=test.pk, action="rash.full_published" if full else "rash.practice_published", reason=reason,
            details={"identifier": package.identifier, "revision": package.revision, "sha256": package.manifest_digest,
                     "provisional_full": full},
        )
        self.stdout.write(f"Published {package.identifier} (test {test.pk}).")
