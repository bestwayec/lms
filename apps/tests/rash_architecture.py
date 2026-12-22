"""RASH-only Uzbek Language architecture, safe legacy conversion, and revision control.

Enforces that Uzbek Language & Literature (``subject="uzbek"``) examinations use
RASH-compatible modes (RASH Practice without mandatory essay, or Full RASH Mock
with 24-point essay assessment) across creation and attempt flows, without
mutating historical ordinary test results or regressing other subjects.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import AdministrativeAuditEvent
from apps.essays.models import EssayTopic
from apps.tests.models import (
    Choice,
    ExamPart,
    ExamSection,
    GapBlank,
    Question,
    QuestionGroup,
    RashExamPackage,
    ReadingPassage,
    Test,
    TestAttempt,
)
from apps.tests.rash_policy import RUBRIC_VERSION, package_for

UZBEK_SUBJECT = "uzbek"
RASCH_ELIGIBLE_SUBJECTS = frozenset({"uzbek", "chemistry", "biology", "law"})
UZBEK_RASH_MODES = (RashExamPackage.Mode.PRACTICE, RashExamPackage.Mode.FULL)
ENGLISH_EXAM_TYPES = frozenset({
    Test.ExamType.IELTS_ACADEMIC,
    Test.ExamType.IELTS_GENERAL,
    Test.ExamType.CEFR_MULTILEVEL,
})
FORBIDDEN_UZBEK_EXAM_TYPES = ENGLISH_EXAM_TYPES


class UzbekRashModeError(ValueError):
    """Raised when an Uzbek examination violates RASH-only mode requirements."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def is_uzbek_subject(subject: str | None) -> bool:
    return (subject or "").strip().lower() == UZBEK_SUBJECT


_ENGLISH_ALIASES = frozenset({
    "english",
    "ielts",
    "ielts_academic",
    "ielts_general",
    "cefr",
    "multilevel",
    "cefr_multilevel",
    "english_reading",
    "english_listening",
    "english_writing",
    "english_speaking",
})


def is_english_assessment(test_or_subject: Any, *, exam_type: str | None = None) -> bool:
    """Identify English examinations even when historical Tests defaulted subject='uzbek'.

    Never convert IELTS Academic, IELTS General, CEFR Multilevel, or English
    skill assessments to Rasch automatically.
    """
    if isinstance(test_or_subject, str) or test_or_subject is None:
        norm_subj = (test_or_subject or "").strip().lower()
        norm_exam = (exam_type or "").strip().lower()
    else:
        norm_subj = (getattr(test_or_subject, "subject", "") or "").strip().lower()
        norm_exam = (exam_type or getattr(test_or_subject, "exam_type", "") or "").strip().lower()
    if norm_exam in ENGLISH_EXAM_TYPES or norm_exam in _ENGLISH_ALIASES:
        return True
    return norm_subj in _ENGLISH_ALIASES or norm_subj.startswith("english_")


def assessment_subject(test: Test) -> str:
    return "english" if is_english_assessment(test) else test.subject


def assessment_subject_filter(subject: str, prefix: str = "") -> Q:
    """Query equivalent of the explicit English profile precedence."""
    matching_subject = Q(**{f"{prefix}subject": subject})
    english_profile = Q(**{f"{prefix}exam_type__in": ENGLISH_EXAM_TYPES})
    return matching_subject | english_profile if subject == "english" else matching_subject & ~english_profile


def answers_released_filter(attempt_prefix: str = "") -> Q:
    """Whether the correct answers of an attempt are already visible to its student.

    ``attempt_prefix`` is the relation path to the attempt from the filtered
    queryset (``""`` on ``TestAttempt``, ``"attempt__"`` on ``StudentAnswer``).

    A test that publishes results at once releases them on submission. A
    practice attempt releases every explanation inline while it is still open,
    so its mistakes are reviewable even when the test withholds its key.
    """
    return Q(**{f"{attempt_prefix}test__show_results_immediately": True}) | Q(
        **{f"{attempt_prefix}mode": TestAttempt.Mode.PRACTICE}
    )


def answers_released(attempt) -> bool:
    """Instance-level twin of :func:`answers_released_filter`."""
    return bool(getattr(attempt.test, "show_results_immediately", False)) or (
        getattr(attempt, "mode", None) == TestAttempt.Mode.PRACTICE
    )


def resolve_uzbek_rash_mode(
    subject: str | None,
    *,
    exam_type: str | None = None,
    assessment_category: str | None = None,
    rash_mode: str | None = None,
    strict_mode: bool = False,
) -> tuple[str, str, str | None]:
    """Normalize and validate RASH-only mode settings for Uzbek examinations.

    Non-Uzbek subjects pass through unchanged. For ``subject="uzbek"``:
    - Incompatible English exam modes (IELTS, CEFR) are rejected.
    - Explicit ``rash_mode`` must be ``"practice"`` or ``"full"``.
    - ``exam_type`` is enforced to ``Test.ExamType.NATIONAL_CERT``.
    - ``assessment_category`` maps ``full`` -> ``full_mock`` and ``practice`` ->
      ``national_cert`` (preserving ``attestation`` / ``topic_test`` only when
      ``strict_mode`` is False and no ``rash_mode`` was requested).
    """
    norm_exam = (exam_type or "").strip().lower()
    norm_cat = (assessment_category or "").strip().lower()
    norm_mode = (rash_mode or "").strip().lower() or None

    if not is_uzbek_subject(subject):
        if is_english_assessment(subject, exam_type=norm_exam) and norm_mode in UZBEK_RASH_MODES:
            raise UzbekRashModeError(
                "english_excluded_from_rasch",
                "Ingliz tili (IELTS / CEFR / Multilevel) avtomatik Rasch hisoblashiga kiritilmaydi.",
            )
        return norm_exam or Test.ExamType.GENERAL, norm_cat or Test.AssessmentCategory.CLASSROOM_QUIZ, None

    if norm_exam in FORBIDDEN_UZBEK_EXAM_TYPES:
        raise UzbekRashModeError(
            "uzbek_rash_mode_only",
            "Ona tili va adabiyot imtihonlari faqat RASH (Milliy Sertifikat) rejimida yaratiladi.",
        )

    if norm_mode is not None and norm_mode not in UZBEK_RASH_MODES:
        raise UzbekRashModeError(
            "invalid_rash_mode",
            "RASH rejimi faqat 'practice' (mashq) yoki 'full' (to'liq sinov) bo'lishi kerak.",
        )

    if strict_mode and norm_exam and norm_exam not in (Test.ExamType.NATIONAL_CERT,):
        raise UzbekRashModeError(
            "uzbek_rash_mode_only",
            "Ona tili va adabiyot imtihonlari uchun faqat RASH (national_cert) turi ruxsat etiladi.",
        )

    if norm_mode == RashExamPackage.Mode.FULL or norm_cat == Test.AssessmentCategory.FULL_MOCK:
        resolved_mode = RashExamPackage.Mode.FULL
        resolved_cat = Test.AssessmentCategory.FULL_MOCK
    elif norm_mode == RashExamPackage.Mode.PRACTICE:
        resolved_mode = RashExamPackage.Mode.PRACTICE
        resolved_cat = Test.AssessmentCategory.NATIONAL_CERT
    elif norm_cat in (Test.AssessmentCategory.ATTESTATION, Test.AssessmentCategory.TOPIC_TEST):
        resolved_mode = RashExamPackage.Mode.PRACTICE
        resolved_cat = norm_cat
    else:
        resolved_mode = RashExamPackage.Mode.PRACTICE
        resolved_cat = Test.AssessmentCategory.NATIONAL_CERT

    return Test.ExamType.NATIONAL_CERT, resolved_cat, resolved_mode


def resolve_subject_rasch_profile(
    subject: str | None,
    *,
    exam_type: str | None = None,
    assessment_category: str | None = None,
    rash_mode: str | None = None,
) -> dict[str, Any]:
    """Return subject-aware assessment configuration across all 5 GRANDEC subjects.

    - Uzbek: RASH Practice or Full Mock (with 24-pt essay).
    - Chemistry, Biology, Law: configurable Rasch Practice / National Certificate Mock (NO Uzbek essay).
    - Attestation: stays independently configurable (official rules unless Rasch practice requested).
    - English: excluded from Rasch (`english_excluded=True`, rejects forced Rasch modes).
    """
    norm_subj = (subject or "").strip().lower() or UZBEK_SUBJECT
    norm_exam = (exam_type or "").strip().lower()
    norm_cat = (assessment_category or "").strip().lower()
    norm_mode = (rash_mode or "").strip().lower() or None

    if is_english_assessment(norm_subj, exam_type=norm_exam):
        if norm_mode in UZBEK_RASH_MODES:
            raise UzbekRashModeError(
                "english_excluded_from_rasch",
                "Ingliz tili (IELTS / CEFR Multilevel) mustaqil baholash tizimiga ega va Rasch rejimiga o'tkazilmaydi.",
            )
        return {
            "subject": "english" if norm_subj == "english" else norm_subj,
            "english_excluded": True,
            "rasch_eligible": False,
            "profile_key": "ms_english" if norm_exam == Test.ExamType.CEFR_MULTILEVEL else norm_exam,
            "requires_essay": False,
            "official_national_equivalence": False,
        }

    if norm_cat == Test.AssessmentCategory.ATTESTATION:
        return {
            "subject": norm_subj,
            "english_excluded": False,
            "rasch_eligible": norm_subj in RASCH_ELIGIBLE_SUBJECTS and norm_mode in UZBEK_RASH_MODES,
            "profile_key": "attestation_general",
            "mode": norm_mode or "practice",
            "requires_essay": False,
            "scoring_note": "Attestation uses official configurable criteria; Rasch is enabled only for practice when explicitly requested.",
            "official_national_equivalence": False,
        }

    from apps.tests.rash_subjects import requires_written_essay, spec_for_subject

    spec = spec_for_subject(norm_subj)
    if spec is None:
        return {
            "subject": norm_subj,
            "english_excluded": False,
            "rasch_eligible": False,
            "profile_key": "",
            "requires_essay": False,
            "official_national_equivalence": False,
        }

    mode = RashExamPackage.Mode.FULL if (norm_mode == RashExamPackage.Mode.FULL or norm_cat == Test.AssessmentCategory.FULL_MOCK) else RashExamPackage.Mode.PRACTICE
    return {
        "subject": norm_subj,
        "english_excluded": False,
        "rasch_eligible": True,
        "profile_key": spec.profile_key,
        "mode": mode,
        "requires_essay": requires_written_essay(norm_subj, mode),
        "supports_partial_credit": spec.supports_partial_credit,
        "default_time_minutes": spec.default_time_minutes,
        "official_national_equivalence": False,
    }


def enforce_uzbek_attempt_mode(test: Test) -> None:
    """Enforce valid RASH invariants on managed packages while never breaking English tests without packages."""
    from apps.tests.rash_policy import package_for

    pkg = package_for(test)
    if pkg is None:
        return
    if is_english_assessment(test):
        raise UzbekRashModeError(
            "english_excluded_from_rasch",
            "Ingliz tili (IELTS / CEFR) imtihoniga Rasch paketi biriktirilishi mumkin emas.",
        )
    if test.subject == UZBEK_SUBJECT and (test.exam_type != Test.ExamType.NATIONAL_CERT or pkg.mode not in UZBEK_RASH_MODES):
        raise UzbekRashModeError(
            "uzbek_rash_mode_only",
            "Ona tili va adabiyot imtihoni noto'g'ri formatda sozlangan; faqat RASH rejimi ruxsat etiladi.",
        )
    if pkg.mode not in UZBEK_RASH_MODES or test.subject not in RASCH_ELIGIBLE_SUBJECTS:
        raise UzbekRashModeError(
            "invalid_rash_package_subject",
            "Rasch paketi faqat mos keluvchi fanlar va RASH rejimlari uchun qo'llaniladi.",
        )


def _content_digest(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _legacy_conversion_analysis(legacy_test: Test, *, mode: str) -> dict[str, Any]:
    questions = list(
        legacy_test.questions.select_related("reading_passage", "section")
        .prefetch_related("choices", "gap_blanks")
        .order_by("position", "pk")
    )
    objective = [q for q in questions if q.question_type != Question.QuestionType.WRITTEN]
    written = [q for q in questions if q.question_type == Question.QuestionType.WRITTEN]
    issues: list[str] = []
    if not objective:
        issues.append("Legacy test contains no objective questions.")
    if len(objective) != 49:
        issues.append(
            f"Converted draft has {len(objective)} objective fields (standard RASH structure requires 49 fields across 44 questions)."
        )
    missing_keys = 0
    for q in objective:
        if q.choices.exists():
            if not any(c.is_correct for c in q.choices.all()):
                missing_keys += 1
        elif not (q.correct_text or "").strip() and not q.gap_blanks.exists():
            missing_keys += 1
    if missing_keys:
        issues.append(f"{missing_keys} converted question(s) are missing verified answer keys.")
    if mode == RashExamPackage.Mode.FULL and not written:
        issues.append("Full RASH mock requires an essay prompt (question 45); a draft topic placeholder was attached.")
    return {
        "legacy_test_id": legacy_test.pk,
        "legacy_title": legacy_test.title,
        "legacy_attempts_preserved": legacy_test.attempts.count(),
        "objective_fields": len(objective),
        "written_questions": len(written),
        "passages_count": legacy_test.passages.count(),
        "mode": mode,
        "issues": issues,
    }


@transaction.atomic
def convert_legacy_uzbek_test_to_rash(
    legacy_test: Test,
    actor,
    *,
    mode: str = RashExamPackage.Mode.PRACTICE,
    dry_run: bool = True,
    essay_title: str = "",
    essay_prompt: str = "",
) -> dict[str, Any]:
    """Safely convert a legacy Uzbek Test into a new draft RASH Test + RashExamPackage.

    The original legacy Test and all of its historical TestAttempt / Result records
    remain completely untouched and readable.
    """
    if is_english_assessment(legacy_test):
        raise UzbekRashModeError(
            "english_excluded_from_rasch",
            "Ingliz tili (IELTS / CEFR) testlari RASH formatiga avtomatik o'tkazilmaydi.",
        )
    if not is_uzbek_subject(legacy_test.subject):
        raise UzbekRashModeError("not_uzbek_test", "Faqat ona tili va adabiyot testlarini RASH formatiga o'tkazish mumkin.")
    if mode not in UZBEK_RASH_MODES:
        raise UzbekRashModeError("invalid_rash_mode", "RASH rejimi faqat 'practice' yoki 'full' bo'lishi mumkin.")
    if package_for(legacy_test) is not None:
        raise UzbekRashModeError("already_rash_package", "Bu test allaqachon RASH paketi sifatida ro'yxatdan o'tgan.")

    summary = _legacy_conversion_analysis(legacy_test, mode=mode)
    if dry_run:
        return {"dry_run": True, "created": False, **summary}

    questions = list(
        legacy_test.questions.select_related("reading_passage", "section")
        .prefetch_related("choices", "gap_blanks")
        .order_by("position", "pk")
    )
    objective = [q for q in questions if q.question_type != Question.QuestionType.WRITTEN]
    written = [q for q in questions if q.question_type == Question.QuestionType.WRITTEN]

    identifier = f"legacy-{legacy_test.pk}"
    digest = _content_digest({
        "legacy_test_id": legacy_test.pk,
        "mode": mode,
        "title": legacy_test.title,
        "question_signatures": [
            (q.pk, q.text, q.correct_text, [(c.text, c.is_correct) for c in q.choices.all()])
            for q in questions
        ],
    })
    previous = RashExamPackage.objects.select_related("test").filter(
        identifier=identifier, mode=mode, superseded_at__isnull=True,
    ).first()
    if previous is not None and previous.source_digest == digest:
        return {
            "dry_run": False,
            "created": False,
            "reused": True,
            "new_test_id": previous.test_id,
            "package_id": previous.pk,
            "revision": previous.revision,
            **summary,
        }

    mode_suffix = " · RASH to‘liq sinov" if mode == RashExamPackage.Mode.FULL else " · RASH mashq"
    new_title = legacy_test.title[: 255 - len(mode_suffix)] + mode_suffix
    new_test = Test.objects.create(
        course=legacy_test.course,
        created_by=actor,
        title=new_title,
        description=legacy_test.description,
        subject=UZBEK_SUBJECT,
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=(
            Test.AssessmentCategory.FULL_MOCK
            if mode == RashExamPackage.Mode.FULL
            else Test.AssessmentCategory.NATIONAL_CERT
        ),
        status=Test.Status.DRAFT,
        access_type=legacy_test.access_type,
        audience_mode=legacy_test.audience_mode,
        time_limit_minutes=legacy_test.time_limit_minutes or 180,
        shuffle_questions=False,
        shuffle_choices=False,
        show_results_immediately=True,
    )

    topic_title = (essay_title or f"{legacy_test.title[:200]} — Esse")[:250]
    topic_prompt = essay_prompt or (written[0].text if written else "Berilgan mavzu bo'yicha 250–350 so'zli esse yozing.")
    essay = EssayTopic.objects.create(
        title=topic_title,
        description=topic_prompt,
        subject=UZBEK_SUBJECT,
        created_by=actor,
        is_active=False,
    )

    existing_count = RashExamPackage.objects.filter(identifier=identifier, mode=mode).count()
    revision = f"legacy-v{existing_count + 1}"
    if previous is not None:
        if previous.published_at or previous.test.attempts.filter(is_preview=False).exists():
            identifier = f"legacy-{legacy_test.pk}-{int(timezone.now().timestamp())}"
            previous = None
        else:
            previous.superseded_at = timezone.now()
            previous.save(update_fields=["superseded_at"])
            previous.test.status = Test.Status.ARCHIVED
            previous.test.is_active = False
            previous.test.save(update_fields=["status", "is_active"])

    package = RashExamPackage.objects.create(
        identifier=identifier,
        test=new_test,
        mode=mode,
        source_origin=RashExamPackage.SourceOrigin.LEGACY_CONVERSION,
        revision=revision,
        source_digest=digest,
        manifest_digest=digest,
        attribution=f"Converted from legacy test #{legacy_test.pk}",
        library_order=100,
        editorial_issues=summary["issues"],
        distribution_confirmed=False,
        classroom_distribution_confirmed=False,
        review_confirmed=False,
        supersedes=previous,
        essay_topic=essay,
    )

    section = ExamSection.objects.create(test=new_test, name="Ona tili va adabiyot", code=ExamSection.LANGUAGE, order=1)
    passage_map: dict[int, ReadingPassage] = {}
    for idx, p in enumerate(legacy_test.passages.order_by("order", "pk"), start=1):
        passage_map[p.pk] = ReadingPassage.objects.create(
            test=new_test,
            section=section,
            title=p.title,
            content=p.content,
            source=p.source,
            order=idx,
            stimulus_ref=p.stimulus_ref or f"passage-{idx}",
        )

    groups: dict[int | None, QuestionGroup] = {}
    for pos, src in enumerate(objective, start=1):
        passage = passage_map.get(src.reading_passage_id)
        group_key = passage.pk if passage else None
        if group_key not in groups:
            part = ExamPart.objects.create(section=section, number=str(len(groups) + 1), order=len(groups) + 1)
            groups[group_key] = QuestionGroup.objects.create(part=part, passage=passage)
        choices = list(src.choices.order_by("position", "pk"))
        is_choice = bool(choices)
        text_answers = [b.answer_text for b in src.gap_blanks.all() if b.answer_text]
        correct_text = src.correct_text or "|".join(text_answers)
        topic = (src.config or {}).get("topic") or (src.skill_tags[0] if src.skill_tags else "aralash")
        q_config = {
            **(src.config or {}),
            "number": pos,
            "rash_label": (src.config or {}).get("rash_label") or str(pos),
            "rash_revision": revision,
            "topic": topic,
            "legacy_question_id": src.pk,
        }
        cloned = Question.objects.create(
            test=new_test,
            section=section,
            group=groups[group_key],
            reading_passage=passage,
            position=pos,
            text=src.text,
            explanation=src.explanation,
            skill_tags=src.skill_tags or [topic],
            question_type=Question.QuestionType.SINGLE_CHOICE if is_choice else Question.QuestionType.TEXT_MATCH,
            correct_text="" if is_choice else correct_text,
            points=1,
            config=q_config,
        )
        if is_choice:
            Choice.objects.bulk_create([
                Choice(question=cloned, text=c.text, position=i, is_correct=c.is_correct)
                for i, c in enumerate(choices, start=1)
            ])

    if mode == RashExamPackage.Mode.FULL:
        writing = ExamSection.objects.create(test=new_test, name="Esse", code=ExamSection.WRITING, order=2)
        part = ExamPart.objects.create(section=writing, number="1", order=1)
        group = QuestionGroup.objects.create(part=part)
        Question.objects.create(
            test=new_test,
            section=writing,
            group=group,
            position=len(objective) + 1,
            text=essay.description,
            question_type=Question.QuestionType.WRITTEN,
            points=24,
            config={"number": 45, "rash_label": "45", "rash_revision": revision, "rubric_version": RUBRIC_VERSION},
        )

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=new_test.pk,
        action="rash.legacy_converted",
        reason=f"Safe non-destructive conversion from legacy test #{legacy_test.pk}",
        details={"legacy_test_id": legacy_test.pk, "package_id": package.pk, "mode": mode, "issues": summary["issues"]},
    )

    return {
        "dry_run": False,
        "created": True,
        "new_test_id": new_test.pk,
        "package_id": package.pk,
        "identifier": package.identifier,
        "revision": package.revision,
        **summary,
    }


def _next_revision_label(current: str) -> str:
    if "-r" in current:
        prefix, tail = current.rsplit("-r", 1)
        if tail.isdigit():
            return f"{prefix}-r{int(tail) + 1}"
    return f"{current}-r2"


@transaction.atomic
def create_rash_revision(
    published_test: Test,
    actor,
    *,
    reason: str = "",
    new_revision: str = "",
) -> tuple[Test, RashExamPackage]:
    """Create a new editable draft revision from a published RASH examination.

    Preserves the published examination, all historical attempts, historical answer
    keys, historical grading policy, and source passage associations intact.
    """
    source_test = Test.objects.select_for_update().get(pk=published_test.pk)
    source_pkg = RashExamPackage.objects.select_for_update().filter(test=source_test).first()
    if source_pkg is None:
        raise UzbekRashModeError("not_rash_package", "Bu imtihon RASH versiyalash paketiga ega emas.")
    if source_pkg.superseded_at is not None:
        raise UzbekRashModeError("revision_already_superseded", "Ushbu versiya allaqachon yangi versiya bilan almashtirilgan.")

    revision_label = (new_revision or _next_revision_label(source_pkg.revision))[:64]

    new_test = Test.objects.create(
        course=source_test.course,
        created_by=actor,
        title=source_test.title,
        description=source_test.description,
        subject=source_test.subject,
        exam_type=source_test.exam_type,
        assessment_category=source_test.assessment_category,
        status=Test.Status.DRAFT,
        access_type=source_test.access_type,
        audience_mode=source_test.audience_mode,
        time_limit_minutes=source_test.time_limit_minutes,
        max_attempts=source_test.max_attempts,
        shuffle_questions=False,
        shuffle_choices=False,
        show_results_immediately=source_test.show_results_immediately,
    )

    # Clone sections, passages, parts, groups, questions, choices, and gap blanks
    section_map: dict[int, ExamSection] = {}
    for sec in source_test.sections.order_by("order", "pk"):
        section_map[sec.pk] = ExamSection.objects.create(
            test=new_test, name=sec.name, code=sec.code, order=sec.order,
            duration_minutes=sec.duration_minutes, weight=sec.weight,
        )

    passage_map: dict[int, ReadingPassage] = {}
    for p in source_test.passages.order_by("order", "pk"):
        passage_map[p.pk] = ReadingPassage.objects.create(
            test=new_test,
            section=section_map.get(p.section_id),
            title=p.title,
            content=p.content,
            source=p.source,
            order=p.order,
            stimulus_ref=p.stimulus_ref,
        )

    group_map: dict[int, QuestionGroup] = {}
    for sec in source_test.sections.order_by("order", "pk"):
        new_sec = section_map[sec.pk]
        for part in sec.parts.order_by("order", "pk"):
            new_part = ExamPart.objects.create(
                section=new_sec, number=part.number, title=part.title, order=part.order,
            )
            for grp in part.groups.order_by("order", "pk"):
                group_map[grp.pk] = QuestionGroup.objects.create(
                    part=new_part,
                    title=grp.title,
                    instructions=grp.instructions,
                    passage=passage_map.get(grp.passage_id),
                    options_label=grp.options_label,
                    each_option_once=grp.each_option_once,
                    order=grp.order,
                )

    for q in source_test.questions.prefetch_related("choices", "gap_blanks").order_by("position", "pk"):
        cfg = dict(q.config or {})
        cfg["rash_revision"] = revision_label
        cloned_q = Question.objects.create(
            test=new_test,
            section=section_map.get(q.section_id),
            group=group_map.get(q.group_id),
            reading_passage=passage_map.get(q.reading_passage_id),
            position=q.position,
            text=q.text,
            explanation=q.explanation,
            skill_tags=list(q.skill_tags or []),
            question_type=q.question_type,
            correct_text=q.correct_text,
            points=q.points,
            config=cfg,
        )
        choices = list(q.choices.order_by("position", "pk"))
        if choices:
            Choice.objects.bulk_create([
                Choice(question=cloned_q, text=c.text, position=c.position, is_correct=c.is_correct)
                for c in choices
            ])
        blanks = list(q.gap_blanks.order_by("position", "pk"))
        if blanks:
            GapBlank.objects.bulk_create([
                GapBlank(question=cloned_q, position=b.position, answer_text=b.answer_text)
                for b in blanks
            ])

    # Mark prior package superseded so unique active constraint stays intact,
    # while keeping source_test + attempts + results + keys 100% preserved!
    source_pkg.superseded_at = timezone.now()
    source_pkg.save(update_fields=["superseded_at"])

    digest = _content_digest({
        "parent_package_id": source_pkg.pk,
        "revision": revision_label,
        "test_id": new_test.pk,
    })
    new_pkg = RashExamPackage.objects.create(
        identifier=source_pkg.identifier,
        test=new_test,
        subject=source_pkg.subject,
        profile_key=source_pkg.profile_key,
        mode=source_pkg.mode,
        source_origin=source_pkg.source_origin,
        revision=revision_label,
        source_digest=source_pkg.source_digest,
        manifest_digest=digest,
        attribution=source_pkg.attribution,
        library_order=source_pkg.library_order,
        editorial_issues=list(source_pkg.editorial_issues or []),
        scoring_policy=dict(source_pkg.scoring_policy or {}),
        distribution_confirmed=source_pkg.distribution_confirmed,
        classroom_distribution_confirmed=source_pkg.classroom_distribution_confirmed,
        review_confirmed=False,
        supersedes=source_pkg,
        essay_topic=source_pkg.essay_topic,
    )

    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=new_test.pk,
        action="rash.revision_created",
        reason=(reason or f"New RASH revision {revision_label} branched from test #{source_test.pk}")[:500],
        details={
            "previous_test_id": source_test.pk,
            "previous_package_id": source_pkg.pk,
            "new_package_id": new_pkg.pk,
            "revision": revision_label,
        },
    )
    return new_test, new_pkg


def list_rash_revisions(test: Test) -> list[dict[str, Any]]:
    """Return chronological revision history for a RASH examination."""
    pkg = package_for(test)
    if pkg is None:
        return []
    packages = (
        RashExamPackage.objects.filter(identifier=pkg.identifier, mode=pkg.mode)
        .select_related("test")
        .order_by("pk")
    )
    return [
        {
            "package_id": row.pk,
            "test_id": row.test_id,
            "identifier": row.identifier,
            "mode": row.mode,
            "revision": row.revision,
            "source_origin": row.source_origin,
            "status": row.test.status,
            "is_current": row.superseded_at is None,
            "published_at": row.published_at.isoformat() if row.published_at else None,
            "superseded_at": row.superseded_at.isoformat() if row.superseded_at else None,
            "attempts_count": row.test.attempts.filter(is_preview=False).count(),
            "editorial_issues_count": len(row.editorial_issues or []),
        }
        for row in packages
    ]


def audit_historical_english_subject_ambiguities() -> dict[str, Any]:
    """Read-only audit of legacy Tests whose subject='uzbek' conflicts with an English exam_type."""
    mislabeled_tests = list(
        Test.objects.filter(
            subject=UZBEK_SUBJECT,
            exam_type__in=ENGLISH_EXAM_TYPES,
        )
        .values("id", "title", "subject", "exam_type", "assessment_category", "status")
        .order_by("id")
    )
    english_packages = list(
        RashExamPackage.objects.filter(
            Q(test__exam_type__in=ENGLISH_EXAM_TYPES) | Q(test__subject="english") | Q(subject="english")
        )
        .values("id", "identifier", "test_id", "subject", "test__exam_type", "mode")
        .order_by("id")
    )
    return {
        "mislabeled_uzbek_english_tests_count": len(mislabeled_tests),
        "mislabeled_uzbek_english_tests": mislabeled_tests,
        "english_linked_rash_packages_count": len(english_packages),
        "english_linked_rash_packages": english_packages,
    }
