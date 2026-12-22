"""School JSON API — groups, parent portal, teacher overview, analytics,
essay leaderboard and CSV imports. Mirrors apps/web/views.py queries.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Avg, Case, Count, F, FloatField, Max, Q, Value, When
from django.db.models.functions import Coalesce, TruncDate
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import is_platform_admin
from apps.accounts.models import ParentStudentLink, User
from apps.courses.models import StudentGroup
from apps.essays.models import EssaySubmission, EssayTopic
from apps.results.models import Result
from apps.tests.models import Test

from .permissions import IsTeacherOrAdmin
from .serializers import GroupMemberSerializer, StudentGroupSerializer


def _teacher_groups(user):
    """The one canonical group scope (platform admin / own center / own groups)."""
    from apps.courses.teacher_workspace_service import get_teacher_groups

    return get_teacher_groups(user)


def _eligible_students(user, group=None):
    """Students already in the actor's groups or in the target's branch/center."""
    students = User.objects.filter(role="student", is_active=True, is_bot=False)
    if is_platform_admin(user):
        return students
    if getattr(user, "role", None) == "center_admin":
        scope = Q(branch__director=user) | Q(branch__center__owner=user)
        if getattr(user, "branch_id", None):
            scope |= Q(branch_id=user.branch_id)
        if getattr(user, "learning_center_id", None):
            scope |= Q(learning_center_id=user.learning_center_id) | Q(branch__center_id=user.learning_center_id)
        return students.filter(scope).distinct()

    # Teacher
    scope = Q(pk__in=_teacher_groups(user).values("students__pk"))
    if group and group.branch_id:
        scope |= Q(branch_id=group.branch_id)
        if group.branch.center_id:
            scope |= Q(learning_center_id=group.branch.center_id)
    elif getattr(user, "branch_id", None):
        scope |= Q(branch_id=user.branch_id)
    elif getattr(user, "learning_center_id", None):
        scope |= Q(learning_center_id=user.learning_center_id)
    return students.filter(scope).distinct()


# ---------------------------------------------------------------------------
# Groups
# ---------------------------------------------------------------------------
@api_view(["GET", "POST"])
@permission_classes([IsTeacherOrAdmin])
def groups_view(request):
    if request.method == "POST":
        import hashlib
        from django.core.cache import cache
        from django.db import IntegrityError, transaction

        name = str(request.data.get("name", "")).strip()
        if not name:
            return Response({"detail": "Name is required."}, status=400)
        subject = str(request.data.get("subject", "uzbek") or "uzbek").strip().lower()
        if subject not in ("uzbek", "english", "biology", "chemistry", "law"):
            subject = "uzbek"

        idem_key = (request.META.get("HTTP_X_IDEMPOTENCY_KEY") or "").strip()
        cache_key = ""
        if idem_key:
            digest = hashlib.sha256(
                f"{request.user.id}:{idem_key}:{name}:{subject}".encode()
            ).hexdigest()
            cache_key = f"school_group_create:{digest}"
            cached_data = cache.get(cache_key)
            if (
                isinstance(cached_data, dict)
                and cached_data.get("id")
                and StudentGroup.objects.filter(
                    id=cached_data["id"], teacher=request.user
                ).exists()
            ):
                return Response(cached_data, status=201)

        teacher = request.user
        branch = getattr(request.user, "branch", None)
        try:
            with transaction.atomic():
                if _teacher_groups(request.user).filter(name=name).exists():
                    return Response({"detail": "Group with this name exists."}, status=400)
                group = StudentGroup.objects.create(
                    teacher=teacher,
                    branch=branch,
                    name=name,
                    subject=subject,
                    description=str(request.data.get("description", "")),
                )
        except IntegrityError:
            return Response({"detail": "Group with this name exists."}, status=400)

        payload = StudentGroupSerializer(group).data
        if cache_key:
            cache.set(cache_key, payload, timeout=60)
        return Response(payload, status=201)
    qs = _teacher_groups(request.user).prefetch_related("students").order_by("name")
    return Response(StudentGroupSerializer(qs, many=True).data)


@api_view(["GET", "PATCH", "DELETE"])
@permission_classes([IsTeacherOrAdmin])
def group_detail_view(request, group_id: int):
    group = get_object_or_404(_teacher_groups(request.user), id=group_id)
    if request.method == "DELETE":
        from apps.courses.group_service import delete_group_safely

        try:
            delete_group_safely(group, request.user)
        except PermissionDenied as exc:
            return Response({"detail": str(exc)}, status=403)
        except ValidationError as exc:
            return Response({"detail": " ".join(exc.messages)}, status=409)
        return Response(status=204)
    if request.method == "PATCH":
        if "name" in request.data:
            group.name = str(request.data["name"]).strip() or group.name
        if "description" in request.data:
            group.description = str(request.data.get("description", ""))
        if "subject" in request.data:
            sub = str(request.data.get("subject", "")).strip().lower()
            if sub in ("uzbek", "english", "biology", "chemistry", "law"):
                group.subject = sub
        group.save()
    return Response(
        StudentGroupSerializer(
            _teacher_groups(request.user).prefetch_related("students").get(id=group.id)
        ).data
    )


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def group_content_view(request, group_id: int):
    from apps.courses.models import Homework

    group = get_object_or_404(_teacher_groups(request.user), pk=group_id)
    assignments = group.homeworks.exclude(status=Homework.Status.CANCELLED)
    tests = Test.objects.filter(Q(assigned_group=group) | Q(pk__in=assignments.values("test_id")))
    return Response({
        "tests": list(tests.order_by("title", "pk").values("id", "title", "status")[:100]),
        "lessons": [
            {**row, "has_attachment": bool(row.pop("lesson__attachment"))}
            for row in assignments.filter(lesson__isnull=False).order_by("due_date", "pk").values(
                "id", "lesson_id", "lesson__title", "lesson__content_body", "lesson__content_url", "lesson__attachment",
                "due_date", "start_date", "status",
            )[:100]
        ],
        "assignments": list(
            assignments.order_by("-due_date", "-pk").values(
                "id", "title", "due_date", "status", "test_id", "essay_topic_id", "content_type",
            )[:100]
        ),
    })


def _lesson_dates(data):
    from django.utils.dateparse import parse_datetime

    due = parse_datetime(str(data.get("due_date") or ""))
    start = parse_datetime(str(data.get("start_date") or "")) if data.get("start_date") else None
    if due is None or (data.get("start_date") and start is None):
        raise DRFValidationError({"detail": "Muddatni to'g'ri kiriting."})
    if timezone.is_naive(due):
        due = timezone.make_aware(due)
    if start is not None and timezone.is_naive(start):
        start = timezone.make_aware(start)
    return due, start


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def group_lessons_view(request, group_id: int):
    """Create a lesson (text, link and/or protected file) and publish it to this classroom."""
    from apps.courses.lesson_service import LessonError, create_classroom_lesson

    group = get_object_or_404(_teacher_groups(request.user), pk=group_id)
    due, start = _lesson_dates(request.data)
    try:
        homework, created = create_classroom_lesson(
            request.user, group,
            title=str(request.data.get("title") or ""),
            body=str(request.data.get("body") or ""),
            url=str(request.data.get("url") or ""),
            attachment=request.FILES.get("attachment"),
            due_date=due,
            start_date=start,
            idempotency_key=request.headers.get("Idempotency-Key") or request.data.get("idempotency_key"),
        )
    except PermissionError as exc:
        return Response({"detail": str(exc)}, status=403)
    except (LessonError, ValueError, DjangoValidationError) as exc:
        return Response({"detail": getattr(exc, "messages", [str(exc)])[0]}, status=400)
    return Response({"id": homework.pk, "lesson_id": homework.lesson_id, "created": created}, status=201 if created else 200)


@api_view(["PATCH"])
@permission_classes([IsTeacherOrAdmin])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def lesson_detail_view(request, lesson_id: int):
    from apps.courses.lesson_service import LessonError, update_lesson
    from apps.courses.models import Lesson

    lesson = get_object_or_404(Lesson.objects.select_related("module__course"), pk=lesson_id)
    data = request.data
    try:
        update_lesson(
            request.user, lesson,
            title=data.get("title"), body=data.get("body"), url=data.get("url"),
            attachment=request.FILES.get("attachment"),
            remove_attachment=str(data.get("remove_attachment", "")).lower() in ("1", "true"),
        )
    except PermissionError as exc:
        return Response({"detail": str(exc)}, status=403)
    except (LessonError, DjangoValidationError) as exc:
        return Response({"detail": getattr(exc, "messages", [str(exc)])[0]}, status=400)
    return Response(status=204)


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def lesson_attachment_view(request, lesson_id: int):
    """Protected lesson material: authors, classroom staff and current recipients only."""
    from apps.core.private_files import private_file_response
    from apps.courses.lesson_service import lesson_attachment_allowed
    from apps.courses.models import Lesson

    lesson = get_object_or_404(Lesson.objects.select_related("module__course"), pk=lesson_id)
    if not lesson.attachment or not lesson_attachment_allowed(request.user, lesson):
        raise Http404
    return private_file_response(lesson.attachment, request=request)


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def group_members_view(request, group_id: int):
    """{add: [user_ids], remove: [user_ids]} — students only."""
    group = get_object_or_404(_teacher_groups(request.user), id=group_id)
    add_ids = request.data.get("add", []) or []
    remove_ids = request.data.get("remove", []) or []
    if not isinstance(add_ids, list) or not isinstance(remove_ids, list) or any(
        isinstance(pk, bool) or not isinstance(pk, int) or pk <= 0
        for pk in add_ids + remove_ids
    ):
        return Response({"detail": "Student IDs must be lists of positive integers."}, status=400)
    if set(add_ids) & set(remove_ids):
        return Response({"detail": "Cannot add and remove the same student."}, status=400)
    if remove_ids and group.students.filter(pk__in=remove_ids).count() != len(set(remove_ids)):
        return Response({"detail": "One or more students are not group members."}, status=400)
    if add_ids:
        eligible_students = list(_eligible_students(request.user, group).filter(id__in=add_ids))
        if len(eligible_students) != len(set(add_ids)):
            return Response({"detail": "One or more students cannot be added to this group."}, status=400)
        from apps.courses.group_service import add_student_to_group
        for st in eligible_students:
            try:
                add_student_to_group(group=group, student=st, actor=request.user, reason="manual_add")
            except ValueError as err:
                return Response({"detail": str(err)}, status=400)
    if remove_ids:
        from apps.courses.group_service import remove_student_from_group
        to_remove = list(group.students.filter(id__in=remove_ids))
        for st in to_remove:
            remove_student_from_group(group=group, student=st, actor=request.user, reason="manual_remove")
    group.refresh_from_db()
    return Response(StudentGroupSerializer(group, context={"request": request, "group": group}).data)


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def group_student_results_view(request, group_id: int, student_id: int):
    """Only results for tests explicitly assigned to this group are shared."""
    group = get_object_or_404(_teacher_groups(request.user), id=group_id)
    student = get_object_or_404(group.students, id=student_id)
    results = (
        Result.objects.filter(student=student)
        .filter(Q(test__assigned_group=group) | Q(test__homework_assignments__group=group))
        .select_related("test", "attempt")
        .distinct()
        .order_by("-calculated_at", "-pk")
    )
    return Response({
        "student": {"id": student.pk, "name": student.get_full_name() or student.email},
        "results": [{
            "id": result.pk,
            "test": result.test.title,
            "subject": result.test.subject,
            "calculated_at": result.calculated_at,
            "grading_status": result.grading_status,
            "score": result.score if result.grading_status == "graded" else None,
            "max_score": result.max_score if result.grading_status == "graded" else None,
            "percentage": result.percentage if result.grading_status == "graded" else None,
        } for result in results[:100]],
    })


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def group_membership_history_view(request, group_id: int):
    """Guruh a'zoligi tarixi va audit jurnali."""
    group = get_object_or_404(_teacher_groups(request.user), id=group_id)
    from apps.courses.group_service import get_group_membership_history

    history_qs = get_group_membership_history(group)[:100]
    data = []
    for h in history_qs:
        actor_name = ""
        if h.actor:
            actor_name = h.actor.get_full_name() or h.actor.email
        data.append({
            "id": h.id,
            "student_id": h.student_id,
            "student_name": h.student.get_full_name() or h.student.email,
            "student_email": h.student.email,
            "action": h.action,
            "action_display": h.get_action_display(),
            "joined_at": h.joined_at,
            "removed_at": h.removed_at,
            "actor_id": h.actor_id,
            "actor_name": actor_name,
            "reason": h.reason,
            "created_at": h.created_at,
        })
    return Response(data)


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def group_analytics_view(request, group_id: int):
    """Guruh bo'yicha jonli monitoring, test/esse ko'rsatkichlari va BMB taqsimoti."""
    group = get_object_or_404(_teacher_groups(request.user), id=group_id)
    from apps.courses.group_service import (
        build_group_extended_analytics,
        get_group_full_analytics,
    )

    payload = get_group_full_analytics(group)
    payload.update(build_group_extended_analytics(group))
    return Response(payload)


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def group_export_excel_view(request, group_id: int):
    """Guruh hisobotini Excel (.xlsx) formatida yuklab olish."""
    from django.http import HttpResponse
    from apps.courses.group_service import export_group_to_excel, report_filename

    group = get_object_or_404(_teacher_groups(request.user), id=group_id)
    excel_bytes = export_group_to_excel(group)
    response = HttpResponse(
        excel_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{report_filename(group, "xlsx")}"'
    )
    return response


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def group_export_pdf_view(request, group_id: int):
    """Guruh hisobotini PDF formatida yuklab olish."""
    from django.http import HttpResponse
    from apps.courses.group_service import export_group_to_pdf, report_filename

    group = get_object_or_404(_teacher_groups(request.user), id=group_id)
    pdf_bytes = export_group_to_pdf(group)
    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="{report_filename(group, "pdf")}"'
    )
    return response


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def group_broadcast_vedomost_view(request, group_id: int):
    """Deliver a group report privately to the authenticated, verified actor."""
    import os
    from apps.notifications.services.telegram_service import TelegramService
    from apps.results.pdf_generator import generate_group_vedomost_pdf

    group = get_object_or_404(_teacher_groups(request.user), id=group_id)
    actor = request.user
    if not actor.telegram_chat_id or not actor.telegram_identity_verified_at:
        return Response({"error": "Hisobot uchun tasdiqlangan Telegram hisobini bog'lang."}, status=400)
    test_id = request.data.get("test_id") if isinstance(request.data, dict) else None
    if test_id is not None:
        try:
            test_id = int(test_id)
            if test_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return Response({"error": "Noto'g'ri test identifikatori."}, status=400)
    try:
        pdf_path = generate_group_vedomost_pdf(group.id, test_id=test_id)
    except Test.DoesNotExist:
        return Response({"error": "Test bu guruhga biriktirilmagan."}, status=404)
    try:
        result = TelegramService._send_document(
            chat_id=actor.telegram_chat_id, file_path=pdf_path,
            caption="Guruh hisoboti", recipient=actor, parse_mode="HTML",
        )
    finally:
        if os.path.exists(pdf_path):
            os.unlink(pdf_path)
    if not result.get("success"):
        return Response({"error": "Hisobotni yuborib bo'lmadi. Bot bilan shaxsiy suhbatni tekshiring."}, status=502)
    return Response({"status": "ok", "message": "Hisobot shaxsiy Telegram suhbatingizga yuborildi."})


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def group_join_view(request):
    """O'quvchi taklif kodi (#GR-XXX) orqali guruhga qo'shiladi."""
    code = request.data.get("invite_code") or request.data.get("code", "")
    if not isinstance(code, str) or not code.strip():
        return Response({"error": "Taklif kodi kiritilmadi."}, status=400)
    from apps.courses.invitation_service import join_group_by_reference

    try:
        result = join_group_by_reference(request.user, code)
        if result["status"] == "pending_approval":
            return Response(result)
        group = get_object_or_404(StudentGroup, pk=result["group_id"])
        return Response(
            {
                "success": True,
                "message": f"Siz '{group.name}' guruhiga muvaffaqiyatli qo'shildingiz!",
                "group": StudentGroupSerializer(group).data,
            }
        )
    except (ValidationError, ValueError) as err:
        message = " ".join(err.messages) if isinstance(err, ValidationError) else str(err)
        return Response({"error": message}, status=400)


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def group_join_by_token_view(request, token: str):
    """
    1-klikda guruhga taklif havolasi (/join/:token).
    GET: Guruh nomi, ustoz F.I.Sh, fan va a'zolar sonini qaytaradi.
    POST: Foydalanuvchini ushbu guruhga o'quvchi sifatida biriktiradi.
    """
    from apps.courses.group_service import find_group_by_token_or_code
    from apps.courses.invitation_service import find_invitation, join_group_by_reference

    try:
        invitation = find_invitation(token)
    except ValidationError as err:
        return Response({"error": " ".join(err.messages)}, status=400)
    if invitation is not None:
        if invitation.target_student_id and not request.user.is_authenticated and request.method == "GET":
            return Response({"requires_login": True})
        if invitation.target_student_id and invitation.target_student_id != request.user.pk:
            if request.user.is_authenticated:
                return Response({"error": "Taklif havolasi topilmadi."}, status=404)
            return Response({"detail": "Avval tizimga kiring.", "status": "UNAUTHORIZED"}, status=401)
        if not invitation.is_usable:
            return Response({"error": "Taklif havolasi faol emas."}, status=410)
    group = invitation.group if invitation else find_group_by_token_or_code(token)
    if not group:
        return Response(
            {"error": "Taklif havolasi bo'yicha guruh topilmadi.", "status": "NOT_FOUND"},
            status=404,
        )
    if getattr(group, "status", "active") == "archived":
        return Response(
            {"error": "Ushbu guruh arxivlangan. Taklif havolasi faol emas.", "status": "ARCHIVED"},
            status=410,
        )

    if request.method == "GET":
        subject_display = (
            group.get_subject_display()
            if hasattr(group, "get_subject_display")
            else group.subject
        )
        is_member = bool(
            request.user
            and request.user.is_authenticated
            and group.students.filter(id=request.user.id).exists()
        )
        return Response(
            {
                "id": group.id,
                "name": group.name,
                "description": (group.description or "") if is_member else "",
                "teacher_name": group.teacher.get_full_name(),
                "subject": group.subject,
                "subject_display": subject_display,
                "student_count": group.student_count,
                "is_member": is_member,
            }
        )

    # POST: Join group
    if not request.user or not request.user.is_authenticated:
        return Response(
            {
                "detail": "Guruhga qo'shilish uchun avval tizimga kiring.",
                "status": "UNAUTHORIZED",
            },
            status=401,
        )

    try:
        joined = join_group_by_reference(request.user, token)
        if joined["status"] == "pending_approval":
            return Response(joined)
        already = joined["status"] == "already_member"
        return Response({
            "status": "ALREADY_MEMBER" if already else "SUCCESS",
            "group_id": group.pk,
            "name": group.name,
            "message": joined["message"],
            **({} if already else {"group": StudentGroupSerializer(group).data}),
        })
    except (ValidationError, ValueError) as err:
        message = " ".join(err.messages) if isinstance(err, ValidationError) else str(err)
        return Response({"error": message}, status=400)


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def student_search_view(request):
    """Find students to add to groups (email/name search)."""
    q = (request.GET.get("q") or "").strip()
    group_id = request.GET.get("group_id")
    group = None
    if group_id:
        if not str(group_id).isdigit():
            return Response({"detail": "Invalid group."}, status=400)
        group = get_object_or_404(_teacher_groups(request.user), pk=int(group_id))
    if len(q) < 2:
        return Response([])
    qs = _eligible_students(request.user, group).filter(
        Q(email__icontains=q)
        | Q(first_name__icontains=q)
        | Q(last_name__icontains=q)
    )
    return Response(list(qs.order_by("first_name", "last_name", "pk").values(
        "id", "email", "first_name", "last_name"
    )[:20]))


# ---------------------------------------------------------------------------
# Parent portal
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def parent_overview_view(request):
    parent = request.user
    if request.GET.get("user_id") and is_platform_admin(request.user):
        parent = get_object_or_404(User, id=request.GET["user_id"])
    if parent.role != "parent" and not is_platform_admin(request.user):
        return Response({"detail": "Parent access required."}, status=403)
    # A pending relationship reveals no child PII or progress until approved.
    # Platform admins can inspect the full relationship list for support.    # A requested user_id must still be a parent. Admin requests for another
    # role are rejected rather than returning an empty or misleading portal.
    if parent.role != "parent":
        return Response({"detail": "Parent account required."}, status=400)

    # A pending relationship must not disclose a child's identity or progress.
    # Platform admins may inspect pending links for account support.
    links = ParentStudentLink.objects.filter(parent=parent)
    if not is_platform_admin(request.user):
        links = links.filter(is_approved=True)
    links = links.select_related("student").order_by("-created_at")

    children = []

    for link in links:
        s = link.student
        results = (
            Result.objects.filter(student=s)
            .select_related("test")
            .order_by("-calculated_at")[:10]
        )
        children.append(
            {
                "id": s.id,
                "name": s.get_full_name(),
                "email": s.email,
                "relationship": link.relationship,
                "is_approved": link.is_approved,
                "results": [
                    {
                        "test": r.test.title,
                        "percentage": float(r.percentage),
                        "is_passed": r.is_passed,
                        "date": r.calculated_at.isoformat(),
                    }
                    for r in results
                ],
            }
        )
    return Response({"children": children})


# ---------------------------------------------------------------------------
# Teacher overview + analytics
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def teacher_overview_view(request):
    """
    Teacher Workspace 3.0 overview endpoint.
    Aggregates today's lessons, active assignments, upcoming deadlines,
    review queue, attendance summary, and backward-compatible metrics.
    """
    from apps.courses.teacher_workspace_service import get_teacher_workspace_overview

    payload = get_teacher_workspace_overview(request.user)
    return Response(payload)


@api_view(["GET", "POST"])
@permission_classes([IsTeacherOrAdmin])
def teacher_homeworks_view(request):
    """
    List teacher's homework assignments or create a new homework.
    """
    if request.method == "GET":
        from apps.courses.models import Homework
        from apps.courses.teacher_workspace_service import get_teacher_groups

        groups = get_teacher_groups(request.user)
        group_id = request.GET.get("group_id")
        student_id = request.GET.get("student_id")
        active_only = request.GET.get("active_only") == "1"

        qs = (
            Homework.objects.filter(
                Q(group__in=groups) | Q(created_by=request.user)
            )
            .exclude(status=Homework.Status.CANCELLED)
            .select_related(
                "group",
                "student",
                "test",
                "essay_topic",
                "vocabulary_pack",
                "lesson",
            )
            .order_by("-due_date")
        )
        if group_id:
            try:
                qs = qs.filter(group_id=int(group_id))
            except (ValueError, TypeError):
                pass
        if student_id:
            try:
                qs = qs.filter(student_id=int(student_id))
            except (ValueError, TypeError):
                pass
        if active_only:
            qs = qs.filter(due_date__gte=timezone.now())

        results = []
        for hw in qs[:100]:
            results.append(
                {
                    "id": hw.id,
                    "title": hw.title,
                    "description": hw.description,
                    "content_type": hw.content_type,
                    "group_id": hw.group_id,
                    "group_name": hw.group.name if hw.group else "Individual topshiriq",
                    "student_id": hw.student_id,
                    "student_name": (
                        hw.student.get_full_name() if hw.student else None
                    ),
                    "due_date": hw.due_date.isoformat(),
                    "time_limit": hw.time_limit,
                    "max_attempts": hw.max_attempts,
                    "status": hw.status,
                    "is_overdue": hw.due_date < timezone.now(),
                    "type": (
                        "test"
                        if hw.test_id
                        else ("essay" if hw.essay_topic_id else ("vocabulary" if hw.vocabulary_pack_id else ("lesson" if hw.lesson_id else "custom")))
                    ),
                    "test_id": hw.test_id,
                    "test_title": hw.test.title if hw.test else None,
                    "essay_topic_id": hw.essay_topic_id,
                    "essay_topic_title": (
                        hw.essay_topic.title if hw.essay_topic else None
                    ),
                    "vocabulary_pack_id": hw.vocabulary_pack_id,
                    "vocabulary_pack_title": (
                        hw.vocabulary_pack.title if hw.vocabulary_pack else None
                    ),
                    "lesson_id": hw.lesson_id,
                    "lesson_title": hw.lesson.title if hw.lesson else None,
                    "created_at": hw.created_at.isoformat(),
                }
            )
        return Response({"results": results})

    # POST: create homework
    from apps.courses.homework_service import create_unified_homework

    data = request.data
    group_id = data.get("group_id")
    student_id = data.get("student_id")
    title = data.get("title")
    due_date_raw = data.get("due_date")
    description = data.get("description", "")
    content_type = data.get("content_type")
    test_id = data.get("test_id")
    essay_topic_id = data.get("essay_topic_id")
    vocabulary_pack_id = data.get("vocabulary_pack_id")
    lesson_id = data.get("lesson_id")
    start_date_raw = data.get("start_date")
    time_limit = data.get("time_limit", 0)
    max_attempts = data.get("max_attempts", 1)
    idempotency_key = data.get("idempotency_key")

    if not group_id and not student_id:
        return Response(
            {"detail": "Guruh yoki o'quvchi tanlanishi shart."}, status=400
        )
    if not title:
        return Response(
            {"detail": "Vazifa sarlavhasi kiritilishi shart."}, status=400
        )
    if not due_date_raw:
        return Response(
            {"detail": "Topshirish muddati (deadline) ko'rsatilishi shart."},
            status=400,
        )

    try:
        due_date = datetime.fromisoformat(
            str(due_date_raw).replace("Z", "+00:00")
        )
    except (ValueError, TypeError):
        return Response(
            {"detail": "Topshirish muddati formati noto'g'ri (ISO format kerak)."},
            status=400,
        )

    start_date = None
    if start_date_raw:
        try:
            start_date = datetime.fromisoformat(
                str(start_date_raw).replace("Z", "+00:00")
            )
        except (ValueError, TypeError):
            pass

    try:
        hw, created = create_unified_homework(
            request.user,
            group_id=int(group_id) if group_id else None,
            student_id=int(student_id) if student_id else None,
            content_type=str(content_type).lower() if content_type else None,
            title=str(title),
            due_date=due_date,
            description=str(description or ""),
            test_id=int(test_id) if test_id else None,
            essay_topic_id=int(essay_topic_id) if essay_topic_id else None,
            vocabulary_pack_id=int(vocabulary_pack_id) if vocabulary_pack_id else None,
            lesson_id=int(lesson_id) if lesson_id else None,
            start_date=start_date,
            time_limit=int(time_limit or 0),
            max_attempts=int(max_attempts or 1),
            idempotency_key=str(idempotency_key) if idempotency_key else None,
        )
    except PermissionError as pe:
        return Response({"detail": str(pe)}, status=403)
    except ValueError as ve:
        return Response({"detail": str(ve)}, status=400)

    return Response(
        {
            "id": hw.id,
            "title": hw.title,
            "description": hw.description,
            "content_type": hw.content_type,
            "group_id": hw.group_id,
            "group_name": hw.group.name if hw.group else "Individual topshiriq",
            "student_id": hw.student_id,
            "due_date": hw.due_date.isoformat(),
            "time_limit": hw.time_limit,
            "max_attempts": hw.max_attempts,
            "status": hw.status,
            "type": (
                "test"
                if hw.test_id
                else ("essay" if hw.essay_topic_id else "custom")
            ),
            "created_at": hw.created_at.isoformat(),
        },
        status=201 if created else 200,
    )


@api_view(["DELETE"])
@permission_classes([IsTeacherOrAdmin])
def teacher_homework_detail_view(request, homework_id: int):
    """Cancel or delete a teacher's homework."""
    from apps.courses.teacher_workspace_service import delete_teacher_homework

    try:
        delete_teacher_homework(request.user, homework_id)
        return Response({"status": "deleted", "id": homework_id})
    except PermissionError as pe:
        return Response({"detail": str(pe)}, status=403)
    except ValueError as ve:
        return Response({"detail": str(ve)}, status=404)


@api_view(["GET"])
@permission_classes([IsTeacherOrAdmin])
def analytics_view(request):
    try:
        days = min(max(int(request.GET.get("days", 14)), 1), 90)
    except (TypeError, ValueError):
        days = 14
    since = timezone.now() - timedelta(days=days)
    qs = Result.objects.filter(calculated_at__gte=since)
    if not is_platform_admin(request.user):
        qs = qs.filter(test__course__teacher=request.user)
    daily = (
        qs.annotate(day=TruncDate("calculated_at"))
        .values("day")
        .annotate(attempts=Count("id"), avg=Avg("percentage"))
        .order_by("day")
    )
    by_day = {str(row["day"]): row for row in daily}
    labels, attempts, avg = [], [], []
    for i in range(days - 1, -1, -1):
        day = (timezone.now() - timedelta(days=i)).date().isoformat()
        row = by_day.get(day, {})
        labels.append(day)
        attempts.append(row.get("attempts", 0))
        avg.append(round(float(row.get("avg") or 0), 1))
    # Phase 5: essay totals with TEACHER_REVIEWED + effective_score + is_off_topic
    _graded = [EssaySubmission.Status.GRADED, EssaySubmission.Status.TEACHER_REVIEWED]
    essay_qs = EssaySubmission.objects.filter(status__in=_graded)
    if not is_platform_admin(request.user):
        _g = _teacher_groups(request.user).values_list("students__id", flat=True)
        _ids = set(_g)
        _ids.discard(None)
        if _ids:
            essay_qs = essay_qs.filter(student_id__in=_ids)
        elif _teacher_groups(request.user).exists():
            essay_qs = essay_qs.none()
    essay_stats = essay_qs.aggregate(
        total=Count("id"),
        avg_score=Avg(Coalesce(F("final_score"), F("total_score"))),
        off_topic=Count("id", filter=Q(is_off_topic=True)),
    )
    return Response(
        {
            "labels": labels,
            "attempts": attempts,
            "avg_percentage": avg,
            "totals": {
                "attempts": sum(attempts),
                "passed": qs.filter(is_passed=True).count(),
            },
            "essay": {
                "total": essay_stats["total"],
                "avg_score": round(float(essay_stats["avg_score"] or 0), 1),
                "off_topic": essay_stats["off_topic"],
            },
        }
    )


# ---------------------------------------------------------------------------
# Essay leaderboard (same queryset as web essay_leaderboard_view)
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def essay_leaderboard_view(request):
    target = getattr(settings, "ESSAY_TARGET_SCALE", 75)
    off_topic_score = getattr(settings, "ESSAY_OFF_TOPIC_SCORE", 35)
    # The divisor is deliberately a FLOAT: with an integer literal, SQLite
    # truncates the division (22/24*75 -> 68) instead of rounding it, so the
    # same submission scored differently on dev and on PostgreSQL.
    converted_expr = Case(
        When(
            final_score__isnull=False,
            then=F("final_score") * Value(float(target)) / Value(24.0),
        ),
        When(is_off_topic=True, then=Value(off_topic_score)),
        default=F("total_score") * Value(float(target)) / Value(24.0),
        output_field=FloatField(),
    )
    stats = (
        EssaySubmission.objects.filter(
            status__in=[
                EssaySubmission.Status.GRADED,
                EssaySubmission.Status.TEACHER_REVIEWED,
            ]
        )
        .values("student__id", "student__first_name", "student__last_name")
        .annotate(
            best_score=Max(Coalesce(F("final_score"), F("total_score"))),
            best_converted=Max(converted_expr),
            essay_count=Count("id"),
            avg_score=Avg(Coalesce(F("final_score"), F("total_score"))),
        )
        .order_by("-best_score")[:20]
    )
    board = []
    for i, s in enumerate(stats, 1):
        best = float(s["best_score"] or 0)
        if s.get("best_converted") is not None:
            converted = int(round(float(s["best_converted"])))
        else:
            converted = round(best / 24 * target) if best > 0 else 0
        board.append(
            {
                "rank": i,
                "name": f"{s['student__first_name']} {s['student__last_name']}",
                "student_id": s["student__id"],
                "best_score": best,
                "converted_score": converted,
                "essay_count": s["essay_count"],
                "avg_score": round(float(s["avg_score"] or 0), 1),
            }
        )
    return Response(
        {
            "podium": board[:3],
            "rest": board[3:],
            "total_essays": EssaySubmission.objects.filter(
                status__in=[
                    EssaySubmission.Status.GRADED,
                    EssaySubmission.Status.TEACHER_REVIEWED,
                ]
            ).count(),
            "total_students": len(board),
        }
    )


# ---------------------------------------------------------------------------
# Public platform stats (landing page — aggregate only, no personal data)
# ---------------------------------------------------------------------------
@api_view(["GET"])
@permission_classes([AllowAny])
def public_stats_view(request):
    """Public totals + last-14-days activity for the landing Statistika band."""
    from apps.essays.models import EssaySubmission

    days = 30
    since = timezone.now() - timedelta(days=days)
    qs = Result.objects.filter(calculated_at__gte=since)
    daily = (
        qs.annotate(day=TruncDate("calculated_at"))
        .values("day")
        .annotate(attempts=Count("id"), avg=Avg("percentage"))
        .order_by("day")
    )
    by_day = {str(row["day"]): row for row in daily}
    labels, attempts, avg = [], [], []
    for i in range(days - 1, -1, -1):
        day = (timezone.now() - timedelta(days=i)).date().isoformat()
        row = by_day.get(day, {})
        labels.append(day)
        attempts.append(row.get("attempts", 0))
        avg.append(round(float(row.get("avg") or 0), 1))
    return Response(
        {
            "totals": {
                "tests": Test.objects.filter(status=Test.Status.PUBLISHED).count(),
                "students": User.objects.filter(role="student", is_active=True).count(),
                "essays_graded": EssaySubmission.objects.filter(
                    status__in=[
                        EssaySubmission.Status.GRADED,
                        EssaySubmission.Status.TEACHER_REVIEWED,
                    ]
                ).count(),
            },
            "daily": {"labels": labels, "attempts": attempts, "avg": avg},
        }
    )


# ---------------------------------------------------------------------------
# CSV imports (same services + guards as web views)
# ---------------------------------------------------------------------------
def _csv_guard(csv_file):
    if not csv_file:
        return "CSV faylni tanlang."
    if not csv_file.name.lower().endswith(".csv"):
        return "Faqat CSV fayllar qabul qilinadi."
    if csv_file.size > 5 * 1024 * 1024:
        return "CSV fayl hajmi 5 MB dan oshmasligi kerak."
    try:
        csv_file.read().decode("utf-8-sig")
        csv_file.seek(0)
    except (UnicodeDecodeError, ValueError):
        return "CSV fayl UTF-8 kodlangan bo'lishi kerak."
    return None


@api_view(["POST"])
@permission_classes([IsTeacherOrAdmin])
def import_students_view(request):
    err = _csv_guard(request.FILES.get("csv_file"))
    if err:
        return Response({"detail": err}, status=400)
    from apps.accounts.services.csv_import import CSVImportService

    result = CSVImportService.import_students(
        csv_content=request.FILES["csv_file"].read(),
        created_by=request.user,
        send_welcome=True,
    )
    return Response(
        {
            "created": result.get("created", 0),
            "skipped": result.get("skipped", 0),
            "errors": result.get("errors", []),
        }
    )


@api_view(["GET", "POST"])
@permission_classes([IsTeacherOrAdmin])
def import_test_view(request):
    from apps.courses.models import Course

    # Courses: platform admin can import into any course; teachers can only import into their own courses.
    if is_platform_admin(request.user):
        courses = Course.objects.all().order_by("title")
    else:
        courses = Course.objects.filter(teacher=request.user).order_by("title")
    course_opts = [{"id": c.id, "title": c.title} for c in courses]
    if request.method == "GET":
        return Response({"courses": course_opts})
    err = _csv_guard(request.FILES.get("csv_file"))
    if err:
        return Response({"detail": err}, status=400)
    test_title = str(request.data.get("test_title", "")).strip()
    course_id = request.data.get("course_id")
    if not test_title:
        return Response({"detail": "Test nomini kiriting."}, status=400)
    if not course_id:
        return Response({"detail": "Kursni tanlang."}, status=400)
    try:
        time_limit = int(request.data.get("time_limit", 30) or 30)
        pass_pct = float(request.data.get("pass_percentage", 60) or 60)
    except (ValueError, TypeError):
        return Response({"detail": "Vaqt/foiz noto'g'ri."}, status=400)
    if not (1 <= time_limit <= 600) or not (0 <= pass_pct <= 100):
        return Response({"detail": "Vaqt (1-600) yoki foiz (0-100) xato."}, status=400)
    if not courses.filter(id=course_id).exists():
        return Response({"detail": "Kurs topilmadi."}, status=404)
    from apps.tests.bulk_import import BulkTestImportService

    result = BulkTestImportService.import_test(
        csv_content=request.FILES["csv_file"].read(),
        test_title=test_title,
        course_id=int(course_id),
        created_by=request.user,
        time_limit_minutes=time_limit,
        pass_percentage=pass_pct,
    )
    status = 201 if result.get("success") else 400
    return Response(result, status=status)
