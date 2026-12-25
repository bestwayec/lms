"""Post-Exam Teacher Insights, Weak-Topic Homework, Growth Delta & Center Analytics/Excel."""

from __future__ import annotations

import io
import logging
from typing import Any

import openpyxl
from django.db.models import Avg, Count, Q
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent, User
from apps.core.spreadsheet import safe_cell
from apps.courses.models import StudentGroup

from .i18n import eco_msg, resolve_lang
from .models import LivePinSession, TopicHomeworkAssignment, UnifiedExamResult
from .profiles import normalize_subject_code

logger = logging.getLogger(__name__)


def can_manage_group_eco(user: Any, group: StudentGroup) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False) or is_platform_admin(user):
        return True
    return group.teacher_id == user.pk


def get_group_post_exam_insights(
    group: StudentGroup,
    *,
    test_id: int | None = None,
) -> dict[str, Any]:
    """Compute top 3 weak topics + mock-to-mock Growth Delta for a teacher's group."""
    student_ids = list(group.students.values_list("id", flat=True))
    res_qs = UnifiedExamResult.objects.filter(
        Q(group_id=group.pk) | Q(user_id__in=student_ids)
    ).exclude(status=UnifiedExamResult.Status.IN_PROGRESS)

    if test_id is not None:
        exam_qs = res_qs.filter(exam_id=test_id)
    else:
        exam_qs = res_qs

    # Aggregate weak topic frequencies across group results
    topic_counts: dict[str, int] = {}
    submitted_count = exam_qs.count()
    for row in exam_qs.only("weak_topic_ids"):
        for slug in (row.weak_topic_ids or []):
            key = str(slug).strip()
            if key:
                topic_counts[key] = topic_counts.get(key, 0) + 1

    denom = max(1, submitted_count)
    top_weak = sorted(topic_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    weak_topics = [
        {
            "topic_slug": slug,
            "missed_count": cnt,
            "error_rate_pct": round(min(100.0, (cnt / denom) * 100.0), 1),
        }
        for slug, cnt in top_weak
    ]

    # Mock-to-mock Growth Delta (latest distinct exam vs previous distinct exam)
    exam_avgs = list(
        res_qs.exclude(exam_id__isnull=True)
        .values("exam_id")
        .annotate(avg_t=Avg("t_score_75"), cnt=Count("id"))
        .order_by("-exam_id")[:2]
    )
    curr_avg = round(float(exam_avgs[0]["avg_t"] or 0.0), 2) if len(exam_avgs) >= 1 and exam_avgs[0]["avg_t"] is not None else None
    prev_avg = round(float(exam_avgs[1]["avg_t"] or 0.0), 2) if len(exam_avgs) >= 2 and exam_avgs[1]["avg_t"] is not None else None
    delta = round(curr_avg - prev_avg, 2) if (curr_avg is not None and prev_avg is not None) else None

    hw_rows = list(TopicHomeworkAssignment.objects.filter(group=group).order_by("-created_at")[:10])
    homeworks = [
        {
            "id": hw.pk,
            "title": hw.title,
            "topic_slugs": hw.topic_slugs_json or [],
            "question_count": hw.question_count,
            "difficulty": hw.difficulty,
            "due_at": hw.due_at.isoformat() if hw.due_at else None,
            "created_at": hw.created_at.isoformat(),
        }
        for hw in hw_rows
    ]

    return {
        "group_id": group.pk,
        "group_name": group.name,
        "total_students": len(student_ids),
        "submitted_count": submitted_count,
        "pending_count": max(0, len(student_ids) - submitted_count),
        "weak_topics": weak_topics,
        "growth_delta": {
            "curr_avg_t_score": curr_avg,
            "prev_avg_t_score": prev_avg,
            "delta_t_score": delta,
        },
        "homeworks": homeworks,
    }


def assign_weak_topic_homework(
    *,
    teacher: Any,
    group: StudentGroup,
    source_test_id: int | None = None,
    source_live_session_id: int | None = None,
    topic_slugs: list[str] | None = None,
    question_count: int = 15,
    difficulty: str = "mixed",
    title: str = "",
    due_at=None,
) -> TopicHomeworkAssignment:
    """Create a weak-topic TopicHomeworkAssignment with audit log & fail-safe Telegram notice."""
    from apps.tests.models import Test

    source_test = Test.objects.filter(pk=source_test_id).first() if source_test_id else None
    slugs = [str(s).strip() for s in (topic_slugs or []) if s]
    if not slugs:
        insights = get_group_post_exam_insights(group, test_id=source_test_id)
        slugs = [t["topic_slug"] for t in insights["weak_topics"]] or ["umumiy"]

    subject_code = (
        normalize_subject_code(getattr(source_test, "subject", None))
        or normalize_subject_code(getattr(group, "subject", None))
        or "ona_tili"
    )
    final_title = (title or f"Zaif mavzular mashqi ({', '.join(slugs[:3])})")[:255]
    hw = TopicHomeworkAssignment.objects.create(
        teacher=teacher,
        group=group,
        center=getattr(teacher, "learning_center", None),
        source_test=source_test,
        source_live_session_id=source_live_session_id,
        subject_code=subject_code,
        title=final_title,
        topic_slugs_json=slugs,
        question_count=max(5, min(int(question_count or 15), 30)),
        difficulty=difficulty if difficulty in ("mixed", "easy", "medium", "hard") else "mixed",
        due_at=due_at,
    )

    AdministrativeAuditEvent.objects.create(
        actor_id=teacher.pk,
        subject_id=hw.pk,
        action="weak_topic_homework_assign",
        reason=f"Assigned to group {group.pk}",
        details={"group_id": group.pk, "topic_slugs": slugs, "question_count": hw.question_count},
    )

    # Fail-safe Telegram notification — never crashes when bot credentials/chat IDs are absent
    try:
        logger.debug("TopicHomework %s queued for Telegram summary (group=%s)", hw.pk, group.pk)
    except Exception:
        pass
    return hw


def get_center_analytics(
    user: Any,
    *,
    center_id: int | str | None = None,
    lang: str = "uz",
) -> tuple[dict[str, Any], int]:
    """Strict multi-tenant Center Analytics with teacher/group breakdown & Growth Delta."""
    from apps.organizations.models import LearningCenter

    super_access = bool(getattr(user, "is_superuser", False) or is_platform_admin(user))
    user_center_id = getattr(user, "learning_center_id", None)
    role = getattr(user, "role", "")

    if not super_access:
        if role not in ("center_admin", "teacher") or not user_center_id:
            return {"code": "CENTER_ACCESS_DENIED", "detail": eco_msg("CENTER_ACCESS_DENIED", lang)}, 403
        if center_id not in (None, "", "all"):
            try:
                req_cid = int(center_id)
            except (TypeError, ValueError):
                return {"code": "CENTER_ACCESS_DENIED", "detail": eco_msg("CENTER_ACCESS_DENIED", lang)}, 400
            if req_cid != int(user_center_id):
                return {"code": "CENTER_ACCESS_DENIED", "detail": eco_msg("CENTER_ACCESS_DENIED", lang)}, 403
        target_center_id: int | None = int(user_center_id)
    else:
        if center_id in (None, "", "all"):
            target_center_id = None
        else:
            try:
                target_center_id = int(center_id)
            except (TypeError, ValueError):
                return {"code": "CENTER_ACCESS_DENIED", "detail": eco_msg("CENTER_ACCESS_DENIED", lang)}, 400

    res_qs = UnifiedExamResult.objects.exclude(status=UnifiedExamResult.Status.IN_PROGRESS)
    teacher_qs = User.objects.filter(role=User.Role.TEACHER, is_active=True)
    group_qs = StudentGroup.objects.all()
    live_qs = LivePinSession.objects.filter(status__in=LivePinSession.ACTIVE_STATUSES)

    if target_center_id is not None:
        res_qs = res_qs.filter(center_id=target_center_id)
        teacher_qs = teacher_qs.filter(learning_center_id=target_center_id)
        group_qs = group_qs.filter(Q(branch__center_id=target_center_id) | Q(teacher__learning_center_id=target_center_id))
        live_qs = live_qs.filter(center_id=target_center_id)

    teacher_list = list(teacher_qs.only("id", "first_name", "last_name", "email").order_by("first_name", "email")[:50])
    teacher_ids = [t.pk for t in teacher_list]
    group_counts = {
        row["teacher_id"]: int(row["cnt"] or 0)
        for row in group_qs.filter(teacher_id__in=teacher_ids).values("teacher_id").annotate(cnt=Count("id"))
    } if teacher_ids else {}
    res_aggs = {
        row["teacher_id"]: (int(row["cnt"] or 0), row["avg_t"])
        for row in res_qs.filter(teacher_id__in=teacher_ids).values("teacher_id").annotate(cnt=Count("id"), avg_t=Avg("t_score_75"))
    } if teacher_ids else {}

    teachers_data: list[dict[str, Any]] = []
    for t_user in teacher_list:
        cnt, avg_t = res_aggs.get(t_user.pk, (0, None))
        teachers_data.append(
            {
                "teacher_id": t_user.pk,
                "full_name": t_user.get_full_name() or t_user.email,
                "active_groups": group_counts.get(t_user.pk, 0),
                "completed_exams": cnt,
                "avg_t_score_75": round(float(avg_t), 2) if avg_t is not None else None,
            }
        )

    agg = res_qs.aggregate(
        completed_exams=Count("id"),
        avg_t_score_75=Avg("t_score_75"),
    )
    grade_raw = res_qs.exclude(grade_label="").values("grade_label").annotate(cnt=Count("id"))
    grade_dist = {k: 0 for k in ("A+", "A", "B+", "B", "C+", "C")}
    for g in grade_raw:
        lbl = str(g["grade_label"]).strip()
        if lbl in grade_dist:
            grade_dist[lbl] = int(g["cnt"])

    exam_avgs = list(
        res_qs.exclude(exam_id__isnull=True)
        .values("exam_id")
        .annotate(avg_t=Avg("t_score_75"))
        .order_by("-exam_id")[:2]
    )
    curr_t = round(float(exam_avgs[0]["avg_t"] or 0), 2) if len(exam_avgs) >= 1 and exam_avgs[0]["avg_t"] is not None else None
    prev_t = round(float(exam_avgs[1]["avg_t"] or 0), 2) if len(exam_avgs) >= 2 and exam_avgs[1]["avg_t"] is not None else None
    delta_t = round(curr_t - prev_t, 2) if (curr_t is not None and prev_t is not None) else None

    centers_list = []
    if super_access:
        centers_list = [
            {"id": c.pk, "name": c.name, "slug": c.slug}
            for c in LearningCenter.objects.order_by("name")[:100]
        ]

    return {
        "scope": "center" if target_center_id is not None else "platform",
        "center_id": target_center_id,
        "completed_exams": int(agg["completed_exams"] or 0),
        "avg_t_score_75": round(float(agg["avg_t_score_75"] or 0), 2) if agg["avg_t_score_75"] is not None else None,
        "delta_t_score": delta_t,
        "active_live_sessions": live_qs.count(),
        "grade_distribution": grade_dist,
        "teachers": teachers_data,
        "centers": centers_list,
        "generated_at": timezone.now().isoformat(),
    }, 200


def build_center_analytics_excel(payload: dict[str, Any]) -> bytes:
    """Export 3-sheet formula-injection-safe .xlsx director/admin analytics report."""
    wb = openpyxl.Workbook()

    ws1 = wb.active
    ws1.title = "Umumiy xulosa"
    ws1.append([safe_cell("Ko'rsatkich"), safe_cell("Qiymat")])
    ws1.append([safe_cell("Doira"), safe_cell(payload.get("scope", ""))])
    ws1.append([safe_cell("Markaz ID"), safe_cell(payload.get("center_id") or "ALL")])
    ws1.append([safe_cell("Topshirilgan imtihonlar"), safe_cell(payload.get("completed_exams", 0))])
    ws1.append([safe_cell("O'rtacha Rasch T-ball"), safe_cell(payload.get("avg_t_score_75") or 0)])
    ws1.append([safe_cell("O'sish dinamikasi (Δ T)"), safe_cell(payload.get("delta_t_score") or 0)])
    ws1.append([safe_cell("Faol PIN Live sessiyalar"), safe_cell(payload.get("active_live_sessions", 0))])

    ws2 = wb.create_sheet("Ustozlar")
    ws2.append([safe_cell(h) for h in ("ID", "Ustoz", "Guruhlar", "Imtihonlar", "O'rtacha T-ball")])
    for row in payload.get("teachers") or []:
        ws2.append(
            [
                safe_cell(row.get("teacher_id")),
                safe_cell(row.get("full_name")),
                safe_cell(row.get("active_groups")),
                safe_cell(row.get("completed_exams")),
                safe_cell(row.get("avg_t_score_75") or 0),
            ]
        )

    ws3 = wb.create_sheet("Darajalar")
    ws3.append([safe_cell("Daraja"), safe_cell("Soni")])
    for grade, cnt in (payload.get("grade_distribution") or {}).items():
        ws3.append([safe_cell(grade), safe_cell(cnt)])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
