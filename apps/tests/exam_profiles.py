"""Versioned National Certificate and Attestation exam profiles.

Each profile records the official structure GRANDEC follows, the source it was
taken from and the date it was checked. A profile is ``official`` only when the
structure was read from a UZBMB / government publication. Anything else is a
``practice_approximation`` and must be labelled as such in the interface.

GRANDEC never issues official results. Practice scores and the A+…C level shown
for practice tests are estimates computed from the percentage of points earned;
the official levels are assigned by UZBMB on a Rasch-scaled score.

National Certificate and Attestation profiles are independent: changing one
never changes the other. Profiles are code-defined and versioned so a stored
``Result.scoring_version`` keeps pointing at the rules it was graded with.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

CHECKED_ON = "2026-12-01"

SOURCES: dict[str, dict[str, str]] = {
    "uzbmb-spec-index": {
        "title": "UZBMB — Milliy test tizimi spetsifikatsiyasi (index, updated 2026-11-17)",
        "url": "https://gov.uz/oz/uzbmb/sections/view/49468",
    },
    "uzbmb-ona-tili": {
        "title": "Ona tili va adabiyot fanidan milliy test tizimi uchun test varianti tafsiloti (published 2025-12-12)",
        "url": "https://api-portal.gov.uz/uploads/165/2025/12/12/4c14ca4d-3a55-dea7-c097-e8b6d073f9b2_media_.pdf",
    },
    "uzbmb-kimyo": {
        "title": "Kimyo fanidan milliy test sinovi tizimi uchun test spetsifikatsiyasi (published 2025-04-28)",
        "url": "https://api-portal.gov.uz/uploads/165/2025/04/28/f4bf0451-d5d2-48e4-6b81-cc17f4f7a3f5_media_.pdf",
    },
    "uzbmb-biologiya": {
        "title": "Biologiya fanidan milliy test tizimi uchun test spetsifikatsiyasi (published 2025-04-28)",
        "url": "https://api-portal.gov.uz/uploads/165/2025/04/28/74cc6d5e-d4e4-2af1-14f1-c0d5e8901485_media_.pdf",
    },
    "uzbmb-huquq": {
        "title": "Huquqshunoslik fanidan milliy test tizimi uchun test varianti tafsiloti (published 2026-11-17)",
        "url": "https://api-portal.gov.uz/uploads/165/2026/11/17/3b10f62b-456a-3cd1-17c6-1b535340a062_media_.pdf",
    },
    "uzbmb-rasch-levels": {
        "title": "UZBMB — Milliy sertifikat natijalari Rash modeli asosida (A+ ≥70 … C 46–49.9)",
        "url": "https://uzbmb.uz/post/view/milliy-sertifikat-imtihonlarida-test-natijalari-xalqaro-metodika-rash-modeli-asosida-hisoblanadi",
    },
    "uzbmb-multilevel": {
        "title": "UZBMB Multilevel test format (see apps/tests/blueprints.py SOURCES)",
        "url": "https://uzbmb.uz/page/test_sinovlari_formati",
    },
    "attestation-structure": {
        "title": "Ta'lim nazorati (Telegram) — pedagog kadrlar attestatsiyasi malaka sinovi tuzilmasi (secondary source)",
        "url": "https://t.me/s/uztdi?before=9084",
    },
}

#: Official National Certificate levels on the Rasch-scaled score (UZBMB).
OFFICIAL_LEVELS: tuple[dict[str, Any], ...] = (
    {"level": "A+", "min": 70.0, "max": None},
    {"level": "A", "min": 65.0, "max": 69.9},
    {"level": "B+", "min": 60.0, "max": 64.9},
    {"level": "B", "min": 55.0, "max": 59.9},
    {"level": "C+", "min": 50.0, "max": 54.9},
    {"level": "C", "min": 46.0, "max": 49.9},
)


@dataclass(frozen=True)
class TaskBlock:
    code: str            # official block code (Y-1, Y-2, O-1, O-2)
    first: int           # first task number
    last: int            # last task number
    kind: str            # single | matching | situational | short | extended | written
    studio_type: str     # Smart Builder block type used by the template ("" = not created in Builder)
    note: str = ""

    @property
    def count(self) -> int:
        return self.last - self.first + 1


@dataclass(frozen=True)
class ContentArea:
    code: str
    tasks: int


@dataclass(frozen=True)
class ExamProfile:
    key: str
    track: str           # national_certificate | attestation
    subject: str
    version: str
    status: str          # official | practice_approximation
    sources: tuple[str, ...]
    time_minutes: int
    blocks: tuple[TaskBlock, ...]
    content_areas: tuple[ContentArea, ...] = ()
    scoring: dict[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    @property
    def total_tasks(self) -> int:
        return sum(b.count for b in self.blocks)

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["total_tasks"] = self.total_tasks
        data["checked_on"] = CHECKED_ON
        data["sources"] = [{"key": key, **SOURCES[key]} for key in self.sources]
        for block in data["blocks"]:
            block["count"] = block["last"] - block["first"] + 1
        return data


_RASCH = {
    "method": "rasch",
    "official_levels": OFFICIAL_LEVELS,
    "practice_estimate": "percentage_of_points",
    "notice": "practice_estimate_not_official",
}

_SCIENCE_BLOCKS = (
    TaskBlock("Y-1", 1, 32, "single", "mcq"),
    TaskBlock("Y-2", 33, 35, "matching", "matching"),
    TaskBlock("O-1", 36, 40, "short", "short"),
    TaskBlock("O-2", 41, 43, "extended", "short", "Extended written solutions are checked by a teacher."),
)

PROFILES: dict[str, ExamProfile] = {p.key: p for p in (
    ExamProfile(
        key="ms_uzbek", track="national_certificate", subject="uzbek",
        version="UZBMB_MS_ONA_TILI_2025_12", status="official",
        sources=("uzbmb-spec-index", "uzbmb-ona-tili", "uzbmb-rasch-levels"), time_minutes=180,
        blocks=(
            TaskBlock("Y-1", 1, 32, "single", "mcq"),
            TaskBlock("Y-2", 33, 35, "matching", "matching"),
            TaskBlock("O-1", 36, 44, "short", "short"),
            TaskBlock("O-2", 45, 45, "written", "written", "Written literacy task, graded through Essay Studio with the GRANDEC practice rubric."),
        ),
        content_areas=(
            ContentArea("imlo", 2), ContentArea("leksikologiya", 2), ContentArea("uslubiyat", 2),
            ContentArea("grammatika", 6), ContentArea("punktuatsiya", 1), ContentArea("adabiyot", 5),
            ContentArea("matn_tahlili", 15), ContentArea("moslashtirish", 3), ContentArea("badiiy_tahlil", 9),
            ContentArea("yozma_nutq", 1),
        ),
        scoring=_RASCH,
        notes=("Content-area counts are taken from the specification table and total 46 there; the "
               "specification's task-type table lists 45 tasks. GRANDEC follows the 45-task layout.",),
    ),
    ExamProfile(
        key="ms_chemistry", track="national_certificate", subject="chemistry",
        version="UZBMB_MS_KIMYO_2025_04", status="official",
        sources=("uzbmb-spec-index", "uzbmb-kimyo", "uzbmb-rasch-levels"), time_minutes=180,
        blocks=_SCIENCE_BLOCKS, scoring=_RASCH,
    ),
    ExamProfile(
        key="ms_biology", track="national_certificate", subject="biology",
        version="UZBMB_MS_BIOLOGIYA_2025_04", status="official",
        sources=("uzbmb-spec-index", "uzbmb-biologiya", "uzbmb-rasch-levels"), time_minutes=180,
        blocks=_SCIENCE_BLOCKS, scoring=_RASCH,
        notes=("The specification allocates 100 minutes to tasks 1–40 and 80 minutes to tasks 41–43.",),
    ),
    ExamProfile(
        key="ms_law", track="national_certificate", subject="law",
        version="UZBMB_MS_HUQUQ_2026_11", status="official",
        sources=("uzbmb-spec-index", "uzbmb-huquq", "uzbmb-rasch-levels"), time_minutes=90,
        blocks=(
            TaskBlock("Y-1", 1, 32, "single", "mcq"),
            TaskBlock("Y-2", 33, 35, "situational", "mcq", "Situational closed tasks with one correct answer."),
            TaskBlock("O", 36, 45, "short", "short"),
        ),
        scoring=_RASCH,
    ),
    ExamProfile(
        key="ms_english", track="national_certificate", subject="english",
        version="UZBMB_MULTILEVEL_EN_2026_V2", status="official",
        sources=("uzbmb-multilevel",), time_minutes=0,
        blocks=(),
        scoring={"method": "multilevel_scale", "notice": "practice_estimate_not_official"},
        notes=("English uses the Multilevel blueprint in apps/tests/blueprints.py (four skills, own timing).",),
    ),
    ExamProfile(
        key="attestation_general", track="attestation", subject="*",
        version="GRANDEC_ATTESTATION_PRACTICE_2026_V1", status="practice_approximation",
        sources=("attestation-structure",), time_minutes=90,
        blocks=(
            TaskBlock("F", 1, 35, "single", "mcq", "Subject knowledge."),
            TaskBlock("KS", 36, 40, "single", "mcq", "Professional standards of the teacher."),
            TaskBlock("PM", 41, 50, "single", "mcq", "Pedagogical skill (case study, project, interactive methods)."),
        ),
        scoring={"method": "points", "points_per_task": 2, "maximum": 100,
                 "stages": [{"tasks": 40, "points": 80}, {"tasks": 10, "points": 20}],
                 "notice": "practice_approximation"},
        notes=("120 minutes are reported for mathematics, informatics, chemistry, biology and physics.",
               "Structure comes from a secondary source and the 2024–2025 cycles. Confirm the current "
               "cycle with the official pedagog platform before relying on it."),
    ),
)}

_SUBJECT_TO_MS = {"uzbek": "ms_uzbek", "chemistry": "ms_chemistry", "biology": "ms_biology",
                  "law": "ms_law", "english": "ms_english"}

# Smart Builder block types -> stored question types that satisfy them.
_KIND_QTYPES = {
    "single": {"MULTIPLE_CHOICE", "single", "multiple"},
    "situational": {"MULTIPLE_CHOICE", "single", "multiple", "legal_case_study"},
    "matching": {"MATCHING", "matching", "HEADING_MATCHING", "MAP_LABELING", "matching_matrix"},
    "short": {"INLINE_GAP_FILL", "GAP_FILL", "gap_fill", "text", "SHORT_ANSWER", "dual_open_calc"},
    "extended": {"INLINE_GAP_FILL", "GAP_FILL", "gap_fill", "text", "SHORT_ANSWER", "written", "dual_open_calc"},
    "written": {"written"},
}


def list_profiles(track: str | None = None) -> list[dict[str, Any]]:
    return [p.as_dict() for p in PROFILES.values() if not track or p.track == track]


def get_profile(key: str) -> ExamProfile | None:
    return PROFILES.get(key)


def profile_for_test(test) -> ExamProfile | None:
    """The profile a test is checked against, chosen from its category and subject."""
    from apps.tests.rash_architecture import assessment_subject, is_english_assessment

    category = getattr(test, "assessment_category", "") or ""
    exam_type = (getattr(test, "exam_type", "") or "").strip().lower()
    if is_english_assessment(test):
        if exam_type == "cefr_multilevel":
            return PROFILES["ms_english"]
        if category == "attestation":
            return PROFILES["attestation_general"]
        if category in ("national_cert", "full_mock") and exam_type not in ("ielts_academic", "ielts_general"):
            return PROFILES["ms_english"]
        return None
    if category == "attestation":
        return PROFILES["attestation_general"]
    if category in ("national_cert", "full_mock") or exam_type == "national_cert":
        return PROFILES.get(_SUBJECT_TO_MS.get(assessment_subject(test), ""))
    return None


def check_test(test, profile: ExamProfile) -> dict[str, Any]:
    """Compare a test's questions with the profile's official block layout."""
    questions = list(test.questions.order_by("position", "id").values_list("question_type", flat=True))
    issues: list[dict[str, Any]] = []
    blocks = []
    for block in profile.blocks:
        segment = questions[block.first - 1: block.last]
        allowed = _KIND_QTYPES.get(block.kind, set())
        mismatched = sum(1 for qtype in segment if qtype not in allowed)
        present = len(segment)
        blocks.append({"code": block.code, "first": block.first, "last": block.last, "kind": block.kind,
                       "expected": block.count, "present": present, "mismatched": mismatched})
        if present < block.count:
            issues.append({"code": "block_incomplete", "block": block.code, "expected": block.count, "present": present})
        if mismatched:
            issues.append({"code": "block_type_mismatch", "block": block.code, "count": mismatched})
    if profile.blocks and len(questions) > profile.total_tasks:
        issues.append({"code": "too_many_tasks", "expected": profile.total_tasks, "present": len(questions)})
    time_limit = getattr(test, "time_limit_minutes", None) or getattr(test, "time_limit", None)
    if profile.time_minutes and time_limit and int(time_limit) != profile.time_minutes:
        issues.append({"code": "time_differs", "expected": profile.time_minutes, "present": int(time_limit)})
    return {
        "profile": profile.key,
        "version": profile.version,
        "status": profile.status,
        "matches": not issues,
        "total_tasks": profile.total_tasks,
        "present_tasks": len(questions),
        "blocks": blocks,
        "issues": issues,
    }


def practice_notice(test) -> dict[str, Any] | None:
    """Label attached to results so practice scores are never read as official results."""
    profile = profile_for_test(test)
    if profile is None:
        return None
    return {
        "profile": profile.key,
        "version": profile.version,
        "status": profile.status,
        "kind": "practice_estimate",
        "official_national_equivalence": False,
        "official_levels": profile.scoring.get("official_levels") if profile.track == "national_certificate" else None,
    }
