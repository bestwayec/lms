"""Auto-sync & query services for UnifiedExamResult and Multi-Tenant Center Overview."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from django.db.models import Avg, Count, Q
from django.utils import timezone

from apps.accounts.access import is_platform_admin

from .i18n import eco_msg, grade_explanation, resolve_lang
from .models import UnifiedExamResult
from .profiles import normalize_subject_code, resolve_user_active_subject_code

logger = logging.getLogger(__name__)


def _to_decimal(value: Any, default: str = "0.00") -> Decimal:
    if value is None or value == "":
        return Decimal(default)
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal(default)


def _derive_source_mode(test: Any, attempt: Any = None) -> str:
    if attempt is not None:
        src = str(getattr(attempt, "access_source", "") or "").lower()
        ms = getattr(attempt, "media_state", None)
        ms_mode = str(ms.get("source_mode") or "").lower() if isinstance(ms, dict) else ""
        if src == "topic_drill" or ms_mode == "topic_drill":
            return UnifiedExamResult.SourceMode.TOPIC_DRILL
        if src == "pin_live" or ms_mode == "pin_live":
            return UnifiedExamResult.SourceMode.PIN_LIVE
    if test is None:
        return UnifiedExamResult.SourceMode.RASCH_MOCK
    cat = str(getattr(test, "assessment_category", "") or "").lower()
    if cat == "topic_test":
        return UnifiedExamResult.SourceMode.TOPIC_DRILL
    return UnifiedExamResult.SourceMode.RASCH_MOCK


def _resolve_context_ids_for_user_and_test(user: Any, test: Any = None) -> tuple[int | None, int | None, int | None]:
    """Resolve (center_id, teacher_id, group_id) without lazy-loading User FK rows."""
    center_id = getattr(user, "learning_center_id", None)
    teacher_id = None
    group_id = None
    if test is not None:
        course = getattr(test, "course", None) if getattr(test, "course_id", None) else None
        if course is not None:
            teacher_id = getattr(course, "teacher_id", None) or getattr(course, "instructor_id", None)
        if teacher_id is None:
            teacher_id = getattr(test, "created_by_id", None)
        if center_id is None and teacher_id is not None and teacher_id == getattr(user, "pk", None):
            center_id = getattr(user, "learning_center_id", None)
        elif center_id is None and teacher_id is not None and getattr(test, "created_by", None) is not None:
            center_id = getattr(test.created_by, "learning_center_id", None)
    return center_id, teacher_id, group_id


def sync_attempt_to_unified_result(
    attempt_or_id: Any,
    *,
    result: Any = None,
    answers: list[Any] | None = None,
    questions_by_id: dict[int, Any] | None = None,
    is_new_attempt: bool = False,
) -> UnifiedExamResult | None:
    """Idempotently upsert a TestAttempt (and its Result) into UnifiedExamResult."""
    from django.db import IntegrityError, transaction

    from apps.results.models import Result
    from apps.tests.models import StudentAnswer, TestAttempt

    if isinstance(attempt_or_id, int):
        attempt = (
            TestAttempt.objects.select_related(
                "student",
                "student__learning_center",
                "test",
                "test__course",
            )
            .filter(pk=attempt_or_id)
            .first()
        )
    else:
        attempt = attempt_or_id

    if attempt is None or getattr(attempt, "is_preview", False) or getattr(attempt, "voided_at", None):
        return None

    if result is None:
        result = Result.all_objects.filter(attempt_id=attempt.pk).first()
    test = getattr(attempt, "test", None)
    student = attempt.student
    subject_code = normalize_subject_code(getattr(test, "subject", None)) or resolve_user_active_subject_code(student)
    center_id, teacher_id, group_id = _resolve_context_ids_for_user_and_test(student, test)

    if attempt.status == TestAttempt.Status.IN_PROGRESS:
        uni_status = UnifiedExamResult.Status.IN_PROGRESS
    elif attempt.status == TestAttempt.Status.PENDING_GRADING or (
        result is not None and result.grading_status == "pending_grading"
    ):
        uni_status = UnifiedExamResult.Status.SUBMITTED
    else:
        uni_status = UnifiedExamResult.Status.GRADED

    raw_score = _to_decimal(result.score if result else getattr(attempt, "score", 0))
    max_score = _to_decimal(result.max_score if result else 0)
    score_pct = _to_decimal(result.percentage if result else 0)

    if result is not None:
        answered = int(result.correct_answers or 0) + int(result.wrong_answers or 0)
        accuracy_pct = (
            (Decimal(result.correct_answers) / Decimal(answered) * Decimal("100")).quantize(Decimal("0.01"))
            if answered > 0
            else Decimal("0.00")
        )
        t_score = _to_decimal(result.rasch_score) if result.rasch_score else None
        grade_label = str(result.rasch_grade or "")
        calibration_mode = str(result.rasch_mode or "practice")
        explanation_text = str(result.rasch_explanation or "")
        completed_at = result.calculated_at or attempt.completed_at or timezone.now()
    else:
        accuracy_pct = score_pct
        t_score = None
        grade_label = ""
        calibration_mode = "practice"
        explanation_text = ""
        completed_at = attempt.completed_at

    if answers is None:
        answers = list(
            StudentAnswer.objects.filter(attempt_id=attempt.pk)
            .select_related("question", "question__section")
        )
    elif questions_by_id:
        for ans in answers:
            q_prefetched = questions_by_id.get(ans.question_id)
            if q_prefetched is not None:
                ans.question = q_prefetched

    missed_item_ids: list[int] = []
    weak_topics: list[str] = []
    seen_topics: set[str] = set()
    for ans in answers:
        if ans.is_correct is not False:
            continue
        q = ans.question
        missed_item_ids.append(int(q.pk))
        candidates: list[str] = []
        skill_tags = getattr(q, "skill_tags", None)
        if isinstance(skill_tags, list):
            candidates.extend(str(tag).strip() for tag in skill_tags if tag)
        elif isinstance(skill_tags, str) and skill_tags.strip():
            candidates.append(skill_tags.strip())
        if getattr(q, "section_id", None) and getattr(q, "section", None) and q.section.name:
            candidates.append(str(q.section.name).strip())
        for t_str in candidates:
            if t_str and t_str not in seen_topics:
                seen_topics.add(t_str)
                weak_topics.append(t_str)

    # Extract Rasch theta/se if present on attempt media_state
    rasch_theta = None
    rasch_se = None
    media_state = getattr(attempt, "media_state", None)
    if isinstance(media_state, dict):
        if media_state.get("rasch_theta") is not None:
            rasch_theta = _to_decimal(media_state.get("rasch_theta"), "0.0000")
        if media_state.get("rasch_se") is not None:
            rasch_se = _to_decimal(media_state.get("rasch_se"), "0.0000")

    explanation_json: dict[str, Any] = {
        "text": explanation_text,
        "correct_answers": int(result.correct_answers) if result else 0,
        "wrong_answers": int(result.wrong_answers) if result else 0,
        "unanswered": int(result.unanswered) if result else 0,
        "time_taken_seconds": int(result.time_taken_seconds) if result else 0,
    }

    # Update StudentTopicMastery (EWMA alpha=0.4 + uncertainty Elo) when attempt is finished
    if uni_status in (UnifiedExamResult.Status.GRADED, UnifiedExamResult.Status.SUBMITTED):
        try:
            from .mastery import update_topic_mastery_from_attempt

            mastery_weak = update_topic_mastery_from_attempt(
                attempt, answers=answers, subject_code=subject_code
            )
            for mslug in mastery_weak:
                if mslug not in seen_topics:
                    seen_topics.add(mslug)
                    weak_topics.append(mslug)
        except Exception:
            logger.exception("Topic mastery update failed for attempt=%s", attempt.pk)

    defaults = {
        "user_id": attempt.student_id,
        "center_id": center_id,
        "teacher_id": teacher_id,
        "group_id": group_id,
        "subject_code": subject_code,
        "source_mode": _derive_source_mode(test, attempt),
        "status": uni_status,
        "title": str(getattr(test, "title", "") or "")[:255],
        "exam_id": attempt.test_id,
        "attempt_id": attempt.pk,
        "raw_score": raw_score,
        "max_score": max_score,
        "score_pct": score_pct,
        "accuracy_pct": accuracy_pct,
        "rasch_theta": rasch_theta,
        "rasch_se": rasch_se,
        "t_score_75": t_score,
        "grade_label": grade_label,
        "calibration_mode": calibration_mode,
        "explanation_json": explanation_json,
        "missed_item_ids": missed_item_ids[:100],
        "weak_topic_ids": weak_topics[:30],
        "completed_at": completed_at,
    }
    source_key = f"attempt:{attempt.pk}"
    if is_new_attempt:
        try:
            with transaction.atomic():
                return UnifiedExamResult.objects.create(source_key=source_key, **defaults)
        except IntegrityError:
            pass
    obj, _ = UnifiedExamResult.objects.update_or_create(
        source_key=source_key,
        defaults=defaults,
    )
    if obj.status == UnifiedExamResult.Status.GRADED:
        try:
            from .telegram_notify import notify_user_exam_result_via_telegram

            notify_user_exam_result_via_telegram(obj)
        except Exception:
            logger.debug("Telegram notification skipped for attempt=%s", attempt.pk, exc_info=True)
    return obj


def sync_essay_to_unified_result(submission_or_id: Any) -> UnifiedExamResult | None:
    """Idempotently upsert an EssaySubmission into UnifiedExamResult."""
    from apps.essays.models import EssaySubmission

    if isinstance(submission_or_id, int):
        sub = (
            EssaySubmission.objects.select_related("student", "student__learning_center", "topic")
            .filter(pk=submission_or_id)
            .first()
        )
    else:
        sub = submission_or_id

    if sub is None:
        return None

    student = sub.student
    topic = getattr(sub, "topic", None)
    raw_subj = getattr(topic, "subject", None) if topic is not None else None
    subject_code = normalize_subject_code(raw_subj) or resolve_user_active_subject_code(student)
    if subject_code not in ("ona_tili", "ingliz_tili"):
        subject_code = "ona_tili"

    center = getattr(student, "learning_center", None)
    teacher = getattr(topic, "created_by", None) if topic is not None else None

    status_map = {
        EssaySubmission.Status.DRAFT: UnifiedExamResult.Status.IN_PROGRESS,
        EssaySubmission.Status.PENDING: UnifiedExamResult.Status.AI_PENDING,
        EssaySubmission.Status.AI_PENDING: UnifiedExamResult.Status.AI_PENDING,
        EssaySubmission.Status.ERROR: UnifiedExamResult.Status.GRADING_FAILED_RETRYABLE,
        EssaySubmission.Status.PENDING_TEACHER: UnifiedExamResult.Status.SUBMITTED,
        EssaySubmission.Status.GRADED: UnifiedExamResult.Status.GRADED,
        EssaySubmission.Status.AI_GRADED: UnifiedExamResult.Status.GRADED,
        EssaySubmission.Status.AI_EVALUATED: UnifiedExamResult.Status.GRADED,
        EssaySubmission.Status.TEACHER_REVIEWED: UnifiedExamResult.Status.GRADED,
    }
    uni_status = status_map.get(sub.status, UnifiedExamResult.Status.SUBMITTED)

    raw_score = _to_decimal(sub.total_score)
    max_score = _to_decimal(sub.max_score, "24.00")
    score_pct = (
        (raw_score / max_score * Decimal("100")).quantize(Decimal("0.01"))
        if max_score > 0
        else Decimal("0.00")
    )
    score_pct = min(Decimal("100.00"), max(Decimal("0.00"), score_pct))

    title = (
        (topic.title if topic else "")
        or getattr(sub, "custom_title", "")
        or "Esse"
    )[:255]

    raw_result = sub.raw_result if isinstance(sub.raw_result, dict) else {}
    band = raw_result.get("overall_band")
    grade_label = f"Band {band}" if band else ""

    obj, _ = UnifiedExamResult.objects.update_or_create(
        source_key=f"essay:{sub.pk}",
        defaults={
            "user": student,
            "center": center,
            "teacher": teacher,
            "group": None,
            "subject_code": subject_code,
            "source_mode": UnifiedExamResult.SourceMode.ESSAY,
            "status": uni_status,
            "title": title,
            "essay_submission": sub,
            "raw_score": raw_score,
            "max_score": max_score,
            "score_pct": score_pct,
            "accuracy_pct": score_pct,
            "t_score_75": None,
            "grade_label": grade_label,
            "calibration_mode": "practice",
            "explanation_json": {"text": str(sub.summary or ""), "word_count": int(sub.word_count or 0)},
            "missed_item_ids": [],
            "weak_topic_ids": [],
            "completed_at": sub.graded_at or sub.updated_at or sub.created_at,
        },
    )
    if obj.status == UnifiedExamResult.Status.GRADED:
        try:
            from .telegram_notify import notify_user_exam_result_via_telegram

            notify_user_exam_result_via_telegram(obj)
        except Exception:
            logger.debug("Telegram notification skipped for essay=%s", sub.pk, exc_info=True)
    return obj


def serialize_unified_result(row: UnifiedExamResult, *, lang: str = "uz", include_detail: bool = False) -> dict[str, Any]:
    t_val = float(row.t_score_75) if row.t_score_75 is not None else None
    pct_val = float(row.score_pct or 0)
    expl = row.explanation_json if isinstance(row.explanation_json, dict) else {}
    data: dict[str, Any] = {
        "id": row.pk,
        "source_key": row.source_key,
        "subject_code": row.subject_code,
        "source_mode": row.source_mode,
        "status": row.status,
        "title": row.title,
        "exam_id": row.exam_id,
        "attempt_id": row.attempt_id,
        "essay_submission_id": row.essay_submission_id,
        "raw_score": float(row.raw_score or 0),
        "max_score": float(row.max_score or 0),
        "score_pct": pct_val,
        "accuracy_pct": float(row.accuracy_pct or 0),
        "rasch_theta": float(row.rasch_theta) if row.rasch_theta is not None else None,
        "rasch_se": float(row.rasch_se) if row.rasch_se is not None else None,
        "t_score_75": t_val,
        "grade_label": row.grade_label,
        "calibration_mode": row.calibration_mode,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        "why_this_grade": expl.get("text") or grade_explanation(
            row.grade_label, t_val, pct_val, row.calibration_mode, lang=lang
        ),
    }
    if include_detail:
        data.update(
            {
                "explanation": expl,
                "missed_item_ids": list(row.missed_item_ids or []),
                "weak_topic_ids": list(row.weak_topic_ids or []),
                "center_id": row.center_id,
                "teacher_id": row.teacher_id,
                "group_id": row.group_id,
            }
        )
    return data


class ResultQueryService:
    """Bounded-query read service for UnifiedExamResult & Center multi-tenancy."""

    @staticmethod
    def get_summary(user: Any, *, subject_code: str | None = None, lang: str = "uz") -> dict[str, Any]:
        active_subject = normalize_subject_code(subject_code) or resolve_user_active_subject_code(user)
        base_qs = (
            UnifiedExamResult.objects.filter(user=user, subject_code=active_subject)
            .exclude(status=UnifiedExamResult.Status.IN_PROGRESS)
            .order_by("-completed_at", "-id")
        )
        # Single aggregate query + single slice query (bounded SQL).
        agg = base_qs.aggregate(
            total_attempts=Count("id"),
            avg_score_pct=Avg("score_pct"),
            avg_accuracy_pct=Avg("accuracy_pct"),
        )
        recent = list(base_qs[:5])
        latest = recent[0] if recent else None
        weak_topics: list[str] = []
        seen: set[str] = set()
        for r in recent:
            for tid in (r.weak_topic_ids or []):
                s = str(tid).strip()
                if s and s not in seen:
                    seen.add(s)
                    weak_topics.append(s)
                    if len(weak_topics) >= 8:
                        break
            if len(weak_topics) >= 8:
                break

        return {
            "subject_code": active_subject,
            "total_attempts": int(agg["total_attempts"] or 0),
            "avg_score_pct": round(float(agg["avg_score_pct"] or 0), 1),
            "avg_accuracy_pct": round(float(agg["avg_accuracy_pct"] or 0), 1),
            "latest_grade": latest.grade_label if latest else "",
            "latest_result": serialize_unified_result(latest, lang=lang) if latest else None,
            "recent_results": [serialize_unified_result(r, lang=lang) for r in recent],
            "weak_topics": weak_topics,
        }

    @staticmethod
    def get_history(
        user: Any,
        *,
        subject_code: str | None = None,
        limit: int = 50,
        lang: str = "uz",
    ) -> dict[str, Any]:
        qs = (
            UnifiedExamResult.objects.filter(user=user)
            .exclude(status=UnifiedExamResult.Status.IN_PROGRESS)
            .order_by("-completed_at", "-id")
        )
        norm = normalize_subject_code(subject_code) if subject_code and subject_code != "all" else None
        if norm:
            qs = qs.filter(subject_code=norm)
        capped = max(1, min(int(limit or 50), 100))
        rows = list(qs[:capped])
        counts_raw = (
            UnifiedExamResult.objects.filter(user=user)
            .exclude(status=UnifiedExamResult.Status.IN_PROGRESS)
            .values("subject_code")
            .annotate(cnt=Count("id"))
        )
        subject_counts = {r["subject_code"]: int(r["cnt"]) for r in counts_raw}
        return {
            "results": [serialize_unified_result(r, lang=lang) for r in rows],
            "subject_counts": subject_counts,
            "total": sum(subject_counts.values()),
        }

    @staticmethod
    def can_view_result(user: Any, row: UnifiedExamResult) -> bool:
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        if row.user_id == user.pk:
            return True
        if is_platform_admin(user) or getattr(user, "is_superuser", False):
            return True
        if row.teacher_id and row.teacher_id == user.pk:
            return True
        role = getattr(user, "role", "")
        user_center_id = getattr(user, "learning_center_id", None)
        if role == "center_admin" and user_center_id and row.center_id == user_center_id:
            return True
        return False

    @staticmethod
    def get_center_overview(
        user: Any,
        *,
        center_id: int | None = None,
        lang: str = "uz",
    ) -> tuple[dict[str, Any], int]:
        from apps.accounts.models import User
        from apps.courses.models import StudentGroup
        from apps.organizations.models import LearningCenter

        super_access = bool(is_platform_admin(user) or getattr(user, "is_superuser", False))
        user_center_id = getattr(user, "learning_center_id", None)
        role = getattr(user, "role", "")

        if not super_access:
            if role not in ("center_admin", "teacher") or not user_center_id:
                return {"code": "CENTER_ACCESS_DENIED", "detail": eco_msg("CENTER_ACCESS_DENIED", lang)}, 403
            if center_id is not None and int(center_id) != int(user_center_id):
                return {"code": "CENTER_ACCESS_DENIED", "detail": eco_msg("CENTER_ACCESS_DENIED", lang)}, 403
            target_center_id: int | None = int(user_center_id)
        else:
            target_center_id = int(center_id) if center_id is not None else None

        res_qs = UnifiedExamResult.objects.exclude(status=UnifiedExamResult.Status.IN_PROGRESS)
        user_qs = User.objects.filter(is_active=True)
        group_qs = StudentGroup.objects.all()

        if target_center_id is not None:
            res_qs = res_qs.filter(center_id=target_center_id)
            user_qs = user_qs.filter(learning_center_id=target_center_id)
            group_qs = group_qs.filter(Q(branch__center_id=target_center_id) | Q(teacher__learning_center_id=target_center_id))

        teacher_count = user_qs.filter(role=User.Role.TEACHER).count()
        student_count = user_qs.filter(role=User.Role.STUDENT).count()
        group_count = group_qs.distinct().count()

        agg = res_qs.aggregate(
            submitted_exam_count=Count("id"),
            avg_t_score_75=Avg("t_score_75"),
            avg_score_pct=Avg("score_pct"),
        )
        grade_counts_raw = res_qs.exclude(grade_label="").values("grade_label").annotate(cnt=Count("id"))
        grade_distribution = {k: 0 for k in ("A+", "A", "B+", "B", "C+", "C")}
        for item in grade_counts_raw:
            lbl = str(item["grade_label"]).strip()
            if lbl in grade_distribution:
                grade_distribution[lbl] = int(item["cnt"])

        centers_payload: list[dict[str, Any]] = []
        if super_access:
            centers_payload = [
                {"id": c.pk, "name": c.name, "slug": c.slug, "is_active": c.is_active}
                for c in LearningCenter.objects.order_by("name")[:100]
            ]

        return {
            "scope": "center" if target_center_id is not None else "platform",
            "center_id": target_center_id,
            "teacher_count": int(teacher_count),
            "student_count": int(student_count),
            "group_count": int(group_count),
            "submitted_exam_count": int(agg["submitted_exam_count"] or 0),
            "avg_t_score_75": round(float(agg["avg_t_score_75"] or 0), 2) if agg["avg_t_score_75"] is not None else None,
            "avg_score_pct": round(float(agg["avg_score_pct"] or 0), 1),
            "grade_distribution": grade_distribution,
            "centers": centers_payload,
        }, 200
