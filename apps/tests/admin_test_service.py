"""
Admin Test Service — Business logic for Admin Test Control Center 4.0.

Provides scoped querysets, metrics aggregation, safe deletion validation,
duplication, bulk actions, and audit logging for LMS test management.
"""

from __future__ import annotations

import logging
from typing import Any

from django.contrib.admin.models import ADDITION, CHANGE, DELETION, LogEntry
from django.contrib.contenttypes.models import ContentType
from django.db import router, transaction
from django.db.models import Count, Q, QuerySet
from django.db.models.deletion import Collector, ProtectedError, RestrictedError

from apps.accounts.access import is_center_admin, is_platform_admin
from apps.accounts.models import AdministrativeAuditEvent
from apps.tests.models import (
    Choice,
    ExamSection,
    GapBlank,
    MatchingOption,
    MatchingPair,
    MatchingPrompt,
    Question,
    ReadingPassage,
    Test,
)

logger = logging.getLogger(__name__)


def log_test_audit(user: Any, test: Test, action_flag: int, message: str) -> None:
    """Safely records an audit log entry in Django admin LogEntry."""
    try:
        if user and getattr(user, "is_authenticated", False):
            ct = ContentType.objects.get_for_model(test)
            LogEntry.objects.log_action(
                user_id=user.pk,
                content_type_id=ct.pk,
                object_id=test.pk,
                object_repr=str(test)[:200],
                action_flag=action_flag,
                change_message=message,
            )
    except Exception as exc:
        logger.warning("Failed to record test audit log for test %s: %s", getattr(test, "id", None), exc)


def get_scoped_tests_queryset(user: Any) -> QuerySet[Test]:
    """
    Returns tests visible to the given user based on RBAC rules:
    - Platform admin: all tests.
    - Center admin: tests created by teachers in the same center or assigned to center's groups.
    - Teacher: only tests created by this teacher.
    - Student / others: empty queryset.
    """
    if not user or not user.is_authenticated or not getattr(user, "is_active", False):
        return Test.objects.none()

    if is_platform_admin(user):
        return Test.objects.all()

    role = getattr(user, "role", None)

    if is_center_admin(user) or role == "center_admin":
        center_id = getattr(user, "learning_center_id", None)
        if center_id:
            return Test.objects.filter(
                Q(created_by__learning_center_id=center_id)
                | Q(assigned_group__branch__center_id=center_id)
                | Q(created_by=user)
            ).distinct()
        return Test.objects.filter(created_by=user)

    if role == "teacher" or getattr(user, "is_teacher", False):
        return Test.objects.filter(Q(created_by=user) | Q(course__teacher=user)).distinct()

    return Test.objects.none()


def annotate_test_metrics(qs: QuerySet[Test]) -> QuerySet[Test]:
    """Annotates test queryset with question, assignment, attempt, and result counts."""
    return qs.annotate(
        q_count=Count("questions", distinct=True),
        attempts_count=Count("attempts", distinct=True),
        assignments_count=Count("homework_assignments", distinct=True),
        results_count=Count("results", distinct=True),
    )


def calculate_test_stats(qs: QuerySet[Test]) -> dict[str, int]:
    """Calculates overall summary metrics for the Control Center header."""
    agg = qs.aggregate(
        total_count=Count("id", distinct=True),
        published_count=Count("id", filter=Q(status="published", is_active=True), distinct=True),
        draft_count=Count("id", filter=Q(status="draft"), distinct=True),
        archived_count=Count("id", filter=Q(status="archived"), distinct=True),
        attempted_count=Count("id", filter=Q(attempts__isnull=False), distinct=True),
    )
    return {
        "total_count": agg.get("total_count") or 0,
        "published_count": agg.get("published_count") or 0,
        "draft_count": agg.get("draft_count") or 0,
        "archived_count": agg.get("archived_count") or 0,
        "attempted_count": agg.get("attempted_count") or 0,
    }


_DELETABLE_TEST_CONTENT = {
    "tests.test", "tests.examsection", "tests.readingpassage", "tests.exampart",
    "tests.questiongroup", "tests.question", "tests.choice", "tests.gapblank",
    "tests.matchingoption", "tests.matchingpair", "tests.matchingprompt",
    "tests.rashexampackage", "tests.studiodraftrevision",
}


def check_safe_deletion(test: Test, *, allow_archived=False) -> tuple[bool, str, dict[str, int]]:
    collector, message, impact = _plan_test_deletion(test, allow_archived=allow_archived)
    return collector is not None, message, impact


def _plan_test_deletion(test: Test, *, allow_archived: bool) -> tuple[Collector | None, str, dict[str, int]]:
    """Retain published material, assignments, and student history by default."""
    attempts_cnt = test.attempts.count()
    results_cnt = test.results.count()
    assignments_cnt = test.homework_assignments.count() + int(test.assigned_group_id is not None)

    details = {
        "questions_count": test.questions.count(),
        "attempts_count": attempts_cnt,
        "results_count": results_cnt,
        "assignments_count": assignments_cnt,
    }

    if attempts_cnt > 0 or results_cnt > 0:
        return (
            None,
            f"Ushbu testda {attempts_cnt} ta o'quvchi urinishi va {results_cnt} ta natija mavjud. "
            "Tarixiy natijalarni saqlash uchun testni o'chirish o'rniga arxivlang.",
            details,
        )

    if assignments_cnt > 0:
        return (
            None,
            f"Ushbu test {assignments_cnt} ta topshiriqqa yoki guruhga biriktirilgan. "
            "O'chirishdan oldin topshiriqlarni bekor qiling yoki testni arxivlang.",
            details,
        )

    if test.status == "published":
        return (
            None,
            "E'lon qilingan testni to'g'ridan-to'g'ri o'chirib bo'lmaydi. "
            "Avval uni arxivlang yoki qoralamaga o'tkazing.",
            details,
        )

    if test.status == Test.Status.ARCHIVED and not allow_archived:
        return None, "Arxivlangan testni doimiy o'chirish alohida tasdiqlashni talab qiladi.", details

    try:
        collector = _collect_test_content(test)
    except (ProtectedError, RestrictedError):
        collector = None
    if collector is None:
        return None, "Test bilan bog'liq yozuvlar saqlanishi kerak.", details

    return collector, "Test xavfsiz o'chirish uchun mos.", details


def _collect_test_content(test: Test) -> Collector | None:
    """Allow deletion of test content only. Preserve every other related record."""
    collector = Collector(using=router.db_for_write(Test, instance=test))
    collector.collect([test])
    if any(model._meta.label_lower not in _DELETABLE_TEST_CONTENT for model in collector.data):
        return None
    fast_deletes = []
    for queryset in collector.fast_deletes:
        if queryset.model._meta.label_lower in _DELETABLE_TEST_CONTENT:
            fast_deletes.append(queryset)
        elif queryset.exists():
            return None
    collector.fast_deletes = fast_deletes
    for (field, value), batches in list(collector.field_updates.items()):
        if field.model._meta.label_lower not in _DELETABLE_TEST_CONTENT:
            if any(batch.exists() if isinstance(batch, QuerySet) else bool(batch) for batch in batches):
                return None
            del collector.field_updates[(field, value)]
    return collector


def delete_test_content(test: Test, actor, *, reason="", allow_archived=False):
    """Check dependencies and record the audit in the caller's locked transaction."""
    collector, message, impact = _plan_test_deletion(test, allow_archived=allow_archived)
    if collector is None:
        return False, message, impact
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk,
        subject_id=test.pk,
        action="test.permanent_delete",
        reason=reason,
        details={"status": test.status, **impact},
    )
    collector.delete()
    return True, message, impact


def _copy_row(instance, **overrides):
    """Copy every concrete field except the primary key, applying FK overrides."""
    model = type(instance)
    values = {}
    for field in model._meta.concrete_fields:
        if field.primary_key or getattr(field, "auto_now", False) or getattr(field, "auto_now_add", False):
            continue
        values[field.attname] = getattr(instance, field.attname)
    values.update(overrides)
    return model.objects.create(**values)


@transaction.atomic
def duplicate_test(test: Test, user: Any, *, title: str | None = None) -> Test:
    """
    Deep-copy a test as a new draft version owned by ``user``.

    Every authoring field is copied, including answer keys (choices, accepted
    text, gap answers and matching pairs), Studio configuration, sections,
    parts, question groups and passages. Attempts, answers, results and
    assignments stay with the original, so a revised version never alters
    historical grading.
    """
    from apps.tests.content_integrity import assert_test_duplicable
    from apps.tests.models import ExamPart, QuestionGroup

    assert_test_duplicable(test)

    new_test = _copy_row(
        test,
        title=(title or f"{test.title} (Nusxa)")[:255],
        status=Test.Status.DRAFT,
        is_active=True,
        mock_code=None,
        created_by_id=user.pk,
        assigned_group_id=None,
    )

    sections = {sec.pk: _copy_row(sec, test_id=new_test.pk) for sec in test.sections.order_by("order", "pk")}
    passages = {
        p.pk: _copy_row(p, test_id=new_test.pk, section_id=sections[p.section_id].pk if p.section_id else None)
        for p in test.passages.order_by("order", "pk")
    }
    parts = {
        part.pk: _copy_row(part, section_id=sections[part.section_id].pk)
        for part in ExamPart.objects.filter(section__test=test).order_by("order", "pk")
    }
    groups = {
        group.pk: _copy_row(
            group,
            part_id=parts[group.part_id].pk,
            passage_id=passages[group.passage_id].pk if group.passage_id in passages else None,
        )
        for group in QuestionGroup.objects.filter(part__section__test=test).order_by("order", "pk")
    }

    for q in test.questions.order_by("position", "pk"):
        new_q = _copy_row(
            q,
            test_id=new_test.pk,
            section_id=sections[q.section_id].pk if q.section_id in sections else None,
            group_id=groups[q.group_id].pk if q.group_id in groups else None,
            reading_passage_id=passages[q.reading_passage_id].pk if q.reading_passage_id in passages else None,
            total_attempts=0,
            correct_attempts=0,
        )
        for choice in q.choices.order_by("position", "pk"):
            _copy_row(choice, question_id=new_q.pk)
        for blank in q.gap_blanks.order_by("position", "pk"):
            _copy_row(blank, question_id=new_q.pk)
        prompts = {mp.pk: _copy_row(mp, question_id=new_q.pk) for mp in q.matching_prompts.order_by("position", "pk")}
        options = {mo.pk: _copy_row(mo, question_id=new_q.pk) for mo in q.matching_options.order_by("position", "pk")}
        for pair in MatchingPair.objects.filter(prompt__question=q):
            if pair.prompt_id in prompts and pair.correct_option_id in options:
                _copy_row(pair, prompt_id=prompts[pair.prompt_id].pk, correct_option_id=options[pair.correct_option_id].pk)

    log_test_audit(user, new_test, ADDITION, f"Duplicated from test #{test.id} ({test.title})")
    return new_test


def archive_test(test: Test, user: Any) -> Test:
    """Sets test to archived status and deactivates it."""
    test.status = "archived"
    test.save()
    log_test_audit(user, test, CHANGE, "Test arxivlandi.")
    return test


def restore_test(test: Test, user: Any) -> Test:
    """Restores an archived test back to draft status."""
    test.status = "draft"
    test.save()
    log_test_audit(user, test, CHANGE, "Test arxivdan qoralamaga qaytarildi.")
    return test


def unpublish_test(test: Test, user: Any) -> Test:
    """Unpublishes a test, moving it to draft status."""
    test.status = "draft"
    test.save()
    log_test_audit(user, test, CHANGE, "Test e'londan olib tashlandi (qoralamaga o'tkazildi).")
    return test


def preview_bulk_action(test_ids: list[int], action: str, user: Any) -> dict[str, Any]:
    """
    Computes preview statistics for a requested bulk action:
    - total_selected
    - drafts_count
    - published_count
    - archived_count
    - has_assignments_count
    - has_attempts_count
    - safe_to_delete_count
    - blocked_from_delete_count
    - retained_count
    - blocked_tests (list of blocked test summaries)
    """
    qs = get_scoped_tests_queryset(user).filter(id__in=test_ids)
    tests = list(annotate_test_metrics(qs))

    total = len(tests)
    drafts = sum(1 for t in tests if t.status == "draft")
    published = sum(1 for t in tests if t.status == "published")
    archived = sum(1 for t in tests if t.status == "archived")
    has_assignments = sum(1 for t in tests if getattr(t, "assignments_count", 0) > 0)
    has_attempts = sum(1 for t in tests if getattr(t, "attempts_count", 0) > 0 or getattr(t, "results_count", 0) > 0)

    safe_delete = []
    blocked_delete = []

    for t in tests:
        is_safe, reason, _ = check_safe_deletion(t)
        if is_safe:
            safe_delete.append(t.id)
        else:
            blocked_delete.append({
                "id": t.id,
                "title": t.title,
                "status": t.status,
                "attempts_count": getattr(t, "attempts_count", 0),
                "assignments_count": getattr(t, "assignments_count", 0),
                "reason": reason,
            })

    return {
        "action": action,
        "total_selected": total,
        "drafts_count": drafts,
        "published_count": published,
        "archived_count": archived,
        "has_assignments_count": has_assignments,
        "has_attempts_count": has_attempts,
        "safe_to_delete_count": len(safe_delete),
        "blocked_from_delete_count": len(blocked_delete),
        "retained_count": len(blocked_delete) if action in ("delete", "delete_unused_drafts") else total,
        "blocked_tests": blocked_delete[:50],
    }


@transaction.atomic
def execute_bulk_action(test_ids: list[int], action: str, user: Any) -> dict[str, Any]:
    """
    Executes a bulk action across eligible tests while strictly enforcing
    the safe deletion policy:
    - 'archive': archives all selected tests.
    - 'restore': restores all selected archived tests to draft.
    - 'unpublish': unpublishes all selected published tests to draft.
    - 'delete_unused_drafts': permanently deletes only drafts with 0 attempts and 0 assignments.
    - 'delete': safely deletes eligible tests and retains/blocks tests with attempts or assignments.
    - 'export_metadata': returns exported metadata dictionary for selected tests.
    """
    qs = get_scoped_tests_queryset(user).filter(id__in=test_ids)
    tests = list(annotate_test_metrics(qs))

    if action == "archive":
        updated = 0
        for t in tests:
            archive_test(t, user)
            updated += 1
        return {"action": action, "processed_count": updated, "status": "success"}

    elif action == "restore":
        updated = 0
        for t in tests:
            restore_test(t, user)
            updated += 1
        return {"action": action, "processed_count": updated, "status": "success"}

    elif action == "unpublish":
        updated = 0
        for t in tests:
            unpublish_test(t, user)
            updated += 1
        return {"action": action, "processed_count": updated, "status": "success"}

    elif action in ("delete", "delete_unused_drafts"):
        deleted_count = 0
        blocked_count = 0
        blocked_items = []

        for t in Test.objects.select_for_update().filter(pk__in=[test.pk for test in tests]).order_by("pk"):
            if action == "delete_unused_drafts" and t.status != "draft":
                blocked_count += 1
                blocked_items.append({"id": t.id, "title": t.title, "reason": "Faqat qoralama testlar o'chiriladi."})
                continue

            is_safe, reason, _ = delete_test_content(t, user)
            if is_safe:
                deleted_count += 1
            else:
                blocked_count += 1
                blocked_items.append({"id": t.id, "title": t.title, "reason": reason})

        return {
            "action": action,
            "deleted_count": deleted_count,
            "blocked_count": blocked_count,
            "retained_count": blocked_count,
            "blocked_items": blocked_items[:20],
            "status": "success",
        }

    elif action == "export_metadata":
        metadata = [
            {
                "id": t.id,
                "title": t.title,
                "subject": t.subject,
                "status": t.status,
                "is_active": t.is_active,
                "difficulty": t.difficulty,
                "time_limit_minutes": t.time_limit_minutes,
                "questions_count": getattr(t, "q_count", 0),
                "attempts_count": getattr(t, "attempts_count", 0),
                "assignments_count": getattr(t, "assignments_count", 0),
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in tests
        ]
        return {
            "action": action,
            "total_exported": len(metadata),
            "data": metadata,
            "status": "success",
        }

    else:
        raise ValueError(f"Noma'lum amaliyot: {action}")


def audit_public_studio_tests(user: Any) -> list[dict[str, Any]]:
    """
    Audits tests in user's tenant scope that were authored/created in Studio
    or have public visibility (PUBLIC / PUBLIC_FREE).
    Identifies candidates for safe migration to GROUP_ONLY.
    """
    scoped = get_scoped_tests_queryset(user).select_related("created_by", "created_by__learning_center")
    public_tests = scoped.filter(
        Q(audience_mode="PUBLIC_FREE") | Q(access_type="PUBLIC")
    ).filter(
        Q(created_by__isnull=False) | Q(questions__config__has_key="studio_type")
    ).distinct().order_by("-created_at")

    audit_items = []
    for t in public_tests:
        hw_count = t.homework_assignments.filter(status="active").count()
        attempts_count = t.attempts.filter(is_preview=False).count()
        results_count = t.results.count()
        owner = t.created_by
        center = getattr(owner, "learning_center", None) if owner else None

        audit_items.append({
            "id": t.id,
            "title": t.title,
            "subject": t.subject,
            "assessment_category": getattr(t, "assessment_category", "classroom_quiz"),
            "status": t.status,
            "owner_id": owner.id if owner else None,
            "owner_name": owner.get_full_name() or owner.email if owner else "Noma'lum",
            "owner_email": owner.email if owner else "",
            "learning_center_id": center.id if center else None,
            "learning_center_name": center.name if center else "Mustaqil",
            "active_assignments_count": hw_count,
            "existing_attempts_count": attempts_count,
            "results_count": results_count,
            "current_access_type": t.access_type,
            "current_audience_mode": getattr(t, "audience_mode", "PUBLIC_FREE"),
            "proposed_access_type": "STUDENTS_ONLY",
            "proposed_audience_mode": "GROUP_ONLY",
            "safe_to_transition": True,
            "created_at": t.created_at.isoformat() if t.created_at else None,
        })
    return audit_items


@transaction.atomic
def apply_studio_tests_visibility_transition(
    user: Any,
    test_ids: list[int],
    target_mode: str = "GROUP_ONLY",
) -> dict[str, Any]:
    """
    Safely transitions selected public tests to GROUP_ONLY (or GROUP_AND_SUBSCRIBERS).
    Scoped to user's permitted queryset so cross-center tampering is prevented.
    Historical attempts and results are preserved untouched.
    Guarantees private tests can never be silently published.
    """
    from django.contrib.admin.models import CHANGE

    if target_mode not in ("GROUP_ONLY", "GROUP_AND_SUBSCRIBERS"):
        raise ValueError("Auditoriya auditi faqat guruhlarga cheklash (GROUP_ONLY yoki GROUP_AND_SUBSCRIBERS) uchun mo'ljallangan.")

    scoped = get_scoped_tests_queryset(user).filter(id__in=test_ids)
    updated = []
    for t in scoped:
        old_mode = getattr(t, "audience_mode", "PUBLIC_FREE")
        # Only migrate tests that are currently public (PUBLIC_FREE or access_type == PUBLIC)
        if old_mode not in ("PUBLIC_FREE",) and t.access_type not in ("PUBLIC",):
            # Already private test: preserve privacy, never publish
            continue

        t.audience_mode = target_mode
        t.access_type = "STUDENTS_ONLY"
        t.save(update_fields=["audience_mode", "access_type"])
        log_test_audit(
            user,
            t,
            CHANGE,
            f"Test audiensiyasi o'zgartirildi: {old_mode} -> {target_mode} (xavfsiz audit orqali)",
        )
        updated.append(t.id)

    return {
        "status": "success",
        "updated_count": len(updated),
        "updated_ids": updated,
        "target_mode": target_mode,
    }


# ---------------------------------------------------------------------------
# Superadmin management workflow: dependency review, ownership and assignments
# ---------------------------------------------------------------------------
_REMOVABLE_ASSIGNMENT_DATA = {"courses.homework"}


def _assignment_removal_collector(homeworks) -> Collector | None:
    """Delete homework rows only when nothing else (submissions, attempts) refers to them."""
    from apps.courses.models import Homework

    homeworks = list(homeworks)
    collector = Collector(using=router.db_for_write(Homework))
    if not homeworks:
        return collector
    try:
        collector.collect(homeworks)
    except (ProtectedError, RestrictedError):
        return None
    if any(model._meta.label_lower not in _REMOVABLE_ASSIGNMENT_DATA for model in collector.data):
        return None
    for queryset in collector.fast_deletes:
        if queryset.model._meta.label_lower not in _REMOVABLE_ASSIGNMENT_DATA and queryset.exists():
            return None
    collector.fast_deletes = [
        qs for qs in collector.fast_deletes if qs.model._meta.label_lower in _REMOVABLE_ASSIGNMENT_DATA
    ]
    for (field, value), batches in list(collector.field_updates.items()):
        if any(batch.exists() if isinstance(batch, QuerySet) else bool(batch) for batch in batches):
            return None
        del collector.field_updates[(field, value)]
    return collector


def _split_assignments(test: Test):
    """Return (removable, retained) homework for this test."""
    from apps.tests.models import TestAttempt

    used = set(
        TestAttempt.objects.filter(classroom_assignment__test=test).values_list("classroom_assignment_id", flat=True)
    )
    removable, retained = [], []
    for hw in test.homework_assignments.annotate(submission_count=Count("submissions")).order_by("pk"):
        (retained if hw.submission_count or hw.pk in used else removable).append(hw)
    return removable, retained


def eligible_test_owners(test: Test) -> QuerySet:
    """Active staff who may own the test without crossing a learning-center boundary."""
    from apps.accounts.models import User

    owners = User.objects.filter(is_active=True, anonymized_at__isnull=True).filter(
        Q(role__in=(User.Role.TEACHER, User.Role.CENTER_ADMIN, User.Role.ADMIN)) | Q(is_superuser=True)
    )
    centers = _test_center_ids(test)
    if centers:
        owners = owners.filter(
            Q(role=User.Role.ADMIN) | Q(is_superuser=True)
            | Q(learning_center_id__in=centers) | Q(branch__center_id__in=centers)
            | Q(learning_center__isnull=True, branch__isnull=True)
        )
    return owners.exclude(pk=test.created_by_id).order_by("first_name", "last_name", "email")


def _test_center_ids(test: Test) -> set[int]:
    from apps.courses.models import StudentGroup

    groups = StudentGroup.objects.filter(Q(pk=test.assigned_group_id) | Q(homeworks__test=test)).select_related(
        "branch", "teacher"
    ).distinct()
    centers = set()
    for group in groups:
        center = group.branch.center_id if group.branch_id else getattr(group.teacher, "learning_center_id", None)
        if center:
            centers.add(center)
    return centers


def build_test_management_plan(test: Test) -> dict[str, Any]:
    """Explain dependencies and which lawful lifecycle actions are currently available."""
    from apps.tests.content_integrity import attempt_state

    deletable, delete_message, impact = check_safe_deletion(test, allow_archived=True)
    removable, retained = _split_assignments(test)
    attempts = attempt_state(test)
    owner = test.created_by
    blockers = []
    if test.status == Test.Status.PUBLISHED:
        blockers.append("published")
    if impact["attempts_count"] or impact["results_count"]:
        blockers.append("academic_history")
    if retained:
        blockers.append("assignments_with_work")
    if removable or test.assigned_group_id:
        blockers.append("assignments")
    if not deletable and not blockers:
        blockers.append("external_records")
    return {
        "test": {"id": test.pk, "title": test.title, "status": test.status, "subject": test.subject},
        "owner": {
            "id": owner.pk, "name": owner.get_full_name() or owner.email, "email": owner.email, "role": owner.role,
        } if owner else None,
        "impact": {
            **impact,
            "in_progress_attempts": attempts["in_progress"],
            "removable_assignments": len(removable),
            "retained_assignments": len(retained),
            "classroom_link": bool(test.assigned_group_id),
        },
        "removable_assignments": [
            {"id": hw.pk, "title": hw.title, "group": hw.group.name if hw.group_id else None, "status": hw.status}
            for hw in removable[:50]
        ],
        "blockers": blockers,
        "options": {
            "archive": test.status != Test.Status.ARCHIVED,
            "restore": test.status == Test.Status.ARCHIVED,
            "unpublish": test.status == Test.Status.PUBLISHED,
            "transfer_owner": True,
            "new_version": True,
            "remove_assignments": bool(removable) or bool(test.assigned_group_id),
            "permanent_delete": deletable,
        },
        "delete_detail": delete_message,
        "candidate_owners": [
            {"id": u.pk, "name": u.get_full_name() or u.email, "email": u.email, "role": u.role}
            for u in eligible_test_owners(test)[:200]
        ],
    }


def transfer_test_ownership(test: Test, new_owner, actor, *, reason: str) -> Test:
    """Call inside a transaction with ``test`` locked. History and assignments are unchanged."""
    from apps.accounts.models import AdministrativeAuditEvent
    from apps.tests.mock_service import _get_or_create_mock_course

    if not eligible_test_owners(test).filter(pk=new_owner.pk).exists():
        raise ValueError("Tanlangan foydalanuvchi bu testga egalik qila olmaydi.")
    previous = test.created_by_id
    updates = ["created_by", "updated_at"]
    test.created_by = new_owner
    course = test.course
    # Studio tests live in the author's personal mock course; move them with the owner.
    if course.teacher_id == previous and "mock" in (course.title or "").lower():
        test.course = _get_or_create_mock_course(new_owner)
        updates.append("course")
        if test.module_id and test.module.course_id != test.course_id:
            test.module = None
            updates.append("module")
    test.save(update_fields=updates)
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=test.pk, action="test.ownership_transferred", reason=reason,
        details={"previous_owner_id": previous, "owner_id": new_owner.pk, "course_id": test.course_id},
    )
    return test


def remove_unused_assignments(test: Test, actor, *, reason: str) -> dict[str, int]:
    """Delete assignments nobody has worked on and detach the legacy classroom link."""
    from apps.accounts.models import AdministrativeAuditEvent
    from apps.courses.models import Homework

    removable, retained = _split_assignments(test)
    locked = list(Homework.objects.select_for_update().filter(pk__in=[hw.pk for hw in removable]).order_by("pk"))
    collector = _assignment_removal_collector(locked)
    if collector is None:
        raise ValueError("Topshiriqlarga o'quvchi ishi bog'langan; ular saqlanadi.")
    detached_group = test.assigned_group_id
    if detached_group:
        test.assigned_group = None
        test.save(update_fields=["assigned_group", "updated_at"])
    removed = len(locked)
    AdministrativeAuditEvent.objects.create(
        actor_id=actor.pk, subject_id=test.pk, action="test.assignments_removed", reason=reason,
        details={
            "removed_homework_ids": [hw.pk for hw in locked],
            "retained_homework_ids": [hw.pk for hw in retained],
            "detached_group_id": detached_group,
        },
    )
    if locked:
        collector.delete()
    return {"removed": removed, "retained": len(retained), "detached_group": bool(detached_group)}
