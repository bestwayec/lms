"""Topic Mastery Engine (EWMA alpha=0.4 + uncertainty Elo) & Anti-Pigeonholing Drill Builder."""

from __future__ import annotations

import math
import random
from typing import Any

from django.db.models import Q
from django.utils import timezone
from django.utils.text import slugify

from .models import StudentTopicMastery, TopicHomeworkAssignment
from .profiles import legacy_subject_for, normalize_subject_code, resolve_user_active_subject_code

EWMA_ALPHA = 0.4

# Default curriculum taxonomy per canonical subject code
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


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, x))))


def _topic_for_question(question: Any, subject_code: str) -> tuple[str, str, str]:
    """Derive canonical (topic_slug, topic_title, section_title) for a Question."""
    sec_name = ""
    if getattr(question, "section_id", None) and getattr(question, "section", None):
        sec_name = str(question.section.name or "").strip()

    tags = getattr(question, "skill_tags", None)
    raw_topic = ""
    if isinstance(tags, list) and tags:
        raw_topic = str(tags[0] or "").strip()
    elif isinstance(tags, str) and tags.strip():
        raw_topic = tags.strip()
    elif sec_name:
        raw_topic = sec_name

    if raw_topic:
        slug = slugify(raw_topic)[:100] or "umumiy"
        return slug, raw_topic[:200], sec_name[:160]

    defaults = CURRICULUM_TOPICS.get(subject_code) or [("umumiy", "Umumiy mavzu", "Umumiy")]
    pos = max(0, int(getattr(question, "position", 1) or 1) - 1)
    return defaults[pos % len(defaults)]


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


def update_topic_mastery_from_attempt(
    attempt: Any,
    *,
    answers: list[Any] | None = None,
    subject_code: str | None = None,
) -> list[str]:
    """Batch-update StudentTopicMastery from every answer in ``attempt``; returns weakest slugs.

    Uses at most 1 SELECT + 1 bulk_create + 1 bulk_update regardless of exam length.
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
            .select_related("question", "question__section")
        )
    if not answers:
        return []

    mapped: list[tuple[Any, str, str, str, float, float]] = []
    slugs: set[str] = set()
    for ans in answers:
        q = ans.question
        slug, title, sec_title = _topic_for_question(q, resolved_subject)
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


def get_topics_overview(user: Any, *, subject_code: str | None = None) -> dict[str, Any]:
    """Return subject taxonomy merged with student mastery, top 3 weakest topics, and homework."""
    from apps.tests.models import Question

    code = normalize_subject_code(subject_code) or resolve_user_active_subject_code(user)
    legacy = legacy_subject_for(code)

    mastery_rows = list(
        StudentTopicMastery.objects.filter(user=user, subject_code=code).order_by("mastery_score", "topic_slug")
    )
    by_slug = {r.topic_slug: r for r in mastery_rows}

    # Count available published questions for this subject
    total_q = Question.objects.filter(test__subject=legacy, test__status="published").count()

    topics: list[dict[str, Any]] = []
    seen: set[str] = set()
    for slug, title, sec in CURRICULUM_TOPICS.get(code, []):
        seen.add(slug)
        row = by_slug.get(slug)
        topics.append(
            {
                "topic_slug": slug,
                "topic_title": title,
                "section_title": sec,
                "mastery_score": round(row.mastery_score, 3) if row else 0.0,
                "mastery_pct": round((row.mastery_score if row else 0.0) * 100.0, 1),
                "elo_theta": round(row.elo_theta, 3) if row else 0.0,
                "attempts_count": row.attempts_count if row else 0,
                "available_questions": total_q,
                "last_practiced_at": row.last_practiced_at.isoformat() if (row and row.last_practiced_at) else None,
            }
        )
    # Include any custom DB topics learned from live tests
    for row in mastery_rows:
        if row.topic_slug not in seen:
            topics.append(
                {
                    "topic_slug": row.topic_slug,
                    "topic_title": row.topic_title,
                    "section_title": row.section_title,
                    "mastery_score": round(row.mastery_score, 3),
                    "mastery_pct": round(row.mastery_score * 100.0, 1),
                    "elo_theta": round(row.elo_theta, 3),
                    "attempts_count": row.attempts_count,
                    "available_questions": total_q,
                    "last_practiced_at": row.last_practiced_at.isoformat() if row.last_practiced_at else None,
                }
            )

    weakest = [
        {
            "topic_slug": r.topic_slug,
            "topic_title": r.topic_title,
            "mastery_pct": round(r.mastery_score * 100.0, 1),
            "elo_theta": round(r.elo_theta, 3),
            "attempts_count": r.attempts_count,
        }
        for r in mastery_rows[:3]
    ]

    # Assigned post-exam homework for student's groups
    group_ids = list(user.student_groups.values_list("id", flat=True)) if hasattr(user, "student_groups") else []
    hw_rows = list(
        TopicHomeworkAssignment.objects.filter(group_id__in=group_ids, subject_code=code).order_by("-created_at")[:5]
    ) if group_ids else []
    homeworks = [
        {
            "id": hw.pk,
            "title": hw.title,
            "topic_slugs": hw.topic_slugs_json or [],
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
    """Anti-pigeonholing drill builder (70% weak topics + 30% reinforcement in recommended mode)."""
    from apps.tests.models import Question, Test, TestAttempt

    code = normalize_subject_code(subject_code) or resolve_user_active_subject_code(user)
    legacy = legacy_subject_for(code)
    target_count = max(5, min(int(question_count or 10), 30))

    # Locate candidate questions for this subject
    base_qs = Question.objects.filter(
        Q(test__subject=legacy) | Q(test__subject=code),
        test__status="published",
    ).select_related("test", "section")

    if difficulty in ("easy", "medium", "hard"):
        diff_qs = base_qs.filter(test__difficulty=difficulty)
        if diff_qs.exists():
            base_qs = diff_qs

    all_q = list(base_qs[:200])
    if not all_q:
        # Fallback to any published test in the DB for drill continuity
        all_q = list(Question.objects.select_related("test", "section")[:100])
    if not all_q:
        raise ValueError("NO_DRILL_QUESTIONS")

    weak_slugs: set[str] = set()
    if mode == "recommended":
        weak_slugs = set(
            StudentTopicMastery.objects.filter(user=user, subject_code=code)
            .order_by("mastery_score")
            .values_list("topic_slug", flat=True)[:3]
        )
    elif topic_slugs:
        weak_slugs = {str(s).strip().lower() for s in topic_slugs if s}

    weak_pool = []
    other_pool = []
    for q in all_q:
        slug, _, _ = _topic_for_question(q, code)
        if slug in weak_slugs:
            weak_pool.append(q)
        else:
            other_pool.append(q)

    rng = random.SystemRandom()
    rng.shuffle(weak_pool)
    rng.shuffle(other_pool)

    # Anti-pigeonholing blend: ~70% weak topics + ~30% reinforcement items
    if mode == "recommended" and weak_pool:
        weak_quota = max(1, int(round(target_count * 0.7)))
        picked = weak_pool[:weak_quota]
        picked_ids = {q.pk for q in picked}
        reinf = [q for q in other_pool if q.pk not in picked_ids][: max(0, target_count - len(picked))]
        selected = picked + reinf
    else:
        combined = weak_pool + other_pool
        selected = combined[:target_count]

    if not selected:
        selected = all_q[:target_count]

    # Pick the primary host test (so existing TakeTest runner works identically!)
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
            "topic_slugs": sorted(weak_slugs),
            "question_ids": [q.pk for q in selected],
            "difficulty": difficulty,
        },
    )
    return {
        "attempt_id": attempt.pk,
        "test_id": host_test.pk,
        "route": f"/take/{attempt.pk}",
        "source_mode": "topic_drill",
        "drill_mode": mode,
        "question_count": len(selected),
        "weak_topic_slugs": sorted(weak_slugs),
    }
