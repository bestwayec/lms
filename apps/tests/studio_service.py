"""Teacher Studio — save, validate, publish, assign and analyse tests.

Editor blocks map onto the existing CD-format models, no new tables:

    block            → ExamPart + QuestionGroup (one each), inside an ExamSection
    block.passage    → ReadingPassage (shared when several blocks use the same text)
    block.audio_path → ExamPart.audio      block.image_path → QuestionGroup.image
    mcq / matching   → Question(MULTIPLE_CHOICE / MATCHING) + Choice rows
    tfng             → Question(TRUE_FALSE_NOT_GIVEN) + 3 Choice rows
    gap / short      → Question(INLINE_GAP_FILL) + GapBlank rows (one per accepted answer)

Studio tests therefore run on the same CD exam engine (and the same scoring)
as the imported mocks. Assignment reuses ``courses.Homework``.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import statistics
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import transaction
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent
from apps.tests.models import (
    Choice,
    ExamPart,
    ExamSection,
    GapBlank,
    Question,
    QuestionGroup,
    RashExamPackage,
    ReadingPassage,
    StudentAnswer,
    StudioDraftRevision,
    Test,
    TestAttempt,
)
from apps.tests.studio_parser import (
    BLOCK_TYPES,
    LETTERS,
    SECTIONS,
    TF_LABELS,
    YN_LABELS,
    GAP_RE,
    gap_context,
    gap_sentence,
    normalize_choices,
    normalize_letter,
    normalize_tf,
)

MAX_BLOCKS = 60
MAX_QUESTIONS = 300
MAX_DRAFT_REVISIONS = 20
MAX_OPTIONS = 12
AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".ogg"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}  # no SVG: it can carry scripts
MAX_AUDIO_BYTES = 40 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
AUDIO_PREFIX = "exams/audio/"
IMAGE_PREFIX = "exams/images/"
STUDIO_SUBJECTS = {"uzbek", "english", "biology", "chemistry", "law"}
# Ona tili & Adabiyot topic taxonomy (stable codes; labels are translated in the UI).
# Stored per question in Question.config["topic"] — no schema change.
TOPICS_BY_SUBJECT: dict[str, tuple[str, ...]] = {
    "uzbek": (
        "fonetika",
        "leksikologiya",
        "morfologiya",
        "sintaksis",
        "imlo",
        "punktuatsiya",
        "uslubiyat",
        "matn_tahlili",
        "adabiyot",
        "sheriy_tahlil",
        "grammatika",
        "yozma_nutq",
        "milliy_sertifikat",
        "aralash",
    ),
}
# Topic areas for analytics roll-up (Learning Path, Uzbek subject center).
TOPIC_AREAS: dict[str, str] = {
    "fonetika": "grammar", "leksikologiya": "grammar", "morfologiya": "grammar", "sintaksis": "grammar",
    "grammatika": "grammar", "imlo": "spelling", "punktuatsiya": "spelling", "uslubiyat": "grammar",
    "matn_tahlili": "reading", "adabiyot": "literature", "sheriy_tahlil": "literature",
    "yozma_nutq": "writing", "milliy_sertifikat": "mixed", "aralash": "mixed",
}
ALL_TOPICS = frozenset(t for ts in TOPICS_BY_SUBJECT.values() for t in ts)
SECTION_NAMES = {"GENERAL": "Test", "READING": "Reading", "LISTENING": "Listening"}
FLAG_FAIL_RATE = 60.0  # item flagged when more than this % of students failed it
TYPE_TO_QTYPE = {
    "mcq": Question.QuestionType.MULTIPLE_CHOICE,
    "tfng": Question.QuestionType.TRUE_FALSE_NOT_GIVEN,
    "matching": Question.QuestionType.MATCHING,
    "gap": Question.QuestionType.INLINE_GAP_FILL,
    "short": Question.QuestionType.INLINE_GAP_FILL,
    "written": Question.QuestionType.WRITTEN,
    "multipart": Question.QuestionType.DUAL_OPEN_CALC,
}
WRITTEN_WORDS_MAX = 2000
IMPORT_COORDINATES = ("source_number", "source_document", "source_page")


class StudioError(ValueError):
    """Bad input. ``code`` is machine-readable; the UI translates it."""

    def __init__(self, code: str, message: str = "", **extra: Any) -> None:
        super().__init__(message or code)
        self.code = code
        self.extra = extra


class StudioConflict(StudioError):
    """The test can no longer be rebuilt (students already answered it)."""


# ---------------------------------------------------------------------------
# Permissions
# ---------------------------------------------------------------------------
def is_teacher(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and user.is_active
        and (getattr(user, "role", None) == "teacher" or is_platform_admin(user))
    )


def owns_test(user, test: Test) -> bool:
    if is_platform_admin(user):
        return True
    if test.created_by_id == user.id:
        return True
    course = getattr(test, "course", None)
    return bool(course and course.teacher_id == user.id)


def teacher_tests(user):
    qs = Test.objects.all()
    if not is_platform_admin(user):
        qs = qs.filter(created_by=user)
    return qs


def real_attempts(test: Test):
    """Attempts that count: finished, not teacher previews."""
    return TestAttempt.objects.filter(
        test=test,
        is_preview=False,
        voided_at__isnull=True,
        status__in=[TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT, TestAttempt.Status.PENDING_GRADING],
    )


# ---------------------------------------------------------------------------
# Block normalisation
# ---------------------------------------------------------------------------
def _s(value: Any, limit: int = 5000) -> str:
    return str(value if value is not None else "").replace("\r\n", "\n").strip()[:limit]


def _media_path(value: Any, prefix: str) -> str:
    path = _s(value, 300).lstrip("/")
    if not path:
        return ""
    if ".." in path or "\\" in path or not path.startswith(prefix):
        raise StudioError("bad_media_path")
    if not default_storage.exists(path):
        raise StudioError("media_not_found")
    return path


def normalize_blocks(raw_blocks: Any) -> list[dict[str, Any]]:
    """Clean editor blocks. Gap questions are always re-derived from the gap text."""
    if not isinstance(raw_blocks, list):
        raise StudioError("blocks_required")
    if len(raw_blocks) > MAX_BLOCKS:
        raise StudioError("too_many_blocks")
    blocks: list[dict[str, Any]] = []
    total_questions = 0
    for raw in raw_blocks:
        if not isinstance(raw, dict):
            raise StudioError("bad_block")
        btype = raw.get("type")
        if btype not in BLOCK_TYPES:
            raise StudioError("bad_block_type")
        section = raw.get("section") if raw.get("section") in SECTIONS else "GENERAL"
        raw_qs = raw.get("questions") if isinstance(raw.get("questions"), list) else []
        block = {
            "type": btype,
            "section": section,
            "title": _s(raw.get("title"), 255),
            "topic": raw.get("topic") if raw.get("topic") in ALL_TOPICS else "",
            "instructions": _s(raw.get("instructions"), 3000),
            "passage": _s(raw.get("passage"), 30000),
            "gap_text": _s(raw.get("gap_text"), 30000),
            "audio_path": _media_path(raw.get("audio_path"), AUDIO_PREFIX),
            "image_path": _media_path(raw.get("image_path"), IMAGE_PREFIX),
            "options": [_s(o, 500) for o in (raw.get("options") or [])][:MAX_OPTIONS]
            if isinstance(raw.get("options"), list)
            else [],
            "questions": [],
        }
        sref = _s(raw.get("stimulus_ref"), 80)
        if sref:
            block["stimulus_ref"] = sref
        if btype == "tfng":
            block["options"] = list(YN_LABELS if block["options"][:1] == ["YES"] else TF_LABELS)
        if btype == "gap":
            by_number = {}
            for q in raw_qs:
                if isinstance(q, dict):
                    try:
                        by_number[int(q.get("number"))] = _s(q.get("answer"), 500)
                    except (TypeError, ValueError):
                        continue
            for m in GAP_RE.finditer(block["gap_text"]):
                num = int(m.group(1))
                block["questions"].append(
                    {
                        "number": num,
                        "text": gap_sentence(block["gap_text"], num),
                        "options": [],
                        "answer": by_number.get(num) or _s(m.group(2), 500),
                    }
                )
        else:
            for q in raw_qs:
                if not isinstance(q, dict):
                    raise StudioError("bad_question")
                try:
                    number = int(q.get("number"))
                except (TypeError, ValueError):
                    raise StudioError("bad_question_number") from None
                if not 1 <= number <= 999:
                    raise StudioError("bad_question_number")
                opts = q.get("options") if btype == "mcq" and isinstance(q.get("options"), list) else []
                points = 1
                try:
                    points = int(q.get("points") or 1)
                    if points < 1 or points > 100:
                        points = 1
                except (TypeError, ValueError):
                    points = 1
                item = {
                    "number": number,
                    "text": _s(q.get("text"), 3000),
                    "options": [_s(o, 500) for o in opts][:MAX_OPTIONS],
                    "answer": "" if btype == "written" else _s(q.get("answer"), 500),
                    "points": points,
                    "explanation": _s(q.get("explanation"), 3000),
                }
                if btype == "written":
                    item["min_words"] = _word_bound(q.get("min_words"))
                    item["max_words"] = _word_bound(q.get("max_words"))
                elif btype == "multipart":
                    subparts = (
                        [_s(sp, 500) for sp in (q.get("subparts") or [])[:2]]
                        if isinstance(q.get("subparts"), list)
                        else []
                    )
                    raw_ans = q.get("answers") if isinstance(q.get("answers"), list) else []
                    ans_pair = [_s(a, 500) for a in raw_ans[:2]]
                    if not ans_pair and item["answer"]:
                        parts = item["answer"].split("|", 1)
                        ans_pair = [parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""]
                    while len(ans_pair) < 2:
                        ans_pair.append("")
                    item["subparts"] = subparts
                    item["answers"] = ans_pair
                    if not item["answer"] and any(ans_pair):
                        item["answer"] = "|".join(a for a in ans_pair if a)[:500]
                item.update({key: q[key] for key in IMPORT_COORDINATES if type(q.get(key)) is int and 1 <= q[key] <= 999})
                block["questions"].append(item)
        total_questions += len(block["questions"])
        blocks.append(block)
    if total_questions > MAX_QUESTIONS:
        raise StudioError("too_many_questions")
    return blocks


def _word_bound(value: Any) -> int:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return number if 0 < number <= WRITTEN_WORDS_MAX else 0


def _answers(value: str) -> list[str]:
    return [a.strip() for a in value.split("|") if a.strip()]


def validate_blocks(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every problem that must be fixed before publishing, one entry each.

    ``{"block": i, "number": n | None, "option": k | None, "code": ...}``
    """
    issues: list[dict[str, Any]] = []

    def add(block: int, code: str, number: int | None = None, option: int | None = None) -> None:
        issues.append({"block": block, "number": number, "option": option, "code": code})

    if not blocks:
        add(-1, "no_blocks")
    seen: dict[int, int] = {}
    for bi, b in enumerate(blocks):
        if not b["questions"]:
            add(bi, "gap_no_markers" if b["type"] == "gap" else "no_questions")
        if b["section"] == "LISTENING" and not (b.get("audio_path") or b.get("audio_url")):
            add(bi, "audio_missing")
        if b["type"] == "matching":
            if len(b["options"]) < 2:
                add(bi, "too_few_options")
            for oi, opt in enumerate(b["options"]):
                if not opt:
                    add(bi, "empty_option", option=oi)
        for q in b["questions"]:
            n = q["number"]
            if n in seen:
                add(bi, "duplicate_number", n)
            seen[n] = bi
            if b["type"] not in ("gap",) and not q["text"]:
                add(bi, "empty_question", n)
            if b["type"] == "written":
                if q.get("min_words") and q.get("max_words") and q["min_words"] > q["max_words"]:
                    add(bi, "word_limits", n)
                continue  # graded by the teacher / Essay Studio: no answer key
            if b["type"] == "mcq":
                if len(q["options"]) < 2:
                    add(bi, "too_few_options", n)
                for oi, opt in enumerate(q["options"]):
                    if not opt:
                        add(bi, "empty_option", n, oi)
                non_empty = [o.strip().lower() for o in q["options"] if o.strip()]
                if len(non_empty) != len(set(non_empty)):
                    add(bi, "duplicate_option", n)
                if not normalize_choices(q["answer"], len(q["options"])):
                    add(bi, "missing_answer", n)
            elif b["type"] == "matching":
                non_empty = [o.strip().lower() for o in b["options"] if o.strip()]
                if len(non_empty) != len(set(non_empty)):
                    add(bi, "duplicate_option")
                if not normalize_letter(q["answer"], len(b["options"])):
                    add(bi, "missing_answer", n)
            elif b["type"] == "tfng":
                if not normalize_tf(q["answer"], b["options"]):
                    add(bi, "missing_answer", n)
            elif b["type"] == "multipart":
                subparts = q.get("subparts") or []
                if len(subparts) < 2 or any(not str(sp).strip() for sp in subparts[:2]):
                    add(bi, "empty_subpart", n)
                ans_pair = q.get("answers") or []
                if len(ans_pair) < 2 or not all(str(a).strip() for a in ans_pair[:2]):
                    if not _answers(q["answer"]):
                        add(bi, "missing_answer", n)
            elif not _answers(q["answer"]):
                add(bi, "missing_answer", n)
    return issues


# ---------------------------------------------------------------------------
# Save / load
# ---------------------------------------------------------------------------
# Who may take a Studio test. Default: only students the teacher assigns it
# to (free for them). Opening it to subscribers or everyone is an explicit
# teacher choice — never the default.
STUDIO_AUDIENCES = {
    "GROUP_ONLY": ("STUDENTS_ONLY", "GROUP_ONLY"),
    "GROUP_AND_SUBSCRIBERS": ("PUBLIC", "GROUP_AND_SUBSCRIBERS"),
    "PUBLIC_FREE": ("PUBLIC", "PUBLIC_FREE"),
}
DEFAULT_STUDIO_AUDIENCE = "GROUP_ONLY"


@dataclass
class TestMeta:
    title: str
    subject: str
    time_limit_minutes: int
    description: str
    audience: str | None = None  # None = keep (update) / default (create)
    assessment_category: str | None = None
    available_from: datetime | None = None
    available_until: datetime | None = None


def _meta(payload: dict[str, Any]) -> TestMeta:
    from django.utils.dateparse import parse_datetime

    title = _s(payload.get("title"), 255)
    if not title:
        raise StudioError("title_required")
    subject = _s(payload.get("subject"), 20).lower() or "uzbek"
    if subject not in STUDIO_SUBJECTS:
        raise StudioError("bad_subject")
    try:
        minutes = int(payload.get("time_limit_minutes") or 0)
    except (TypeError, ValueError):
        raise StudioError("bad_time_limit") from None
    if not 0 <= minutes <= 600:
        raise StudioError("bad_time_limit")
    audience = payload.get("audience")
    if audience is not None and audience not in STUDIO_AUDIENCES:
        raise StudioError("bad_audience")

    category = payload.get("assessment_category")
    if category:
        valid_cats = {c[0] for c in Test.AssessmentCategory.choices}
        if category not in valid_cats:
            category = Test.AssessmentCategory.CLASSROOM_QUIZ
    else:
        category = Test.AssessmentCategory.CLASSROOM_QUIZ

    avail_from = None
    if payload.get("available_from"):
        try:
            avail_from = parse_datetime(str(payload["available_from"]))
        except Exception:
            avail_from = None

    avail_until = None
    if payload.get("available_until"):
        try:
            avail_until = parse_datetime(str(payload["available_until"]))
        except Exception:
            avail_until = None

    return TestMeta(
        title=title,
        subject=subject,
        time_limit_minutes=minutes,
        description=_s(payload.get("description"), 2000),
        audience=audience,
        assessment_category=category,
        available_from=avail_from,
        available_until=avail_until,
    )


def _apply_audience(test: Test, audience: str) -> None:
    test.access_type, test.audience_mode = STUDIO_AUDIENCES[audience]


def studio_audience(test: Test) -> str:
    from apps.tests.access_policy import normalize_audience_mode

    mode = normalize_audience_mode(test)
    return mode if mode in STUDIO_AUDIENCES else "GROUP_ONLY"


def is_studio_test(test: Test) -> bool:
    """Every question was written by the Studio (an empty test counts too)."""
    return not test.questions.exclude(config__has_key="studio_type").exists()


def has_real_answers(test: Test) -> bool:
    return TestAttempt.objects.filter(test=test, is_preview=False).exists()


def has_live_assignments(test: Test) -> bool:
    from apps.courses.models import Homework

    return Homework.objects.filter(test=test, status=Homework.Status.ACTIVE).exists()


def _clear_content(test: Test) -> None:
    # Preview attempts only (checked by the caller): their answers go with the questions.
    TestAttempt.objects.filter(test=test, is_preview=True).delete()
    test.questions.all().delete()
    test.passages.all().delete()
    test.sections.all().delete()  # cascades parts and groups


def _build_content(test: Test, blocks: list[dict[str, Any]]) -> None:
    sections: dict[str, ExamSection] = {}
    part_counter: dict[str, int] = defaultdict(int)
    passages: dict[str, ReadingPassage] = {}
    order = {code: i for i, code in enumerate(SECTIONS, start=1)}

    for bi, b in enumerate(blocks, start=1):
        code = b["section"]
        section = sections.get(code)
        if section is None:
            section = ExamSection.objects.create(
                test=test, code=code, name=SECTION_NAMES[code], order=order[code]
            )
            sections[code] = section
        part_counter[code] += 1
        part = ExamPart.objects.create(
            section=section,
            number=str(part_counter[code]),
            title=b["title"],
            order=bi,
        )
        if b["audio_path"]:
            part.audio.name = b["audio_path"]
            part.save(update_fields=["audio"])

        passage_text = b["passage"]
        if b["type"] == "gap":
            passage_text = "\n\n".join(p for p in (b["passage"], gap_context(b["gap_text"])) if p)
        passage = None
        if passage_text:
            sref = str(b.get("stimulus_ref") or "").strip()
            pkey = f"ref:{sref}" if sref else f"txt:{passage_text}"
            passage = passages.get(pkey)
            if passage is None:
                passage = ReadingPassage.objects.create(
                    test=test,
                    section=section,
                    title=b["title"],
                    content=passage_text,
                    stimulus_ref=sref[:80],
                    order=bi,
                )
                passages[pkey] = passage

        group = QuestionGroup.objects.create(
            part=part,
            title=b["title"],
            instructions=b["instructions"],
            passage=passage,
            # The exam screen lists shared matching options only under a label.
            options_label=f"A–{LETTERS[len(b['options']) - 1]}" if b["type"] == "matching" and b["options"] else "",
            each_option_once=False,
            order=1,
        )
        if b["image_path"]:
            group.image.name = b["image_path"]
            group.save(update_fields=["image"])

        for qi, q in enumerate(b["questions"]):
            config: dict[str, Any] = {"number": q["number"], "studio_type": b["type"]}
            config.update({key: q[key] for key in IMPORT_COORDINATES if key in q})
            if b.get("topic"):
                config["topic"] = b["topic"]
            if b["type"] == "written":
                for bound in ("min_words", "max_words"):
                    if q.get(bound):
                        config[bound] = q[bound]
            if b["type"] == "multipart" and q.get("subparts"):
                config["subparts"] = list(q["subparts"])
            if b["type"] == "gap" and qi == 0:
                # Answers stripped: Question.config is sent to students as-is.
                config["studio_gap_text"] = GAP_RE.sub(lambda m: f"[{m.group(1)}]", b["gap_text"])
            multipart_answers = list(q.get("answers") or [])
            if b["type"] == "multipart" and not multipart_answers and q.get("answer"):
                parts = q["answer"].split("|", 1)
                multipart_answers = [parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""]
            correct_text = ""
            if b["type"] == "multipart" and multipart_answers:
                a0 = str(multipart_answers[0] if len(multipart_answers) > 0 else "").strip()
                a1 = str(multipart_answers[1] if len(multipart_answers) > 1 else "").strip()
                correct_text = f"{a0}|{a1}"[:500]
            question = Question.objects.create(
                test=test,
                section=section,
                group=group,
                reading_passage=passage,
                text=q["text"],
                question_type=TYPE_TO_QTYPE[b["type"]],
                points=q.get("points", 1),
                explanation=q.get("explanation", ""),
                correct_text=correct_text,
                position=section.order * 1000 + q["number"],
                config=config,
            )
            if b["type"] == "mcq":
                correct = normalize_choices(q["answer"], len(q["options"]))
                indices = {LETTERS.index(letter) for letter in correct.split(",") if letter}
                _choices(question, q["options"], indices)
            elif b["type"] == "matching":
                correct = normalize_letter(q["answer"], len(b["options"]))
                _choices(question, b["options"], {LETTERS.index(correct)} if correct else set())
            elif b["type"] == "tfng":
                label = normalize_tf(q["answer"], b["options"])
                _choices(question, b["options"], {b["options"].index(label)} if label else set())
            elif b["type"] == "multipart":
                GapBlank.objects.bulk_create(
                    GapBlank(question=question, position=idx + 1, answer_text=str(ans).strip()[:200])
                    for idx, ans in enumerate(multipart_answers[:2])
                    if str(ans).strip()
                )
            else:
                GapBlank.objects.bulk_create(
                    GapBlank(question=question, position=0, answer_text=a[:200]) for a in _answers(q["answer"])
                )


def _choices(question: Question, options: list[str], correct_indices: set[int]) -> None:
    seen: set[str] = set()
    rows = []
    for i, text in enumerate(options):
        # Choice(question, text) is unique: a repeated (or empty) option keeps its
        # slot via trailing spaces, which load_blocks strips again. Empty options
        # only exist in drafts: publish validation rejects them.
        label = text
        while label in seen:
            label = f"{label} "
        seen.add(label)
        rows.append(Choice(question=question, text=label[:500], is_correct=i in correct_indices, position=i + 1))
    Choice.objects.bulk_create(rows)


def _record_draft_revision(test, user, blocks):
    snapshot = {
        "title": test.title, "description": test.description, "subject": test.subject,
        "exam_type": test.exam_type, "assessment_category": test.assessment_category,
        "time_limit_minutes": test.time_limit_minutes, "audience": studio_audience(test),
        "available_from": test.available_from.isoformat() if test.available_from else None,
        "available_until": test.available_until.isoformat() if test.available_until else None,
        "blocks": blocks,
    }
    revisions = test.studio_draft_revisions.order_by("-pk")
    latest = revisions.first()
    if latest and latest.snapshot == snapshot:
        return
    StudioDraftRevision.objects.create(test=test, saved_by=user, snapshot=snapshot)
    obsolete = list(revisions.values_list("pk", flat=True)[MAX_DRAFT_REVISIONS:])
    if obsolete:
        StudioDraftRevision.objects.filter(pk__in=obsolete).delete()


@transaction.atomic
def save_test(user, payload: dict[str, Any], test: Test | None = None) -> Test:
    """Create or rebuild a Studio test as a DRAFT (publish is a separate step)."""
    meta = _meta(payload)
    blocks = normalize_blocks(payload.get("blocks"))
    from apps.tests.rash_architecture import UzbekRashModeError, resolve_uzbek_rash_mode

    try:
        resolved_exam_type, resolved_category, _ = resolve_uzbek_rash_mode(
            meta.subject,
            exam_type=payload.get("exam_type"),
            assessment_category=meta.assessment_category or None,
            rash_mode=payload.get("rash_mode"),
        )
    except UzbekRashModeError as exc:
        raise StudioError(exc.code, str(exc)) from exc

    if test is not None:
        test = Test.objects.select_for_update().get(pk=test.pk)
        if not owns_test(user, test):
            raise StudioConflict("draft_conflict")
        if "expected_updated_at" in payload and payload["expected_updated_at"] != test.updated_at.isoformat():
            raise StudioConflict("draft_conflict")
        if not is_studio_test(test):
            # Legacy / imported tests hold types the Studio cannot rebuild.
            raise StudioConflict("not_studio")
        if has_real_answers(test):
            raise StudioConflict("has_attempts")
        if has_live_assignments(test):
            # Rebuilding would silently turn assigned homework into a DRAFT
            # with different questions; duplicate the test instead.
            raise StudioConflict("has_assignments")
        if test.status == Test.Status.DRAFT and not test.studio_draft_revisions.exists():
            previous = [{k: v for k, v in block.items() if k not in ("audio_url", "image_url")} for block in load_blocks(test)]
            _record_draft_revision(test, user, previous)
        _clear_content(test)
        test.title = meta.title
        test.subject = meta.subject
        test.exam_type = resolved_exam_type
        test.time_limit_minutes = meta.time_limit_minutes
        test.description = meta.description
        if meta.audience:
            _apply_audience(test, meta.audience)
        if meta.assessment_category or meta.subject == "uzbek":
            test.assessment_category = resolved_category
        test.available_from = meta.available_from
        test.available_until = meta.available_until
        test.status = Test.Status.DRAFT
        test.save()
    else:
        from apps.tests.mock_service import _get_or_create_mock_course

        test = Test.objects.create(
            course=_get_or_create_mock_course(user),
            created_by=user,
            title=meta.title,
            subject=meta.subject,
            exam_type=resolved_exam_type,
            scoring_type=Test.ScoringType.STANDARD,
            assessment_category=resolved_category,
            available_from=meta.available_from,
            available_until=meta.available_until,
            time_limit_minutes=meta.time_limit_minutes,
            description=meta.description,
            max_attempts=1,
            shuffle_choices=False,
            status=Test.Status.DRAFT,
            access_type=STUDIO_AUDIENCES[meta.audience or DEFAULT_STUDIO_AUDIENCE][0],
            audience_mode=STUDIO_AUDIENCES[meta.audience or DEFAULT_STUDIO_AUDIENCE][1],
        )
    _build_content(test, blocks)
    _record_draft_revision(test, user, blocks)
    return test


@transaction.atomic
def restore_draft_revision(user, test, revision_id, expected_updated_at):
    draft = Test.objects.select_for_update().get(pk=test.pk)
    if draft.status != Test.Status.DRAFT:
        raise StudioConflict("draft_conflict")
    revision = draft.studio_draft_revisions.filter(pk=revision_id).first()
    if not revision:
        raise StudioError("draft_revision_missing")
    return save_test(user, {**revision.snapshot, "expected_updated_at": expected_updated_at}, test=draft)


def studio_package_digest(test: Test, blocks: list[dict[str, Any]]) -> str:
    payload = {
        "test": test.pk, "title": test.title, "subject": test.subject, "exam_type": test.exam_type,
        "category": test.assessment_category, "minutes": test.time_limit_minutes,
        "blocks": [{k: v for k, v in block.items() if k not in ("audio_url", "image_url")} for block in blocks],
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@transaction.atomic
def publish_test(test: Test, *, actor=None) -> tuple[bool, list[dict[str, Any]]]:
    """Publish when the saved content validates; otherwise return the issues."""
    from apps.tests.package_service import check_mock_publish_readiness
    from apps.tests.rash_architecture import RASCH_ELIGIBLE_SUBJECTS, is_english_assessment

    test = Test.objects.select_for_update().get(pk=test.pk)
    package = RashExamPackage.objects.select_for_update().filter(test=test).first()
    studio_rasch = bool(package and package.source_origin == RashExamPackage.SourceOrigin.STUDIO_PACKAGE
                        and test.subject in RASCH_ELIGIBLE_SUBJECTS - {"uzbek"} and not is_english_assessment(test))
    if test.exam_type == Test.ExamType.NATIONAL_CERT and package and not studio_rasch:
        return False, [{"code": "rash_manifest_required"}]
    if studio_rasch and not package.published_at and (test.status != Test.Status.DRAFT or test.attempts.filter(is_preview=False).exists()):
        return False, [{"code": "rash_studio_new_version_required"}]
    blocks = load_blocks(test)
    if studio_rasch and (not package.is_ready or not package.classroom_distribution_confirmed
                         or package.subject != test.subject or package.manifest_digest != studio_package_digest(test, blocks)):
        return False, [{"code": "rash_studio_review_required"}]
    issues = validate_blocks(blocks)
    issues.extend(check_mock_publish_readiness(test))
    if issues:
        return False, issues
    if not test.mock_code:
        from apps.tests.mock_service import generate_unique_mock_code

        test.mock_code = generate_unique_mock_code()
    test.status = Test.Status.PUBLISHED
    test.save()
    if studio_rasch and not package.published_at:
        package.published_at = timezone.now()
        package.save(update_fields=["published_at"])
        if actor:
            AdministrativeAuditEvent.objects.create(
                actor_id=actor.pk, subject_id=package.pk, action="rash.studio_published",
                reason="Published the reviewed Studio assessment", details={"test_id": test.pk, "mode": package.mode},
            )
    return True, []


def _media_url(field) -> str:
    try:
        return field.url if field else ""
    except ValueError:
        return ""


def load_blocks(test: Test) -> list[dict[str, Any]]:
    """Rebuild editor blocks from the saved CD structure (inverse of ``_build_content``)."""
    blocks: list[dict[str, Any]] = []
    questions = (
        test.questions.select_related("group", "reading_passage")
        .prefetch_related("choices", "gap_blanks")
        .order_by("position")
    )
    by_group: dict[int | None, list[Question]] = defaultdict(list)
    for q in questions:
        by_group[q.group_id].append(q)

    parts = (
        ExamPart.objects.filter(section__test=test)
        .select_related("section")
        .prefetch_related("groups__passage")
        .order_by("order", "id")
    )
    for part in parts:
        for group in part.groups.all():
            qs = by_group.get(group.id, [])
            btype = next((q.config.get("studio_type") for q in qs if q.config.get("studio_type")), None)
            if btype is None:
                btype = _infer_type(qs)
            block: dict[str, Any] = {
                "type": btype,
                "section": part.section.code if part.section.code in SECTIONS else "GENERAL",
                "title": group.title or part.title,
                "topic": next((q.config.get("topic") for q in qs if q.config.get("topic")), ""),
                "instructions": group.instructions,
                "passage": "",
                "gap_text": "",
                "audio_path": part.audio.name if part.audio else "",
                "audio_url": _media_url(part.audio) or getattr(part.section, "audio_url", "") or getattr(test, "audio_url", ""),
                "image_path": group.image.name if group.image else "",
                "image_url": _media_url(group.image),
                "options": [],
                "questions": [],
            }
            passage = group.passage.content if group.passage else ""
            if btype == "gap":
                stored = next((q.config.get("studio_gap_text") for q in qs if q.config.get("studio_gap_text")), "")
                if stored:
                    # The stored template has bare "[n]" markers (config reaches
                    # students); the accepted answers come back from GapBlank.
                    alts_by_number = {
                        q.config.get("number"): "|".join(g.answer_text for g in q.gap_blanks.all()) for q in qs
                    }

                    def _fill(m: re.Match[str]) -> str:
                        alts = alts_by_number.get(int(m.group(1)), "")
                        return f"[{m.group(1)}:{alts}]" if alts else f"[{m.group(1)}]"

                    block["gap_text"] = GAP_RE.sub(_fill, stored)
                    ctx = gap_context(stored)
                    block["passage"] = passage[: len(passage) - len(ctx)].strip() if ctx and passage.endswith(ctx) else passage
                else:  # gap group not made in the Studio: one line per gap
                    lines = [passage] if passage else []
                    for q in qs:
                        num = q.config.get("number")
                        alts = "|".join(g.answer_text for g in q.gap_blanks.all())
                        replaced = re.sub(
                            rf"(?:\(\d+\)\s*_{{2,}}|\[{re.escape(str(num))}(?::[^\]]*)?\])",
                            f"[{num}:{alts}]",
                            q.text,
                            count=1,
                        )
                        lines.append(replaced)
                    block["gap_text"] = "\n".join(lines)
            else:
                block["passage"] = passage
            if group.passage and getattr(group.passage, "stimulus_ref", ""):
                block["stimulus_ref"] = group.passage.stimulus_ref
            for q in qs:
                choices = sorted(q.choices.all(), key=lambda c: c.position)
                num = q.config.get("number") or q.position
                answer = ""
                if btype in ("mcq", "matching"):
                    correct_letters = [LETTERS[i] for i, c in enumerate(choices) if c.is_correct]
                    answer = ",".join(correct_letters if btype == "mcq" else correct_letters[:1])
                elif btype == "tfng":
                    answer = next((c.text for c in choices if c.is_correct), "")
                elif btype == "multipart":
                    blanks_by_pos = {g.position: g.answer_text for g in q.gap_blanks.all()}
                    if blanks_by_pos:
                        ans_a = blanks_by_pos.get(1, "")
                        ans_b = blanks_by_pos.get(2, "")
                    elif q.correct_text and "|" in q.correct_text:
                        parts = q.correct_text.split("|", 1)
                        ans_a, ans_b = parts[0].strip(), parts[1].strip()
                    else:
                        ans_a, ans_b = "", ""
                    answer = "|".join(p for p in (ans_a, ans_b) if p)
                else:
                    answer = "|".join(g.answer_text for g in q.gap_blanks.all())
                if btype in ("matching", "tfng") and not block["options"]:
                    block["options"] = [c.text.strip() for c in choices]
                item = {
                    "number": num,
                    "text": q.text,
                    "options": [c.text.strip() for c in choices] if btype == "mcq" else [],
                    "answer": "" if btype == "written" else answer,
                    "points": q.points,
                    "explanation": q.explanation or "",
                }
                item.update({key: q.config[key] for key in IMPORT_COORDINATES if key in q.config})
                if btype == "written":
                    item["min_words"] = int((q.config or {}).get("min_words") or 0)
                    item["max_words"] = int((q.config or {}).get("max_words") or 0)
                elif btype == "multipart":
                    item["subparts"] = list((q.config or {}).get("subparts") or [])
                    item["answers"] = [ans_a, ans_b]
                block["questions"].append(item)
            if btype == "gap":
                block["questions"] = normalize_blocks([{**block, "audio_path": "", "image_path": ""}])[0][
                    "questions"
                ]
            blocks.append(block)
    return blocks


def _infer_type(qs: list[Question]) -> str:
    qtypes = {q.question_type for q in qs}
    if Question.QuestionType.WRITTEN in qtypes:
        return "written"
    if Question.QuestionType.TRUE_FALSE_NOT_GIVEN in qtypes:
        return "tfng"
    if qtypes & {Question.QuestionType.MATCHING, Question.QuestionType.MAP_LABELING, Question.QuestionType.HEADING_MATCHING}:
        return "matching"
    if qtypes & {Question.QuestionType.INLINE_GAP_FILL, Question.QuestionType.GAP_FILL}:
        return "gap"
    return "mcq"


def summarize_test(test: Test) -> dict[str, Any]:
    return {
        "id": test.id,
        "title": test.title,
        "subject": test.subject,
        "assessment_category": getattr(test, "assessment_category", "classroom_quiz") or "classroom_quiz",
        "status": test.status,
        "time_limit_minutes": test.time_limit_minutes,
        "is_timed": bool(getattr(test, "has_time_limit", test.time_limit_minutes > 0)),
        "available_from": test.available_from.isoformat() if getattr(test, "available_from", None) else None,
        "available_until": test.available_until.isoformat() if getattr(test, "available_until", None) else None,
        "mock_code": test.mock_code or "",
        "access_pin": test.access_pin or "",
        "description": test.description,
        "audience": studio_audience(test),
        "editable": is_studio_test(test) and not has_real_answers(test),
        "is_studio": is_studio_test(test),
        "updated_at": test.updated_at.isoformat() if test.updated_at else None,
    }


# ---------------------------------------------------------------------------
# Media
# ---------------------------------------------------------------------------
def store_media(upload, kind: str) -> dict[str, str]:
    import os

    name = getattr(upload, "name", "") or ""
    ext = os.path.splitext(name)[1].lower()
    if kind == "audio":
        allowed, limit, prefix = AUDIO_EXTS, MAX_AUDIO_BYTES, AUDIO_PREFIX
    elif kind == "image":
        allowed, limit, prefix = IMAGE_EXTS, MAX_IMAGE_BYTES, IMAGE_PREFIX
    else:
        raise StudioError("bad_media_kind")
    if ext not in allowed:
        raise StudioError("bad_media_type")
    if (getattr(upload, "size", 0) or 0) > limit:
        raise StudioError("media_too_large")
    path = default_storage.save(f"{prefix}studio/{secrets.token_hex(12)}{ext}", upload)
    return {"path": path, "url": default_storage.url(path)}


# ---------------------------------------------------------------------------
# Assignment (courses.Homework)
# ---------------------------------------------------------------------------
def teacher_groups(user):
    from apps.courses.teacher_workspace_service import get_teacher_groups

    return get_teacher_groups(user)


def bot_username() -> str:
    return getattr(settings, "TELEGRAM_BOT_NAME", "") or "uz_essaygrader_bot"


def share_links(test: Test) -> dict[str, str]:
    return {
        "join_code": test.mock_code or "",
        "access_pin": test.access_pin or "",
        "tma_link": f"https://t.me/{bot_username()}?startapp=test_{test.id}",
        "web_path": f"/tests/{test.id}",
    }


def _parse_due(value: Any) -> datetime:
    raw = _s(value, 40)
    if not raw:
        raise StudioError("due_required")
    try:
        due = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        raise StudioError("bad_due") from None
    if timezone.is_naive(due):
        due = timezone.make_aware(due, timezone.get_current_timezone())
    if due <= timezone.now():
        raise StudioError("due_in_past")
    return due


@transaction.atomic
def assign_test(
    user,
    test: Test,
    group_id: Any = None,
    due_at: Any = None,
    student_id: Any = None,
    time_limit_minutes: Any = None,
    max_attempts: Any = None,
    idempotency_key: Any = None,
) -> dict[str, Any]:
    from apps.courses.homework_service import create_unified_homework
    from apps.tests.rash_policy import package_for

    if test.status != Test.Status.PUBLISHED:
        raise StudioError("not_published")
    package = package_for(test)
    if package and (not package.is_released or (not owns_test(user, test)
                                                and not (package.classroom_distribution_confirmed and group_id))):
        raise StudioError("unauthorized")

    due = _parse_due(due_at)
    g_id = int(group_id) if group_id else None
    s_id = int(student_id) if student_id else None
    if not g_id and not s_id:
        raise StudioError("recipient_required")

    group = None
    if g_id:
        from apps.courses.models import StudentGroup

        try:
            group = teacher_groups(user).get(id=g_id)
        except (TypeError, ValueError, StudentGroup.DoesNotExist):
            raise StudioError("group_not_found") from None

    from apps.courses.models import Homework

    existing_hw = Homework.objects.filter(
        group_id=g_id,
        student_id=s_id,
        test=test,
    ).exclude(status=Homework.Status.CANCELLED).first()

    if existing_hw:
        existing_hw.due_date = due
        if time_limit_minutes:
            existing_hw.time_limit = int(time_limit_minutes)
        if max_attempts:
            existing_hw.max_attempts = int(max_attempts)
        existing_hw.save(update_fields=["due_date", "time_limit", "max_attempts", "updated_at"])
        hw = existing_hw
    else:
        try:
            hw, _created = create_unified_homework(
                user,
                title=test.title[:200],
                group_id=g_id,
                student_id=s_id,
                due_date=due,
                test_id=test.id,
                content_type=None,
                time_limit=int(time_limit_minutes) if time_limit_minutes else (test.time_limit_minutes or 0),
                max_attempts=int(max_attempts) if max_attempts else (test.max_attempts or 1),
                idempotency_key=str(idempotency_key) if idempotency_key else None,
            )
        except PermissionError as e:
            raise StudioError("unauthorized", str(e)) from e
        except ValueError as e:
            raise StudioError("bad_assignment", str(e)) from e

    update_fields = []
    if package is None and test.assigned_group_id is None and group is not None:
        test.assigned_group = group
        update_fields.append("assigned_group")
    if package is None and not test.mock_code:
        from apps.tests.mock_service import generate_unique_mock_code

        test.mock_code = generate_unique_mock_code()
        update_fields.append("mock_code")
    if update_fields:
        test.save(update_fields=update_fields)

    return {"assignment": assignment_payload(hw), **share_links(test)}


def assignment_payload(hw) -> dict[str, Any]:
    return {
        "id": hw.id,
        "group_id": hw.group_id,
        "group_name": hw.group.name if hw.group else "",
        "student_id": hw.student_id,
        "student_name": hw.student.get_full_name() if hw.student else "",
        "student_count": hw.group.students.count() if hw.group else (1 if hw.student else 0),
        "due_at": hw.due_date.isoformat(),
    }


def assignments_for(test: Test, *, teacher=None) -> list[dict[str, Any]]:
    from apps.courses.models import Homework
    from django.db.models import Q

    assignments = Homework.objects.filter(test=test).select_related("group").order_by("due_date")
    if teacher is not None:
        assignments = assignments.filter(Q(group__teacher=teacher) | Q(group__isnull=True, created_by=teacher))
    return [
        assignment_payload(hw)
        for hw in assignments
    ]


def student_has_assignment(student, test: Test) -> bool:
    """A student in any group the test is assigned to (Homework) may take it."""
    from apps.courses.models import Homework

    return Homework.objects.filter(
        Homework.recipient_q(student), test=test, status=Homework.Status.ACTIVE,
    ).exists()


# ---------------------------------------------------------------------------
# Item analysis (real attempts only)
# ---------------------------------------------------------------------------
def item_analysis(test: Test, group=None, *, teacher=None) -> dict[str, Any]:
    """Per-question accuracy over each student's latest finished attempt."""
    attempts = real_attempts(test).select_related("student").order_by("student_id", "-started_at")
    managed_rash = hasattr(test, "rash_package")
    if managed_rash and teacher is not None:
        from apps.tests.rash_policy import assigned_teacher_q

        attempts = attempts.filter(assigned_teacher_q(teacher))
    if group is not None:
        attempts = attempts.filter(classroom_assignment__group=group) if managed_rash else attempts.filter(student__in=group.students.all())
    latest: dict[int, TestAttempt] = {}
    for att in attempts:
        latest.setdefault(att.student_id, att)
    attempt_list = list(latest.values())
    n = len(attempt_list)

    questions = list(
        test.questions.exclude(question_type__in=["SPEAKING_PROMPT", "written"]).order_by("position")
    )
    correct_map: dict[tuple[int, int], bool | None] = {}
    for ans in StudentAnswer.objects.filter(attempt__in=attempt_list).only("attempt_id", "question_id", "is_correct"):
        correct_map[(ans.attempt_id, ans.question_id)] = ans.is_correct

    items = []
    for idx, q in enumerate(questions, start=1):
        correct = sum(1 for a in attempt_list if correct_map.get((a.id, q.id)) is True)
        answered = sum(1 for a in attempt_list if (a.id, q.id) in correct_map)
        accuracy = round(correct / n * 100, 1) if n else None
        items.append(
            {
                "question_id": q.id,
                "number": q.config.get("number") or idx,
                "text": q.text[:160],
                "question_type": q.question_type,
                "topic": (q.config or {}).get("topic", ""),
                "correct": correct,
                "answered": answered,
                "total": n,
                "accuracy": accuracy,
                "flagged": bool(n) and accuracy is not None and (100 - accuracy) > FLAG_FAIL_RATE,
            }
        )

    # Count assigned students from all homework for this test
    from apps.courses.models import Homework

    assigned_hws = Homework.objects.filter(test=test).select_related("group")
    if managed_rash:
        from django.db.models import Q

        assigned_hws = assigned_hws.exclude(status=Homework.Status.CANCELLED)
        if group is not None:
            assigned_hws = assigned_hws.filter(group=group)
        if teacher is not None:
            assigned_hws = assigned_hws.filter(Q(group__teacher=teacher) | Q(group__isnull=True, created_by=teacher))
    assigned_students_set: set[int] = set()
    for h in assigned_hws:
        if h.group:
            assigned_students_set.update(h.group.students.values_list("id", flat=True))
        if h.student_id:
            assigned_students_set.add(h.student_id)
    total_assigned = len(assigned_students_set) if assigned_students_set else n
    submitted_count = n
    unsubmitted_count = max(0, total_assigned - submitted_count)
    pending_review_count = sum(1 for a in attempt_list if a.status == TestAttempt.Status.PENDING_GRADING)

    percentages = [float(a.percentage) for a in attempt_list if a.status != TestAttempt.Status.PENDING_GRADING]
    buckets = [0] * 10
    for p in percentages:
        buckets[min(int(p // 10), 9)] += 1

    rows = []
    for a in sorted(
        attempt_list,
        key=lambda x: (-(float(x.percentage) if x.status != TestAttempt.Status.PENDING_GRADING else -1.0), x.student_id),
    )[:200]:
        student = a.student
        is_pending = a.status == TestAttempt.Status.PENDING_GRADING
        rows.append(
            {
                "attempt_id": a.id,
                "student": student.get_full_name() or getattr(student, "username", "") or student.email,
                "percentage": float(a.percentage) if not is_pending else None,
                "is_pending": is_pending,
                "status": a.status,
                "cells": [
                    (None if (a.id, q.id) not in correct_map else bool(correct_map[(a.id, q.id)]))
                    for q in questions
                ],
            }
        )

    return {
        "test_id": test.id,
        "title": test.title,
        "students": n,
        "total_assigned": total_assigned,
        "submitted_count": submitted_count,
        "unsubmitted_count": unsubmitted_count,
        "pending_review_count": pending_review_count,
        "flag_threshold": FLAG_FAIL_RATE,
        "average": round(statistics.fmean(percentages), 1) if percentages else None,
        "median": round(statistics.median(percentages), 1) if percentages else None,
        "distribution": [{"from": i * 10, "to": i * 10 + 10, "count": c} for i, c in enumerate(buckets)],
        "items": items,
        "topics": topic_breakdown(items),
        "matrix": rows,
    }


def topic_breakdown(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Weak topics from real answers: correct / (questions × finished attempts) per topic.

    Only questions the teacher tagged count; untagged ones are not guessed.
    Sorted weakest first so the teacher sees what to re-teach.
    """
    agg: dict[str, dict[str, int]] = {}
    for it in items:
        topic = it.get("topic") or ""
        if not topic or not it.get("total"):
            continue
        row = agg.setdefault(topic, {"questions": 0, "correct": 0, "possible": 0})
        row["questions"] += 1
        row["correct"] += it["correct"]
        row["possible"] += it["total"]
    out = [
        {
            "topic": topic,
            "questions": r["questions"],
            "correct": r["correct"],
            "possible": r["possible"],
            "accuracy": round(r["correct"] / r["possible"] * 100, 1) if r["possible"] else None,
        }
        for topic, r in agg.items()
    ]
    return sorted(out, key=lambda r: (r["accuracy"] if r["accuracy"] is not None else 101, r["topic"]))


# ---------------------------------------------------------------------------
# Test Bank & Import / Export Extensions (Test Builder 3.0)
# ---------------------------------------------------------------------------
@transaction.atomic
def duplicate_test(user, test: Test, *, reorder_questions=False) -> Test:
    """Duplicate an existing test as a DRAFT owned by user."""
    from apps.tests.mock_service import _get_or_create_mock_course, generate_unique_mock_code

    if reorder_questions:
        test = Test.objects.select_for_update().get(pk=test.pk)
        if not is_studio_test(test):
            raise StudioConflict("not_studio")

    if not owns_test(user, test):
        raise StudioError("unauthorized")

    from apps.tests.content_integrity import ContentLocked, assert_test_duplicable

    try:
        assert_test_duplicable(test)
    except ContentLocked as exc:
        raise StudioConflict(exc.code, str(exc)) from exc
    blocks = load_blocks(test)
    if reorder_questions:
        eligible = [block for block in blocks
                    if block["type"] == "mcq" and block["section"] != "LISTENING" and len(block["questions"]) > 1]
        if not eligible:
            raise StudioError("variant_needs_choice_questions")
        random_order = secrets.SystemRandom()
        for block in eligible:
            questions = block["questions"]
            shuffled = questions.copy()
            random_order.shuffle(shuffled)
            if shuffled == questions:
                shuffled = questions[1:] + questions[:1]
            block["questions"] = [
                {**question, "number": slot["number"], "source_number": question.get("source_number", question["number"])}
                for slot, question in zip(questions, shuffled, strict=True)
            ]

        # The generated title identifies a distinct draft in the test bank.
        suffix = f" · {secrets.token_hex(3).upper()}"
        new_title = f"{test.title[:255 - len(suffix)]}{suffix}"
    else:
        new_title = f"{test.title} (Nusxa)"[:255]
    new_test = Test.objects.create(
        course=_get_or_create_mock_course(user),
        created_by=user,
        title=new_title,
        subject=test.subject,
        exam_type=test.exam_type,
        scoring_type=test.scoring_type,
        assessment_category=getattr(test, "assessment_category", "classroom_quiz"),
        available_from=test.available_from,
        available_until=test.available_until,
        audience_mode=getattr(test, "audience_mode", "GROUP_ONLY"),
        access_type=getattr(test, "access_type", "STUDENTS_ONLY"),
        time_limit_minutes=test.time_limit_minutes,
        description=test.description,
        max_attempts=test.max_attempts,
        shuffle_choices=test.shuffle_choices,
        status=Test.Status.DRAFT,
        mock_code=generate_unique_mock_code(),
    )
    _build_content(new_test, blocks)
    _record_draft_revision(new_test, user, blocks)
    return new_test


@transaction.atomic
def delete_draft_test(user, test: Test) -> None:
    """Apply the same retention rules as the control panel."""
    from apps.tests.admin_test_service import delete_test_content

    test = Test.objects.select_for_update().get(pk=test.pk)
    if not owns_test(user, test):
        raise StudioError("unauthorized")
    permitted, message, impact = delete_test_content(test, user)
    if not permitted:
        if impact["attempts_count"]:
            raise StudioConflict("has_attempts")
        raise StudioConflict(message)


def parse_csv_test_file(content: str | bytes, default_section: str = "GENERAL") -> dict[str, Any]:
    """Parse a CSV file (``,`` ``;`` or tab; UTF-8 or Windows-1251) into Studio blocks."""
    from apps.tests.import_extract import _csv_rows, decode_text

    if isinstance(content, bytes):
        content = decode_text(content)
    rows = _csv_rows(content.strip())
    return parse_table_rows(rows, default_section)


def parse_table_rows(rows: list[list[str]], default_section: str = "GENERAL") -> dict[str, Any]:
    """Rows of a spreadsheet/CSV/DOCX table → one mcq block.

    Columns (any order, uz/ru/en headers): question, choice A–E, correct,
    points, explanation. Without a header row the order is
    question, A, B, C, D, correct[, points[, explanation]].
    """
    from apps.tests.studio_parser import CYR_ORDER, latin_answer

    rows = [[str(c if c is not None else "") for c in r] for r in rows]
    if not rows or not any(any(c.strip() for c in r) for r in rows):
        raise StudioError("file_empty")

    headers = [h.strip().lower().replace(" ", "_") for h in rows[0]]
    col_map: dict[str, int] = {}
    for idx, h in enumerate(headers):
        h = h.replace("’", "'").replace("‘", "'").replace("ʻ", "'").strip(".):")
        if h in ("question", "savol", "text", "prompt", "вопрос", "savol_matni"):
            col_map["question"] = idx
        elif h in ("choice_a", "a", "variant_a", "option_a", "а", "вариант_а"):
            col_map["choice_a"] = idx
        elif h in ("choice_b", "b", "variant_b", "option_b", "б", "вариант_б"):
            col_map["choice_b"] = idx
        elif h in ("choice_c", "c", "variant_c", "option_c", "в", "вариант_в"):
            col_map["choice_c"] = idx
        elif h in ("choice_d", "d", "variant_d", "option_d", "г", "вариант_г"):
            col_map["choice_d"] = idx
        elif h in ("choice_e", "e", "variant_e", "option_e", "д", "вариант_д"):
            col_map["choice_e"] = idx
        elif h in ("correct", "answer", "javob", "kalit", "to'g'ri_javob", "ответ", "правильный_ответ", "жавоб"):
            col_map["correct"] = idx
        elif h in ("points", "ball", "point", "балл", "баллы"):
            col_map["points"] = idx
        elif h in ("explanation", "izoh", "sharh", "comment", "пояснение", "объяснение"):
            col_map["explanation"] = idx
        elif h in ("no", "№", "#", "n", "number", "raqam", "t/r"):
            col_map["number"] = idx

    data_rows = rows[1:] if "question" in col_map else rows
    if "question" not in col_map:
        col_map = {
            "question": 0,
            "choice_a": 1,
            "choice_b": 2,
            "choice_c": 3,
            "choice_d": 4,
            "correct": 5,
        }
        if len(rows[0]) > 6:
            col_map["points"] = 6
        if len(rows[0]) > 7:
            col_map["explanation"] = 7

    russian_order = any(h in ("б", "г", "вариант_б") for h in headers) or any(
        "correct" in col_map and len(r) > col_map["correct"] and r[col_map["correct"]].strip().upper() in CYR_ORDER[1:2] + CYR_ORDER[3:]
        for r in data_rows
    )
    questions = []
    warnings = []
    q_num = 1
    for row_idx, row in enumerate(data_rows, start=2):
        if not row or not any(cell.strip() for cell in row):
            continue
        q_text = row[col_map["question"]].strip() if len(row) > col_map.get("question", -1) else ""
        if not q_text:
            warnings.append({"row": row_idx, "code": "empty_question_text"})
            continue

        number = q_num
        if "number" in col_map and col_map["number"] < len(row):
            source_number = row[col_map["number"]].strip()
            if source_number and source_number.isdecimal() and len(source_number) <= 3 and int(source_number) > 0:
                number = int(source_number)
            elif source_number:
                warnings.append({"row": row_idx, "code": "invalid_source_number", "number": q_num})

        opts = []
        for opt_key in ("choice_a", "choice_b", "choice_c", "choice_d", "choice_e"):
            column = col_map.get(opt_key, len(row))
            opts.append(row[column].strip() if column < len(row) else "")
        while opts and not opts[-1]:
            opts.pop()

        if sum(bool(option) for option in opts) < 2:
            warnings.append({"row": row_idx, "code": "too_few_choices", "question": number})
        if "" in opts:
            warnings.append({"row": row_idx, "code": "missing_option", "number": number})

        ans_raw = row[col_map["correct"]].strip().upper() if "correct" in col_map and len(row) > col_map["correct"] else ""
        ans_raw = latin_answer(ans_raw, russian_order).upper() if ans_raw else ""
        ans = ""
        choices = normalize_choices(ans_raw, len(opts), russian_order)
        if choices and all(opts[LETTERS.index(choice)] for choice in choices.split(",")):
            ans = choices
        elif len(ans_raw) == 1 and ans_raw.isdecimal() and 1 <= int(ans_raw) <= len(opts) and opts[int(ans_raw) - 1]:
            ans = LETTERS[int(ans_raw) - 1]
        elif ans_raw:
            for oi, o in enumerate(opts):
                if o.strip().lower() == ans_raw.lower():
                    ans = LETTERS[oi]
                    break
        if not ans:
            warnings.append({"row": row_idx, "code": "missing_or_invalid_answer", "question": number})

        pts = 1
        if "points" in col_map and len(row) > col_map["points"]:
            try:
                pts = max(1, min(100, int(row[col_map["points"]].strip())))
            except (ValueError, TypeError):
                pts = 1

        exp = row[col_map["explanation"]].strip() if "explanation" in col_map and len(row) > col_map["explanation"] else ""

        questions.append({
            "number": number,
            "text": q_text,
            "options": opts,
            "answer": ans,
            "points": pts,
            "explanation": exp,
        })
        q_num += 1

    section = default_section if default_section in SECTIONS else "GENERAL"
    block = {
        "type": "mcq",
        "section": section,
        "title": "Import qilingan savollar",
        "instructions": "",
        "passage": "",
        "gap_text": "",
        "audio_path": "",
        "image_path": "",
        "options": [],
        "questions": questions,
    }
    return {
        "blocks": [block],
        "questions_count": len(questions),
        "detected_answers": sum(1 for q in questions if q["answer"]),
        "warnings": warnings,
    }


def export_test_questions_csv(test: Test) -> str:
    """Export test questions to CSV format with formula injection protection."""
    import csv
    import io
    from apps.core.spreadsheet import safe_cell

    blocks = load_blocks(test)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "number", "section", "type", "question", "choice_a", "choice_b", "choice_c", "choice_d", "correct", "points", "explanation"
    ])

    for b in blocks:
        for q in b["questions"]:
            opts = q.get("options", [])
            choice_a = opts[0] if len(opts) > 0 else ""
            choice_b = opts[1] if len(opts) > 1 else ""
            choice_c = opts[2] if len(opts) > 2 else ""
            choice_d = opts[3] if len(opts) > 3 else ""
            writer.writerow([
                q["number"],
                safe_cell(b["section"]),
                safe_cell(b["type"]),
                safe_cell(q["text"]),
                safe_cell(choice_a),
                safe_cell(choice_b),
                safe_cell(choice_c),
                safe_cell(choice_d),
                safe_cell(q.get("answer", "")),
                q.get("points", 1),
                safe_cell(q.get("explanation", "")),
            ])
    return output.getvalue()


def import_test_file(
    data: bytes, filename: str = "", default_section: str = "GENERAL", *, extracted=None, subject: str = "uzbek", **extract_options,
) -> dict[str, Any]:
    """Smart Import Pro: any supported file → editor blocks + review report.

    Never saves or publishes: the teacher reviews/edits the preview first.
    """
    from apps.tests.import_extract import ImportError_, build_report, extract
    from apps.tests.studio_parser import MAX_TEXT_CHARS, parse_smart_paste

    try:
        ex = extracted if extracted is not None else extract(data, filename, **extract_options)
    except ImportError_ as e:
        raise StudioError(e.code, **e.extra) from None
    if ex.kind == "json":
        from apps.tests.converter_json import review_exam_json

        result = review_exam_json(data)
    elif ex.rows:
        result = parse_table_rows(ex.rows, default_section)
    else:
        if len(ex.text) > MAX_TEXT_CHARS:
            raise StudioError("import_text_too_long", limit=MAX_TEXT_CHARS)
        result = parse_smart_paste(ex.text, default_section)
        if not any(b["questions"] for b in result["blocks"]):
            raise StudioError("no_questions_found")
    warnings = list(ex.warnings) + list(result.get("warnings", []))
    blocks = result["blocks"]
    question_count = sum(len(b["questions"]) for b in blocks)
    if len(blocks) > MAX_BLOCKS or question_count > MAX_QUESTIONS:
        raise StudioError("import_too_many_questions", limit=MAX_QUESTIONS)
    source: dict[str, Any] = {"kind": ex.kind, "filename": (filename or "")[:200], "subject": subject}
    if ex.page_text:
        from apps.tests.studio_parser import QUESTION_RE

        question_pages = defaultdict(list)
        for page, content in enumerate(ex.page_text, 1):
            for line in content.splitlines():
                match = QUESTION_RE.match(line)
                if match:
                    num = int(match[1])
                    if not question_pages[num] or question_pages[num][-1] != page:
                        question_pages[num].append(page)
        occurrence_cursor: dict[int, int] = defaultdict(int)
        last_page = 1
        for block in blocks:
            for question in block["questions"]:
                qnum = question["number"]
                question.setdefault("source_number", qnum)
                if "source_page" in question:
                    last_page = max(last_page, int(question["source_page"]))
                    continue
                locations = question_pages[qnum]
                idx = occurrence_cursor[qnum]
                occurrence_cursor[qnum] = idx + 1
                if len(locations) == 1:
                    question["source_page"] = locations[0]
                    last_page = max(last_page, locations[0])
                elif locations:
                    chosen = next((p for p in locations[idx:] if p >= last_page), None)
                    if chosen is not None:
                        question["source_page"] = chosen
                        last_page = chosen
        source["page_count"] = len(ex.page_text)
    if ex.kind == "pptx" and ex.slide_lines is not None and not ex.rows:
        from apps.tests.import_extract import slide_map

        numbers = [q["number"] for b in blocks for q in b["questions"]]
        mapping = slide_map(ex.text, ex.slide_lines, numbers)
        source["question_slides"] = {str(n): s for n, s in mapping.items()}
        for b in blocks:
            for q in b["questions"]:
                if q["number"] in mapping:
                    q["slide"] = mapping[q["number"]]
    return {
        **result,
        "warnings": warnings,
        "source": source,
        "report": build_report(blocks, warnings),
        "questions_count": question_count,
        "detected_answers": sum(1 for b in blocks for q in b["questions"] if q.get("answer")),
    }


# ---------------------------------------------------------------------------
# Question Bank: reuse questions from the teacher's own Studio tests
# ---------------------------------------------------------------------------
BANK_TEST_LIMIT = 40
BANK_ITEM_LIMIT = 200


def question_bank(user, *, subject: str = "", query: str = "", block_type: str = "", exclude_test: int | None = None):
    """Questions from the teacher's own Studio tests (platform admins: all), newest tests first.

    Each item carries the block context it needs (type, shared options for
    matching/TFNG, passage) so it can be inserted into another test as is.
    Answer keys are returned because the caller owns the source test.
    """
    tests = teacher_tests(user).exclude(status=Test.Status.ARCHIVED).filter(
        questions__config__has_key="studio_type",
    ).distinct().order_by("-updated_at", "-pk")
    if subject:
        tests = tests.filter(subject=subject)
    if exclude_test:
        tests = tests.exclude(pk=exclude_test)
    needle = (query or "").strip().lower()[:100]
    items: list[dict[str, Any]] = []
    for test in tests[:BANK_TEST_LIMIT]:
        for block in load_blocks(test):
            if block["type"] == "gap" or (block_type and block["type"] != block_type):
                continue
            for q in block["questions"]:
                if needle and needle not in (q.get("text") or "").lower():
                    continue
                items.append({
                    "id": f"{test.pk}:{q['number']}",
                    "test_id": test.pk,
                    "test_title": test.title,
                    "subject": test.subject,
                    "type": block["type"],
                    "section": block.get("section") or "GENERAL",
                    "topic": block.get("topic") or "",
                    "block_options": block.get("options") or [],
                    "passage": (block.get("passage") or "")[:2000],
                    "question": {k: q.get(k) for k in ("text", "options", "answer", "multiple_answers", "points", "explanation")},
                })
                if len(items) >= BANK_ITEM_LIMIT:
                    return items
    return items
