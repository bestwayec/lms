"""Subject registry defaults, capability resolver, and active-attempt helpers."""

from __future__ import annotations

from typing import Any

from .i18n import resolve_lang, subject_badge_label

DEFAULT_PRESETS: list[int] = [30, 45, 60, 90, 120, 150, 180]

DEFAULT_SUBJECT_PROFILES: tuple[dict[str, Any], ...] = (
    {
        "subject_code": "ona_tili",
        "title_uz": "Ona tili va adabiyot",
        "title_ru": "Родной язык и литература",
        "title_en": "Uzbek Language & Literature",
        "has_essay_module": True,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 32,
            "y2_matching": 3,
            "o1_open_short": 10,
            "o2_essay": 1,
            "scale_type": "rasch_75_a_plus_c",
        },
        "cbt_tools_json": {
            "split_screen": True,
            "periodic_table": False,
            "solubility_table": False,
            "audio_player": False,
            "katex_math": False,
            "diagram_zoom": False,
            "essay_editor": True,
        },
        "is_active": True,
        "sort_order": 1,
    },
    {
        "subject_code": "ingliz_tili",
        "title_uz": "Ingliz tili",
        "title_ru": "Английский язык",
        "title_en": "English Language",
        "has_essay_module": True,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 35,
            "y2_matching": 0,
            "o1_open_short": 0,
            "o2_essay": 2,
            "scale_type": "multilevel_cefr_75",
        },
        "cbt_tools_json": {
            "split_screen": True,
            "periodic_table": False,
            "solubility_table": False,
            "audio_player": True,
            "katex_math": False,
            "diagram_zoom": False,
            "essay_editor": True,
        },
        "is_active": True,
        "sort_order": 2,
    },
    {
        "subject_code": "kimyo",
        "title_uz": "Kimyo",
        "title_ru": "Химия",
        "title_en": "Chemistry",
        "has_essay_module": False,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 32,
            "y2_matching": 3,
            "o1_open_short": 10,
            "o2_essay": 0,
            "scale_type": "rasch_75_a_plus_c",
        },
        "cbt_tools_json": {
            "split_screen": False,
            "periodic_table": True,
            "solubility_table": True,
            "audio_player": False,
            "katex_math": True,
            "diagram_zoom": True,
            "essay_editor": False,
        },
        "is_active": True,
        "sort_order": 3,
    },
    {
        "subject_code": "biologiya",
        "title_uz": "Biologiya",
        "title_ru": "Биология",
        "title_en": "Biology",
        "has_essay_module": False,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 32,
            "y2_matching": 3,
            "o1_open_short": 10,
            "o2_essay": 0,
            "scale_type": "rasch_75_a_plus_c",
        },
        "cbt_tools_json": {
            "split_screen": False,
            "periodic_table": False,
            "solubility_table": False,
            "audio_player": False,
            "katex_math": False,
            "diagram_zoom": True,
            "essay_editor": False,
        },
        "is_active": True,
        "sort_order": 4,
    },
    {
        "subject_code": "huquq",
        "title_uz": "Huquqshunoslik",
        "title_ru": "Правоведение",
        "title_en": "Law",
        "has_essay_module": False,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 32,
            "y2_matching": 3,
            "o1_open_short": 10,
            "o2_essay": 0,
            "scale_type": "rasch_75_a_plus_c",
        },
        "cbt_tools_json": {
            "split_screen": True,
            "periodic_table": False,
            "solubility_table": False,
            "audio_player": False,
            "katex_math": False,
            "diagram_zoom": False,
            "essay_editor": False,
        },
        "is_active": True,
        "sort_order": 5,
    },
    {
        "subject_code": "matematika",
        "title_uz": "Matematika",
        "title_ru": "Математика",
        "title_en": "Mathematics",
        "has_essay_module": False,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 32,
            "y2_matching": 3,
            "o1_open_short": 10,
            "o2_essay": 0,
            "scale_type": "rasch_75_a_plus_c",
        },
        "cbt_tools_json": {
            "split_screen": False,
            "periodic_table": False,
            "solubility_table": False,
            "audio_player": False,
            "katex_math": True,
            "diagram_zoom": True,
            "essay_editor": False,
        },
        "is_active": True,
        "sort_order": 6,
    },
    {
        "subject_code": "fizika",
        "title_uz": "Fizika",
        "title_ru": "Физика",
        "title_en": "Physics",
        "has_essay_module": False,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 32,
            "y2_matching": 3,
            "o1_open_short": 10,
            "o2_essay": 0,
            "scale_type": "rasch_75_a_plus_c",
        },
        "cbt_tools_json": {
            "split_screen": False,
            "periodic_table": False,
            "solubility_table": False,
            "audio_player": False,
            "katex_math": True,
            "diagram_zoom": True,
            "essay_editor": False,
        },
        "is_active": True,
        "sort_order": 7,
    },
    {
        "subject_code": "tarix",
        "title_uz": "Tarix",
        "title_ru": "История",
        "title_en": "History",
        "has_essay_module": False,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 32,
            "y2_matching": 3,
            "o1_open_short": 10,
            "o2_essay": 0,
            "scale_type": "rasch_75_a_plus_c",
        },
        "cbt_tools_json": {
            "split_screen": False,
            "periodic_table": False,
            "solubility_table": False,
            "audio_player": False,
            "katex_math": False,
            "diagram_zoom": True,
            "essay_editor": False,
        },
        "is_active": True,
        "sort_order": 8,
    },
    {
        "subject_code": "geografiya",
        "title_uz": "Geografiya",
        "title_ru": "География",
        "title_en": "Geography",
        "has_essay_module": False,
        "default_rasch_duration_minutes": 120,
        "allowed_duration_presets": DEFAULT_PRESETS,
        "allow_custom_duration": True,
        "allow_unlimited_practice": True,
        "exam_structure_json": {
            "y1_closed": 32,
            "y2_matching": 3,
            "o1_open_short": 10,
            "o2_essay": 0,
            "scale_type": "rasch_75_a_plus_c",
        },
        "cbt_tools_json": {
            "split_screen": False,
            "periodic_table": False,
            "solubility_table": False,
            "audio_player": False,
            "katex_math": False,
            "diagram_zoom": True,
            "essay_editor": False,
        },
        "is_active": True,
        "sort_order": 9,
    },
)

DEFAULTS_BY_CODE: dict[str, dict[str, Any]] = {
    row["subject_code"]: row for row in DEFAULT_SUBJECT_PROFILES
}

CANONICAL_TO_LEGACY_SUBJECT: dict[str, str] = {
    "ona_tili": "uzbek",
    "ingliz_tili": "english",
    "kimyo": "chemistry",
    "biologiya": "biology",
    "huquq": "law",
    "matematika": "uzbek",
    "fizika": "uzbek",
    "tarix": "uzbek",
    "geografiya": "uzbek",
}

LEGACY_TO_CANONICAL_SUBJECT: dict[str, str] = {
    "uzbek": "ona_tili",
    "english": "ingliz_tili",
    "chemistry": "kimyo",
    "biology": "biologiya",
    "law": "huquq",
    "math": "matematika",
    "physics": "fizika",
    "history": "tarix",
    "geography": "geografiya",
}

ALLOWED_EXAM_TYPES: tuple[str, ...] = (
    "milliy_sertifikat",
    "attestatsiya",
    "bmb",
    "dtm",
    "ielts",
    "multilevel",
)

ALLOWED_TARGET_GRADES: tuple[str, ...] = ("A+", "A", "B+", "B", "C+", "C")


def normalize_subject_code(raw: str | None) -> str | None:
    """Normalize either canonical ('ona_tili') or legacy ('uzbek') subject codes."""
    if not raw or not isinstance(raw, str):
        return None
    clean = raw.strip().lower()
    if clean in DEFAULTS_BY_CODE:
        return clean
    if clean in LEGACY_TO_CANONICAL_SUBJECT:
        return LEGACY_TO_CANONICAL_SUBJECT[clean]
    return None


def legacy_subject_for(subject_code: str) -> str:
    return CANONICAL_TO_LEGACY_SUBJECT.get(subject_code, "uzbek")


def ensure_default_subject_profiles() -> int:
    """Idempotently seed missing SubjectExamProfile records. Returns created count."""
    from .models import SubjectExamProfile

    created = 0
    for row in DEFAULT_SUBJECT_PROFILES:
        _, was_created = SubjectExamProfile.objects.get_or_create(
            subject_code=row["subject_code"],
            defaults={
                "title_uz": row["title_uz"],
                "title_ru": row["title_ru"],
                "title_en": row["title_en"],
                "has_essay_module": row["has_essay_module"],
                "default_rasch_duration_minutes": row["default_rasch_duration_minutes"],
                "allowed_duration_presets": list(row["allowed_duration_presets"]),
                "allow_custom_duration": row["allow_custom_duration"],
                "allow_unlimited_practice": row["allow_unlimited_practice"],
                "exam_structure_json": dict(row["exam_structure_json"]),
                "cbt_tools_json": dict(row["cbt_tools_json"]),
                "is_active": row["is_active"],
                "sort_order": row["sort_order"],
            },
        )
        if was_created:
            created += 1
    return created


def serialize_subject_profile(row: Any, *, lang: str = "uz") -> dict[str, Any]:
    """Serialize either a SubjectExamProfile model instance or a fallback dict."""
    safe_lang = resolve_lang(explicit=lang)
    if isinstance(row, dict):
        code = row["subject_code"]
        title_uz = row["title_uz"]
        title_ru = row["title_ru"]
        title_en = row["title_en"]
        has_essay = bool(row["has_essay_module"])
        default_dur = int(row["default_rasch_duration_minutes"])
        presets = list(row["allowed_duration_presets"])
        allow_custom = bool(row["allow_custom_duration"])
        allow_unlimited = bool(row["allow_unlimited_practice"])
        structure = dict(row["exam_structure_json"])
        tools = dict(row["cbt_tools_json"])
        is_active = bool(row["is_active"])
        sort_order = int(row["sort_order"])
        updated_at = None
    else:
        code = row.subject_code
        title_uz = row.title_uz
        title_ru = row.title_ru
        title_en = row.title_en
        has_essay = bool(row.has_essay_module)
        default_dur = int(row.default_rasch_duration_minutes)
        presets = list(row.allowed_duration_presets or DEFAULT_PRESETS)
        allow_custom = bool(row.allow_custom_duration)
        allow_unlimited = bool(row.allow_unlimited_practice)
        structure = dict(row.exam_structure_json or {})
        tools = dict(row.cbt_tools_json or {})
        is_active = bool(row.is_active)
        sort_order = int(row.sort_order)
        updated_at = row.updated_at.isoformat() if row.updated_at else None

    title = title_ru if safe_lang == "ru" else title_en if safe_lang == "en" else title_uz
    return {
        "subject_code": code,
        "legacy_subject": legacy_subject_for(code),
        "title": title,
        "title_uz": title_uz,
        "title_ru": title_ru,
        "title_en": title_en,
        "has_essay_module": has_essay,
        "badge_label": subject_badge_label(has_essay, safe_lang),
        "default_rasch_duration_minutes": default_dur,
        "allowed_duration_presets": presets,
        "allow_custom_duration": allow_custom,
        "allow_unlimited_practice": allow_unlimited,
        "exam_structure_json": structure,
        "cbt_tools_json": tools,
        "scale_type": structure.get("scale_type", "rasch_75_a_plus_c"),
        "is_active": is_active,
        "sort_order": sort_order,
        "updated_at": updated_at,
    }


def list_subject_profiles(*, include_inactive: bool = False, lang: str = "uz") -> list[dict[str, Any]]:
    from .models import SubjectExamProfile

    db_rows = list(SubjectExamProfile.objects.all().order_by("sort_order", "subject_code"))
    if not db_rows:
        items = list(DEFAULT_SUBJECT_PROFILES)
    else:
        seen = {r.subject_code for r in db_rows}
        items = list(db_rows)
        for d in DEFAULT_SUBJECT_PROFILES:
            if d["subject_code"] not in seen:
                items.append(d)

    serialized = [serialize_subject_profile(item, lang=lang) for item in items]
    if not include_inactive:
        serialized = [s for s in serialized if s["is_active"]]
    serialized.sort(key=lambda s: (s["sort_order"], s["subject_code"]))
    return serialized


def get_subject_profile_dict(subject_code: str, *, lang: str = "uz") -> dict[str, Any] | None:
    from .models import SubjectExamProfile

    norm = normalize_subject_code(subject_code) or subject_code
    db_row = SubjectExamProfile.objects.filter(subject_code=norm).first()
    if db_row is not None:
        return serialize_subject_profile(db_row, lang=lang)
    default_row = DEFAULTS_BY_CODE.get(norm)
    if default_row is not None:
        return serialize_subject_profile(default_row, lang=lang)
    return None


def resolve_user_active_subject_code(user: Any) -> str:
    """Resolve user's canonical active subject code ('ona_tili', 'kimyo', etc.)."""
    if user is None or not getattr(user, "is_authenticated", False):
        return "ona_tili"
    profile = getattr(user, "profile", None)
    if profile is None:
        return "ona_tili"
    prefs = getattr(profile, "subject_study_preferences", None)
    if isinstance(prefs, dict):
        explicit = normalize_subject_code(prefs.get("active_subject_code"))
        if explicit:
            return explicit
        target = prefs.get("student_target")
        if isinstance(target, dict):
            from_target = normalize_subject_code(target.get("target_subject"))
            if from_target:
                return from_target
    legacy = normalize_subject_code(getattr(profile, "active_subject", None))
    return legacy or "ona_tili"


def get_subject_capabilities(user: Any, *, lang: str = "uz") -> dict[str, Any]:
    """Return canonical subject capability payload for the user's active subject."""
    code = resolve_user_active_subject_code(user)
    prof = get_subject_profile_dict(code, lang=lang) or serialize_subject_profile(
        DEFAULTS_BY_CODE["ona_tili"], lang=lang
    )
    return {
        "subject_code": prof["subject_code"],
        "legacy_subject": prof["legacy_subject"],
        "title": prof["title"],
        "has_essay_module": prof["has_essay_module"],
        "default_rasch_duration_minutes": prof["default_rasch_duration_minutes"],
        "allowed_duration_presets": prof["allowed_duration_presets"],
        "allow_custom_duration": prof["allow_custom_duration"],
        "allow_unlimited_practice": prof["allow_unlimited_practice"],
        "exam_structure": prof["exam_structure_json"],
        "cbt_tools": prof["cbt_tools_json"],
        "scale_type": prof["scale_type"],
        "badge_label": prof["badge_label"],
    }


def is_essay_supported_for_user(user: Any) -> tuple[bool, str]:
    """Return ``(allowed, active_subject_code)``."""
    caps = get_subject_capabilities(user)
    return bool(caps["has_essay_module"]), str(caps["subject_code"])


def get_active_attempt_for_user(user: Any):
    """Return the user's active IN_PROGRESS TestAttempt if one exists."""
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    from apps.tests.models import TestAttempt

    return (
        TestAttempt.objects.filter(
            student=user,
            status=TestAttempt.Status.IN_PROGRESS,
            voided_at__isnull=True,
            is_preview=False,
        )
        .only("id", "test_id", "status", "started_at")
        .order_by("-started_at")
        .first()
    )
