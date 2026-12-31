"""API views for Teacher-Issued Free Test Access Codes."""

from __future__ import annotations

from datetime import timedelta
import re
from typing import Any

from django.db import IntegrityError
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.access import is_platform_admin
from apps.core.locale import resolve_lang
from apps.courses.models import StudentGroup
from apps.tests.access_codes import (
    TEACHER_TESTS_MONTHLY_PRICE_UZS,
    AccessCodeError,
    count_unlocked_tests_for_code,
    generate_unique_access_code,
    normalize_access_code,
    redeem_teacher_access_code,
    serialize_access_code,
    teacher_can_manage_test,
)
from apps.tests.models import TeacherTestAccessCode, Test
from apps.tests.national_mock import safe_public_display_name


def _is_admin(user: Any) -> bool:
    return bool(
        is_platform_admin(user)
        or getattr(user, "is_superuser", False)
        or getattr(user, "role", "") == "admin"
    )


def _is_teacher_or_admin(user: Any) -> bool:
    return _is_admin(user) or getattr(user, "role", "") == "teacher"


class RedeemTeacherAccessCodeView(APIView):
    """POST /api/v1/tests/access-codes/redeem/ — rate-limited atomic redemption."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "access-code-redeem"

    def post(self, request: Request) -> Response:
        raw_code = str(request.data.get("code") or "")
        try:
            redemption, already_redeemed = redeem_teacher_access_code(
                request.user, raw_code, request=request
            )
        except AccessCodeError as exc:
            return Response(
                {
                    "error": exc.code,
                    "code": exc.code,
                    "message": exc.message,
                    "detail": exc.message,
                },
                status=exc.status_code,
            )

        ac = redemption.access_code
        lang = resolve_lang(request)
        teacher_name = safe_public_display_name(ac.teacher) if ac.teacher_id else ""
        tg = getattr(ac, "target_group", None)
        joined_group = (
            {"id": tg.pk, "name": tg.name}
            if (tg is not None and getattr(tg, "status", "") == StudentGroup.Status.ACTIVE)
            else None
        )
        unlocked_test_count = count_unlocked_tests_for_code(ac)

        if joined_group is not None:
            if already_redeemed:
                msgs = {
                    "uz": f"Siz {joined_group['name']} guruhida a'zosiz — bonus testlar ochiq.",
                    "ru": f"Вы уже состоите в группе «{joined_group['name']}» — бонусные тесты открыты.",
                    "en": f"You are already in group '{joined_group['name']}' — bonus tests are unlocked.",
                }
            else:
                msgs = {
                    "uz": f"{teacher_name} guruhiga ({joined_group['name']}) qo'shildingiz va bonus testlar ochildi!",
                    "ru": f"Вы присоединились к группе {teacher_name} («{joined_group['name']}») и открыли бонусные тесты!",
                    "en": f"You joined {teacher_name}'s group ({joined_group['name']}) and unlocked bonus tests!",
                }
        elif already_redeemed:
            msgs = {
                "uz": "Bu kod sizda allaqachon faollashtirilgan — testlar ochiq.",
                "ru": "Этот код уже активирован для вас — тесты открыты.",
                "en": "This code is already active on your account — tests are unlocked.",
            }
        else:
            msgs = {
                "uz": "Kod muvaffaqiyatli faollashtirildi! Testlar bepul ochildi.",
                "ru": "Код успешно активирован! Тесты открыты бесплатно.",
                "en": "Code activated! Tests are now unlocked for free.",
            }
        return Response(
            {
                "status": "unlocked",
                "already_redeemed": already_redeemed,
                "message": msgs.get(lang, msgs["uz"]),
                "code": ac.code,
                "scope": "single_test" if ac.test_id else "all_teacher_tests",
                "test_id": ac.test_id,
                "test_title": ac.test.title if ac.test_id and ac.test else "",
                "teacher_id": ac.teacher_id,
                "teacher_name": teacher_name,
                "unlocked_test_count": unlocked_test_count,
                "joined_group": joined_group,
                "expires_at": ac.expires_at.isoformat() if ac.expires_at else None,
                "subscription_price_uzs": TEACHER_TESTS_MONTHLY_PRICE_UZS,
            },
            status=status.HTTP_200_OK,
        )


class TeacherAccessCodeListCreateView(APIView):
    """GET, POST /api/v1/teacher/access-codes/ — strictly scoped teacher code manager."""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        if not _is_teacher_or_admin(request.user):
            return Response(
                {"error": "FORBIDDEN", "message": "Bu bo'lim faqat ustozlar va adminlar uchun."},
                status=status.HTTP_403_FORBIDDEN,
            )

        qs = TeacherTestAccessCode.objects.select_related("teacher", "test", "target_group")
        if not _is_admin(request.user):
            qs = qs.filter(teacher=request.user)

        test_id = (request.query_params.get("test_id") or "").strip()
        if test_id.isdigit():
            qs = qs.filter(test_id=int(test_id))

        group_id = (
            request.query_params.get("group_id")
            or request.query_params.get("target_group_id")
            or ""
        ).strip()
        if group_id.isdigit():
            qs = qs.filter(target_group_id=int(group_id))

        return Response(
            {
                "results": [serialize_access_code(item) for item in qs[:200]],
                "subscription_price_uzs": TEACHER_TESTS_MONTHLY_PRICE_UZS,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request: Request) -> Response:
        if not _is_teacher_or_admin(request.user):
            return Response(
                {"error": "FORBIDDEN", "message": "Bu amal faqat ustozlar va adminlar uchun."},
                status=status.HTTP_403_FORBIDDEN,
            )

        admin = _is_admin(request.user)
        raw_test_id = request.data.get("test_id")
        raw_group_id = request.data.get("target_group_id") or request.data.get("group_id")
        target_test: Test | None = None
        target_group: StudentGroup | None = None
        target_teacher = request.user

        if raw_group_id not in (None, "", "none"):
            try:
                group_pk = int(raw_group_id)
            except (TypeError, ValueError):
                return Response(
                    {"error": "INVALID_GROUP_ID", "message": "group_id noto'g'ri formatda."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            target_group = StudentGroup.objects.select_related("teacher").filter(pk=group_pk).first()
            if target_group is None:
                return Response(
                    {"error": "GROUP_NOT_FOUND", "message": "Guruh topilmadi."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if not admin and target_group.teacher_id != request.user.pk:
                return Response(
                    {
                        "error": "FORBIDDEN_GROUP_SCOPE",
                        "message": "Faqat o'zingizga tegishli guruh uchun kod yaratishingiz mumkin.",
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )
            if admin and target_group.teacher_id:
                target_teacher = target_group.teacher

        if raw_test_id not in (None, "", "all"):
            try:
                test_pk = int(raw_test_id)
            except (TypeError, ValueError):
                return Response(
                    {"error": "INVALID_TEST_ID", "message": "test_id noto'g'ri formatda."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            target_test = (
                Test.objects.select_related("course", "created_by", "assigned_teacher")
                .filter(pk=test_pk)
                .first()
            )
            if target_test is None:
                return Response(
                    {"error": "TEST_NOT_FOUND", "message": "Test topilmadi."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if not admin and not teacher_can_manage_test(request.user, target_test):
                return Response(
                    {
                        "error": "FORBIDDEN_TEST_SCOPE",
                        "message": "Faqat o'zingiz yaratgan testlar uchun kod yaratishingiz mumkin.",
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )
            if admin and target_group is None:
                if target_test.assigned_teacher_id:
                    target_teacher = target_test.assigned_teacher
                elif target_test.created_by_id:
                    target_teacher = target_test.created_by
                elif target_test.course_id and getattr(target_test.course, "teacher_id", None):
                    target_teacher = target_test.course.teacher

        raw_max_uses = request.data.get("max_uses")
        max_uses: int | None = None
        if raw_max_uses not in (None, ""):
            try:
                parsed_max = int(raw_max_uses)
            except (TypeError, ValueError):
                return Response(
                    {"error": "INVALID_MAX_USES", "message": "max_uses musbat butun son bo'lishi kerak."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if parsed_max < 1:
                return Response(
                    {"error": "INVALID_MAX_USES", "message": "max_uses kamida 1 bo'lishi kerak."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            max_uses = parsed_max

        expires_at = None
        raw_expires_at = request.data.get("expires_at")
        raw_expires_days = request.data.get("expires_in_days")
        if raw_expires_at:
            dt = parse_datetime(str(raw_expires_at).strip())
            if dt is None:
                return Response(
                    {"error": "INVALID_EXPIRES_AT", "message": "expires_at ISO sana formatida bo'lishi kerak."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if timezone.is_naive(dt):
                dt = timezone.make_aware(dt, timezone.get_current_timezone())
            if dt <= timezone.now():
                return Response(
                    {"error": "INVALID_EXPIRES_AT", "message": "Amal qilish muddati kelajakda bo'lishi kerak."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            expires_at = dt
        elif raw_expires_days not in (None, ""):
            try:
                days = int(raw_expires_days)
            except (TypeError, ValueError):
                return Response(
                    {"error": "INVALID_EXPIRES_DAYS", "message": "expires_in_days musbat son bo'lishi kerak."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if days < 1 or days > 3650:
                return Response(
                    {"error": "INVALID_EXPIRES_DAYS", "message": "expires_in_days 1..3650 oralig'ida bo'lishi kerak."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            expires_at = timezone.now() + timedelta(days=days)

        custom_code = normalize_access_code(request.data.get("code"))
        if custom_code:
            if not re.fullmatch(r"[A-Z0-9_-]{6,32}", custom_code):
                return Response(
                    {
                        "error": "INVALID_CODE",
                        "message": "Kod 6..32 ta harf/raqam/chiziqcha (A-Z, 0-9, -, _) dan iborat bo'lishi kerak.",
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if TeacherTestAccessCode.objects.filter(code=custom_code).exists():
                return Response(
                    {"error": "CODE_EXISTS", "message": "Bu kod allaqachon mavjud."},
                    status=status.HTTP_409_CONFLICT,
                )
            code_value = custom_code
        else:
            code_value = generate_unique_access_code()

        note = str(request.data.get("note") or "")[:160].strip()

        try:
            created = TeacherTestAccessCode.objects.create(
                teacher=target_teacher,
                test=target_test,
                target_group=target_group,
                code=code_value,
                max_uses=max_uses,
                expires_at=expires_at,
                is_active=True,
                note=note,
            )
        except IntegrityError:
            return Response(
                {"error": "CODE_EXISTS", "message": "Bu kod allaqachon mavjud."},
                status=status.HTTP_409_CONFLICT,
            )
        created = TeacherTestAccessCode.objects.select_related("teacher", "test", "target_group").get(pk=created.pk)
        return Response(serialize_access_code(created), status=status.HTTP_201_CREATED)


class TeacherAccessCodeDeactivateView(APIView):
    """POST /api/v1/teacher/access-codes/<id>/deactivate/ — deactivate own code."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, code_id: int) -> Response:
        if not _is_teacher_or_admin(request.user):
            return Response(
                {"error": "FORBIDDEN", "message": "Bu amal faqat ustozlar va adminlar uchun."},
                status=status.HTTP_403_FORBIDDEN,
            )

        qs = TeacherTestAccessCode.objects.select_related("teacher", "test", "target_group")
        if not _is_admin(request.user):
            qs = qs.filter(teacher=request.user)

        access_code = qs.filter(pk=code_id).first()
        if access_code is None:
            return Response(
                {"error": "CODE_NOT_FOUND", "message": "Kirish kodi topilmadi."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if access_code.is_active:
            access_code.is_active = False
            access_code.save(update_fields=["is_active"])

        return Response(serialize_access_code(access_code), status=status.HTTP_200_OK)
