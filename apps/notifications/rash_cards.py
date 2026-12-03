"""Private RASH cards on the existing transactional Telegram outbox."""

import html

from apps.notifications.card_i18n import tr
from apps.notifications.outbox import Card, Event, enqueue
from apps.tests.models import ExamWrittenBridge, RashExternalEssayScore, RashResultRevision
from apps.tests.rash_policy import assigned_essay_reviewer


def enqueue_rash_result(attempt, revision):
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
    if msg.event == Event.RASH_CERTIFICATE:
        cert = (Certificate.objects.filter(result=result, certificate_number=msg.payload.get("certificate_number")).first()
                if student_recipient else None)
        if cert is None or not rash_certificate_current(cert):
            return None
        return Card(f"{tr('rash_certificate_ready', lang)}\n\n{title}\n{cert.certificate_number}", open_buttons("/certificates"))

    if msg.event == Event.RASH_REVIEW and student_recipient:
        return None
    state_key = {
        "practice": "rash_submitted", "pending_essay": "rash_review_required", "rejected_essay": "rash_review_rejected",
        "calibration_pending": "rash_waiting_calibration", "scale_review_pending": "rash_waiting_calibration", "final": "rash_graded",
    }[latest.state]
    lines = [tr(state_key, lang), "", title]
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


def _group_summary_data(assignment_id, teacher_id):
    from collections import Counter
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
    package = package_for(assignment.test)
    if package is None or not package.is_released:
        return None
    group = assignment.group
    members = group.students.filter(is_active=True)
    latest: dict[int, tuple[float, int]] = {}
    attempt_results = Result.objects.filter(
        attempt__classroom_assignment=assignment, attempt__is_preview=False, attempt__voided_at__isnull=True,
        test_id=assignment.test_id, student__in=members,
    ).prefetch_related("rash_revisions").order_by("-calculated_at", "-pk")
    pending_reviews = 0
    for res in attempt_results:
        if res.student_id in latest:
            continue
        latest[res.student_id] = (float(res.score or 0), res.attempt_id)
        revs = list(res.rash_revisions.all())
        rev = revs[0] if revs else None
        if rev and rev.state in ("pending_essay", "rejected_essay", "calibration_pending", "scale_review_pending"):
            pending_reviews += 1
    total, completed = members.count(), len(latest)
    # A score average for one or two readers discloses individual performance.
    if completed < 3 or (completed != total and (assignment.due_date is None or assignment.due_date > timezone.now())):
        return None
    avg_raw = round(sum(val for val, _ in latest.values()) / completed, 1)
    attempt_ids = [aid for _, aid in latest.values() if aid]
    missed_topics: Counter[str] = Counter()
    if attempt_ids:
        for ans in StudentAnswer.objects.filter(attempt_id__in=attempt_ids, is_correct=False).select_related("question"):
            topic = (ans.question.config or {}).get("topic")
            if topic:
                missed_topics[str(topic)] += 1
    top_topics = [topic for topic, _ in missed_topics.most_common(3)]
    return assignment, completed, total, avg_raw, pending_reviews, top_topics


def enqueue_group_summary(assignment_id, teacher, *, include_topics: bool = True, include_pending: bool = True):
    data = _group_summary_data(assignment_id, teacher.pk) if teacher.is_active and teacher.role == "teacher" else None
    if data is None:
        raise ValueError("A completed RASH classroom and a verified Telegram binding are required.")
    assignment = data[0]
    return enqueue(
        teacher, Event.RASH_GROUP_SUMMARY, f"rash_group_summary:{assignment.pk}",
        {
            "assignment_id": assignment.pk,
            "group_id": assignment.group_id,
            "chat_id": assignment.group.telegram_chat_id,
            "include_topics": bool(include_topics),
            "include_pending": bool(include_pending),
            "share_mode": "aggregate",
        },
    )


def render_group_summary(msg, lang):
    data = _group_summary_data(msg.payload.get("assignment_id"), msg.recipient_id)
    if data is None:
        return None
    assignment, completed, total, average, pending_reviews, top_topics = data
    if msg.payload.get("group_id") != assignment.group_id or msg.payload.get("chat_id") != assignment.group.telegram_chat_id:
        return None
    title = html.escape(assignment.test.title)
    group = html.escape(assignment.group.name)
    body = tr("rash_group_summary", lang, completed=completed, total=total, average=average)
    extra: list[str] = []
    if msg.payload.get("include_pending", True) and pending_reviews:
        extra.append(tr("rash_pending_reviews", lang, count=pending_reviews))
    if msg.payload.get("include_topics", True) and top_topics:
        extra.append(tr("rash_missed_topics", lang, topics=", ".join(html.escape(t) for t in top_topics)))
    suffix = ("\n" + "\n".join(extra)) if extra else ""
    return assignment.group.telegram_chat_id, Card(f"{title}\n{group}\n\n{body}{suffix}", [])
