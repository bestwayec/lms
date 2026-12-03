from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import ValidationError

from apps.courses.models import Course
from apps.tests.rash_import import checked_manifest, import_practice


class Command(BaseCommand):
    help = "Validate a private RASH content manifest. Use --apply to create one unpublished draft."

    def add_arguments(self, parser):
        parser.add_argument("manifest")
        parser.add_argument("source_pdf")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--full-draft", action="store_true")
        parser.add_argument("--supersede-unreleased", action="store_true")
        parser.add_argument("--course", type=int)
        parser.add_argument("--owner", type=int)

    def handle(self, *args, **options):
        try:
            data, digest = checked_manifest(options["manifest"], options["source_pdf"])
        except (ValueError, OSError, ValidationError) as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f"{data['identifier']} · 44 numbered questions · 49 answer fields · 1 essay · {data['source_pages']} pages")
        self.stdout.write(f"Editorial issues: {len(data['editorial_issues'])}")
        for issue in data["editorial_issues"]:
            self.stdout.write(issue)
        if not options["apply"]:
            return
        owner = get_user_model().objects.filter(pk=options["owner"], is_active=True).first()
        course = Course.objects.filter(pk=options["course"], teacher=owner).first() if owner else None
        if not owner or not course or owner.role not in ("teacher", "admin"):
            raise CommandError("Select an active teacher or administrator and a course they own.")
        try:
            package, created = import_practice(data, digest, course, owner, full=options["full_draft"],
                                               supersede=options["supersede_unreleased"])
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(f"{'Created draft' if created else 'Already imported'} {package.identifier} (test {package.test_id})")
