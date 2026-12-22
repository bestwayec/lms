"""Validate private RASH manifests and build ordinary GRANDEC assessment records."""

import hashlib
import json
import re
from pathlib import Path

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.essays.models import EssayTopic
from apps.tests.models import Choice, ExamPart, ExamSection, Question, QuestionGroup, RashExamPackage, ReadingPassage, Test
from apps.tests.rash_policy import normalize_short_answer

LIBRARY = {"premium-1": 1, "premium-2": 2, "premium-5": 3, "premium-6": 4}
FRAGMENT = re.compile(r"\[(\d{1,3})\]")
MAX_MANIFEST_BYTES = 1024 * 1024


class PassageInput(serializers.Serializer):
    identifier = serializers.SlugField(max_length=60)
    title = serializers.CharField(max_length=255)
    text = serializers.CharField(max_length=30000, trim_whitespace=False)


class QuestionInput(serializers.Serializer):
    number = serializers.IntegerField(min_value=1, max_value=44)
    page = serializers.IntegerField(min_value=1, max_value=100)
    text = serializers.CharField(max_length=6000, trim_whitespace=False)
    topic = serializers.CharField(max_length=120)
    options = serializers.ListField(child=serializers.CharField(max_length=1500, trim_whitespace=False, allow_blank=True), default=list, max_length=6)
    answers = serializers.ListField(
        child=serializers.ListField(child=serializers.CharField(max_length=300), max_length=8),
        min_length=1, max_length=2,
    )
    subparts = serializers.ListField(child=serializers.CharField(max_length=3000, trim_whitespace=False, allow_blank=True), default=list, max_length=2)
    fragment = serializers.RegexField(r"^[1-9]\d{0,2}$", required=False)
    passage = serializers.SlugField(max_length=60, required=False)
    explanation = serializers.CharField(max_length=6000, default="", allow_blank=True, trim_whitespace=False)
    extraction_status = serializers.CharField(max_length=50, required=False)
    answer_status = serializers.CharField(max_length=50, required=False)
    rich_content = serializers.ListField(child=serializers.CharField(max_length=100), max_length=16, required=False)
    editorial_notes = serializers.ListField(child=serializers.CharField(max_length=200), max_length=12, default=list)


class Manifest(serializers.Serializer):
    identifier = serializers.ChoiceField(choices=tuple(LIBRARY))
    revision = serializers.SlugField(max_length=35)
    source_sha256 = serializers.RegexField(r"^[a-f0-9]{64}$")
    source_pages = serializers.IntegerField(min_value=1, max_value=100)
    attribution = serializers.CharField(max_length=255)
    title = serializers.CharField(max_length=255)
    editorial_issues = serializers.ListField(child=serializers.CharField(max_length=300), max_length=50, allow_empty=True)
    rights_confirmed = serializers.BooleanField(default=False)
    classroom_rights_confirmed = serializers.BooleanField(default=False)
    review_confirmed = serializers.BooleanField(default=False)
    essay_title = serializers.CharField(max_length=250)
    essay_prompt = serializers.CharField(max_length=10000, trim_whitespace=False)
    passages = PassageInput(many=True, min_length=3, max_length=6)
    questions = QuestionInput(many=True, min_length=44, max_length=44)

    def validate(self, data):
        if data["classroom_rights_confirmed"] and not data["rights_confirmed"]:
            raise serializers.ValidationError("Confirm distribution rights before allowing classroom assignment.")
        rows = data["questions"]
        if [row["number"] for row in rows] != list(range(1, 45)):
            raise serializers.ValidationError("Use one row for each question from 1 to 44 in order.")
        passages = {p["identifier"]: p for p in data["passages"]}
        if len(passages) != len(data["passages"]):
            raise serializers.ValidationError("Passage identifiers must be unique.")
        issues = list(data["editorial_issues"])
        for row in rows:
            number = row["number"]
            if row["page"] > data["source_pages"]:
                raise serializers.ValidationError(f"Question {number} refers to a nonexistent page.")
            fields = 2 if number >= 40 else 1
            if len(row["answers"]) != fields or len(row["subparts"]) != (2 if fields == 2 else 0):
                raise serializers.ValidationError(f"Question {number} has incorrect subpart alignment.")
            choices = 4 if number <= 32 else 6 if number <= 35 else 0
            if len(row["options"]) != choices:
                raise serializers.ValidationError(f"Question {number} must have {choices} options.")
            if any(not segment.strip() for segment in row["options"] + row["subparts"]):
                if data["review_confirmed"]:
                    raise serializers.ValidationError(f"Question {number} has missing source text.")
                issues.append(f"Question {number} has missing source text.")
            issues.extend(f"Question {number}: {note}" for note in row["editorial_notes"])
            if any(not accepted for accepted in row["answers"]):
                if data["review_confirmed"]:
                    raise serializers.ValidationError(f"Question {number} requires a verified answer before editorial approval.")
                issues.append(f"Question {number} has an unverified or missing answer.")
            key = row["answers"][0]
            if choices and key and (len(key) != 1 or key[0].upper() not in tuple("ABCDEF"[:choices])):
                raise serializers.ValidationError(f"Question {number} requires one option key from the supplied choices.")
            if any(any("|" in answer or not normalize_short_answer(answer) for answer in group)
                   or len("|".join(group)) > 500 for group in row["answers"]):
                raise serializers.ValidationError(f"Question {number} contains an invalid answer entry.")
            passage = passages.get(row.get("passage"))
            if (18 <= number <= 32 or row.get("fragment")) and not passage:
                raise serializers.ValidationError(f"Question {number} must point to a shared passage.")
            if "passage" in row and not passage:
                raise serializers.ValidationError(f"Question {number} points to an unknown passage.")
            ref = row.get("fragment")
            if ref and FRAGMENT.findall(passage["text"]).count(ref) != 1:
                issues.append(f"Question {number} points to an ambiguous or missing fragment [{ref}].")
        data["editorial_issues"] = list(dict.fromkeys(issues))
        return data


def checked_manifest(path, source):
    path, source = Path(path), Path(source)
    if path.stat().st_size > MAX_MANIFEST_BYTES or source.stat().st_size > 15 * 1024 * 1024:
        raise ValueError("Manifest or source size exceeds the import limit.")
    raw = path.read_bytes()
    serializer = Manifest(data=json.loads(raw))
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    with source.open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != data["source_sha256"]:
            raise ValueError("Source fingerprint does not match the private manifest.")
    from pypdf import PdfReader

    if len(PdfReader(source).pages) != data["source_pages"]:
        raise ValueError("Source page count does not match the private manifest.")
    return data, hashlib.sha256(raw).hexdigest()


@transaction.atomic
def import_practice(data, digest, course, actor, *, full=False, supersede=False):
    """Import a complete, reviewed or review-pending manuscript into a private draft."""
    type(course).objects.select_for_update().get(pk=course.pk)
    mode = RashExamPackage.Mode.FULL if full else RashExamPackage.Mode.PRACTICE
    existing = RashExamPackage.objects.select_for_update().filter(
        identifier=data["identifier"], mode=mode, superseded_at__isnull=True,
    ).first()
    if existing:
        if existing.manifest_digest == digest:
            return existing, False
        if not supersede or existing.revision == data["revision"]:
            raise ValueError("Use a new revision and explicitly supersede the existing unpublished draft.")
        original = Test.objects.select_for_update().get(pk=existing.test_id)
        from apps.courses.models import Homework
        from apps.tests.models import TestAttempt

        if (existing.published_at or original.status != Test.Status.DRAFT or original.course_id != course.pk
                or TestAttempt.objects.filter(test=original).exists() or Homework.objects.filter(test=original).exists()):
            raise ValueError("Only a private draft in this course with no attempts or assignments may be superseded.")
        existing.superseded_at = timezone.now()
        existing.save(update_fields=["superseded_at"])
        original.status = Test.Status.ARCHIVED
        original.save(update_fields=["status", "is_active"])
    mode_suffix = " · RASH to‘liq sinov" if full else " · RASH mashq"
    test = Test.objects.create(
        title=data["title"][:255 - len(mode_suffix)] + mode_suffix,
        course=course, created_by=actor, subject="uzbek", exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=Test.AssessmentCategory.FULL_MOCK if full else Test.AssessmentCategory.NATIONAL_CERT,
        status=Test.Status.DRAFT,
        access_type=Test.AccessType.PRO_ONLY, audience_mode="GROUP_AND_SUBSCRIBERS",
        time_limit_minutes=180, shuffle_questions=False, shuffle_choices=False, show_results_immediately=True,
    )
    essay = EssayTopic.objects.create(title=data["essay_title"], description=data["essay_prompt"], created_by=actor, is_active=False)
    package = RashExamPackage.objects.create(
        identifier=data["identifier"], test=test, revision=data["revision"], source_digest=data["source_sha256"],
        mode=mode, supersedes=existing,
        manifest_digest=digest, attribution=data["attribution"], library_order=LIBRARY[data["identifier"]],
        editorial_issues=data["editorial_issues"], distribution_confirmed=data["rights_confirmed"],
        classroom_distribution_confirmed=data["classroom_rights_confirmed"],
        review_confirmed=data["review_confirmed"], essay_topic=essay,
    )
    section = ExamSection.objects.create(test=test, name="Ona tili va adabiyot", code=ExamSection.LANGUAGE)
    passages = {
        row["identifier"]: ReadingPassage.objects.create(
            test=test, section=section, title=row["title"], content=row["text"], source=data["attribution"],
            order=index, stimulus_ref=row["identifier"],
        ) for index, row in enumerate(data["passages"], 1)
    }
    groups = {}
    field_index = 0
    for row in data["questions"]:
        passage = passages.get(row.get("passage"))
        identifier = (row.get("passage"), next(value for value in (17, 22, 27, 32, 35, 39, 44) if row["number"] <= value))
        if identifier not in groups:
            part = ExamPart.objects.create(section=section, number=str(len(groups) + 1), order=len(groups) + 1)
            groups[identifier] = QuestionGroup.objects.create(part=part, passage=passage)
        for sub_index, accepted in enumerate(row["answers"]):
            field_index += 1
            suffix = "ab"[sub_index] if row["subparts"] else ""
            label = f"{row['number']}{suffix}"
            text = "\n".join((row["text"], f"{suffix}) {row['subparts'][sub_index]}")) if suffix else row["text"]
            question = Question.objects.create(
                test=test, section=section, group=groups[identifier], reading_passage=passage, position=field_index,
                text=text, explanation=row["explanation"], skill_tags=[row["topic"]],
                question_type=Question.QuestionType.SINGLE_CHOICE if row["options"] else Question.QuestionType.TEXT_MATCH,
                correct_text="" if row["options"] else "|".join(accepted),
                config={"number": row["number"], "rash_label": label, "rash_revision": package.revision,
                        "source_page": row["page"], "rash_fragment": row.get("fragment", ""), "topic": row["topic"],
                        **{key: row[key] for key in ("extraction_status", "answer_status", "rich_content", "editorial_notes") if key in row}},
            )
            if row["options"]:
                Choice.objects.bulk_create([
                    Choice(question=question, text=choice, position=index + 1,
                           is_correct=bool(accepted) and accepted[0].upper() == "ABCDEF"[index])
                    for index, choice in enumerate(row["options"])
                ])
    if full:
        writing = ExamSection.objects.create(test=test, name="Esse", code=ExamSection.WRITING, order=2)
        part = ExamPart.objects.create(section=writing, number="1", order=1)
        group = QuestionGroup.objects.create(part=part)
        Question.objects.create(
            test=test, section=writing, group=group, position=field_index + 1,
            text=essay.description, question_type=Question.QuestionType.WRITTEN, points=24,
            config={"number": 45, "rash_label": "45", "rash_revision": package.revision},
        )
    return package, True
