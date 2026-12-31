"""Canonical service for 27,000 UZS monthly teacher-test subscription & teacher free access codes."""

from __future__ import annotations

import secrets
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.core.locale import resolve_lang
from apps.tests.models import (
    TeacherTestAccessCode,
    TeacherTestAccessRedemption,
    Test,
)

TEACHER_TESTS_MONTHLY_PRICE_UZS = 27_000
TEACHER_TESTS_DURATION_DAYS = 30
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # Unambiguous high-entropy alphabet
_CODE_BODY_LEN = 8


class AccessCodeError(Exception):
    """Typed domain error with machine code and localized message."""

    def __init__(self, code: str, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


_ERROR_MESSAGES: dict[str, dict[str, str]] = {
    "CODE_REQUIRED": {
        "uz": "Iltimos, ustoz bergan kirish kodini kiriting.",
        "ru": "Пожалуйста, введите код доступа от преподавателя.",
        "en": "Please enter the access code provided by your teacher.",
    },
    "CODE_NOT_FOUND": {
        "uz": "Bunday kirish kodi topilmadi. Kodni tekshirib qayta kiriting.",
        "ru": "Такой код доступа не найден. Проверьте код и попробуйте снова.",
        "en": "Access code not found. Please check the code and try again.",
    },
    "CODE_INACTIVE": {
        "uz": "Bu kirish kodi ustoz tomonidan o'chirilgan.",
        "ru": "Этот код доступа был деактивирован преподавателем.",
        "en": "This access code has been deactivated by the teacher.",
    },
    "CODE_EXPIRED": {
        "uz": "Bu kirish kodining amal qilish muddati tugagan.",
        "ru": "Срок действия этого кода доступа истёк.",
        "en": "This access code has expired.",
    },
    "CODE_EXHAUSTED": {
        "uz": "Bu kirish kodi bo'yicha maksimal foydalanish soni tugagan.",
        "ru": "Лимит использований этого кода доступа исчерпан.",
        "en": "This access code has reached its maximum usage limit.",
    },
    "TEST_UNAVAILABLE": {
        "uz": "Ushbu kod biriktirilgan test hozirda nashr qilinmagan yoki faol emas.",
        "ru": "Тест, к которому привязан этот код, сейчас не опубликован или неактивен.",
        "en": "The test linked to this access code is currently unpublished or inactive.",
    },
}


def localized_error(code: str, user: Any = None, request: Any = None) -> str:
    lang = resolve_lang(request if request is not None else user)
    entry = _ERROR_MESSAGES.get(code) or _ERROR_MESSAGES["CODE_NOT_FOUND"]
    return entry.get(lang, entry["uz"])


def normalize_access_code(raw: str | None) -> str:
    return (raw or "").strip().upper()


def generate_unique_access_code(*, prefix: str = "GR-", tries: int = 20) -> str:
    for _ in range(tries):
        body = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_BODY_LEN))
        candidate = f"{prefix}{body}"
        if not TeacherTestAccessCode.objects.filter(code=candidate).exists():
            return candidate
    raise RuntimeError("Could not generate a unique teacher access code.")


def get_test_author_ids(test: Test) -> set[int]:
    ids: set[int] = set()
    created_by_id = getattr(test, "created_by_id", None)
    if created_by_id:
        ids.add(int(created_by_id))
    assigned_teacher_id = getattr(test, "assigned_teacher_id", None)
    if assigned_teacher_id:
        ids.add(int(assigned_teacher_id))
    course = getattr(test, "course", None)
    course_teacher_id = getattr(course, "teacher_id", None) if course is not None else None
    if course_teacher_id:
        ids.add(int(course_teacher_id))
    return ids


def _teacher_is_active(teacher: Any) -> bool:
    return bool(
        teacher is not None
        and getattr(teacher, "is_active", False)
        and not getattr(teacher, "is_banned", False)
    )


def _single_test_is_published(test: Any) -> bool:
    return bool(
        test is not None
        and getattr(test, "is_active", False)
        and getattr(test, "status", "") == Test.Status.PUBLISHED
    )


def active_teacher_code_q(user: Any) -> Q:
    """Query filter selecting ``Test`` rows unlocked for ``user`` by a redeemed teacher code."""
    if not user or not getattr(user, "is_authenticated", False):
        return Q(pk__in=[])
    now = timezone.now()
    valid_redemptions = TeacherTestAccessRedemption.objects.filter(
        student=user,
        access_code__is_active=True,
        access_code__teacher__is_active=True,
        access_code__teacher__is_banned=False,
    ).filter(
        Q(access_code__expires_at__isnull=True) | Q(access_code__expires_at__gt=now)
    )
    test_ids = valid_redemptions.filter(access_code__test__isnull=False).values("access_code__test_id")
    teacher_ids = valid_redemptions.filter(access_code__test__isnull=True).values("access_code__teacher_id")
    return (
        Q(pk__in=test_ids)
        | Q(created_by_id__in=teacher_ids)
        | Q(assigned_teacher_id__in=teacher_ids)
        | Q(course__teacher_id__in=teacher_ids)
    )


def get_user_teacher_code_redemption(user: Any, test: Test) -> TeacherTestAccessRedemption | None:
    """Return the active, unexpired code redemption covering ``test``, or None."""
    if not user or not getattr(user, "is_authenticated", False) or not getattr(test, "pk", None):
        return None
    now = timezone.now()
    author_ids = get_test_author_ids(test)
    scope_q = Q(access_code__test_id=test.pk)
    if author_ids:
        scope_q |= Q(access_code__test__isnull=True, access_code__teacher_id__in=author_ids)
    return (
        TeacherTestAccessRedemption.objects.select_related(
            "access_code",
            "access_code__teacher",
            "access_code__target_group",
        )
        .filter(
            student=user,
            access_code__is_active=True,
            access_code__teacher__is_active=True,
            access_code__teacher__is_banned=False,
        )
        .filter(Q(access_code__expires_at__isnull=True) | Q(access_code__expires_at__gt=now))
        .filter(scope_q)
        .order_by("-redeemed_at", "-id")
        .first()
    )


def user_has_teacher_code_access(user: Any, test: Test) -> bool:
    """Return True if ``user`` holds a valid, active, unexpired code redemption covering ``test``."""
    return get_user_teacher_code_redemption(user, test) is not None


def user_redeemed_scope_sets(user: Any) -> tuple[set[int], set[int]]:
    """Batch helper returning ``(unlocked_test_ids, unlocked_teacher_ids)`` for list endpoints."""
    if not user or not getattr(user, "is_authenticated", False):
        return set(), set()
    now = timezone.now()
    rows = (
        TeacherTestAccessRedemption.objects.filter(
            student=user,
            access_code__is_active=True,
            access_code__teacher__is_active=True,
            access_code__teacher__is_banned=False,
        )
        .filter(Q(access_code__expires_at__isnull=True) | Q(access_code__expires_at__gt=now))
        .values_list("access_code__test_id", "access_code__teacher_id")
    )
    test_ids: set[int] = set()
    teacher_ids: set[int] = set()
    for test_id, teacher_id in rows:
        if test_id is not None:
            test_ids.add(int(test_id))
        elif teacher_id is not None:
            teacher_ids.add(int(teacher_id))
    return test_ids, teacher_ids


def is_teacher_authored_test(test: Test) -> bool:
    author = getattr(test, "created_by", None)
    if author is not None and getattr(author, "role", "") == "teacher":
        return True
    assigned = getattr(test, "assigned_teacher", None)
    if assigned is not None and getattr(assigned, "role", "") == "teacher":
        return True
    course = getattr(test, "course", None)
    course_teacher = getattr(course, "teacher", None) if course is not None else None
    return bool(course_teacher is not None and getattr(course_teacher, "role", "") == "teacher")


def _auto_enroll_student_in_target_group(access_code: TeacherTestAccessCode, student: Any) -> Any | None:
    """Atomically and idempotently enroll ``student`` into ``access_code.target_group`` if active."""
    from decimal import Decimal
    from apps.courses.models import GroupEnrollment, StudentGroup

    target_group = getattr(access_code, "target_group", None)
    if target_group is None or getattr(target_group, "status", "") != StudentGroup.Status.ACTIVE:
        return None

    target_group.students.add(student)
    today = timezone.localdate()
    try:
        with transaction.atomic():
            enrollment, created = GroupEnrollment.objects.get_or_create(
                group=target_group,
                student=student,
                defaults={
                    "monthly_fee": Decimal(str(target_group.monthly_fee or 400000)),
                    "billing_cycle_day": 10,
                    "last_payment_date": None,
                    "next_payment_due": today + timezone.timedelta(days=7),
                    "payment_status": GroupEnrollment.PaymentStatus.DUE_SOON,
                    "is_active": True,
                },
            )
    except IntegrityError:
        enrollment = GroupEnrollment.objects.get(group=target_group, student=student)
        created = False

    if not created and not enrollment.is_active:
        enrollment.is_active = True
        enrollment.save(update_fields=["is_active", "updated_at"])

    return target_group


def count_unlocked_tests_for_code(access_code: TeacherTestAccessCode) -> int:
    """Count published active tests accessible via this teacher access code."""
    if access_code.test_id is not None:
        return 1 if _single_test_is_published(access_code.test) else 0
    scope_q = (
        Q(created_by_id=access_code.teacher_id)
        | Q(assigned_teacher_id=access_code.teacher_id)
        | Q(course__teacher_id=access_code.teacher_id)
    )
    if access_code.target_group_id:
        scope_q |= Q(assigned_group_id=access_code.target_group_id) | Q(
            homework_assignments__group_id=access_code.target_group_id
        )
    return (
        Test.objects.filter(is_active=True, status=Test.Status.PUBLISHED)
        .filter(scope_q)
        .distinct()
        .count()
    )


def redeem_teacher_access_code(
    student: Any,
    raw_code: str,
    *,
    request: Any = None,
) -> tuple[TeacherTestAccessRedemption, bool]:
    """Atomically redeem a teacher-issued free access code for ``student``.

    Returns ``(redemption, already_redeemed)``. Uses ``select_for_update()`` on the
    code row and handles ``IntegrityError`` so concurrent double-submissions never
    exceed ``max_uses`` or double-increment ``uses_count``. If the code links a
    ``target_group``, also enrolls the student atomically and idempotently.
    """
    code = normalize_access_code(raw_code)
    if not code:
        raise AccessCodeError(
            "CODE_REQUIRED",
            localized_error("CODE_REQUIRED", student, request),
            status_code=400,
        )

    with transaction.atomic():
        access_code = (
            TeacherTestAccessCode.objects.select_for_update(of=("self",))
            .select_related("test", "teacher", "target_group")
            .filter(code=code)
            .first()
        )
        if access_code is None:
            raise AccessCodeError(
                "CODE_NOT_FOUND",
                localized_error("CODE_NOT_FOUND", student, request),
                status_code=404,
            )

        if not access_code.is_active or not _teacher_is_active(access_code.teacher):
            raise AccessCodeError(
                "CODE_INACTIVE",
                localized_error("CODE_INACTIVE", student, request),
                status_code=400,
            )
        if access_code.is_expired:
            raise AccessCodeError(
                "CODE_EXPIRED",
                localized_error("CODE_EXPIRED", student, request),
                status_code=400,
            )
        if access_code.test_id is not None and not _single_test_is_published(access_code.test):
            raise AccessCodeError(
                "TEST_UNAVAILABLE",
                localized_error("TEST_UNAVAILABLE", student, request),
                status_code=400,
            )

        # Idempotent check BEFORE max_uses check: returning an existing redemption never double-increments.
        existing = TeacherTestAccessRedemption.objects.filter(
            access_code=access_code, student=student
        ).first()
        if existing is not None:
            _auto_enroll_student_in_target_group(access_code, student)
            existing.access_code = access_code
            return existing, True

        if access_code.is_exhausted:
            raise AccessCodeError(
                "CODE_EXHAUSTED",
                localized_error("CODE_EXHAUSTED", student, request),
                status_code=400,
            )

        try:
            with transaction.atomic():
                redemption = TeacherTestAccessRedemption.objects.create(
                    access_code=access_code,
                    student=student,
                )
        except IntegrityError:
            existing = TeacherTestAccessRedemption.objects.get(
                access_code=access_code, student=student
            )
            _auto_enroll_student_in_target_group(access_code, student)
            existing.access_code = access_code
            return existing, True

        TeacherTestAccessCode.objects.filter(pk=access_code.pk).update(
            uses_count=F("uses_count") + 1
        )
        access_code.refresh_from_db(fields=["uses_count"])
        _auto_enroll_student_in_target_group(access_code, student)
        redemption.access_code = access_code
        return redemption, False


def serialize_access_code(obj: TeacherTestAccessCode) -> dict[str, Any]:
    from apps.tests.national_mock import safe_public_display_name

    test_ok = obj.test_id is None or _single_test_is_published(obj.test)
    redeemable = bool(obj.is_redeemable and _teacher_is_active(obj.teacher) and test_ok)
    tg = getattr(obj, "target_group", None)
    return {
        "id": obj.pk,
        "code": obj.code,
        "teacher_id": obj.teacher_id,
        "teacher_name": safe_public_display_name(obj.teacher) if obj.teacher_id else "",
        "test_id": obj.test_id,
        "test_title": obj.test.title if obj.test_id and obj.test else "",
        "target_group_id": obj.target_group_id,
        "target_group_name": tg.name if obj.target_group_id and tg else "",
        "scope": "single_test" if obj.test_id else "all_teacher_tests",
        "max_uses": obj.max_uses,
        "uses_count": obj.uses_count,
        "expires_at": obj.expires_at.isoformat() if obj.expires_at else None,
        "is_active": obj.is_active,
        "is_expired": obj.is_expired,
        "is_exhausted": obj.is_exhausted,
        "is_redeemable": redeemable,
        "note": obj.note,
        "created_at": obj.created_at.isoformat() if obj.created_at else None,
    }


def teacher_can_manage_test(user: Any, test: Test) -> bool:
    return bool(
        getattr(test, "created_by_id", None) == user.pk
        or getattr(test, "assigned_teacher_id", None) == user.pk
        or getattr(getattr(test, "course", None), "teacher_id", None) == user.pk
    )
