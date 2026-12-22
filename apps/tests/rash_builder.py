"""Smart RASH Builder 2.0 backend service for authorized teachers and administrators.

Provides:
- Standard 44-question / 49-field RASH scaffold (Practice and Full Mock)
- Rich RASH authoring draft save/update (passages, fragments, MCQ A-D, matching A-F,
  short answers with approved alternatives, independent a/b subparts, essay topic,
  rich-content metadata, configurable duration)
- Strict pre-publication validation (numbering, keys, duplicates, broken passages/fragments,
  incomplete multipart questions)
- Safe revision creation when editing a published RASH exam
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.essays.models import EssayTopic
from apps.tests.models import (
    Choice,
    ExamPart,
    ExamSection,
    Question,
    QuestionGroup,
    RashExamPackage,
    ReadingPassage,
    Test,
    TestAttempt,
)
from apps.tests.rash_architecture import create_rash_revision
from apps.tests.rash_policy import RUBRIC_VERSION, package_for
from apps.tests.rash_universal_import import (
    MANIFEST_SCHEMA_VERSION,
    RESERVED_PREMIUM_IDS,
    export_rash_manifest,
    validate_universal_manifest,
)

UZBEK_TOPICS_DEFAULT = (
    "fonetika", "imlo", "leksikologiya", "morfologiya", "sintaksis",
    "punktuatsiya", "uslubiyat", "matn_tahlili", "adabiyot", "sheriy_tahlil",
)


class RashBuilderError(ValueError):
    def __init__(self, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.extra = extra


def build_rash_scaffold(
    *,
    mode: str = RashExamPackage.Mode.PRACTICE,
    title: str = "Yangi RASH imtihoni",
    identifier: str = "teacher-rash-draft",
) -> dict[str, Any]:
    """Generate an empty, structurally valid 44-question / 49-field RASH scaffold."""
    if mode not in (RashExamPackage.Mode.PRACTICE, RashExamPackage.Mode.FULL):
        raise RashBuilderError("invalid_mode", "RASH rejimi 'practice' yoki 'full' bo'lishi kerak.")
    passages = [
        {
            "identifier": "ilmiy-matn",
            "title": "1-matn (Ilmiy-ommabop matn)",
            "kind": "informational",
            "text": "[1] Birinchi parcha matnini shu yerga kiriting.\n[2] Ikkinchi parcha matnini shu yerga kiriting.",
        },
        {
            "identifier": "badiiy-matn",
            "title": "2-matn (Badiiy matn)",
            "kind": "literary",
            "text": "[1] Badiiy matnning birinchi parchasi.\n[2] Badiiy matnning ikkinchi parchasi.",
        },
        {
            "identifier": "gazal-sher",
            "title": "3-matn (G'azal / She'riy parcha)",
            "kind": "ghazal",
            "text": "[1] Birinchi bayt yoki band.\n[2] Ikkinchi bayt yoki band.",
        },
    ]
    questions = []
    for num in range(1, 45):
        if num <= 17:
            q = {
                "number": num, "page": 1, "text": f"{num}-savol matni",
                "topic": UZBEK_TOPICS_DEFAULT[(num - 1) % len(UZBEK_TOPICS_DEFAULT)],
                "options": ["A variant", "B variant", "C variant", "D variant"],
                "answers": [[]], "explanation": "",
            }
        elif num <= 32:
            passage_id = passages[(num - 18) // 5]["identifier"]
            q = {
                "number": num, "page": 2, "text": f"{num}-savol (matn tahlili)",
                "topic": "matn_tahlili" if num <= 22 else ("adabiyot" if num <= 27 else "sheriy_tahlil"),
                "passage": passage_id,
                **({"fragment": "1"} if num in (18, 23, 28) else {}),
                "options": ["A variant", "B variant", "C variant", "D variant"],
                "answers": [[]], "explanation": "",
            }
        elif num <= 35:
            q = {
                "number": num, "page": 3, "text": f"{num}-moslashtirish savoli (A–F)",
                "topic": "grammatika",
                "options": [f"{letter} variant" for letter in "ABCDEF"],
                "answers": [[]], "explanation": "",
            }
        elif num <= 39:
            q = {
                "number": num, "page": 3, "text": f"{num}-qisqa javobli savol",
                "topic": "punktuatsiya" if num in (36, 37) else "sintaksis",
                "options": [], "answers": [[]], "explanation": "",
            }
        else:
            q = {
                "number": num, "page": 4, "text": f"{num}-ikki qismli (a/b) topshiriq",
                "topic": "sintaksis" if num < 43 else "uslubiyat",
                "options": [], "subparts": ["a) Birinchi kichik topshiriq", "b) Ikkinchi kichik topshiriq"],
                "answers": [[], []], "explanation": "",
            }
        questions.append(q)

    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "identifier": identifier,
        "mode": mode,
        "revision": "builder-v1",
        "title": title,
        "time_limit_minutes": 180,
        "attribution": "Teacher-authored RASH examination",
        "essay_title": f"{title} — Esse mavzusi",
        "essay_prompt": "Mavzu yuzasidan 250–350 so'zdan iborat tahliliy esse yozing.",
        "passages": passages,
        "questions": questions,
    }


@transaction.atomic
def save_rash_builder_draft(
    actor,
    payload: dict[str, Any],
    *,
    test: Test | None = None,
) -> dict[str, Any]:
    """Create or update a teacher/admin-authored RASH examination draft.

    If ``test`` is already published or has real attempts/assignments, callers must
    branch a new revision via ``create_rash_revision`` (or pass ``create_revision=True``),
    guaranteeing completed attempts and historical answer keys are never silently altered.
    """
    mode = str(payload.get("mode") or RashExamPackage.Mode.PRACTICE).strip().lower()
    if mode not in (RashExamPackage.Mode.PRACTICE, RashExamPackage.Mode.FULL):
        raise RashBuilderError("invalid_mode", "RASH rejimi 'practice' yoki 'full' bo'lishi kerak.")

    if test is not None:
        test = Test.objects.select_for_update().get(pk=test.pk)
        existing_pkg = RashExamPackage.objects.select_for_update().filter(test=test).first()
        if existing_pkg and existing_pkg.source_origin == RashExamPackage.SourceOrigin.MANIFEST:
            raise RashBuilderError("rash_manifest_immutable", "Rasmiy manifest paketini builder orqali o'zgartirib bo'lmaydi.")
        from apps.courses.models import Homework

        locked = (
            test.status == Test.Status.PUBLISHED
            or TestAttempt.objects.filter(test=test, is_preview=False).exists()
            or Homework.objects.filter(test=test, status=Homework.Status.ACTIVE).exists()
        )
        if locked:
            if not payload.get("create_revision"):
                raise RashBuilderError(
                    "published_revision_required",
                    "Nashr qilingan yoki urinishlari mavjud RASH imtihonini tahrirlash uchun yangi versiya (revision) yarating.",
                )
            test, existing_pkg = create_rash_revision(
                test, actor, reason=str(payload.get("revision_reason") or "Teacher edited published RASH exam"),
            )
    else:
        existing_pkg = None

    raw_id = str(payload.get("identifier") or (existing_pkg.identifier if existing_pkg else "")).strip().lower()
    if not raw_id:
        raw_id = f"teacher-{actor.pk}-rash-{int(timezone.now().timestamp())}"
    if raw_id in RESERVED_PREMIUM_IDS:
        raise RashBuilderError("reserved_identifier", "Premium 1/2/5/6 identifikatorlari faqat egasi manifesti uchun band.")
    if test is None and RashExamPackage.objects.filter(identifier=raw_id, mode=mode, superseded_at__isnull=True).exists():
        base_id = raw_id[:48]
        suffix_n = 2
        while RashExamPackage.objects.filter(identifier=f"{base_id}-{suffix_n}", mode=mode, superseded_at__isnull=True).exists():
            suffix_n += 1
        raw_id = f"{base_id}-{suffix_n}"

    normalized = {
        **payload,
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "identifier": raw_id,
        "mode": mode,
        "revision": str(payload.get("revision") or (existing_pkg.revision if existing_pkg else "builder-v1"))[:64],
    }
    validation = validate_universal_manifest(
        normalized,
        allow_reserved_premium=False,
        require_complete_44=False,
    )
    if validation["blocking_errors"]:
        raise RashBuilderError(
            "invalid_rash_structure",
            validation["blocking_errors"][0],
            blocking_errors=validation["blocking_errors"],
            editorial_issues=validation["editorial_issues"],
        )

    duration = int(normalized.get("time_limit_minutes", 180) or 180)
    title = str(normalized["title"]).strip()[:255]
    digest = hashlib.sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()

    if test is None:
        from apps.tests.mock_service import _get_or_create_mock_course

        test = Test.objects.create(
            course=_get_or_create_mock_course(actor),
            created_by=actor,
            title=title,
            subject="uzbek",
            exam_type=Test.ExamType.NATIONAL_CERT,
            assessment_category=(
                Test.AssessmentCategory.FULL_MOCK
                if mode == RashExamPackage.Mode.FULL
                else Test.AssessmentCategory.NATIONAL_CERT
            ),
            status=Test.Status.DRAFT,
            access_type=Test.AccessType.STUDENTS_ONLY,
            audience_mode=Test.AudienceMode.GROUP_ONLY,
            time_limit_minutes=duration,
            shuffle_questions=False,
            shuffle_choices=False,
            show_results_immediately=True,
        )
        essay = EssayTopic.objects.create(
            title=str(normalized.get("essay_title") or f"{title} — Esse")[:250],
            description=str(normalized.get("essay_prompt") or "Mavzu bo'yicha esse yozing.")[:10000],
            subject="uzbek",
            created_by=actor,
            is_active=False,
        )
        existing_pkg = RashExamPackage.objects.create(
            identifier=raw_id,
            test=test,
            mode=mode,
            source_origin=RashExamPackage.SourceOrigin.BUILDER,
            revision=normalized["revision"],
            source_digest=digest,
            manifest_digest=digest,
            attribution=str(normalized.get("attribution") or f"Authored by {actor.get_full_name() or actor.email}")[:255],
            library_order=100,
            editorial_issues=validation["editorial_issues"],
            scoring_policy=dict(normalized.get("scoring_policy") or {}),
            distribution_confirmed=True,
            classroom_distribution_confirmed=True,
            review_confirmed=not validation["editorial_issues"],
            essay_topic=essay,
        )
    else:
        TestAttempt.objects.filter(test=test, is_preview=True).delete()
        test.questions.all().delete()
        test.passages.all().delete()
        test.sections.all().delete()
        test.title = title
        test.time_limit_minutes = duration
        test.assessment_category = (
            Test.AssessmentCategory.FULL_MOCK
            if mode == RashExamPackage.Mode.FULL
            else Test.AssessmentCategory.NATIONAL_CERT
        )
        test.status = Test.Status.DRAFT
        test.save(update_fields=["title", "time_limit_minutes", "assessment_category", "status", "updated_at"])
        if existing_pkg is not None:
            existing_pkg.mode = mode
            existing_pkg.revision = normalized["revision"]
            existing_pkg.manifest_digest = digest
            existing_pkg.editorial_issues = validation["editorial_issues"]
            existing_pkg.scoring_policy = dict(normalized.get("scoring_policy") or existing_pkg.scoring_policy or {})
            existing_pkg.review_confirmed = not validation["editorial_issues"]
            existing_pkg.save(update_fields=[
                "mode", "revision", "manifest_digest", "editorial_issues", "scoring_policy", "review_confirmed",
            ])
            if existing_pkg.essay_topic_id:
                existing_pkg.essay_topic.title = str(normalized.get("essay_title") or existing_pkg.essay_topic.title)[:250]
                existing_pkg.essay_topic.description = str(normalized.get("essay_prompt") or existing_pkg.essay_topic.description)[:10000]
                existing_pkg.essay_topic.save(update_fields=["title", "description"])

    # Build canonical CD sections / passages / questions
    section = ExamSection.objects.create(test=test, name="Ona tili va adabiyot", code=ExamSection.LANGUAGE, order=1)
    passages = {
        row["identifier"]: ReadingPassage.objects.create(
            test=test,
            section=section,
            title=str(row.get("title") or row["identifier"])[:255],
            content=str(row.get("text") or ""),
            source=existing_pkg.attribution if existing_pkg else "",
            order=idx,
            stimulus_ref=row["identifier"],
        )
        for idx, row in enumerate(normalized.get("passages") or [], start=1)
    }

    groups: dict[tuple[str | None, int], QuestionGroup] = {}
    field_index = 0
    for row in sorted(normalized.get("questions") or [], key=lambda item: int(item["number"])):
        num = int(row["number"])
        passage = passages.get(row.get("passage"))
        group_key = (row.get("passage"), next((v for v in (17, 22, 27, 32, 35, 39, 44) if num <= v), 44))
        if group_key not in groups:
            part = ExamPart.objects.create(section=section, number=str(len(groups) + 1), order=len(groups) + 1)
            groups[group_key] = QuestionGroup.objects.create(part=part, passage=passage)
        options = list(row.get("options") or [])
        subparts = list(row.get("subparts") or [])
        expected_fields = 2 if num >= 40 else 1
        answers = list(row.get("answers") or ([[]] * expected_fields))
        topic = str(row.get("topic") or "aralash")[:120]

        for sub_idx, accepted in enumerate(answers):
            field_index += 1
            suffix = "ab"[sub_idx] if subparts else ""
            label = f"{num}{suffix}"
            if suffix:
                raw_sub = str(subparts[sub_idx]).strip()
                if len(raw_sub) >= 2 and raw_sub[0].lower() == suffix and raw_sub[1] in (")", ".", ":"):
                    raw_sub = raw_sub[2:].strip()
                text = "\n".join((row["text"], f"{suffix}) {raw_sub}"))
            else:
                text = row["text"]
            q_cfg = {
                "number": num,
                "rash_label": label,
                "rash_revision": existing_pkg.revision if existing_pkg else "builder-v1",
                "source_page": int(row.get("page") or 1),
                "rash_fragment": str(row.get("fragment") or ""),
                "topic": topic,
                "rich_content": list(row.get("rich_content") or []),
            }
            question = Question.objects.create(
                test=test,
                section=section,
                group=groups[group_key],
                reading_passage=passage,
                position=field_index,
                text=text,
                explanation=str(row.get("explanation") or ""),
                skill_tags=[topic],
                question_type=Question.QuestionType.SINGLE_CHOICE if options else Question.QuestionType.TEXT_MATCH,
                correct_text="" if options else "|".join(str(a).strip() for a in accepted),
                config=q_cfg,
            )
            if options:
                Choice.objects.bulk_create([
                    Choice(
                        question=question,
                        text=choice,
                        position=opt_idx + 1,
                        is_correct=bool(accepted) and str(accepted[0]).strip().upper() == "ABCDEF"[opt_idx],
                    )
                    for opt_idx, choice in enumerate(options)
                ])

    if mode == RashExamPackage.Mode.FULL and existing_pkg is not None and existing_pkg.essay_topic_id:
        writing = ExamSection.objects.create(test=test, name="Esse", code=ExamSection.WRITING, order=2)
        part = ExamPart.objects.create(section=writing, number="1", order=1)
        group = QuestionGroup.objects.create(part=part)
        Question.objects.create(
            test=test,
            section=writing,
            group=group,
            position=field_index + 1,
            text=existing_pkg.essay_topic.description,
            question_type=Question.QuestionType.WRITTEN,
            points=24,
            config={"number": 45, "rash_label": "45", "rash_revision": existing_pkg.revision, "rubric_version": RUBRIC_VERSION},
        )

    exported = export_rash_manifest(test)
    return {
        "test_id": test.pk,
        "package_id": existing_pkg.pk if existing_pkg else None,
        "status": test.status,
        "manifest": exported,
        "validation": validate_universal_manifest(exported, allow_reserved_premium=False, require_complete_44=True),
    }


@transaction.atomic
def publish_rash_builder_test(actor, test: Test) -> dict[str, Any]:
    """Validate and publish a teacher/admin-authored RASH Builder examination."""
    test = Test.objects.select_for_update().get(pk=test.pk)
    pkg = package_for(test)
    if pkg is None:
        raise RashBuilderError("not_rash_package", "Bu imtihon RASH paketi emas.")
    if pkg.source_origin == RashExamPackage.SourceOrigin.STUDIO_PACKAGE and test.subject != "uzbek":
        raise RashBuilderError("rash_studio_review_required", "Ushbu imtihonni Smart Builder orqali ko‘rib chiqing va nashr qiling.")
    if pkg.source_origin == RashExamPackage.SourceOrigin.MANIFEST:
        raise RashBuilderError(
            "rash_manifest_required",
            "Rasmiy Premium manifest paketlari faqat superadmin publish_rash_practice buyrug'i orqali nashr qilinadi.",
        )

    manifest = export_rash_manifest(test)
    validation = validate_universal_manifest(manifest, allow_reserved_premium=False, require_complete_44=True)
    if not validation["valid"] or validation["editorial_issues"]:
        raise RashBuilderError(
            "rash_publish_validation_failed",
            "RASH imtihonini nashr qilishdan oldin barcha strukturaviy va javob kaliti xatolarini tuzating.",
            blocking_errors=validation["blocking_errors"],
            editorial_issues=validation["editorial_issues"],
        )

    pkg.editorial_issues = []
    pkg.review_confirmed = True
    pkg.distribution_confirmed = True
    pkg.published_at = timezone.now()
    pkg.save(update_fields=["editorial_issues", "review_confirmed", "distribution_confirmed", "published_at"])
    test.status = Test.Status.PUBLISHED
    test.is_active = True
    test.save(update_fields=["status", "is_active", "updated_at"])

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=pkg.pk,
        action="rash.builder_published",
        reason=f"Published teacher-authored RASH exam {pkg.identifier} ({pkg.revision})",
        details={"test_id": test.pk, "mode": pkg.mode},
    )
    return {"published": True, "test_id": test.pk, "package_id": pkg.pk, "revision": pkg.revision}
