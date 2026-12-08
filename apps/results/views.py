"""
Results views — student results and analytics.

Endpoints:
    GET /api/results/my-results/      — O'quvchining barcha natijalari
    GET /api/results/{id}/detail/     — Natija tafsilotlari
    GET /api/results/{id}/pdf/        — Natija vedomosti / scorecard PDF
    GET /api/results/stats/           — Umumiy statistika
"""

import logging
import os
from io import BytesIO

from django.db.models import Avg, Count, Exists, OuterRef, Q, Sum
from django.http import FileResponse, Http404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.access import is_platform_admin

from .models import Result
from .access import result_queryset_for_user
from .serializers import (
    ResultDetailSerializer,
    ResultListSerializer,
    ResultStatsSerializer,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# My Results (Student)
# ---------------------------------------------------------------------------


class MyResultsView(generics.ListAPIView):
    """
    GET /api/results/my-results/

    O'quvchining barcha natijalari — kamdan-kamga tartiblangan.
    Agar o'quvchi bo'lmasa, o'z natijalarini ko'radi.
    Agar o'qituvchi bo'lsa, o'z kurslaridagi natijalarni ko'radi.
    Agar admin bo'lsa, barcha natijalarni ko'radi.
    """

    serializer_class = ResultListSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        from apps.tests.models import Question

        milliy_questions = Question.objects.filter(
            test_id=OuterRef("test_id"),
        ).filter(
            Q(section__isnull=False)
            | Q(
                question_type__in=(
                    Question.QuestionType.GAP_FILL,
                    Question.QuestionType.MATCHING,
                    Question.QuestionType.WRITTEN,
                )
            )
        )
        return (
            result_queryset_for_user(self.request.user)
            .annotate(
                is_milliy=Exists(milliy_questions),
            )
            .select_related(
                "test",
                "test__scoring_profile",
                "attempt",
                "course",
                "student",
            )
            .prefetch_related("rash_revisions")
        )

    def list(self, request: Request, *args, **kwargs) -> Response:
        response = super().list(request, *args, **kwargs)
        if isinstance(response.data, dict) and "results" in response.data:
            from apps.results.models import ManualAssessmentResult

            manual_qs = ManualAssessmentResult.objects.filter(student=request.user).select_related("test", "recorded_by")
            if getattr(request.user, "role", None) in ("admin",) or getattr(request.user, "is_superuser", False):
                manual_qs = ManualAssessmentResult.objects.all().select_related("test", "recorded_by")
            response.data["manual_results"] = [
                {
                    "id": m.pk,
                    "assessment_label": m.assessment_label,
                    "source": m.source,
                    "assessed_on": m.assessed_on.isoformat(),
                    "score": str(m.score),
                    "max_score": str(m.max_score),
                    "criteria": list(m.criteria or []),
                    "test_id": m.test_id,
                    "recorded_by": m.recorded_by.get_full_name() or m.recorded_by.email if m.recorded_by_id else None,
                    "created_at": m.created_at.isoformat() if m.created_at else None,
                }
                for m in manual_qs.order_by("-assessed_on", "-pk")[:50]
            ]
        return response


# ---------------------------------------------------------------------------
# Result Detail
# ---------------------------------------------------------------------------


class ResultDetailView(generics.RetrieveAPIView):
    """
    GET /api/results/{id}/detail/

    Natija tafsilotlari — qaysi savollarda xato qilganini ko'rsatadi.
    Student faqat o'z natijasini ko'radi.
    """

    serializer_class = ResultDetailSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return (
            result_queryset_for_user(self.request.user)
            .select_related(
                "test",
                "attempt",
                "scoring_profile",
            )
            .prefetch_related("section_scores", "rash_revisions")
        )

    def retrieve(self, request: Request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        return Response(serializer.data)


# ---------------------------------------------------------------------------
# Result Vedomost PDF
# ---------------------------------------------------------------------------


class ResultVedomostPdfView(APIView):
    """
    GET /api/results/{id}/pdf/

    O'quvchining rasmiy test natijasi vedomosti / scorecard PDF faylini yuklab olish.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, pk: int, *args, **kwargs) -> Response:
        from apps.results.pdf_generator import generate_student_vedomost_pdf

        try:
            result = Result.objects.select_related("student", "test", "course").get(pk=pk)
        except Result.DoesNotExist:
            raise Http404("Natija topilmadi.")

        user = request.user
        if result.scoring_version.startswith("rash:"):
            if not result_queryset_for_user(user).filter(pk=pk).exists():
                return Response(status=status.HTTP_403_FORBIDDEN)
            return Response({"code": "rash_calibration_pending"}, status=status.HTTP_409_CONFLICT)
        if (
            result.student_id != user.id
            and not is_platform_admin(user)
            and not (getattr(user, "role", "") == "teacher" and result.course.teacher_id == user.id)
        ):
            return Response({"error": "Ruxsat etilmagan."}, status=status.HTTP_403_FORBIDDEN)

        if not result.attempt_id:
            return Response(
                {"error": "Bu natija uchun urinish mavjud emas."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pdf_path = None
        try:
            pdf_path = generate_student_vedomost_pdf(result.attempt_id)
            if not pdf_path or not os.path.exists(pdf_path):
                return Response(
                    {"error": "PDF vedomost generatsiya qilinmadi."},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )

            with open(pdf_path, "rb") as report:
                content = BytesIO(report.read())
            response = FileResponse(
                content,
                content_type="application/pdf",
                as_attachment=True,
                filename=f"grandec_natija_{result.id}.pdf",
            )
            response["Cache-Control"] = "private, no-store"
            return response
        except Exception:
            logger.exception("Failed to serve vedomost PDF for result_id=%s", pk)
            return Response(
                {"error": "PDF tayyorlanmadi. Iltimos, qayta urinib ko‘ring."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        finally:
            if pdf_path:
                try:
                    os.unlink(pdf_path)
                except FileNotFoundError:
                    pass


# ---------------------------------------------------------------------------
# Result Stats
# ---------------------------------------------------------------------------


class StudentInsightsView(APIView):
    """
    GET /api/results/insights/

    O'quvchining haqiqiy o'quv ko'rsatkichlari: fanlar kesimida natijalar,
    o'sish sur'ati (kamida 4 urinish bo'lganda), vazifa bajarilishi va
    ustozning so'nggi esse izohlari.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, *args, **kwargs) -> Response:
        from apps.results.services.insights import build_student_insights

        return Response(build_student_insights(request.user))


class ResultStatsView(APIView):
    """
    GET /api/results/stats/

    O'quvchining umumiy statistikasi:
        - Jami testlar soni
        - O'tganlar / o'tmaganlar
        - O'rtacha foiz
        - Eng yuqori foiz
        - Jami sarflangan vaqt
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, *args, **kwargs) -> Response:
        """Statistika hisoblash."""
        try:
            qs = result_queryset_for_user(request.user)

            from django.db.models import Max

            stats = qs.aggregate(
                total_tests_taken=Count("id"),
                total_passed=Count("id", filter=Q(is_passed=True)),
                total_failed=Count("id", filter=Q(is_passed=False)),
                average_percentage=Avg("percentage"),
                best_percentage=Max("percentage"),
                total_time_spent_seconds=Sum("time_taken_seconds"),
            )

            stats["best_percentage"] = (
                float(stats["best_percentage"]) if stats["best_percentage"] is not None else 0.0
            )
            stats["average_percentage"] = round(
                float(stats["average_percentage"] or 0), 2
            )
            stats["total_time_spent_seconds"] = stats["total_time_spent_seconds"] or 0
            try:
                from apps.essays.models import EssaySubmission

                stats["total_essays_submitted"] = EssaySubmission.objects.filter(student=request.user).count()
            except Exception:
                stats["total_essays_submitted"] = 0

            serializer = ResultStatsSerializer(data=stats)
            serializer.is_valid(raise_exception=True)

            return Response(serializer.data, status=status.HTTP_200_OK)
        except Exception:
            return Response(
                {
                    "total_tests_taken": 0,
                    "total_passed": 0,
                    "total_failed": 0,
                    "average_percentage": 0.0,
                    "best_percentage": 0.0,
                    "total_time_spent_seconds": 0,
                    "total_essays_submitted": 0,
                },
                status=status.HTTP_200_OK,
            )
