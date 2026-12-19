"""
Views for B2B SaaS Enterprise Learning Center Hub.
"""

from __future__ import annotations

import csv
import io
import logging
import secrets
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.spreadsheet import safe_row
from apps.accounts.models import Profile
from apps.accounts.services.csv_import import CSVImportService
from apps.organizations.models import CenterBranch, LearningCenter
from apps.results.models import Result

User = get_user_model()
logger = logging.getLogger(__name__)


def _get_user_center(user) -> LearningCenter | None:
    """Find the learning center owned by or linked to the user."""
    if hasattr(user, "owned_centers") and user.owned_centers.exists():
        return user.owned_centers.first()
    if getattr(user, "learning_center", None):
        return user.learning_center
    if user.is_superuser or user.role == "admin":
        return LearningCenter.objects.first()
    return None


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def enterprise_dashboard_view(request):
    """
    Direktor va Menejer Kabineti:
    - Umumiy statistika (Jami o'quvchilar, bugun test ishlaganlar, o'rtacha BMB).
    - Ustozlar reytingi.
    - Filiallararo raqobat statistikasi.
    """
    user = request.user
    if getattr(user, "role", None) == "student" and not user.is_superuser:
        return Response(
            {"error": "O'quvchilar uchun markaz boshqaruvi ruxsat etilmagan."},
            status=status.HTTP_403_FORBIDDEN,
        )

    # All centers accessible to this user
    if user.is_superuser or user.role == "admin":
        centers_qs = LearningCenter.objects.all().order_by("-created_at")
    elif hasattr(user, "owned_centers"):
        centers_qs = user.owned_centers.all().order_by("-created_at")
    else:
        centers_qs = LearningCenter.objects.none()

    centers_qs = centers_qs.annotate(
        annotated_students_count=Count("users", filter=Q(users__role="student", users__is_active=True), distinct=True),
        annotated_branches_count=Count("branches", distinct=True),
    )

    center_id = request.GET.get("center_id")
    center = None
    if center_id:
        try:
            center = centers_qs.get(id=center_id)
        except (LearningCenter.DoesNotExist, ValueError):
            center = None

    if not center:
        center = _get_user_center(user)

    all_centers = [
        {
            "id": c.id,
            "name": c.name,
            "slug": c.slug,
            "phone": c.phone,
            "address": c.address,
            "student_seat_limit": c.student_seat_limit,
            "total_students": getattr(c, "annotated_students_count", c.total_students_count),
            "remaining_seats": max(0, c.student_seat_limit - getattr(c, "annotated_students_count", c.total_students_count)),
            "branches_count": getattr(c, "annotated_branches_count", c.branches.count()),
            "is_active": c.is_active,
        }
        for c in centers_qs
    ]

    # If user doesn't have a center yet, return empty state data cleanly
    if not center:
        return Response(
            {
                "center": None,
                "centers": all_centers,
                "stats": None,
                "branches": [],
                "teachers": [],
                "recent_results": [],
            }
        )

    students = center.users.filter(role="student", is_active=True)
    total_students = students.count()
    seat_limit = center.student_seat_limit

    today = timezone.now().date()
    active_today = (
        Result.objects.filter(
            student__in=students,
            calculated_at__date=today,
        )
        .values("student")
        .distinct()
        .count()
    )

    results_qs = Result.objects.filter(student__in=students)
    avg_score = results_qs.aggregate(avg=Avg("percentage"))["avg"] or 0.0

    # Calculate BMB Grade
    if avg_score >= 86:
        bmb_grade = "A+ (A'lo)"
    elif avg_score >= 80:
        bmb_grade = "A (A'lo)"
    elif avg_score >= 73:
        bmb_grade = "B+ (Yaxshi)"
    elif avg_score >= 67:
        bmb_grade = "B (Yaxshi)"
    elif avg_score >= 60:
        bmb_grade = "C+ (Qoniqarli)"
    elif avg_score >= 53:
        bmb_grade = "C (Qoniqarli)"
    else:
        bmb_grade = "Boshlang'ich"

    # Branch Competition stats (batched)
    branch_student_counts = dict(
        students.filter(branch__isnull=False)
        .values("branch_id")
        .annotate(cnt=Count("id"))
        .values_list("branch_id", "cnt")
    )
    branch_avg_scores = dict(
        Result.objects.filter(student__in=students, student__branch__isnull=False)
        .values("student__branch_id")
        .annotate(avg=Avg("percentage"))
        .values_list("student__branch_id", "avg")
    )

    branches_data = []
    for branch in center.branches.all():
        b_count = branch_student_counts.get(branch.id, 0)
        b_avg = branch_avg_scores.get(branch.id, 0.0) or 0.0
        branches_data.append(
            {
                "id": branch.id,
                "name": branch.name,
                "students_count": b_count,
                "avg_score": round(float(b_avg), 1),
                "phone": branch.phone,
                "is_active": branch.is_active,
            }
        )
    branches_data.sort(key=lambda x: x["avg_score"], reverse=True)

    # Teachers ranking (batched)
    teachers = list(center.users.filter(role="teacher", is_active=True).select_related("branch"))
    teachers_data = []
    for t in teachers:
        if t.branch_id:
            t_count = branch_student_counts.get(t.branch_id, 0)
            t_avg = branch_avg_scores.get(t.branch_id, 0.0) or 0.0
        else:
            t_count = total_students
            t_avg = avg_score
        teachers_data.append(
            {
                "id": t.id,
                "name": t.get_full_name() or t.email,
                "email": t.email,
                "students_count": t_count,
                "avg_score": round(float(t_avg), 1),
                "branch_name": t.branch.name if t.branch else "Umumiy",
            }
        )
    teachers_data.sort(key=lambda x: x["avg_score"], reverse=True)

    # Recent results
    recent_results = []
    for r in results_qs.select_related("student", "test").order_by("-calculated_at")[
        :8
    ]:
        recent_results.append(
            {
                "id": r.id,
                "student_name": r.student.get_full_name(),
                "test_title": r.test.title,
                "percentage": float(r.percentage),
                "is_passed": r.is_passed,
                "created_at": r.calculated_at,
            }
        )

    return Response(
        {
            "center": {
                "id": center.id,
                "name": center.name,
                "slug": center.slug,
                "phone": center.phone,
                "address": center.address,
                "student_seat_limit": seat_limit,
                "remaining_seats": center.remaining_seats,
                "subscription_expires_at": center.subscription_expires_at,
                "is_active": center.is_active,
            },
            "centers": all_centers,
            "stats": {
                "total_students": total_students,
                "seat_limit": seat_limit,
                "active_today": active_today,
                "avg_score": round(float(avg_score), 1),
                "bmb_grade": bmb_grade,
            },
            "branches": branches_data,
            "teachers": teachers_data,
            "recent_results": recent_results,
        }
    )


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def enterprise_create_center_view(request):
    """
    Yangi O'quv Markazi Yaratish (Create Learning Center):
    - POST: name, address, phone, branches_count, student_seat_limit
    - GET: foydalanuvchiga tegishli markazlar ro'yxati
    """
    user = request.user
    if getattr(user, "role", None) == "student" and not user.is_superuser:
        return Response(
            {"error": "O'quvchilar uchun markaz boshqaruvi ruxsat etilmagan."},
            status=status.HTTP_403_FORBIDDEN,
        )
    if request.method == "GET":
        if user.is_superuser or user.role == "admin":
            qs = LearningCenter.objects.all().order_by("-created_at")
        elif hasattr(user, "owned_centers"):
            qs = user.owned_centers.all().order_by("-created_at")
        else:
            qs = LearningCenter.objects.none()

        return Response(
            {
                "count": qs.count(),
                "centers": [
                    {
                        "id": c.id,
                        "name": c.name,
                        "slug": c.slug,
                        "phone": c.phone,
                        "address": c.address,
                        "student_seat_limit": c.student_seat_limit,
                        "total_students": c.total_students_count,
                        "remaining_seats": c.remaining_seats,
                        "branches_count": c.branches.count(),
                        "is_active": c.is_active,
                    }
                    for c in qs
                ],
            }
        )

    name = (request.data.get("name") or "").strip()
    if not name:
        return Response(
            {"detail": "Markaz nomini kiritish majburiy."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    phone = (request.data.get("phone") or "").strip()
    address = (request.data.get("address") or "").strip()
    branches_count_raw = request.data.get("branches_count", 1)
    try:
        parsed_branches = int(branches_count_raw) if not isinstance(branches_count_raw, bool) else 1
        branches_count = max(1, parsed_branches) if user.is_superuser else max(1, min(20, parsed_branches))
    except (ValueError, TypeError):
        branches_count = 1

    seat_limit_raw = request.data.get("student_seat_limit", 50)
    try:
        parsed_seats = int(seat_limit_raw) if not isinstance(seat_limit_raw, bool) else 50
        seat_limit = max(1, parsed_seats) if user.is_superuser else max(10, min(10000, parsed_seats))
    except (ValueError, TypeError):
        seat_limit = 50

    with transaction.atomic():
        center = LearningCenter.objects.create(
            name=name,
            owner=user,
            phone=phone,
            address=address,
            student_seat_limit=seat_limit,
            subscription_expires_at=timezone.now() + timedelta(days=365),
            is_active=True,
        )

        CenterBranch.objects.create(
            center=center,
            name="Bosh filial",
            phone=phone,
            address=address,
        )
        for i in range(2, branches_count + 1):
            CenterBranch.objects.create(
                center=center,
                name=f"{i}-filial",
                phone=phone,
                address=address,
            )

        if getattr(user, "role", None) not in ("admin", "center_admin") and not user.is_superuser:
            user.role = "center_admin"
        if not user.learning_center:
            user.learning_center = center
        user.save()

    return Response(
        {
            "success": True,
            "message": "Yangi o'quv markazi muvaffaqiyatli yaratildi!",
            "center": {
                "id": center.id,
                "name": center.name,
                "slug": center.slug,
                "phone": center.phone,
                "address": center.address,
                "student_seat_limit": center.student_seat_limit,
                "remaining_seats": center.remaining_seats,
                "is_active": center.is_active,
            },
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def enterprise_bulk_import_view(request):
    """
    O'quvchilarni ommaviy yuklash (Bulk Import via CSV / Excel / JSON).
    Bir vaqtning o'zida 500 tagacha o'quvchini bazaga kiritish.
    """
    if not (
        request.user.is_superuser
        or request.user.role in (User.Role.ADMIN, User.Role.CENTER_ADMIN)
    ):
        return Response(
            {"error": "Faqat markaz rahbari yoki platforma admini o'quvchi import qila oladi."},
            status=status.HTTP_403_FORBIDDEN,
        )
    center = _get_user_center(request.user)
    if not center:
        return Response(
            {"error": "Sizda o'quv markazi biriktirilmagan."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    students_payload = request.data.get("students")
    csv_file = request.FILES.get("file")

    rows_to_import = []

    if csv_file:
        try:
            decoded = csv_file.read().decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(decoded))
            for row in reader:
                rows_to_import.append(
                    {
                        "first_name": row.get("first_name")
                        or row.get("ism")
                        or "O'quvchi",
                        "last_name": row.get("last_name") or row.get("familiya") or "",
                        "email": row.get("email") or "",
                        "phone": row.get("phone") or row.get("telefon") or "",
                        "branch_name": row.get("branch") or row.get("filial") or "",
                    }
                )
        except Exception as e:
            return Response(
                {"error": f"CSV faylni o'qishda xatolik: {e}"},
                status=status.HTTP_400_BAD_REQUEST,
            )
    elif isinstance(students_payload, list):
        rows_to_import = students_payload

    if not rows_to_import:
        return Response(
            {"error": "Yuklash uchun o'quvchilar ro'yxati yoki CSV fayl topilmadi."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    # Check seat limit (platform superadmin bypasses artificial seat cap)
    current_count = center.total_students_count
    remaining = center.student_seat_limit - current_count
    if len(rows_to_import) > remaining and not request.user.is_superuser:
        return Response(
            {
                "error": f"Markazingizdagi bo'sh o'rinlar soni: {remaining} ta. "
                f"Siz {len(rows_to_import)} ta o'quvchi yuklamoqchisiz. "
                f"Iltimos, tarifingizni kengaytiring."
            },
            status=status.HTTP_400_BAD_REQUEST,
        )

    imported_count = 0
    skipped_count = 0
    manual_setup_count = 0

    with transaction.atomic():
        for r in rows_to_import[:500]:
            first_name = str(r.get("first_name", "")).strip() or "O'quvchi"
            last_name = str(r.get("last_name", "")).strip()
            raw_email = str(r.get("email", "")).strip().lower()
            has_contact_email = bool(raw_email)
            phone = str(r.get("phone", "")).strip()
            branch_name = str(r.get("branch_name", "")).strip()

            if not raw_email:
                # generate unique email if not provided
                import uuid

                clean_phone = (
                    "".join(filter(str.isdigit, phone)) or uuid.uuid4().hex[:6]
                )
                raw_email = f"student_{clean_phone}@grandec.uz"

            branch = None
            if branch_name:
                branch, _ = CenterBranch.objects.get_or_create(
                    center=center,
                    name=branch_name,
                )
            elif center.branches.exists():
                branch = center.branches.first()

            user_obj, created = User.objects.get_or_create(
                email=raw_email,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "role": "student",
                    "learning_center": center,
                    "branch": branch,
                },
            )
            if created:
                # Independent, unguessable initial password. Students set their
                # own password through the existing one-hour email link.
                # No shared credentials are returned or logged.
                user_obj.set_password(secrets.token_urlsafe(32))
                user_obj.save(update_fields=["password"])
                Profile.objects.get_or_create(user=user_obj, defaults={"phone": phone})
                imported_count += 1

                if has_contact_email:
                    # Do not send mail for a transaction that could roll back.
                    def _send_setup_link(user_pk=user_obj.pk):
                        try:
                            student = User.objects.get(pk=user_pk)
                            CSVImportService._send_welcome_email(student)
                        except Exception as exc:
                            logger.warning(
                                "Enterprise import setup email failed for user_id=%s: %s",
                                user_pk,
                                exc,
                            )

                    transaction.on_commit(_send_setup_link)
                else:
                    # A synthetic placeholder address cannot receive a link.
                    # The director must add a real email before password reset.
                    manual_setup_count += 1
            else:
                # An email address does not prove consent to transfer a
                # pre-existing unassigned account to another tenant.
                skipped_count += 1

    return Response(
        {
            "success": True,
            "imported": imported_count,
            "skipped": skipped_count,
            "total_students": center.total_students_count,
            "message": (
                f"{imported_count} ta o'quvchi qo'shildi. "
                "Haqiqiy emaili bor o'quvchilarga parol o'rnatish havolasi yuboriladi."
            ),
            "manual_setup_required": manual_setup_count,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def enterprise_report_export_view(request):
    """
    Markaz logotipi va imzosi tushirilgan umumiy oylik tahliliy hisobotni eksport qilish.
    """
    if getattr(request.user, "role", None) == "student" and not request.user.is_superuser:
        return Response(
            {"error": "O'quvchilar uchun hisobot eksporti ruxsat etilmagan."},
            status=status.HTTP_403_FORBIDDEN,
        )
    center = _get_user_center(request.user)
    if not center:
        return Response(
            {"error": "Markaz topilmadi."}, status=status.HTTP_404_NOT_FOUND
        )

    students = center.users.filter(role="student")
    results = Result.objects.filter(student__in=students).select_related(
        "student", "test"
    )

    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")
    response["Content-Disposition"] = (
        f'attachment; filename="{center.slug}_monthly_report.csv"'
    )

    writer = csv.writer(response)
    writer.writerow(
        safe_row(
            [
                "GRAND EDUCATION — B2B ENTERPRISE MONITORING HISOBOTI",
                f"Markaz: {center.name}",
                f"Sana: {timezone.now().strftime('%Y-%m-%d %H:%M')}",
            ]
        )
    )
    writer.writerow([])
    writer.writerow(
        ["№", "O'quvchi", "Filial", "Test", "Ball", "Foiz", "Natija", "Sana"]
    )

    for idx, r in enumerate(results.order_by("-calculated_at")[:1000], start=1):
        branch_name = r.student.branch.name if r.student.branch else "—"
        writer.writerow(
            safe_row(
                [
                    idx,
                    r.student.get_full_name(),
                    branch_name,
                    r.test.title,
                    r.score,
                    f"{r.percentage}%",
                    "O'tdi" if r.is_passed else "O'tmadi",
                    r.calculated_at.strftime("%Y-%m-%d %H:%M") if r.calculated_at else "",
                ]
            )
        )

    return response


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def branding_update_view(request):
    """
    GET /api/v1/organizations/branding/
    POST /api/v1/organizations/branding/
    Accepts:
      - center_name: str
      - header_title: str
      - brand_color: str
      - center_logo: file
      - stamp_signature: file
    """
    user = request.user
    if getattr(user, "role", None) == "student" and not user.is_superuser:
        return Response(
            {"error": "O'quvchilar uchun brending sozlamalari ruxsat etilmagan."},
            status=status.HTTP_403_FORBIDDEN,
        )
    center = _get_user_center(user)
    if not center and (
        user.role in ("teacher", "admin", "center_admin") or user.is_superuser
    ):
        center = LearningCenter.objects.create(
            name=f"{user.get_full_name() or user.first_name or 'Grand'} Ta'lim Markazi",
            owner=user,
            student_seat_limit=100,
            subscription_expires_at=timezone.now() + timedelta(days=365),
        )
    profile, _ = Profile.objects.get_or_create(user=user)

    if request.method == "POST":
        center_name = str(request.data.get("center_name") or "").strip()
        header_title = str(request.data.get("header_title") or "").strip()
        brand_color = str(request.data.get("brand_color") or "").strip()
        logo_file = request.FILES.get("center_logo")
        stamp_file = request.FILES.get("stamp_signature")

        if center_name:
            profile.center_name = center_name
            if center:
                center.name = center_name
        if header_title and center:
            center.header_title = header_title
        if brand_color and center:
            center.brand_color = brand_color
        if logo_file:
            profile.center_logo = logo_file
            if center:
                center.logo = logo_file
        if stamp_file:
            profile.stamp_signature = stamp_file
            if center:
                center.stamp_signature = stamp_file

        profile.save()
        if center:
            center.save()

    logo_url = (
        center.logo.url
        if center and center.logo
        else (profile.center_logo.url if profile.center_logo else None)
    )
    stamp_url = (
        center.stamp_signature.url
        if center and center.stamp_signature
        else (profile.stamp_signature.url if profile.stamp_signature else None)
    )

    return Response(
        {
            "success": True,
            "center_name": (center.name if center else profile.center_name)
            or "GRAND EDUCATION Hamkor Markazi",
            "header_title": (center.header_title if center else "")
            or "OYLIK AKADEMIK TAHLIL VA NATIJALAR HISOBOTI",
            "brand_color": (center.brand_color if center else "#0F766E") or "#0F766E",
            "center_logo_url": logo_url,
            "stamp_signature_url": stamp_url,
        }
    )


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def monthly_report_pdf_view(request, group_id: int):
    """
    GET /api/v1/school/groups/<group_id>/export/monthly-report-pdf/
    Generates an A4 PDF parent/director monthly report with center branding.
    """
    from apps.courses.models import StudentGroup
    from apps.attendance.models import AttendanceRecord
    from apps.essays.models import EssaySubmission
    from .reports_pdf import generate_monthly_group_report_pdf

    group = get_object_or_404(StudentGroup, pk=group_id)
    is_admin = getattr(request.user, "role", None) == "admin" or request.user.is_superuser
    if not (is_admin or group.teacher_id == request.user.id):
        return Response(
            {"error": "Sizda ushbu guruh hisobotini yuklash huquqi yo'q."},
            status=status.HTTP_403_FORBIDDEN,
        )

    center = _get_user_center(group.teacher)
    profile, _ = Profile.objects.get_or_create(user=group.teacher)

    branding = {
        "center_name": (center.name if center else profile.center_name)
        or "GRAND EDUCATION",
        "header_title": (center.header_title if center else "")
        or "OYLIK AKADEMIK TAHLIL VA NATIJALAR HISOBOTI",
        "brand_color": (center.brand_color if center else "#0F766E") or "#0F766E",
        "stamp_signature_path": (
            center.stamp_signature.path
            if center and center.stamp_signature
            else (profile.stamp_signature.path if profile.stamp_signature else None)
        ),
    }

    students = list(group.students.all())
    student_ids = [s.id for s in students]

    result_stats = {
        row["student_id"]: row
        for row in Result.objects.filter(student_id__in=student_ids)
        .values("student_id")
        .annotate(tests=Count("id"), avg_pct=Avg("percentage"))
    }

    att_stats = {
        row["student_id"]: row
        for row in AttendanceRecord.objects.filter(student_id__in=student_ids, session__group=group)
        .values("student_id")
        .annotate(
            total_sessions=Count("id"),
            presents=Count("id", filter=Q(status="present")),
        )
    }

    essay_stats = {
        row["student_id"]: row["essays"]
        for row in EssaySubmission.objects.filter(
            student_id__in=student_ids,
            status__in=["graded", "teacher_reviewed"],
        )
        .values("student_id")
        .annotate(essays=Count("id"))
    }

    roster_data = []
    total_tests_taken = 0
    total_percentage_sum = 0.0
    total_essays_count = 0
    total_att_sum = 0.0

    for s in students:
        r_stat = result_stats.get(s.id)
        test_count = r_stat["tests"] if r_stat else 0
        avg_score = (
            round(float(r_stat["avg_pct"]), 1)
            if r_stat and r_stat["avg_pct"] is not None
            else 0.0
        )

        # Attendance
        a_stat = att_stats.get(s.id)
        total_sessions = a_stat["total_sessions"] if a_stat else 0
        presents = a_stat["presents"] if a_stat else 0
        att_rate = (
            round((presents / total_sessions * 100), 1) if total_sessions > 0 else 100.0
        )

        # Essays
        essays_done = essay_stats.get(s.id, 0)

        total_tests_taken += test_count
        total_percentage_sum += avg_score
        total_essays_count += essays_done
        total_att_sum += att_rate

        overall_grade = (
            "A'lo"
            if avg_score >= 85 and att_rate >= 90
            else "Yaxshi"
            if avg_score >= 65 and att_rate >= 75
            else "Qoniqarli"
        )

        roster_data.append(
            {
                "name": s.get_full_name() or s.email.split("@")[0],
                "attendance_rate": att_rate,
                "tests_taken": test_count,
                "avg_score": avg_score,
                "essays_done": essays_done,
                "overall_grade": overall_grade,
            }
        )

    num_students = len(students)
    summary_stats = {
        "total_students": num_students,
        "avg_attendance": round(total_att_sum / num_students, 1)
        if num_students > 0
        else 100.0,
        "avg_test_score": round(total_percentage_sum / num_students, 1)
        if num_students > 0
        else 0.0,
        "total_essays": total_essays_count,
    }

    try:
        pdf_bytes = generate_monthly_group_report_pdf(
            group, branding, roster_data, summary_stats
        )
    except Exception as e:
        logger.exception("Error generating monthly report PDF: %s", e)
        return Response(
            {"error": f"PDF generatsiyasida xatolik: {e}"},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = (
        f'inline; filename="monthly-report-group-{group.id}.pdf"'
    )
    return response
