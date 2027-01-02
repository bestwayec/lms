"""Topic Mastery Engine (EWMA alpha=0.4 + uncertainty Elo), Canonical Topic Catalog,
Alias Normalization & Anti-Pigeonholing Drill Builder."""

from __future__ import annotations

import math
import random
import re
from collections import defaultdict
from typing import Any

from django.db.models import Count, Max, Q
from django.utils import timezone
from django.utils.text import slugify

from .models import CurriculumTopic, StudentTopicMastery, TopicHomeworkAssignment
from .profiles import legacy_subject_for, normalize_subject_code, resolve_user_active_subject_code

EWMA_ALPHA = 0.4

# Default curriculum taxonomy per canonical subject code:
# (slug, title_uz, section_title)
CURRICULUM_TOPICS: dict[str, list[tuple[str, str, str]]] = {
    "ona_tili": [
        ("fonetika", "Fonetika va imlo", "Tilshunoslik"),
        ("leksikologiya", "Leksikologiya va frazeologiya", "Tilshunoslik"),
        ("morfologiya", "Morfologiya (so'z turkumlari)", "Grammatika"),
        ("sintaksis", "Sintaksis va punktuatsiya", "Grammatika"),
        ("matn-tahlili", "Matnni o'qish va tahlil", "O'qib tushunish"),
        ("adabiyot", "Mumtoz va zamonaviy adabiyot", "Adabiyot"),
    ],
    "ingliz_tili": [
        ("reading", "Reading Comprehension", "Skills"),
        ("listening", "Listening", "Skills"),
        ("grammar", "Grammar & Syntax", "Language"),
        ("vocabulary", "Vocabulary & Collocations", "Language"),
    ],
    "kimyo": [
        ("umumiy-kimyo", "Umumiy kimyo va atom tuzilishi", "Umumiy"),
        ("anorganik-kimyo", "Anorganik kimyo va reaksiyalar", "Anorganik"),
        ("eritmalar", "Eritmalar va elektroliz", "Fizikaviy"),
        ("organik-kimyo", "Organik kimyo", "Organik"),
        ("masalalar", "Hisoblash masalalari", "Amaliy"),
    ],
    "biologiya": [
        ("sitologiya", "Sitologiya va hujayra", "Umumiy"),
        ("genetika", "Genetika va molekulyar biologiya", "Genetika"),
        ("botanika", "Botanika", "Tizimlar"),
        ("zoologiya", "Zoologiya", "Tizimlar"),
        ("anatomiya", "Odam anatomiyasi", "Fiziologiya"),
    ],
    "huquq": [
        ("konstitutsiya", "Konstitutsiyaviy huquq", "Ommaviy"),
        ("fuqarolik", "Fuqarolik huquqi", "Xususiy"),
        ("jinoyat", "Jinoyat huquqi", "Ommaviy"),
        ("mehnat", "Mehnat va oila huquqi", "Xususiy"),
    ],
    "matematika": [
        ("sonlar-algebra", "Sonlar va algebraik ifodalar", "Algebra"),
        ("tenglamalar", "Tenglama va tengsizliklar", "Algebra"),
        ("funksiyalar", "Funksiyalar va analiz", "Analiz"),
        ("geometriya", "Planimetriya va stereometriya", "Geometriya"),
        ("ehtimollik", "Kombinatorika va ehtimollik", "Diskret"),
    ],
    "fizika": [
        ("mexanika", "Mexanika", "Umumiy"),
        ("termodinamika", "Molekulyar fizika va termodinamika", "Umumiy"),
        ("elektr", "Elektrodinamika", "Elektr"),
        ("optika-kvant", "Optika va kvant fizika", "Zamonaviy"),
    ],
    "tarix": [
        ("qadimgi-dunyo", "Qadimgi dunyo tarixi", "Jahon"),
        ("orta-asrlar", "O'rta asrlar tarixi", "Jahon"),
        ("ozbekiston-tarixi", "O'zbekiston tarixi", "Milliy"),
        ("yangi-davr", "Yangi va eng yangi tarix", "Jahon"),
    ],
    "geografiya": [
        ("tabiiy-geografiya", "Tabiiy geografiya", "Umumiy"),
        ("iqtisodiy-geografiya", "Iqtisodiy geografiya", "Ijtimoiy"),
        ("ozbekiston-geo", "O'zbekiston geografiyasi", "Milliy"),
    ],
}

# Localized display names for default canonical slugs (uz / ru / en)
CURRICULUM_TOPIC_LABELS: dict[str, dict[str, str]] = {
    "fonetika": {
        "uz": "Fonetika va imlo",
        "ru": "Фонетика и орфография",
        "en": "Phonetics & Spelling",
    },
    "leksikologiya": {
        "uz": "Leksikologiya va frazeologiya",
        "ru": "Лексикология и фразеология",
        "en": "Lexicology & Phraseology",
    },
    "morfologiya": {
        "uz": "Morfologiya (so'z turkumlari)",
        "ru": "Морфология (части речи)",
        "en": "Morphology (Parts of Speech)",
    },
    "sintaksis": {
        "uz": "Sintaksis va punktuatsiya",
        "ru": "Синтаксис и пунктуация",
        "en": "Syntax & Punctuation",
    },
    "matn-tahlili": {
        "uz": "Matnni o'qish va tahlil",
        "ru": "Чтение и анализ текста",
        "en": "Reading & Text Analysis",
    },
    "adabiyot": {
        "uz": "Mumtoz va zamonaviy adabiyot",
        "ru": "Классическая и современная литература",
        "en": "Classical & Modern Literature",
    },
    "reading": {
        "uz": "Reading (O'qib tushunish)",
        "ru": "Чтение (Reading)",
        "en": "Reading Comprehension",
    },
    "listening": {
        "uz": "Listening (Tinglab tushunish)",
        "ru": "Аудирование (Listening)",
        "en": "Listening",
    },
    "grammar": {
        "uz": "Grammatika va sintaksis",
        "ru": "Грамматика и синтаксис",
        "en": "Grammar & Syntax",
    },
    "vocabulary": {
        "uz": "Leksika va so'z boyligi",
        "ru": "Лексика и коллокации",
        "en": "Vocabulary & Collocations",
    },
    "umumiy-kimyo": {
        "uz": "Umumiy kimyo va atom tuzilishi",
        "ru": "Общая химия и строение атома",
        "en": "General Chemistry & Atomic Structure",
    },
    "anorganik-kimyo": {
        "uz": "Anorganik kimyo va reaksiyalar",
        "ru": "Неорганическая химия и реакции",
        "en": "Inorganic Chemistry & Reactions",
    },
    "eritmalar": {
        "uz": "Eritmalar va elektroliz",
        "ru": "Растворы и электролиз",
        "en": "Solutions & Electrolysis",
    },
    "organik-kimyo": {
        "uz": "Organik kimyo",
        "ru": "Органическая химия",
        "en": "Organic Chemistry",
    },
    "masalalar": {
        "uz": "Hisoblash masalalari",
        "ru": "Расчётные задачи",
        "en": "Stoichiometry & Calculations",
    },
    "sitologiya": {
        "uz": "Sitologiya va hujayra",
        "ru": "Цитология и клетка",
        "en": "Cytology & Cell Biology",
    },
    "genetika": {
        "uz": "Genetika va molekulyar biologiya",
        "ru": "Генетика и молекулярная биология",
        "en": "Genetics & Molecular Biology",
    },
    "botanika": {
        "uz": "Botanika",
        "ru": "Ботаника",
        "en": "Botany",
    },
    "zoologiya": {
        "uz": "Zoologiya",
        "ru": "Зоология",
        "en": "Zoology",
    },
    "anatomiya": {
        "uz": "Odam anatomiyasi",
        "ru": "Анатомия человека",
        "en": "Human Anatomy",
    },
    "konstitutsiya": {
        "uz": "Konstitutsiyaviy huquq",
        "ru": "Конституционное право",
        "en": "Constitutional Law",
    },
    "fuqarolik": {
        "uz": "Fuqarolik huquqi",
        "ru": "Гражданское право",
        "en": "Civil Law",
    },
    "jinoyat": {
        "uz": "Jinoyat huquqi",
        "ru": "Уголовное право",
        "en": "Criminal Law",
    },
    "mehnat": {
        "uz": "Mehnat va oila huquqi",
        "ru": "Трудовое и семейное право",
        "en": "Labor & Family Law",
    },
}

# Single source of truth for legacy/sub-topic alias -> canonical topic slug
TOPIC_SLUG_ALIASES: dict[str, dict[str, str]] = {
    "ona_tili": {
        "imlo": "fonetika",
        "orfografiya": "fonetika",
        "imlo-va-orfografiya": "fonetika",
        "fonetika-va-imlo": "fonetika",
        "tovushlar": "fonetika",
        "grafika": "fonetika",
        "talaffuz": "fonetika",
        "punktuatsiya": "sintaksis",
        "tinish-belgilari": "sintaksis",
        "sintaksis-va-punktuatsiya": "sintaksis",
        "gap-bolaklari": "sintaksis",
        "qoshma-gap": "sintaksis",
        "uslubiyat": "leksikologiya",
        "stilistika": "leksikologiya",
        "frazeologiya": "leksikologiya",
        "leksika": "leksikologiya",
        "leksikologiya-va-frazeologiya": "leksikologiya",
        "soz-manosi": "leksikologiya",
        "nutq-madaniyati": "leksikologiya",
        "soz-turkumlari": "morfologiya",
        "soz-yasalishi": "morfologiya",
        "grammatika": "morfologiya",
        "morfologiya-soz-turkumlari": "morfologiya",
        "oqib-tushunish": "matn-tahlili",
        "matn": "matn-tahlili",
        "matnni-oqish": "matn-tahlili",
        "matnni-oqish-va-tahlil": "matn-tahlili",
        "ilmiy-matn": "matn-tahlili",
        "badiiy-matn": "matn-tahlili",
        "mumtoz-adabiyot": "adabiyot",
        "zamonaviy-adabiyot": "adabiyot",
        "gazal-tahlili": "adabiyot",
        "mumtoz-va-zamonaviy-adabiyot": "adabiyot",
        "badiiy-asar": "adabiyot",
    },
    "ingliz_tili": {
        "reading-comprehension": "reading",
        "listening-comprehension": "listening",
        "grammar-syntax": "grammar",
        "grammar-and-syntax": "grammar",
        "vocab": "vocabulary",
        "collocations": "vocabulary",
        "vocabulary-collocations": "vocabulary",
    },
    "kimyo": {
        "umumiy": "umumiy-kimyo",
        "atom-tuzilishi": "umumiy-kimyo",
        "anorganik": "anorganik-kimyo",
        "anorganika": "anorganik-kimyo",
        "elektroliz": "eritmalar",
        "organika": "organik-kimyo",
        "organik": "organik-kimyo",
        "hisoblash": "masalalar",
        "stexiometriya": "masalalar",
    },
    "biologiya": {
        "hujayra": "sitologiya",
        "molekulyar-biologiya": "genetika",
        "seleksiya": "genetika",
        "odam-anatomiyasi": "anatomiya",
        "fiziologiya": "anatomiya",
    },
    "huquq": {
        "konstitutsiyaviy-huquq": "konstitutsiya",
        "fuqarolik-huquqi": "fuqarolik",
        "jinoyat-huquqi": "jinoyat",
        "mehnat-huquqi": "mehnat",
        "oila-huquqi": "mehnat",
    },
}

_APOSTROPHE_RE = re.compile(r"[‘’'ʻʼ`´]")


class TopicDrillError(ValueError):
    """Structured error raised by the adaptive drill builder."""

    def __init__(self, code: str, *, http_status: int = 400, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.http_status = http_status
        self.detail = detail or code


def clean_slug_text(raw: Any) -> str:
    """Normalize apostrophes, underscores, whitespace, and lowercase into a clean slug."""
    if not raw:
        return ""
    s = str(raw).strip()
    if not s:
        return ""
    # Strip Uzbek apostrophes (o', g', etc.) so "o'qish" -> "oqish" cleanly before slugify
    s = _APOSTROPHE_RE.sub("", s)
    s = s.replace("_", "-").replace("/", "-")
    return slugify(s)[:100]


def normalize_topic_slug(raw_slug: Any, subject_code: str = "ona_tili") -> str:
    """Canonicalize a raw topic slug/name via subject alias table (single source of truth)."""
    code = normalize_subject_code(subject_code) or "ona_tili"
    cleaned = clean_slug_text(raw_slug)
    if not cleaned:
        return ""
    aliases = TOPIC_SLUG_ALIASES.get(code, {})
    return aliases.get(cleaned, cleaned)


def humanize_topic_slug(slug: str) -> str:
    """Convert an unknown slug into a clean human-readable title (never raw lowercase)."""
    cleaned = str(slug or "").strip().replace("-", " ").replace("_", " ")
    if not cleaned:
        return "Umumiy mavzu"
    return cleaned[:1].upper() + cleaned[1:]


def get_subject_topic_catalog(subject_code: str, *, lang: str = "uz") -> list[dict[str, Any]]:
    """Merge default CURRICULUM_TOPICS with admin-managed CurriculumTopic DB entries."""
    code = normalize_subject_code(subject_code) or "ona_tili"
    safe_lang = lang if lang in ("uz", "ru", "en") else "uz"

    db_rows = list(
        CurriculumTopic.objects.filter(subject_code=code).order_by("sort_order", "slug")
    )
    db_by_slug = {r.slug: r for r in db_rows}

    catalog: list[dict[str, Any]] = []
    seen: set[str] = set()

    for idx, (slug, default_title, default_section) in enumerate(CURRICULUM_TOPICS.get(code, [])):
        seen.add(slug)
        db_row = db_by_slug.get(slug)
        if db_row is not None:
            if not db_row.is_active:
                continue
            title = db_row.localized_title(safe_lang)
            section = db_row.section_title or default_section
            sort_order = db_row.sort_order
            topic_id = db_row.pk
            is_custom = False
        else:
            title = CURRICULUM_TOPIC_LABELS.get(slug, {}).get(safe_lang) or default_title
            section = default_section
            sort_order = (idx + 1) * 10
            topic_id = None
            is_custom = False
        catalog.append(
            {
                "id": topic_id,
                "slug": slug,
                "title": title,
                "title_uz": db_row.title_uz if db_row else CURRICULUM_TOPIC_LABELS.get(slug, {}).get("uz", default_title),
                "title_ru": db_row.title_ru if db_row else CURRICULUM_TOPIC_LABELS.get(slug, {}).get("ru", default_title),
                "title_en": db_row.title_en if db_row else CURRICULUM_TOPIC_LABELS.get(slug, {}).get("en", default_title),
                "section_title": section,
                "sort_order": sort_order,
                "is_custom": is_custom,
            }
        )

    for db_row in db_rows:
        if db_row.slug in seen or not db_row.is_active:
            continue
        seen.add(db_row.slug)
        catalog.append(
            {
                "id": db_row.pk,
                "slug": db_row.slug,
                "title": db_row.localized_title(safe_lang),
                "title_uz": db_row.title_uz,
                "title_ru": db_row.title_ru,
                "title_en": db_row.title_en,
                "section_title": db_row.section_title or "Mavzu",
                "sort_order": db_row.sort_order,
                "is_custom": True,
            }
        )

    catalog.sort(key=lambda item: (item["sort_order"], item["slug"]))
    return catalog


def resolve_topic_display(
    raw_slug: str,
    subject_code: str,
    *,
    lang: str = "uz",
    catalog_by_slug: dict[str, dict[str, Any]] | None = None,
    fallback_title: str = "",
    fallback_section: str = "",
) -> tuple[str, str, str]:
    """Return (canonical_slug, human_readable_title, section_title)."""
    code = normalize_subject_code(subject_code) or "ona_tili"
    canonical = normalize_topic_slug(raw_slug, code) or "umumiy"

    if catalog_by_slug is None:
        catalog_by_slug = {item["slug"]: item for item in get_subject_topic_catalog(code, lang=lang)}

    entry = catalog_by_slug.get(canonical)
    if entry is not None:
        return canonical, entry["title"], entry["section_title"]

    # Check localized default table directly as fallback
    safe_lang = lang if lang in ("uz", "ru", "en") else "uz"
    if canonical in CURRICULUM_TOPIC_LABELS:
        title = CURRICULUM_TOPIC_LABELS[canonical].get(safe_lang) or CURRICULUM_TOPIC_LABELS[canonical]["uz"]
        return canonical, title, fallback_section or "Mavzu"

    # Never leak raw lowercase slug as title
    clean_fallback = str(fallback_title or "").strip()
    if clean_fallback and clean_fallback.lower() != canonical and clean_fallback.lower() != str(raw_slug or "").strip().lower():
        title = clean_fallback[:200]
    else:
        title = humanize_topic_slug(canonical)
    return canonical, title, fallback_section or "Mavzu"


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def _topic_for_question(
    question: Any,
    subject_code: str,
    *,
    lang: str = "uz",
    catalog_by_slug: dict[str, dict[str, Any]] | None = None,
) -> tuple[str, str, str]:
    """Derive canonical (topic_slug, topic_title, section_title) for a Question."""
    code = normalize_subject_code(subject_code) or "ona_tili"
    sec_name = ""
    if getattr(question, "section_id", None) and getattr(question, "section", None):
        sec_name = str(question.section.name or "").strip()

    tags = getattr(question, "skill_tags", None)
    raw_topic = ""
    if isinstance(tags, list) and tags:
        raw_topic = str(tags[0] or "").strip()
    elif isinstance(tags, str) and tags.strip():
        raw_topic = tags.strip()

    # Fall back to test-level topic_slug if question omitted skill_tags
    if not raw_topic:
        test_obj = getattr(question, "test", None)
        test_topic = str(getattr(test_obj, "topic_slug", "") or "").strip()
        if test_topic:
            raw_topic = test_topic
        elif sec_name:
            raw_topic = sec_name

    if raw_topic:
        canonical, title, sec_title = resolve_topic_display(
            raw_topic,
            code,
            lang=lang,
            catalog_by_slug=catalog_by_slug,
            fallback_title=raw_topic,
            fallback_section=sec_name[:160],
        )
        return canonical, title[:200], (sec_title or sec_name)[:160]

    defaults = CURRICULUM_TOPICS.get(code) or [("umumiy", "Umumiy mavzu", "Umumiy")]
    pos = max(0, int(getattr(question, "position", 1) or 1) - 1)
    slug, title, sec = defaults[pos % len(defaults)]
    return resolve_topic_display(
        slug,
        code,
        lang=lang,
        catalog_by_slug=catalog_by_slug,
        fallback_title=title,
        fallback_section=sec,
    )


def _explicit_topic_slugs_for_question(question: Any, subject_code: str) -> set[str]:
    """Return normalized explicit topic slugs attached to a question or its parent test."""
    code = normalize_subject_code(subject_code) or "ona_tili"
    found: set[str] = set()

    tags = getattr(question, "skill_tags", None)
    if isinstance(tags, list):
        for tag in tags:
            ns = normalize_topic_slug(tag, code)
            if ns:
                found.add(ns)
    elif isinstance(tags, str) and tags.strip():
        ns = normalize_topic_slug(tags, code)
        if ns:
            found.add(ns)

    test_obj = getattr(question, "test", None)
    test_topic = normalize_topic_slug(getattr(test_obj, "topic_slug", ""), code)
    if test_topic:
        found.add(test_topic)

    if not found and getattr(question, "section_id", None) and getattr(question, "section", None):
        sec_slug = normalize_topic_slug(question.section.name, code)
        if sec_slug:
            found.add(sec_slug)

    return found


def apply_ewma_elo_update(
    prev_mastery: float,
    prev_theta: float,
    prev_count: int,
    score_ratio: float,
    item_difficulty: float = 0.0,
) -> tuple[float, float, int]:
    """Single-step EWMA (alpha=0.4) + uncertainty Elo update.

    For the first observation (prev_count == 0), mastery initializes cleanly to
    ``score_ratio`` so a strong student starts high and a weak student starts low.
    Subsequent observations blend monotonically with ``alpha = 0.4``.
    """
    s = max(0.0, min(1.0, float(score_ratio)))
    n = max(0, int(prev_count))
    if n == 0:
        new_mastery = s
    else:
        new_mastery = (1.0 - EWMA_ALPHA) * float(prev_mastery) + EWMA_ALPHA * s
    new_mastery = round(max(0.0, min(1.0, new_mastery)), 4)

    k_factor = 1.0 / (1.0 + 0.05 * n)
    expected = _sigmoid(float(prev_theta) - float(item_difficulty))
    new_theta = round(max(-5.0, min(5.0, float(prev_theta) + k_factor * (s - expected))), 4)
    return new_mastery, new_theta, n + 1


def _merge_mastery_rows_by_canonical(
    rows: list[StudentTopicMastery],
    subject_code: str,
    *,
    lang: str = "uz",
    catalog_by_slug: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Aggregate legacy/aliased StudentTopicMastery rows into canonical slugs cleanly."""
    code = normalize_subject_code(subject_code) or "ona_tili"
    if catalog_by_slug is None:
        catalog_by_slug = {item["slug"]: item for item in get_subject_topic_catalog(code, lang=lang)}

    buckets: dict[str, list[StudentTopicMastery]] = defaultdict(list)
    for r in rows:
        canonical = normalize_topic_slug(r.topic_slug, code) or r.topic_slug
        buckets[canonical].append(r)

    merged: dict[str, dict[str, Any]] = {}
    for canonical, group in buckets.items():
        total_attempts = sum(max(0, int(r.attempts_count or 0)) for r in group)
        total_correct = sum(float(r.correct_sum or 0.0) for r in group)
        if total_attempts > 0:
            weighted_mastery = sum(
                float(r.mastery_score or 0.0) * max(1, int(r.attempts_count or 0))
                for r in group
            ) / sum(max(1, int(r.attempts_count or 0)) for r in group)
            weighted_theta = sum(
                float(r.elo_theta or 0.0) * max(1, int(r.attempts_count or 0))
                for r in group
            ) / sum(max(1, int(r.attempts_count or 0)) for r in group)
        else:
            weighted_mastery = sum(float(r.mastery_score or 0.0) for r in group) / max(1, len(group))
            weighted_theta = sum(float(r.elo_theta or 0.0) for r in group) / max(1, len(group))

        latest_ts = max(
            (r.last_practiced_at for r in group if r.last_practiced_at is not None),
            default=None,
        )
        # Prefer canonical row's fallback title/section if custom
        primary_row = next((r for r in group if r.topic_slug == canonical), group[0])
        _, display_title, display_section = resolve_topic_display(
            canonical,
            code,
            lang=lang,
            catalog_by_slug=catalog_by_slug,
            fallback_title=primary_row.topic_title,
            fallback_section=primary_row.section_title,
        )
        merged[canonical] = {
            "topic_slug": canonical,
            "slug": canonical,
            "topic_title": display_title,
            "title": display_title,
            "section_title": display_section,
            "category": display_section,
            "mastery_score": round(max(0.0, min(1.0, weighted_mastery)), 3),
            "mastery_pct": round(max(0.0, min(1.0, weighted_mastery)) * 100.0, 1),
            "mastery_percent": round(max(0.0, min(1.0, weighted_mastery)) * 100.0, 1),
            "elo_theta": round(weighted_theta, 3),
            "attempts_count": total_attempts,
            "attempted_count": total_attempts,
            "correct_sum": round(total_correct, 2),
            "last_practiced_at": latest_ts.isoformat() if latest_ts else None,
        }
    return merged


def get_normalized_weak_topics(
    user: Any,
    *,
    subject_code: str | None = None,
    lang: str = "uz",
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Single source of truth for weakest topics shared by /topics and /dashboard/student."""
    code = normalize_subject_code(subject_code) or resolve_user_active_subject_code(user)
    catalog = get_subject_topic_catalog(code, lang=lang)
    catalog_by_slug = {item["slug"]: item for item in catalog}
    mastery_rows = list(
        StudentTopicMastery.objects.filter(user=user, subject_code=code).order_by("mastery_score", "topic_slug")
    )
    merged = _merge_mastery_rows_by_canonical(
        mastery_rows,
        code,
        lang=lang,
        catalog_by_slug=catalog_by_slug,
    )
    ordered = sorted(
        merged.values(),
        key=lambda row: (row["mastery_score"], -row["attempts_count"], row["topic_slug"]),
    )
    return [
        {
            "topic_slug": row["topic_slug"],
            "slug": row["slug"],
            "topic_title": row["topic_title"],
            "title": row["title"],
            "section_title": row["section_title"],
            "category": row["category"],
            "mastery_pct": row["mastery_pct"],
            "mastery_percent": row["mastery_percent"],
            "elo_theta": row["elo_theta"],
            "attempts_count": row["attempts_count"],
            "attempted_count": row["attempted_count"],
        }
        for row in ordered[:limit]
    ]


def update_topic_mastery_from_attempt(
    attempt: Any,
    *,
    answers: list[Any] | None = None,
    subject_code: str | None = None,
) -> list[str]:
    """Batch-update StudentTopicMastery from every answer in ``attempt``; returns weakest slugs.

    All topic slugs are normalized through the canonical alias table so legacy tags like
    ``imlo`` / ``uslubiyat`` / ``punktuatsiya`` always roll up into their canonical parent.
    """
    from apps.tests.models import StudentAnswer

    if attempt is None or getattr(attempt, "is_preview", False):
        return []
    test = getattr(attempt, "test", None)
    resolved_subject = (
        normalize_subject_code(subject_code)
        or normalize_subject_code(getattr(test, "subject", None))
        or resolve_user_active_subject_code(attempt.student)
    )
    if answers is None:
        answers = list(
            StudentAnswer.objects.filter(attempt_id=attempt.pk)
            .select_related("question", "question__section", "question__test")
        )
    if not answers:
        return []

    catalog_by_slug = {
        item["slug"]: item for item in get_subject_topic_catalog(resolved_subject, lang="uz")
    }
    mapped: list[tuple[Any, str, str, str, float, float]] = []
    slugs: set[str] = set()
    for ans in answers:
        q = ans.question
        slug, title, sec_title = _topic_for_question(
            q,
            resolved_subject,
            lang="uz",
            catalog_by_slug=catalog_by_slug,
        )
        s = 1.0 if bool(ans.is_correct) else 0.0
        b_i = float(getattr(q, "difficulty_logit", 0.0) or 0.0)
        mapped.append((ans, slug, title, sec_title, s, b_i))
        slugs.add(slug)

    existing_rows = {
        row.topic_slug: row
        for row in StudentTopicMastery.objects.filter(
            user_id=attempt.student_id,
            subject_code=resolved_subject,
            topic_slug__in=slugs,
        )
    }

    now = timezone.now()
    to_create: dict[str, StudentTopicMastery] = {}
    to_update_slugs: set[str] = set()
    touched_weak: dict[str, float] = {}

    for _ans, slug, title, sec_title, s, b_i in mapped:
        if slug in existing_rows:
            obj = existing_rows[slug]
            to_update_slugs.add(slug)
        elif slug in to_create:
            obj = to_create[slug]
        else:
            obj = StudentTopicMastery(
                user_id=attempt.student_id,
                subject_code=resolved_subject,
                topic_slug=slug,
                topic_title=title,
                section_title=sec_title,
                mastery_score=0.0,
                elo_theta=0.0,
                attempts_count=0,
                correct_sum=0.0,
            )
            to_create[slug] = obj

        new_m, new_th, new_n = apply_ewma_elo_update(
            obj.mastery_score,
            obj.elo_theta,
            obj.attempts_count,
            s,
            item_difficulty=b_i,
        )
        obj.topic_title = title
        obj.section_title = sec_title
        obj.mastery_score = new_m
        obj.elo_theta = new_th
        obj.attempts_count = new_n
        obj.correct_sum = round(float(obj.correct_sum or 0.0) + s, 2)
        obj.last_practiced_at = now
        if s < 1.0:
            touched_weak[slug] = new_m

    if to_create:
        StudentTopicMastery.objects.bulk_create(list(to_create.values()))
    if to_update_slugs:
        StudentTopicMastery.objects.bulk_update(
            [existing_rows[sl] for sl in to_update_slugs],
            fields=[
                "topic_title",
                "section_title",
                "mastery_score",
                "elo_theta",
                "attempts_count",
                "correct_sum",
                "last_practiced_at",
            ],
        )

    ordered = sorted(touched_weak.items(), key=lambda pair: pair[1])
    return [slug for slug, _ in ordered[:8]]


def update_single_question_mastery(
    user: Any,
    question: Any,
    is_correct: bool,
    *,
    subject_code: str | None = None,
) -> dict[str, Any]:
    """Update StudentTopicMastery immediately after an instant-practice question check."""
    test = getattr(question, "test", None)
    resolved_subject = (
        normalize_subject_code(subject_code)
        or normalize_subject_code(getattr(test, "subject", None))
        or resolve_user_active_subject_code(user)
    )
    catalog_by_slug = {
        item["slug"]: item for item in get_subject_topic_catalog(resolved_subject, lang="uz")
    }
    slug, title, sec_title = _topic_for_question(
        question,
        resolved_subject,
        lang="uz",
        catalog_by_slug=catalog_by_slug,
    )
    s = 1.0 if is_correct else 0.0
    b_i = float(getattr(question, "difficulty_logit", 0.0) or 0.0)

    obj, created = StudentTopicMastery.objects.get_or_create(
        user=user,
        subject_code=resolved_subject,
        topic_slug=slug,
        defaults={
            "topic_title": title,
            "section_title": sec_title,
            "mastery_score": 0.0,
            "elo_theta": 0.0,
            "attempts_count": 0,
            "correct_sum": 0.0,
        },
    )
    new_m, new_th, new_n = apply_ewma_elo_update(
        obj.mastery_score,
        obj.elo_theta,
        obj.attempts_count,
        s,
        item_difficulty=b_i,
    )
    obj.topic_title = title
    obj.section_title = sec_title
    obj.mastery_score = new_m
    obj.elo_theta = new_th
    obj.attempts_count = new_n
    obj.correct_sum = round(float(obj.correct_sum or 0.0) + s, 2)
    obj.last_practiced_at = timezone.now()
    obj.save(
        update_fields=[
            "topic_title",
            "section_title",
            "mastery_score",
            "elo_theta",
            "attempts_count",
            "correct_sum",
            "last_practiced_at",
        ]
    )
    return {
        "topic_slug": slug,
        "topic_title": title,
        "mastery_pct": round(new_m * 100.0, 1),
    }


def _subject_tests_queryset(code: str, legacy: str):
    """Return published active Tests matching canonical or legacy subject code."""
    from apps.tests.models import Test

    return Test.objects.filter(
        Q(subject=legacy) | Q(subject=code),
        status=Test.Status.PUBLISHED,
        is_active=True,
    )


def _is_topic_pack_test(test: Any) -> bool:
    from apps.tests.models import Test

    return bool(
        getattr(test, "exam_type", "") == Test.ExamType.TOPIC_PRACTICE
        or getattr(test, "assessment_category", "") == Test.AssessmentCategory.TOPIC_TEST
        or bool(getattr(test, "topic_slug", ""))
    )


def _resolve_pack_topic_slug(test: Any, subject_code: str, question_slugs: list[str]) -> str:
    """Resolve the primary canonical topic slug for a topic_practice / topic_test pack."""
    if getattr(test, "topic_slug", ""):
        ns = normalize_topic_slug(test.topic_slug, subject_code)
        if ns:
            return ns
    if question_slugs:
        # Most frequent normalized topic slug among its questions
        counts: dict[str, int] = defaultdict(int)
        for s in question_slugs:
            if s:
                counts[s] += 1
        if counts:
            return max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
    return ""


def get_topics_overview(
    user: Any,
    *,
    subject_code: str | None = None,
    lang: str = "uz",
) -> dict[str, Any]:
    """Return subject taxonomy merged with student mastery, topic test packs, exact counts & homework."""
    from apps.results.models import Result
    from apps.tests.access_codes import active_teacher_code_q
    from apps.tests.models import Question, Test
    from apps.tests.visibility import visible_tests

    code = normalize_subject_code(subject_code) or resolve_user_active_subject_code(user)
    legacy = legacy_subject_for(code)
    safe_lang = lang if lang in ("uz", "ru", "en") else "uz"

    catalog = get_subject_topic_catalog(code, lang=safe_lang)
    catalog_by_slug = {item["slug"]: item for item in catalog}

    mastery_rows = list(
        StudentTopicMastery.objects.filter(user=user, subject_code=code).order_by("mastery_score", "topic_slug")
    )
    merged_mastery = _merge_mastery_rows_by_canonical(
        mastery_rows,
        code,
        lang=safe_lang,
        catalog_by_slug=catalog_by_slug,
    )

    # Fetch published tests for this subject & partition into accessible vs locked
    all_subject_tests_qs = _subject_tests_queryset(code, legacy)
    accessible_ids = set(visible_tests(all_subject_tests_qs, user).values_list("id", flat=True))
    teacher_code_ids = set(
        all_subject_tests_qs.filter(active_teacher_code_q(user)).values_list("id", flat=True)
    )

    all_tests = list(
        all_subject_tests_qs.annotate(q_count=Count("questions", distinct=True))
        .only(
            "id",
            "title",
            "exam_type",
            "assessment_category",
            "topic_slug",
            "is_free",
            "difficulty",
            "time_limit_minutes",
            "audience_mode",
            "access_type",
            "assigned_teacher_id",
        )
        .order_by("-created_at", "-id")
    )
    test_by_id = {t.pk: t for t in all_tests}

    # Best score per test for this user (for topic pack badges)
    best_scores_by_test: dict[int, float] = {}
    if all_tests:
        for row in (
            Result.objects.filter(student=user, test_id__in=test_by_id.keys())
            .values("test_id")
            .annotate(best_pct=Max("percentage"))
        ):
            if row["best_pct"] is not None:
                best_scores_by_test[int(row["test_id"])] = round(float(row["best_pct"]), 1)

    # Inspect questions across published tests in this subject (1 query, zero N+1)
    available_q_by_topic: dict[str, int] = defaultdict(int)
    locked_q_by_topic: dict[str, int] = defaultdict(int)
    test_q_slugs: dict[int, list[str]] = defaultdict(list)

    if all_tests:
        q_rows = (
            Question.objects.filter(test_id__in=test_by_id.keys())
            .exclude(question_type__in=(Question.QuestionType.WRITTEN, Question.QuestionType.SPEAKING_PROMPT))
            .select_related("section", "test")
            .only("id", "test_id", "skill_tags", "position", "section__name", "test__topic_slug")
        )
        for q in q_rows:
            t_slugs = _explicit_topic_slugs_for_question(q, code)
            if not t_slugs:
                fallback_slug, _, _ = _topic_for_question(q, code, lang=safe_lang, catalog_by_slug=catalog_by_slug)
                t_slugs = {fallback_slug}
            for s in t_slugs:
                test_q_slugs[q.test_id].append(s)
                if q.test_id in accessible_ids:
                    available_q_by_topic[s] += 1
                else:
                    locked_q_by_topic[s] += 1

    # Group dedicated uploaded topic packs per canonical topic slug
    packs_by_topic: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tst in all_tests:
        if not _is_topic_pack_test(tst):
            continue
        pack_slug = _resolve_pack_topic_slug(tst, code, test_q_slugs.get(tst.pk, []))
        if not pack_slug:
            continue
        is_accessible = tst.pk in accessible_ids
        is_free_pack = bool(tst.is_free or tst.audience_mode == Test.AudienceMode.PUBLIC_FREE)
        packs_by_topic[pack_slug].append(
            {
                "id": tst.pk,
                "title": tst.title,
                "question_count": int(getattr(tst, "q_count", 0) or 0),
                "is_free": is_free_pack,
                "is_locked": not is_accessible,
                "is_teacher_bonus": bool(tst.pk in teacher_code_ids or tst.assigned_teacher_id is not None),
                "best_score_percent": best_scores_by_test.get(tst.pk),
                "difficulty": tst.difficulty or "medium",
                "time_limit_minutes": int(tst.time_limit_minutes or 0),
                "exam_type": tst.exam_type,
            }
        )

    topics: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _build_topic_entry(slug: str, title: str, section_title: str) -> dict[str, Any]:
        row = merged_mastery.get(slug)
        packs = packs_by_topic.get(slug, [])
        avail_q = int(available_q_by_topic.get(slug, 0))
        locked_q = int(locked_q_by_topic.get(slug, 0))
        mastery_score = row["mastery_score"] if row else 0.0
        mastery_pct = row["mastery_pct"] if row else 0.0
        attempts_count = row["attempts_count"] if row else 0
        elo_theta = row["elo_theta"] if row else 0.0
        last_practiced_at = row["last_practiced_at"] if row else None
        return {
            "slug": slug,
            "topic_slug": slug,
            "title": title,
            "topic_title": title,
            "category": section_title,
            "section_title": section_title,
            "mastery_score": mastery_score,
            "mastery_pct": mastery_pct,
            "mastery_percent": mastery_pct,
            "elo_theta": elo_theta,
            "attempts_count": attempts_count,
            "attempted_count": attempts_count,
            "topic_tests_count": len(packs),
            "available_questions": avail_q,
            "available_questions_count": avail_q,
            "locked_questions_count": locked_q,
            "packs": packs,
            "last_practiced_at": last_practiced_at,
        }

    for item in catalog:
        slug = item["slug"]
        seen.add(slug)
        topics.append(_build_topic_entry(slug, item["title"], item["section_title"]))

    # Include any extra merged custom slugs present in mastery or uploaded topic packs
    extra_slugs = sorted((set(merged_mastery.keys()) | set(packs_by_topic.keys())) - seen)
    for slug in extra_slugs:
        row = merged_mastery.get(slug)
        _, title, section = resolve_topic_display(
            slug,
            code,
            lang=safe_lang,
            catalog_by_slug=catalog_by_slug,
            fallback_title=(row["topic_title"] if row else ""),
            fallback_section=(row["section_title"] if row else ""),
        )
        topics.append(_build_topic_entry(slug, title, section))

    weakest = get_normalized_weak_topics(user, subject_code=code, lang=safe_lang, limit=3)

    # Assigned post-exam homework for student's groups
    group_ids = list(user.student_groups.values_list("id", flat=True)) if hasattr(user, "student_groups") else []
    hw_rows = list(
        TopicHomeworkAssignment.objects.filter(group_id__in=group_ids, subject_code=code).order_by("-created_at")[:5]
    ) if group_ids else []
    homeworks = [
        {
            "id": hw.pk,
            "title": hw.title,
            "topic_slugs": [normalize_topic_slug(s, code) for s in (hw.topic_slugs_json or []) if s],
            "question_count": hw.question_count,
            "difficulty": hw.difficulty,
            "due_at": hw.due_at.isoformat() if hw.due_at else None,
            "source_test_id": hw.source_test_id,
        }
        for hw in hw_rows
    ]

    return {
        "subject_code": code,
        "topics": topics,
        "weakest_topics": weakest,
        "assigned_homework": homeworks,
    }


def build_topic_drill_attempt(
    user: Any,
    *,
    subject_code: str | None = None,
    mode: str = "recommended",
    topic_slugs: list[str] | None = None,
    difficulty: str = "all",
    question_count: int = 10,
) -> dict[str, Any]:
    """Anti-pigeonholing drill builder respecting paywall, alias normalization & topic_practice packs."""
    from apps.tests.models import Question, Test, TestAttempt
    from apps.tests.visibility import visible_tests

    code = normalize_subject_code(subject_code) or resolve_user_active_subject_code(user)
    legacy = legacy_subject_for(code)
    target_count = max(5, min(int(question_count or 10), 30))

    # Strict paywall enforcement: ONLY pull from published tests accessible to this user
    all_subject_tests_qs = _subject_tests_queryset(code, legacy)
    accessible_tests_qs = visible_tests(all_subject_tests_qs, user)
    accessible_test_ids = set(accessible_tests_qs.values_list("id", flat=True))
    locked_test_ids = set(
        all_subject_tests_qs.exclude(id__in=accessible_test_ids).values_list("id", flat=True)
    )

    base_qs = (
        Question.objects.filter(test_id__in=accessible_test_ids)
        .exclude(question_type__in=(Question.QuestionType.WRITTEN, Question.QuestionType.SPEAKING_PROMPT))
        .select_related("test", "section")
    )

    if difficulty in ("easy", "medium", "hard"):
        diff_qs = base_qs.filter(
            Q(test__difficulty=difficulty) | Q(config__difficulty=difficulty)
        )
        if diff_qs.exists():
            base_qs = diff_qs

    all_q = list(base_qs[:400])

    # Determine target canonical slugs
    requested_slugs: set[str] = set()
    if mode == "recommended":
        weak_items = get_normalized_weak_topics(user, subject_code=code, limit=3)
        requested_slugs = {item["topic_slug"] for item in weak_items}
    elif topic_slugs:
        requested_slugs = {
            normalize_topic_slug(s, code)
            for s in topic_slugs
            if normalize_topic_slug(s, code)
        }

    def _question_matches_slugs(q: Question, targets: set[str]) -> bool:
        if not targets:
            return False
        explicit = _explicit_topic_slugs_for_question(q, code)
        if explicit & targets:
            return True
        if not explicit:
            fallback_slug, _, _ = _topic_for_question(q, code)
            return fallback_slug in targets
        return False

    # Helper to check whether locked paid tests have matching questions
    def _has_locked_questions(targets: set[str] | None) -> bool:
        if not locked_test_ids:
            return False
        locked_qs = (
            Question.objects.filter(test_id__in=locked_test_ids)
            .exclude(question_type__in=(Question.QuestionType.WRITTEN, Question.QuestionType.SPEAKING_PROMPT))
            .select_related("test", "section")[:300]
        )
        if not targets:
            return len(locked_qs) > 0
        return any(_question_matches_slugs(lq, targets) for lq in locked_qs)

    if not all_q:
        if _has_locked_questions(requested_slugs if mode == "manual" else None):
            raise TopicDrillError("DRILL_REQUIRES_PLAN", http_status=403)
        raise TopicDrillError("NO_DRILL_QUESTIONS", http_status=400)

    # Prioritize dedicated topic_practice / topic_test questions first, then general accessible questions
    matched_priority: list[Question] = []
    matched_other: list[Question] = []
    other_pool: list[Question] = []

    for q in all_q:
        is_match = _question_matches_slugs(q, requested_slugs) if requested_slugs else False
        if is_match:
            if _is_topic_pack_test(q.test):
                matched_priority.append(q)
            else:
                matched_other.append(q)
        else:
            other_pool.append(q)

    rng = random.SystemRandom()
    rng.shuffle(matched_priority)
    rng.shuffle(matched_other)
    rng.shuffle(other_pool)
    weak_pool = matched_priority + matched_other

    if mode == "manual" and requested_slugs:
        if not weak_pool:
            if _has_locked_questions(requested_slugs):
                raise TopicDrillError("DRILL_REQUIRES_PLAN", http_status=403)
            raise TopicDrillError("NO_DRILL_QUESTIONS", http_status=400)
        selected = weak_pool[:target_count]
    elif mode == "recommended" and weak_pool:
        # Anti-pigeonholing blend: ~70% weak topics + ~30% reinforcement items
        weak_quota = max(1, int(round(target_count * 0.7)))
        picked = weak_pool[:weak_quota]
        picked_ids = {q.pk for q in picked}
        reinf = [q for q in other_pool if q.pk not in picked_ids][: max(0, target_count - len(picked))]
        selected = picked + reinf
    else:
        combined = weak_pool + other_pool
        selected = combined[:target_count]

    if not selected:
        raise TopicDrillError("NO_DRILL_QUESTIONS", http_status=400)

    host_test = Test.objects.filter(pk=selected[0].test_id).first()
    attempt = TestAttempt.objects.create(
        test=host_test,
        student=user,
        status=TestAttempt.Status.IN_PROGRESS,
        is_untimed=True,
        mode=TestAttempt.Mode.PRACTICE,
        study_mode="topic_drill",
        access_source="topic_drill",
        media_state={
            "source_mode": "topic_drill",
            "drill_mode": mode,
            "instant_feedback": True,
            "topic_slugs": sorted(requested_slugs),
            "question_ids": [q.pk for q in selected],
            "difficulty": difficulty,
        },
    )
    sorted_slugs = sorted(requested_slugs)
    return {
        "attempt_id": attempt.pk,
        "test_id": host_test.pk,
        "route": f"/take/{attempt.pk}",
        "source_mode": "topic_drill",
        "drill_mode": mode,
        "instant_feedback": True,
        "question_count": len(selected),
        "topic_slug": sorted_slugs[0] if len(sorted_slugs) == 1 else "",
        "topic_slugs": sorted_slugs,
        "weak_topic_slugs": sorted_slugs,
    }
