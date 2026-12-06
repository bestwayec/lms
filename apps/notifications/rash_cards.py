"""Private RASH cards on the existing transactional Telegram outbox."""

import html

from django.conf import settings

from apps.notifications.card_i18n import SUPPORTED as CARD_LANGS, tr
from apps.notifications.outbox import Card, Event, enqueue
from apps.tests.models import ExamWrittenBridge, RashExternalEssayScore, RashResultRevision
from apps.tests.rash_architecture import assessment_subject, is_english_assessment
from apps.tests.rash_policy import assigned_essay_reviewer
from apps.tests.rash_subjects import subject_telegram_header


def group_public_privacy_allows_individual_data() -> bool:
    """Default False: public/linked Telegram group summaries NEVER expose private grades or individual mistakes."""
    return bool(getattr(settings, "TELEGRAM_GROUP_ALLOW_PUBLIC_INDIVIDUAL_GRADES", False))


def enqueue_rash_result(attempt, revision):
    if attempt is None or is_english_assessment(getattr(attempt, "test", None)):
        return
    payload = {"result_id": revision.result_id, "revision": revision.number}
    enqueue(attempt.student, Event.RASH_RESULT, f"rash_result:{revision.pk}:student", payload)
    teacher = assigned_essay_reviewer(attempt)
    if teacher is None:
        return
    if revision.state == RashResultRevision.State.PENDING_ESSAY:
        online = ExamWrittenBridge.objects.filter(attempt=attempt, essay_submission__isnull=False).exists()
        claim = RashExternalEssayScore.objects.filter(attempt=attempt, status=RashExternalEssayScore.Status.PENDING).exists()
        if online or claim:
            enqueue(teacher, Event.RASH_REVIEW, f"rash_review:{revision.pk}:{teacher.pk}", payload)
    elif revision.state != RashResultRevision.State.REJECTED_ESSAY:
        enqueue(teacher, Event.RASH_RESULT, f"rash_result:{revision.pk}:{teacher.pk}", payload)


def enqueue_rash_certificate(certificate):
    if getattr(certificate, "test", None) is not None and is_english_assessment(certificate.test):
        return
    enqueue(
        certificate.student, Event.RASH_CERTIFICATE, f"rash_certificate:{certificate.certificate_number}",
        {"result_id": certificate.result_id, "revision": certificate.rash_revision.number,
         "certificate_number": certificate.certificate_number},
    )


def render_rash_card(msg, lang, open_buttons):
    from apps.certificates.services.rash import rash_certificate_current
    from apps.results.models import Certificate, Result

    result = Result.objects.select_related("test", "student", "attempt__classroom_assignment__group").filter(
        pk=msg.payload.get("result_id"),
    ).first()
    if result is None or not result.attempt_id or result.attempt.voided_at:
        return None
    if is_english_assessment(result.test):
        return None
    latest = result.rash_revisions.first()
    if not latest or latest.number != msg.payload.get("revision"):
        return None

    student_recipient = msg.recipient_id == result.student_id
    teacher = assigned_essay_reviewer(result.attempt)
    if not student_recipient and (teacher is None or teacher.pk != msg.recipient_id):
        return None
    assignment = result.attempt.classroom_assignment
    group = assignment.group if assignment and assignment.group_id else None
    if not student_recipient and group and not group.students.filter(pk=result.student_id).exists():
        return None

    title = html.escape(result.test.title)
    subj_header = html.escape(subject_telegram_header(assessment_subject(result.test)))
    if msg.event == Event.RASH_CERTIFICATE:
        cert = (Certificate.objects.filter(result=result, certificate_number=msg.payload.get("certificate_number")).first()
                if student_recipient else None)
        if cert is None or not rash_certificate_current(cert):
            return None
        return Card(f"{subj_header}\n{tr('rash_certificate_ready', lang)}\n\n{title}\n{cert.certificate_number}", open_buttons("/certificates"))

    if msg.event == Event.RASH_REVIEW and student_recipient:
        return None
    state_key = {
        "practice": "rash_submitted", "pending_essay": "rash_review_required", "rejected_essay": "rash_review_rejected",
        "calibration_pending": "rash_waiting_calibration", "scale_review_pending": "rash_waiting_calibration", "final": "rash_graded",
    }[latest.state]
    lines = [subj_header, tr(state_key, lang), "", title]
    if not student_recipient:
        lines.append(f"{tr('student_label', lang)}: {html.escape(result.student.get_full_name() or result.student.email)}")
        if group:
            lines.append(f"{tr('group_label', lang)}: {html.escape(group.name)}")
    lines.append(f"{tr('correct_answers', lang)}: {latest.objective_raw}/{result.total_questions}")
    if latest.essay_raw is not None:
        lines.append(f"{tr('rash_verified_essay', lang)}: {latest.essay_raw}/24")
    elif latest.state in (RashResultRevision.State.PENDING_ESSAY, RashResultRevision.State.REJECTED_ESSAY):
        lines.append(tr("rash_essay_pending_line", lang))
    if latest.state == RashResultRevision.State.FINAL:
        lines.append(f"{tr('final_score', lang)}: {latest.score} {latest.level}")
        if student_recipient:
            active_cert = Certificate.objects.filter(result=result, rash_revision=latest).first()
            if active_cert and rash_certificate_current(active_cert):
                lines.append(f"{tr('rash_cert_number_line', lang)}: {html.escape(active_cert.certificate_number)}")
    path = f"/results/{result.pk}" if student_recipient else f"/tests/{result.test_id}/gradebook"
    if msg.event == Event.RASH_REVIEW:
        bridge = ExamWrittenBridge.objects.filter(attempt=result.attempt, essay_submission__isnull=False).first()
        if bridge:
            path = f"/teacher/essays/{bridge.essay_submission_id}/review"
    return Card("\n".join(lines), open_buttons(path))


def _group_summary_data(assignment_id, teacher_id, *, allow_all_subjects: bool = False):
    from collections import Counter
    from django.db.models import Q
    from django.utils import timezone

    from apps.courses.models import Homework, StudentGroup
    from apps.results.models import Result
    from apps.tests.models import StudentAnswer
    from apps.tests.rash_policy import package_for

    assignment = Homework.objects.select_related("group", "test__rash_package").filter(
        pk=assignment_id, group__teacher_id=teacher_id, student_id__isnull=True, status=Homework.Status.ACTIVE,
        group__status=StudentGroup.Status.ACTIVE, group__telegram_chat_id__lt=0, group__telegram_check_status="connected",
    ).first()
    if assignment is None or assignment.test_id is None:
        return None
    english = is_english_assessment(assignment.test)
    package = None if english else package_for(assignment.test)
    if package is None:
        if not allow_all_subjects:
            return None
        if not assignment.test.show_results_immediately and not english:
            return None
    elif not package.is_released:
        return None

    group = assignment.group
    members = group.students.filter(is_active=True)
    latest: dict[int, tuple[float, float, int, float | None]] = {}
    scope_q = Q(attempt__classroom_assignment=assignment)
    if package is None:
        scope_q |= Q(attempt__classroom_assignment__isnull=True)
    attempt_results = (
        Result.objects.filter(
            scope_q,
            attempt__is_preview=False,
            attempt__voided_at__isnull=True,
            test_id=assignment.test_id,
            student__in=members,
        )
        .select_related("attempt")
        .prefetch_related("rash_revisions")
        .order_by("-calculated_at", "-pk")
    )
    pending_reviews = 0
    for res in attempt_results:
        if res.student_id in latest:
            continue
        band = float(res.attempt.band_score) if (english and res.attempt_id and res.attempt.band_score is not None) else None
        latest[res.student_id] = (float(res.score or 0), float(res.percentage or 0), res.attempt_id, band)
        if not english:
            revs = list(res.rash_revisions.all())
            rev = revs[0] if revs else None
            if rev and rev.state in ("pending_essay", "rejected_essay", "calibration_pending", "scale_review_pending"):
                pending_reviews += 1
        elif res.grading_status == "pending_grading":
            pending_reviews += 1
    total, completed = members.count(), len(latest)
    # K-anonymity guard: a score average for 1 or 2 readers discloses individual performance.
    if completed < 3 or (completed != total and (assignment.due_date is None or assignment.due_date > timezone.now())):
        return None
    avg_raw = round(sum(val for val, _, _, _ in latest.values()) / completed, 1)
    avg_pct = round(sum(pct for _, pct, _, _ in latest.values()) / completed, 1)
    bands = [b for _, _, _, b in latest.values() if b is not None]
    avg_band = round(sum(bands) / len(bands), 1) if bands else None
    attempt_ids = [aid for _, _, aid, _ in latest.values() if aid]
    missed_topics: Counter[str] = Counter()
    if attempt_ids:
        for ans in StudentAnswer.objects.filter(attempt_id__in=attempt_ids, is_correct=False).select_related("question"):
            topic = (ans.question.config or {}).get("topic")
            if topic:
                missed_topics[str(topic)] += 1
    top_topics = [topic for topic, _ in missed_topics.most_common(3)]
    return {
        "assignment": assignment,
        "completed": completed,
        "total": total,
        "average_raw": avg_raw,
        "average_percentage": avg_pct,
        "average_band": avg_band,
        "pending_reviews": pending_reviews,
        "top_topics": top_topics,
        "is_english": english,
        "is_rash": package is not None,
    }


def enqueue_group_summary(
    assignment_id,
    teacher,
    *,
    include_topics: bool = True,
    include_pending: bool = True,
    share_mode: str = "aggregate",
    include_individual_grades: bool = False,
    include_mistakes: bool = False,
    language: str | None = None,
    allow_all_subjects: bool = False,
):
    if (
        share_mode != "aggregate" or include_individual_grades or include_mistakes
    ) and not group_public_privacy_allows_individual_data():
        raise PermissionError(
            "Public Telegram group summaries cannot disclose private student grades or individual question mistakes."
        )
    data = (
        _group_summary_data(assignment_id, teacher.pk, allow_all_subjects=allow_all_subjects)
        if teacher.is_active and teacher.role == "teacher"
        else None
    )
    if data is None:
        raise ValueError("A completed classroom and a verified Telegram binding are required.")
    assignment = data["assignment"]
    clean_lang = (language or "").strip().lower()[:2]
    payload = {
        "assignment_id": assignment.pk,
        "group_id": assignment.group_id,
        "chat_id": assignment.group.telegram_chat_id,
        "include_topics": bool(include_topics),
        "include_pending": bool(include_pending),
        "share_mode": "aggregate",
        "allow_all_subjects": bool(allow_all_subjects),
    }
    if clean_lang in CARD_LANGS:
        payload["language"] = clean_lang
    return enqueue(
        teacher, Event.RASH_GROUP_SUMMARY, f"rash_group_summary:{assignment.pk}",
        payload,
    )


def render_group_summary(msg, lang):
    # Enforce default group privacy guard even if a payload were manually crafted.
    if msg.payload.get("share_mode", "aggregate") != "aggregate" and not group_public_privacy_allows_individual_data():
        return None
    if (msg.payload.get("include_individual_grades") or msg.payload.get("include_mistakes")) and not group_public_privacy_allows_individual_data():
        return None

    allow_all = bool(msg.payload.get("allow_all_subjects", False))
    data = _group_summary_data(msg.payload.get("assignment_id"), msg.recipient_id, allow_all_subjects=allow_all)
    if data is None:
        return None
    assignment = data["assignment"]
    if msg.payload.get("group_id") != assignment.group_id or msg.payload.get("chat_id") != assignment.group.telegram_chat_id:
        return None

    effective_lang = msg.payload.get("language") or lang
    if effective_lang not in CARD_LANGS:
        effective_lang = "uz"

    title = html.escape(assignment.test.title)
    group = html.escape(assignment.group.name)
    if data["is_english"]:
        body = tr(
            "english_group_summary",
            effective_lang,
            completed=data["completed"],
            total=data["total"],
            average=data["average_percentage"],
        )
    else:
        body = tr(
            "rash_group_summary",
            effective_lang,
            completed=data["completed"],
            total=data["total"],
            average=data["average_raw"],
        )
    extra: list[str] = []
    if data["is_english"] and data["average_band"] is not None:
        extra.append(tr("english_group_avg_band", effective_lang, band=data["average_band"]))
    if msg.payload.get("include_pending", True) and data["pending_reviews"]:
        extra.append(tr("rash_pending_reviews", effective_lang, count=data["pending_reviews"]))
    if msg.payload.get("include_topics", True) and data["top_topics"]:
        extra.append(tr("rash_missed_topics", effective_lang, topics=", ".join(html.escape(t) for t in data["top_topics"])))
    extra.append(tr("group_privacy_footer", effective_lang))
    suffix = ("\n" + "\n".join(extra)) if extra else ""
    return assignment.group.telegram_chat_id, Card(f"{title}\n{group}\n\n{body}{suffix}", [])
