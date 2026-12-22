"""Teacher lesson authoring for classrooms and protected lesson materials.

A lesson created from a classroom lives in the classroom teacher's private
"classroom lessons" course and is published to the classroom through the
existing lesson homework, so membership, opening time and history rules are
the same as for every other assignment. Attachments are stored under a private
media prefix and are only delivered through ``lesson_attachment_allowed``.
"""

from __future__ import annotations

from datetime import datetime
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from apps.accounts.access import is_platform_admin
from apps.core.validators import sanitize_text_xss, validate_attachment_upload
from apps.courses.homework_service import _is_current_recipient, can_assign_lesson, create_unified_homework
from apps.courses.models import Course, Homework, Lesson, Module, StudentGroup
from apps.courses.teacher_workspace_service import get_teacher_groups

MAX_LESSON_BODY = 20_000


class LessonError(ValueError):
    pass


def _clean_url(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    try:
        parts = urlsplit(value)
    except ValueError as exc:
        raise LessonError("Havola noto'g'ri.") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname or len(value) > 500:
        raise LessonError("Havola http(s) bilan boshlanishi kerak.")
    return value


def _clean_fields(title: str, body: str, url: str) -> tuple[str, str, str]:
    title = (title or "").strip()
    if not 1 <= len(title) <= 255:
        raise LessonError("Dars sarlavhasi 1–255 belgidan iborat bo'lishi kerak.")
    body = sanitize_text_xss((body or "").strip())
    if len(body) > MAX_LESSON_BODY:
        raise LessonError("Dars matni juda uzun.")
    return title, body, _clean_url(url)


def classroom_lesson_module(teacher) -> Module:
    """The teacher's private course that holds lessons authored from classrooms."""
    course, _ = Course.objects.get_or_create(
        slug=f"classroom-lessons-{teacher.pk}",
        defaults={
            "teacher": teacher,
            "title": "Sinf darslari",
            "description": "Guruhlar uchun yaratilgan darslar.",
            "status": Course.Status.DRAFT,
        },
    )
    module, _ = Module.objects.get_or_create(course=course, title="Darslar", defaults={"position": 0})
    return module


def can_manage_group(user, group: StudentGroup) -> bool:
    return is_platform_admin(user) or get_teacher_groups(user).filter(pk=group.pk).exists()


@transaction.atomic
def create_classroom_lesson(
    user,
    group: StudentGroup,
    *,
    title: str,
    body: str = "",
    url: str = "",
    attachment=None,
    due_date: datetime,
    start_date: datetime | None = None,
    idempotency_key: str | None = None,
) -> tuple[Homework, bool]:
    """Create a lesson and publish it to one classroom as a lesson assignment."""
    if not can_manage_group(user, group):
        raise PermissionError("Bu guruhga dars qo'shish huquqingiz yo'q.")
    if group.status != StudentGroup.Status.ACTIVE:
        raise LessonError("Faqat faol guruhga dars qo'shish mumkin.")
    title, body, url = _clean_fields(title, body, url)
    if not (body or url or attachment):
        raise LessonError("Dars matni, havola yoki fayldan kamida bittasini kiriting.")
    if idempotency_key:
        from apps.courses.homework_service import _namespaced_idempotency_key

        existing = Homework.objects.filter(
            idempotency_key=_namespaced_idempotency_key(user, idempotency_key), created_by=user,
        ).first()
        if existing:
            return existing, False
    if attachment is not None:
        validate_attachment_upload(attachment)
    owner = group.teacher or user
    module = classroom_lesson_module(owner)
    lesson = Lesson.objects.create(
        module=module,
        title=title,
        content_type=Lesson.ContentType.FILE if attachment is not None and not body else Lesson.ContentType.TEXT,
        content_body=body,
        content_url=url,
        position=module.lessons.count(),
    )
    if attachment is not None:
        lesson.attachment.save(attachment.name, attachment, save=True)
    return create_unified_homework(
        user,
        title=title,
        due_date=due_date,
        group_id=group.pk,
        content_type=Homework.ContentType.LESSON,
        lesson_id=lesson.pk,
        start_date=start_date,
        idempotency_key=idempotency_key,
    )


@transaction.atomic
def update_lesson(user, lesson: Lesson, *, title=None, body=None, url=None, attachment=None, remove_attachment=False):
    if not can_assign_lesson(user, lesson):
        raise PermissionError("Bu darsni tahrirlash huquqingiz yo'q.")
    lesson = Lesson.objects.select_for_update().get(pk=lesson.pk)
    new_title, new_body, new_url = _clean_fields(
        lesson.title if title is None else title,
        lesson.content_body if body is None else body,
        lesson.content_url if url is None else url,
    )
    lesson.title, lesson.content_body, lesson.content_url = new_title, new_body, new_url
    lesson.save(update_fields=["title", "content_body", "content_url"])
    if remove_attachment and lesson.attachment:
        lesson.attachment.delete(save=True)
    if attachment is not None:
        validate_attachment_upload(attachment)
        if lesson.attachment:
            lesson.attachment.delete(save=False)
        lesson.attachment.save(attachment.name, attachment, save=True)
    Homework.objects.filter(lesson=lesson, content_type=Homework.ContentType.LESSON).exclude(title=new_title).update(
        title=new_title,
    )
    return lesson


def lesson_attachment_allowed(user, lesson: Lesson) -> bool:
    """Authors and admins, or a current recipient of an open lesson assignment."""
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if can_assign_lesson(user, lesson):
        return True
    assignments = Homework.objects.select_related("group").filter(lesson=lesson, status=Homework.Status.ACTIVE)
    # Staff who manage a classroom the lesson is assigned to may review it.
    if getattr(user, "role", "") != "student" and get_teacher_groups(user).filter(
        pk__in=assignments.exclude(group__isnull=True).values("group_id"),
    ).exists():
        return True
    now = timezone.now()
    for hw in assignments.filter(Homework.recipient_q(user)):
        if (hw.start_date is None or hw.start_date <= now) and _is_current_recipient(hw, user):
            return True
    return False
