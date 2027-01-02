from django.conf import settings
from django.db import transaction
from django.db.models import Q
"""
Tests views — test-taking endpoints.

OPTIMIZATIONS (Phase 7):
    1. Proper logging for all error paths.
    2. Edge case handling: stale attempt detection, timeout on view access.
    3. Better error responses with structured messages.

Endpoints:
    POST /api/tests/{id}/start/                  — Testni boshlash
    GET  /api/tests/attempts/{id}/               — Attempt status + timer
    POST /api/tests/attempts/{id}/save-answer/   — Javob auto-save
    POST /api/tests/attempts/{id}/submit/        — Testni yakunlash
    GET  /api/tests/                             — Testlar ro'yxati
"""

from typing import Any

import logging

from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.access import is_platform_admin
from apps.payments.entitlements import QuotaDenied

from .access_policy import test_access_payload
from .models import ExamPart, Question, StudentAnswer, Test, TestAttempt
from .permissions import CanStartAttempt, IsAttemptOwner
from .serializers import (
    AttemptDetailSerializer,
    AttemptSerializer,
    SaveAnswerSerializer,
    TestDetailSerializer,
    TestListSerializer,
)
from .visibility import can_see_test_content, visible_tests
from .services import (
    AttemptClosedError,
    AttemptExpiredError,
    AttemptHeartbeatService,
    SaveAnswerService,
    SectionExpiredError,
    SessionLockConflictError,
    StaleRevisionError,
    StartAttemptService,
    SubmitAttemptService,
    TakeoverSessionService,
    TestAccessDeniedError,
    TestInvalidPinError,
    TestPinLockedError,
    TestPinRequiredError,
    award_attempt_completion_xp,
)

logger = logging.getLogger(__name__)


def _own_attempt_or_404(request: Request, attempt_id: int):
    """Owner-student attempt or None (→ 404, hides existence from others).

    Teachers may READ own-course attempts (IsAttemptOwner on safe views) but
    only the taking student may mutate/submit through these endpoints.
    """
    try:
        return TestAttempt.objects.get(id=attempt_id, student=request.user)
    except TestAttempt.DoesNotExist:
        return None
    except Exception as exc:
        logger.warning("_own_attempt_or_404 error: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Test List (Student: only active tests, Teacher/Admin: all)
# ---------------------------------------------------------------------------
def _my_status_map(user, tests) -> dict[int, dict[str, Any]]:
    """
    Per test on this page: an attempt in progress, else the latest finished
    result, else nothing. Two queries for the whole page; staff previews and
    free-trial parts are not "taken".
    """
    if not user or not user.is_authenticated or not tests:
        return {}
    from apps.results.models import Result

    ids = [t.pk for t in tests]
    english = {t.pk for t in tests if t.subject == "english" or str(t.exam_type).startswith(("ielts", "cefr"))}
    # Section → part → group tests (e.g. Teacher Studio) run on the CD engine in any subject.
    english |= set(ExamPart.objects.filter(section__test_id__in=ids).values_list("section__test_id", flat=True))
    out: dict[int, dict[str, Any]] = {}
    for r in (
        Result.objects.filter(student=user, test_id__in=ids, attempt__is_preview=False, attempt__trial_part__isnull=True)
        .order_by("test_id", "-calculated_at", "-id")
        .values("test_id", "id", "percentage", "correct_answers", "total_questions")
    ):
        out.setdefault(
            r["test_id"],
            {
                "state": "done",
                "result_id": r["id"],
                "percentage": float(r["percentage"]),
                "correct": r["correct_answers"],
                "total": r["total_questions"],
            },
        )
    for a in (
        TestAttempt.objects.filter(
            student=user,
            test_id__in=ids,
            status__in=(TestAttempt.Status.PENDING_GRADING, TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT),
            is_preview=False,
            trial_part__isnull=True,
        )
        .order_by("test_id", "-started_at", "-id")
        .values("test_id", "id", "status", "score", "percentage")
    ):
        out.setdefault(
            a["test_id"],
            {
                "state": "pending_grading" if a["status"] == TestAttempt.Status.PENDING_GRADING else "done",
                "attempt_id": a["id"],
                "percentage": float(a["percentage"] or 0),
                "correct": None,
                "total": None,
            },
        )
    for a in (
        TestAttempt.objects.filter(student=user, test_id__in=ids, status=TestAttempt.Status.IN_PROGRESS, is_preview=False)
        .select_related("test")
        .order_by("-started_at")
    ):
        if a.test_id in out and out[a.test_id]["state"] == "in_progress":
            continue
        if a.is_time_expired:
            continue
        out[a.test_id] = {
            "state": "in_progress",
            "attempt_id": a.id,
            "route": f"/english-exam/{a.id}" if a.test_id in english else f"/take/{a.id}",
        }
    return out


@extend_schema_view(
    list=extend_schema(
        summary="Testlar ro'yxati",
        description=(
            "Barcha testlarni olish.\n\n"
            "- **Student**: faqat active testlar\n"
            "- **Teacher**: o'zi yaratgan testlar\n"
            "- **Admin**: barcha testlar"
        ),
        tags=["Tests"],
    ),
)
class TestListView(generics.ListAPIView):
    """GET /api/tests/ — Testlar ro'yxati."""

    serializer_class = TestListSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        queryset = self.filter_queryset(self.get_queryset()).prefetch_related("sections")
        if not queryset.ordered:
            queryset = queryset.order_by("-id")  # stable pages: no test repeats or goes missing between pages
        page = self.paginate_queryset(queryset)
        items = list(page if page is not None else queryset)
        context = {**self.get_serializer_context(), "my_status": _my_status_map(request.user, items)}
        data = self.get_serializer(items, many=True, context=context).data
        return self.get_paginated_response(data) if page is not None else Response(data)

    def get_queryset(self):
        try:
            from django.db.models import Count, F, Q
            from apps.tests.views_placement import ensure_multi_subject_seed_data

            try:
                ensure_multi_subject_seed_data()
            except Exception as exc:
                logger.warning("ensure_multi_subject_seed_data failed: %s", exc)

            user = getattr(self.request, "user", None)
            qs = Test.objects.select_related("course").annotate(
                total_questions=Count("questions", filter=Test.counted_questions_q()),
            )
            subject = (self.request.query_params.get("subject") or "").strip().lower()
            if subject == "uzbek":
                qs = qs.filter(
                    Q(subject="uzbek") | Q(subject="") | Q(subject__isnull=True)
                ).exclude(
                    Q(title__icontains="IELTS")
                    | Q(title__icontains="Multi-level")
                    | Q(mock_code__icontains="IELTS")
                ).order_by(F("rash_package__library_order").asc(nulls_last=True), "rash_package__mode", "-created_at", "-pk")
            elif subject == "english":
                qs = qs.filter(
                    Q(subject="english")
                    | Q(title__icontains="IELTS")
                    | Q(title__icontains="Multi-level")
                    | Q(mock_code__icontains="IELTS")
                )
            elif subject in ("biology", "chemistry", "law"):
                qs = qs.filter(subject=subject)

            category = (
                self.request.query_params.get("category")
                or self.request.query_params.get("assessment_category")
                or ""
            ).strip().lower()
            if category:
                qs = qs.filter(assessment_category=category)

            # One shared rule (apps/tests/visibility.py): group-only tests are listed only for
            # their members and staff, drafts only for their authors/teachers.
            return visible_tests(qs, user)
        except Exception as exc:
            logger.exception("Error in TestListView.get_queryset: %s", exc)
            # Fail closed: the public catalogue, never a wider set.
            return visible_tests(Test.objects.all(), None)


# ---------------------------------------------------------------------------
# Test Detail (with questions)
# ---------------------------------------------------------------------------
@extend_schema_view(
    retrieve=extend_schema(
        summary="Test tafsilotlari",
        description="Test ID bo'yicha to'liq ma'lumot olish — savollar va variantlar bilan.",
        tags=["Tests"],
    ),
)
class TestDetailView(generics.RetrieveAPIView):
    """GET /api/tests/{id}/ — Test tafsilotlari."""

    serializer_class = TestDetailSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        # Group-only tests are 404 for non-members; drafts for everyone but their staff.
        return visible_tests(Test.objects.all(), getattr(self.request, "user", None))

    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        try:
            instance = self.get_object()
        except Exception as exc:
            logger.warning("TestDetailView get_object failed: %s", exc)
            return Response(
                {"error": "Test topilmadi yoki faol emas.", "detail": str(exc)},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            serializer = self.get_serializer(instance)
            data = dict(serializer.data)
            if not can_see_test_content(request.user, instance):
                # The question text and passages are the exam itself. Students receive them
                # through their own attempt (after the PIN / access checks), never from here.
                data["questions"] = []
                data["passages"] = []
            access_info = test_access_payload(request.user, instance)
            data["access"] = access_info
            data["access_bonus"] = access_info.get("access_bonus")
            return Response(data)
        except Exception as exc:
            logger.exception("Failed to serialize test: %s", exc)
            return Response(
                {
                    "error": "Test ma'lumotlarini yuklashda xatolik yuz berdi.",
                    "detail": str(exc),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# ---------------------------------------------------------------------------
# Start Attempt
# ---------------------------------------------------------------------------
class StartAttemptView(APIView):
    """
    POST /api/tests/{id}/start/

    Testni boshlash — yangi TestAttempt yaratish.
    Faqat o'quvchilar. Max attempts chegarasi nazorat qilinadi.
    """

    permission_classes = [IsAuthenticated, CanStartAttempt]

    @extend_schema(
        summary="Testni boshlash",
        description=(
            "Yangi test attempt yaratish.\n\n"
            "**Business rules:**\n"
            "- Faol testlar uchun attempt yaratiladi\n"
            "- Aktiv attempt bo'lsa, qaytariladi yoki davom ettiriladi\n"
            "- Max attempts chegarasini bosmaslik kerak\n"
            "- Vaqt chegarasi: `time_limit_minutes` daqiqa"
        ),
        request=None,
        responses={
            201: AttemptSerializer,
            400: {"description": "Business rule xatoligi"},
            403: {"description": "Limit yoki ruxsat yo'q"},
        },
        tags=["Tests"],
    )
    def post(
        self, request: Request, test_id: int, *args: Any, **kwargs: Any
    ) -> Response:
        """Yangi attempt yaratish."""
        is_admin_or_teacher = (
            is_platform_admin(request.user)
            or getattr(request.user, "is_superuser", False)
            or getattr(request.user, "role", "") in ["admin", "teacher"]
        )

        # A free trial of one part is the answer to a used-up quota, so it
        # skips the quota check; StartAttemptService allows it once per test.
        trial = str(request.data.get("trial", "")).lower() in ("1", "true")

        mode = request.data.get("mode", "strict")
        pin = request.data.get("pin", "")
        try:
            with transaction.atomic():
                attempt = StartAttemptService.execute(
                    test_id=test_id,
                    student=request.user,
                    mode=mode,
                    pin=pin,
                    trial=trial and not is_admin_or_teacher,
                )
        except TestPinRequiredError as e:
            return Response(
                {
                    "error": "PIN_REQUIRED",
                    "code": "PIN_REQUIRED",
                    "message": str(e) or "Ushbu test uchun PIN-kod talab etiladi.",
                    "detail": str(e) or "Ushbu test uchun PIN-kod talab etiladi.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except TestPinLockedError as e:
            response = Response(
                {
                    "error": "PIN_LOCKED",
                    "code": "PIN_LOCKED",
                    "message": str(e),
                    "detail": str(e),
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
            response["Retry-After"] = str(e.retry_after)
            return response
        except TestInvalidPinError as e:
            return Response(
                {
                    "error": "INVALID_PIN",
                    "code": "INVALID_PIN",
                    "message": str(e) or "Kiritilgan PIN-kod noto'g'ri.",
                    "detail": str(e) or "Kiritilgan PIN-kod noto'g'ri.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except QuotaDenied as e:
            return Response(
                {
                    "error": "LIMIT_EXCEEDED",
                    "code": "LIMIT_EXCEEDED",
                    "detail": "LIMIT_EXCEEDED",
                    "message": e.message,
                    "upgrade_url": "/pricing",
                    "quota": e.remaining.get("test", e.remaining),
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        except TestAccessDeniedError as e:
            reason_code = getattr(e, "reason_code", "ACCESS_DENIED") or "ACCESS_DENIED"
            return Response(
                {
                    "error": "ACCESS_DENIED",
                    "code": "ACCESS_DENIED",
                    "reason_code": reason_code,
                    "access_reason": reason_code,
                    "message": str(e),
                    "detail": str(e),
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        except ValueError as e:
            from apps.tests.national_mock import NationalMockError

            if isinstance(e, NationalMockError):
                return Response(
                    {
                        "error": e.code,
                        "code": e.code,
                        "message": str(e),
                        "detail": str(e),
                        **e.extra,
                    },
                    status=e.status_code,
                )
            msg = str(e)
            logger.warning(
                "Start attempt failed: test=%d, user=%d, error=%s",
                test_id,
                request.user.id,
                msg,
            )
            if "PIN" in msg.upper() and ("TALAB" in msg.upper() or "SHART" in msg.upper()):
                return Response(
                    {
                        "error": "PIN_REQUIRED",
                        "code": "PIN_REQUIRED",
                        "message": msg,
                        "detail": msg,
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return Response(
                {"error": msg, "message": msg, "detail": msg},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            logger.exception(
                "Unexpected error starting attempt test=%d: %s", test_id, e
            )
            return Response(
                {
                    "error": "Testni boshlashda kutilmagan xatolik yuz berdi.",
                    "message": "Testni boshlashda kutilmagan xatolik yuz berdi.",
                    "detail": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        try:
            serializer = AttemptSerializer(attempt)
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        except Exception as e:
            logger.exception("Failed to serialize new attempt: %s", e)
            return Response(
                {"id": attempt.id, "message": "Attempt yaratildi."},
                status=status.HTTP_201_CREATED,
            )


# ---------------------------------------------------------------------------
# Attempt Status (with timer)
# ---------------------------------------------------------------------------
@extend_schema_view(
    retrieve=extend_schema(
        summary="Attempt holati",
        description=(
            "Aktiv attempt holatini olish — timer, javoblar, savollar.\n\n"
            "Student faqat o'z attemptini ko'radi.\n"
            "Vaqt tugagan bo'lsa, avtomatik timeout qilinadi."
        ),
        responses={200: AttemptDetailSerializer},
        tags=["Tests"],
    ),
)
class AttemptDetailView(generics.RetrieveAPIView):
    """GET /api/tests/attempts/{id}/ — Attempt status + timer."""

    serializer_class = AttemptDetailSerializer
    permission_classes = [IsAuthenticated, IsAttemptOwner]

    def get_queryset(self):
        return TestAttempt.objects.select_related(
            "test",
            "test__course",
            "test__rash_package",
            "test__linked_essay_topic",
            "student",
            "trial_part",
        ).prefetch_related(
            "answers",
            "answers__selected_choices",
            "answers__gap_responses",
            "answers__matching_responses",
            "section_progress",
            "section_progress__section",
        )

    def retrieve(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Attempt holatini olish + timeout tekshirish."""
        try:
            instance = self.get_object()
        except Exception as exc:
            logger.warning("Attempt retrieve get_object failed: %s", exc)
            return Response(
                {
                    "error": "Attempt topilmadi yoki ruxsat berilmagan.",
                    "detail": str(exc),
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        try:
            if instance.status == TestAttempt.Status.IN_PROGRESS:
                if instance.is_time_expired:
                    from .services import SubmitAttemptService

                    SubmitAttemptService._timeout_attempt(instance)
                    instance.refresh_from_db()
                    logger.info("Auto-timeout on attempt view: id=%d", instance.id)
            elif instance.status == TestAttempt.Status.PENDING_GRADING:
                from .services import SubmitAttemptService

                try:
                    SubmitAttemptService.finalize_pending_grading(
                        attempt_id=instance.id,
                        student=request.user,
                    )
                    instance.refresh_from_db()
                    logger.info("Auto-finalized on attempt view: id=%d", instance.id)
                except ValueError:
                    pass
        except Exception as exc:
            logger.warning(
                "Timeout/grading check error on attempt %s: %s",
                getattr(instance, "id", None),
                exc,
            )

        try:
            serializer = self.get_serializer(instance)
            return Response(serializer.data)
        except Exception as exc:
            logger.exception(
                "Failed to serialize attempt %s: %s", getattr(instance, "id", None), exc
            )
            return Response(
                {
                    "error": "Attempt ma'lumotlarini yuklashda xatolik yuz berdi.",
                    "detail": str(exc),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


# ---------------------------------------------------------------------------
# Save Answer (Auto-save)
# ---------------------------------------------------------------------------


class SaveBatchAnswerView(APIView):
    """
    POST /api/tests/save-batch/
    POST /api/tests/attempts/{attempt_id}/save-batch/

    Offline-first imtihon rejimida to'plangan javoblarni bittada saqlash (batch-sync).
    Internet uzilib qaytganda yoki offline ishlanganda frontend ushbu endpointga yuboradi.
    """

    permission_classes = [IsAuthenticated]

    def post(
        self, request: Request, attempt_id: int | None = None, *args: Any, **kwargs: Any
    ) -> Response:
        from django.db import transaction
        from django.utils import timezone

        effective_attempt_id = attempt_id or request.data.get("attempt_id")
        if not effective_attempt_id:
            return Response(
                {"error": "attempt_id ko'rsatilishi shart.", "code": "attempt_id_required", "confirmed": False},
                status=status.HTTP_400_BAD_REQUEST,
            )

        attempt = _own_attempt_or_404(request, int(effective_attempt_id))
        if attempt is None:
            return Response(
                {"error": "Attempt topilmadi yoki sizga tegishli emas.", "code": "not_found", "confirmed": False},
                status=status.HTTP_404_NOT_FOUND,
            )

        answers = request.data.get("answers", [])
        if not isinstance(answers, list):
            return Response(
                {"error": "answers massiv (list) formatida bo'lishi kerak.", "code": "invalid_payload", "confirmed": False},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Enforce server-authoritative closure / expiry BEFORE opening the batch transaction
        # so an automatic timeout finalization can never be rolled back with a batch error.
        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            return Response(
                {
                    "error": "Bu attempt allaqachon yakunlangan. Javob o'zgartirib bo'lmaydi.",
                    "code": "ATTEMPT_CLOSED",
                    "attempt_status": attempt.status,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        from apps.exam_ecosystem.i18n import eco_msg, resolve_lang
        from apps.exam_ecosystem.time_control import check_attempt_mutation_allowed

        allowed, lock_code, lock_rem = check_attempt_mutation_allowed(attempt)
        if not allowed and lock_code == "ATTEMPT_PAUSED":
            return Response(
                {
                    "error": eco_msg("ATTEMPT_PAUSED", resolve_lang(request)),
                    "detail": eco_msg("ATTEMPT_PAUSED", resolve_lang(request)),
                    "code": "ATTEMPT_PAUSED",
                    "is_paused": True,
                    "remaining_seconds": lock_rem,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_409_CONFLICT,
            )

        if attempt.is_time_expired:
            reason = attempt.expiry_reason or "timer_expired"
            SubmitAttemptService._timeout_attempt(attempt)
            attempt.refresh_from_db()
            return Response(
                {
                    "error": "Vaqt tugadi! Test avtomatik yakunlandi.",
                    "code": "DEADLINE_EXCEEDED" if reason == "scheduled_deadline_passed" else "ATTEMPT_EXPIRED",
                    "deadline_reason": reason,
                    "time_expired": True,
                    "deadline_exceeded": reason == "scheduled_deadline_passed",
                    "attempt_status": attempt.status,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_408_REQUEST_TIMEOUT,
            )

        ignore_stale = bool(request.data.get("ignore_stale", False))
        req_token = (
            request.data.get("session_token")
            or request.headers.get("X-Attempt-Session-Token")
        )
        saved_count = 0
        confirmed_items: list[dict[str, Any]] = []
        confirmed_qids: list[int] = []
        confirmed_blank_keys: list[str] = []
        confirmed_keys: list[str] = []
        skipped_stale_items: list[dict[str, Any]] = []

        try:
            with transaction.atomic():
                for item in answers:
                    if not isinstance(item, dict):
                        continue
                    q_id = item.get("question_id") or item.get("id")
                    if not q_id:
                        continue

                    choice_ids = item.get("choice_ids")
                    if choice_ids is None:
                        choice_ids = item.get("selected_choices") or []
                    if isinstance(choice_ids, (int, str)):
                        choice_ids = [int(choice_ids)]

                    text_ans = item.get("text_answer") or item.get("text") or ""
                    gap_ans = item.get("gap_answers") or item.get("gaps") or {}
                    matching_ans = item.get("matching") or item.get("matching_answers") or {}
                    written_ans = item.get("written_text") if "written_text" in item else item.get("written")

                    try:
                        saved_ans = SaveAnswerService.execute(
                            attempt_id=int(effective_attempt_id),
                            question_id=int(q_id),
                            choice_ids=choice_ids,
                            text_answer=text_ans,
                            gap_answers=gap_ans,
                            matching=matching_ans,
                            written_text=written_ans,
                            revision=item.get("revision"),
                            expected_revision=item.get("expected_revision"),
                            session_token=item.get("session_token") or req_token,
                            annotations=item.get("annotations"),
                            allow_clear=bool(item.get("allow_clear", False)),
                            time_spent_ms=item.get("time_spent_ms"),
                            answer_changes=item.get("answer_changes"),
                            student=request.user,
                        )
                    except StaleRevisionError as stale:
                        if ignore_stale:
                            skipped_stale_items.append(
                                {
                                    "question_id": int(q_id),
                                    "code": stale.code,
                                    "server_revision": stale.server_revision,
                                }
                            )
                            continue
                        raise

                    saved_count += 1
                    item_ack = SaveAnswerService.build_confirmation_payload(
                        saved_ans,
                        attempt=saved_ans.attempt if saved_ans is not None else attempt,
                        question_id=int(q_id),
                    )
                    confirmed_items.append(
                        {
                            "question_id": item_ack["question_id"],
                            "revision": item_ack["revision"],
                            "saved_choices": item_ack["saved_choices"],
                            "saved_gap_positions": item_ack["saved_gap_positions"],
                            "confirmed_blank_keys": item_ack["confirmed_blank_keys"],
                            "confirmed_matching_prompt_ids": item_ack["confirmed_matching_prompt_ids"],
                            "confirmed_keys": item_ack["confirmed_keys"],
                            "acknowledged_at": item_ack["acknowledged_at"],
                        }
                    )
                    if int(q_id) not in confirmed_qids:
                        confirmed_qids.append(int(q_id))
                    for bk in item_ack["confirmed_blank_keys"]:
                        if bk not in confirmed_blank_keys:
                            confirmed_blank_keys.append(bk)
                    for ck in item_ack["confirmed_keys"]:
                        if ck not in confirmed_keys:
                            confirmed_keys.append(ck)
        except AttemptExpiredError as expired:
            # Finalize in a fresh committed transaction after rollback.
            try:
                SubmitAttemptService._timeout_attempt(attempt)
            except Exception:
                pass
            return Response(
                {
                    "error": str(expired),
                    "code": expired.code,
                    "deadline_reason": expired.deadline_reason,
                    "time_expired": True,
                    "deadline_exceeded": expired.deadline_reason == "scheduled_deadline_passed",
                    "attempt_status": expired.attempt_status,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_408_REQUEST_TIMEOUT,
            )
        except AttemptClosedError as closed:
            return Response(
                {
                    "error": str(closed),
                    "code": closed.code,
                    "attempt_status": closed.attempt_status,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except SectionExpiredError as sec_exp:
            return Response(
                {
                    "error": str(sec_exp),
                    "code": sec_exp.code,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except (StaleRevisionError, SessionLockConflictError) as conflict:
            return Response(
                {
                    "error": str(conflict),
                    "code": conflict.code,
                    "server_revision": conflict.server_revision,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_409_CONFLICT,
            )
        except Exception as e:
            logger.warning(
                "Batch save partial failure: attempt=%s, user=%s, error=%s",
                effective_attempt_id,
                request.user.id,
                str(e),
            )
            return Response(
                {"error": str(e), "confirmed": False, "saved_count": 0},
                status=status.HTTP_400_BAD_REQUEST,
            )

        attempt.refresh_from_db()
        now_iso = timezone.now().isoformat()
        deadline = attempt.deadline

        return Response(
            {
                "success": True,
                "confirmed": True,
                "acknowledged_at": now_iso,
                "message": f"{saved_count} ta javob muvaffaqiyatli sinxronlandi.",
                "saved_count": saved_count,
                "confirmed_items": confirmed_items,
                "confirmed_question_ids": confirmed_qids,
                "confirmed_blank_keys": confirmed_blank_keys,
                "confirmed_keys": confirmed_keys,
                "skipped_stale_items": skipped_stale_items,
                "attempt_last_revision": int(attempt.last_revision or 0),
                "remaining_seconds": attempt.remaining_seconds,
                "deadline": deadline.isoformat() if deadline else None,
                "server_time": now_iso,
                "synced": True,
            },
            status=status.HTTP_200_OK,
        )

class SaveAnswerView(APIView):
    """
    POST /api/tests/attempts/{id}/save-answer/

    Javobni avtomatik saqlash — har bir javob yozilganda.
    Frontend har bir javob o'zgarishida shu endpointni chaqiradi.
    """

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    @extend_schema(
        summary="Javobni avtomatik saqlash",
        description=(
            "Single yoki multiple choice javobni saqlash.\n\n"
            "- Har bir javob o'zgarishida frontend chaqiradi\n"
            "- Eski javob bo'lsa, yangilanadi (upsert)\n"
            "- Vaqt tugagan bo'lsa, avtomatik timeout"
        ),
        request=SaveAnswerSerializer,
        responses={
            200: {
                "description": "Javob saqlandi",
                "examples": [
                    {
                        "message": "Javob saqlandi.",
                        "question_id": 15,
                        "saved_choices": [23],
                        "remaining_seconds": 1750,
                    }
                ],
            },
            400: {"description": "Validation xatoligi"},
        },
        tags=["Tests"],
    )
    def post(
        self, request: Request, attempt_id: int, *args: Any, **kwargs: Any
    ) -> Response:
        """Javobni saqlash (barcha savol turlari; kalitlar hech qachon qaytmaydi)."""
        from django.utils import timezone

        try:
            attempt = _own_attempt_or_404(request, attempt_id)
            if attempt is None:
                return Response(
                    {"error": "Attempt topilmadi.", "confirmed": False},
                    status=status.HTTP_404_NOT_FOUND,
                )
            serializer = SaveAnswerSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)

            from apps.exam_ecosystem.i18n import eco_msg, resolve_lang
            from apps.exam_ecosystem.time_control import check_attempt_mutation_allowed

            allowed, lock_code, lock_rem = check_attempt_mutation_allowed(attempt)
            if not allowed and lock_code in ("ATTEMPT_PAUSED", "ATTEMPT_EXPIRED"):
                return Response(
                    {
                        "error": eco_msg(lock_code, resolve_lang(request)),
                        "detail": eco_msg(lock_code, resolve_lang(request)),
                        "code": lock_code,
                        "is_paused": lock_code == "ATTEMPT_PAUSED",
                        "time_expired": lock_code == "ATTEMPT_EXPIRED",
                        "remaining_seconds": lock_rem,
                        "confirmed": False,
                        "server_time": timezone.now().isoformat(),
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            session_token = (
                serializer.validated_data.get("session_token")
                or request.headers.get("X-Attempt-Session-Token")
            )
            answer = SaveAnswerService.execute(
                attempt_id=attempt_id,
                question_id=serializer.validated_data["question_id"],
                choice_ids=serializer.validated_data.get("choice_ids") or [],
                text_answer=serializer.validated_data.get("text_answer", ""),
                gap_answers=serializer.validated_data.get("gap_answers") or {},
                matching=serializer.validated_data.get("matching") or {},
                written_text=serializer.validated_data.get("written_text"),
                revision=serializer.validated_data.get("revision"),
                session_token=session_token,
                annotations=serializer.validated_data.get("annotations"),
                time_spent_ms=request.data.get("time_spent_ms"),
                answer_changes=request.data.get("answer_changes"),
                student=request.user,
            )
            ack = SaveAnswerService.build_confirmation_payload(
                answer,
                attempt=answer.attempt if answer is not None else attempt,
                question_id=serializer.validated_data["question_id"],
            )
            return Response(
                {
                    "message": "Javob saqlandi.",
                    **ack,
                },
                status=status.HTTP_200_OK,
            )
        except AttemptExpiredError as expired:
            return Response(
                {
                    "error": str(expired),
                    "code": expired.code,
                    "deadline_reason": expired.deadline_reason,
                    "time_expired": True,
                    "deadline_exceeded": expired.deadline_reason == "scheduled_deadline_passed",
                    "attempt_status": expired.attempt_status,
                    "confirmed": False,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_408_REQUEST_TIMEOUT,
            )
        except AttemptClosedError as closed:
            return Response(
                {
                    "error": str(closed),
                    "code": closed.code,
                    "attempt_status": closed.attempt_status,
                    "confirmed": False,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except SectionExpiredError as sec_exp:
            return Response(
                {
                    "error": str(sec_exp),
                    "code": sec_exp.code,
                    "confirmed": False,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except (StaleRevisionError, SessionLockConflictError) as conflict:
            return Response(
                {
                    "error": str(conflict),
                    "code": conflict.code,
                    "server_revision": conflict.server_revision,
                    "confirmed": False,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_409_CONFLICT,
            )
        except ValueError as e:
            logger.warning(
                "Save answer failed: attempt=%d, user=%d, error=%s",
                attempt_id,
                request.user.id,
                str(e),
            )
            return Response(
                {"error": str(e), "confirmed": False},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as exc:
            logger.exception(
                "Save answer unexpected error attempt=%d: %s", attempt_id, exc
            )
            return Response(
                {"error": "Javobni saqlashda xatolik yuz berdi.", "detail": str(exc), "confirmed": False},
                status=status.HTTP_400_BAD_REQUEST,
            )


class CheckPracticeAnswerView(APIView):
    """POST /api/tests/attempts/{attempt_id}/check-answer/

    Instant Practice Feedback for untimed topic_practice / topic_drill attempts ONLY.
    Strictly returns 403 Forbidden (zero answer/explanation leak) on timed Milliy Sertifikat,
    CEFR/IELTS, strict-mode, or Live PIN exam attempts.
    """

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    def post(self, request: Request, attempt_id: int, *args: Any, **kwargs: Any) -> Response:
        from datetime import timedelta
        from django.utils import timezone

        from apps.exam_ecosystem.grading_ast import canonicalize_uzbek_text
        from apps.exam_ecosystem.mastery import update_single_question_mastery
        from .models import ErrorNotebookEntry
        from .services import is_instant_practice_eligible

        attempt = _own_attempt_or_404(request, attempt_id)
        if attempt is None:
            return Response(
                {"error": "Attempt topilmadi.", "code": "NOT_FOUND"},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not is_instant_practice_eligible(attempt):
            return Response(
                {
                    "code": "INSTANT_CHECK_FORBIDDEN",
                    "detail": "Darhol tekshirish faqat mavzuli mashq rejimida ruxsat etiladi.",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            return Response(
                {
                    "code": "ATTEMPT_CLOSED",
                    "detail": "Bu urinish allaqachon yakunlangan.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = SaveAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        qid = int(serializer.validated_data["question_id"])
        choice_ids = list(serializer.validated_data.get("choice_ids") or [])
        text_answer = str(serializer.validated_data.get("text_answer") or "")
        matching_in = serializer.validated_data.get("matching") or {}
        gap_answers = serializer.validated_data.get("gap_answers") or {}

        try:
            answer = SaveAnswerService.execute(
                attempt_id=attempt_id,
                question_id=qid,
                choice_ids=choice_ids,
                text_answer=text_answer,
                gap_answers=gap_answers,
                matching=matching_in,
                student=request.user,
            )
        except ValueError as exc:
            return Response({"code": "INVALID_QUESTION", "detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        question = (
            Question.objects.select_related("test", "section")
            .prefetch_related("choices", "matching_prompts__correct_pair")
            .filter(pk=qid)
            .first()
        )
        if question is None:
            return Response({"code": "NOT_FOUND", "detail": "Savol topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        correct_choice_ids = [c.id for c in question.choices.all() if c.is_correct]
        qtype = (question.question_type or "").lower()
        is_correct = False

        if qtype in ("single", "multiple_choice", "multiple", "true_false_not_given"):
            is_correct = bool(correct_choice_ids) and set(choice_ids) == set(correct_choice_ids)
        elif qtype in ("short_answer", "text", "gap_fill", "inline_gap_fill"):
            cfg = question.config if isinstance(question.config, dict) else {}
            accepted = cfg.get("accepted_answers")
            if not isinstance(accepted, list) or not accepted:
                accepted = [x.strip() for x in (question.correct_text or "").split(";") if x.strip()]
            student_norm = canonicalize_uzbek_text(text_answer)
            is_correct = bool(student_norm) and any(
                canonicalize_uzbek_text(acc) == student_norm for acc in accepted if acc
            )
        elif qtype in ("matching", "matching_matrix"):
            expected_pairs = {
                str(p.id): (p.correct_pair.correct_option_id if hasattr(p, "correct_pair") else None)
                for p in question.matching_prompts.all()
            }
            if expected_pairs:
                is_correct = all(
                    str(matching_in.get(pk_s) or "") == str(opt_id or "")
                    for pk_s, opt_id in expected_pairs.items()
                    if opt_id is not None
                )

        if answer is not None:
            answer.is_correct = is_correct
            answer.save(update_fields=["is_correct"])

        # Log wrong answers directly into Error Notebook (Xatolar daftari)
        if not is_correct:
            now = timezone.now()
            entry, created = ErrorNotebookEntry.objects.get_or_create(
                user=request.user,
                question=question,
                defaults={
                    "source_test": question.test,
                    "last_attempt": attempt,
                    "wrong_count": 1,
                    "mastery_stage": 0,
                    "next_review_at": now + timedelta(days=1),
                    "is_mastered": False,
                },
            )
            if not created:
                entry.wrong_count = int(entry.wrong_count or 0) + 1
                entry.mastery_stage = 0
                entry.is_mastered = False
                entry.last_attempt = attempt
                entry.next_review_at = now + timedelta(days=1)
                entry.save(
                    update_fields=[
                        "wrong_count",
                        "mastery_stage",
                        "is_mastered",
                        "last_attempt",
                        "next_review_at",
                        "updated_at",
                    ]
                )

        topic_mastery = update_single_question_mastery(request.user, question, is_correct)

        return Response(
            {
                "question_id": question.pk,
                "is_correct": is_correct,
                "correct_choice_ids": correct_choice_ids,
                "correct_text": question.correct_text or "",
                "explanation": (question.explanation or "").strip(),
                "topic_mastery": topic_mastery,
            },
            status=status.HTTP_200_OK,
        )


# ---------------------------------------------------------------------------
# Submit Attempt (Finish)
# ---------------------------------------------------------------------------
class SubmitAttemptView(APIView):
    """
    POST /api/tests/attempts/{id}/submit/

    Testni yakunlash — barcha javoblarni tekshirish, ball hisoblash,
    Result yaratish, PDF sertifikat va Telegram xabar async yuborish.
    """

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    @extend_schema(
        summary="Testni yakunlash",
        description=(
            "Testni yakunlash va natijani hisoblash.\n\n"
            "**Steps:**\n"
            "1. Barcha javoblar grading qilinadi\n"
            "2. Ball hisoblanadi (single/multiple choice)\n"
            "3. Result modeliga saqlanadi\n"
            "4. Agar o'tgan bo'lsa → PDF sertifikat generatsiya\n"
            "5. Telegram xabar yuboriladi (async Celery task)"
        ),
        request=None,
        responses={
            200: {
                "description": "Test yakunlandi",
                "examples": [
                    {
                        "message": "Test muvaffaqiyatli yakunlandi!",
                        "result": {
                            "attempt_id": 1,
                            "total_questions": 10,
                            "correct_answers": 8,
                            "wrong_answers": 2,
                            "unanswered": 0,
                            "score": "8.00",
                            "max_score": "10.00",
                            "percentage": "80.00",
                            "is_passed": True,
                            "time_taken_seconds": 1200,
                        },
                    }
                ],
            },
            400: {"description": "Business rule xatoligi"},
        },
        tags=["Tests"],
    )
    def post(
        self, request: Request, attempt_id: int, *args: Any, **kwargs: Any
    ) -> Response:
        """Testni yakunlash."""
        if _own_attempt_or_404(request, attempt_id) is None:
            return Response(
                {"error": "Attempt topilmadi."},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            idem_key = (
                request.headers.get("Idempotency-Key")
                or (request.data.get("idempotency_key") if isinstance(request.data, dict) else None)
            )
            session_token = (
                (request.data.get("session_token") if isinstance(request.data, dict) else None)
                or request.headers.get("X-Attempt-Session-Token")
            )
            result = SubmitAttemptService.execute(
                attempt_id=attempt_id,
                student=request.user,
                idempotency_key=idem_key,
                session_token=session_token,
            )
        except SessionLockConflictError as conflict:
            return Response(
                {
                    "error": str(conflict),
                    "code": conflict.code,
                    "server_revision": conflict.server_revision,
                },
                status=status.HTTP_409_CONFLICT,
            )
        except AttemptClosedError as closed:
            return Response(
                {
                    "error": str(closed),
                    "code": closed.code,
                    "attempt_status": closed.attempt_status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValueError as e:
            logger.warning(
                "Submit failed: attempt=%d, user=%d, error=%s",
                attempt_id,
                request.user.id,
                str(e),
            )
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        streak_result = award_attempt_completion_xp(request.user, attempt_id, result)

        from apps.results.models import Result as ResultRow

        result_id = ResultRow.objects.filter(attempt_id=attempt_id).values_list("id", flat=True).first()
        return Response(
            {
                "message": "Test muvaffaqiyatli yakunlandi!",
                "result": {
                    "result_id": result_id,
                    "attempt_id": result.attempt_id,
                    "total_questions": result.total_questions,
                    "correct_answers": result.correct_answers,
                    "wrong_answers": result.wrong_answers,
                    "unanswered": result.unanswered,
                    "score": str(result.score),
                    "max_score": str(result.max_score),
                    "percentage": str(result.percentage),
                    "is_passed": result.is_passed,
                    "time_taken_seconds": result.time_taken_seconds,
                    "grading_status": result.grading_status,
                    "certificate_status": result.certificate_status,
                    "objective_score": str(result.objective_score),
                    "writing_score": str(result.writing_score),
                    "pending_written_count": result.pending_written_count,
                    "rasch_score": str(getattr(result, "rasch_score", "0.00")),
                    "max_rasch_score": str(getattr(result, "max_rasch_score", "0.00")),
                    "rasch_grade": getattr(result, "rasch_grade_label", "") or getattr(result, "rasch_grade", ""),
                    "rasch_mode": getattr(result, "rasch_mode", ""),
                    "rasch_explanation": getattr(result, "rasch_explanation", ""),
                    "streak_info": streak_result,
                },
            },
            status=status.HTTP_200_OK,
        )


class SessionTakeoverView(APIView):
    """POST /api/tests/attempts/{id}/session-takeover/ — transfer session lease."""

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    def post(self, request: Request, attempt_id: int, *args: Any, **kwargs: Any) -> Response:
        if _own_attempt_or_404(request, attempt_id) is None:
            return Response(
                {"error": "Attempt topilmadi."},
                status=status.HTTP_404_NOT_FOUND,
            )
        channel = request.data.get("channel", "") if isinstance(request.data, dict) else ""
        try:
            payload = TakeoverSessionService.execute(
                attempt_id=attempt_id,
                student=request.user,
                channel=str(channel or ""),
            )
            return Response(payload, status=status.HTTP_200_OK)
        except AttemptExpiredError as expired:
            return Response(
                {
                    "error": str(expired),
                    "code": expired.code,
                    "deadline_reason": expired.deadline_reason,
                    "time_expired": True,
                    "attempt_status": expired.attempt_status,
                },
                status=status.HTTP_408_REQUEST_TIMEOUT,
            )
        except AttemptClosedError as closed:
            return Response(
                {
                    "error": str(closed),
                    "code": closed.code,
                    "attempt_status": closed.attempt_status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class AttemptHeartbeatView(APIView):
    """POST /api/tests/attempts/{id}/heartbeat/ — server clock sync & lease validation."""

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    def post(self, request: Request, attempt_id: int, *args: Any, **kwargs: Any) -> Response:
        if _own_attempt_or_404(request, attempt_id) is None:
            return Response(
                {"error": "Attempt topilmadi."},
                status=status.HTTP_404_NOT_FOUND,
            )
        session_token = (
            (request.data.get("session_token") if isinstance(request.data, dict) else None)
            or request.headers.get("X-Attempt-Session-Token")
        )
        channel = request.data.get("channel", "") if isinstance(request.data, dict) else ""
        try:
            payload = AttemptHeartbeatService.execute(
                attempt_id=attempt_id,
                student=request.user,
                session_token=session_token,
                channel=str(channel or ""),
            )
            return Response(payload, status=status.HTTP_200_OK)
        except SessionLockConflictError as conflict:
            return Response(
                {
                    "error": str(conflict),
                    "code": conflict.code,
                    "session_valid": False,
                    "server_revision": conflict.server_revision,
                },
                status=status.HTTP_409_CONFLICT,
            )
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class ListeningScheduleView(APIView):
    """GET/POST /api/tests/attempts/{id}/listening/{part_id}/play/ — server playback schedule."""

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    def get(self, request: Request, attempt_id: int, part_id: int, *args: Any, **kwargs: Any) -> Response:
        if _own_attempt_or_404(request, attempt_id) is None:
            return Response({"error": "Attempt topilmadi."}, status=status.HTTP_404_NOT_FOUND)
        from .listening_service import get_or_update_listening_schedule

        try:
            data = get_or_update_listening_schedule(
                attempt_id=attempt_id,
                student=request.user,
                part_id=part_id,
                start_play=False,
            )
            return Response(data, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    def post(self, request: Request, attempt_id: int, part_id: int, *args: Any, **kwargs: Any) -> Response:
        if _own_attempt_or_404(request, attempt_id) is None:
            return Response({"error": "Attempt topilmadi."}, status=status.HTTP_404_NOT_FOUND)
        from .listening_service import get_or_update_listening_schedule

        dur = request.data.get("duration_seconds") if isinstance(request.data, dict) else None
        try:
            dur_val = float(dur) if dur is not None else None
        except (TypeError, ValueError):
            dur_val = None
        try:
            data = get_or_update_listening_schedule(
                attempt_id=attempt_id,
                student=request.user,
                part_id=part_id,
                start_play=True,
                duration_seconds=dur_val,
            )
            return Response(data, status=status.HTTP_200_OK)
        except ValueError as exc:
            return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class ListeningAudioStreamView(APIView):
    """GET /api/tests/attempts/{id}/listening/{part_id}/audio/ — Range-safe audio without counting plays."""

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    def get(self, request: Request, attempt_id: int, part_id: int, *args: Any, **kwargs: Any):
        from django.http import Http404
        from apps.core.private_files import stream_range_file_response

        attempt = _own_attempt_or_404(request, attempt_id)
        if attempt is None:
            raise Http404
        part = ExamPart.objects.filter(pk=part_id, section__test_id=attempt.test_id).first()
        if part is None or not part.audio:
            raise Http404
        # The authenticated client downloads the whole file before the first
        # counted play. Serve it only while the attempt is running and the
        # server-side play allowance is not used up, so a reload or a direct
        # request cannot re-obtain the recording after the limit or the exam.
        from .listening_service import _schedule_key, effective_play_limit

        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            return Response({"error": "Audio is available only during the attempt."}, status=status.HTTP_403_FORBIDDEN)
        limit = effective_play_limit(attempt, part)
        used = int(((attempt.media_state or {}).get(_schedule_key(part.pk)) or {}).get("plays_used") or 0)
        if limit > 0 and used >= limit:
            return Response({"error": "Audio eshitish limiti tugadi."}, status=status.HTTP_403_FORBIDDEN)
        return stream_range_file_response(
            request,
            part.audio,
            download_name=f"listening-part-{part.number}.wav",
        )


class AttemptSpeakingUploadView(APIView):
    """
    POST /api/tests/attempts/{attempt_id}/questions/{question_id}/speaking/

    Record & attach a Speaking response directly inside an active Full Mock / English exam
    using bounded WAV/WebM/OGG duration verification and duplicate-hash protection.
    """

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    def post(self, request: Request, attempt_id: int, question_id: int, *args: Any, **kwargs: Any) -> Response:
        from django.db import transaction
        from apps.speaking.audio_verify import InvalidSpeakingAudio, inspect_uploaded_audio
        from apps.speaking.models import SpeakingSubmission, SpeakingTopic

        audio_file = request.FILES.get("audio")
        if not audio_file:
            return Response(
                {"ok": False, "code": "SPEAKING_AUDIO_EMPTY", "error": "Ovoz yozuvi (audio) yuklanmadi."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        expected_raw = request.data.get("expected_seconds")
        expected_seconds = int(expected_raw) if str(expected_raw or "").isdigit() else None
        duration_raw = request.data.get("duration_seconds", "60")
        duration = max(5, min(900, int(duration_raw) if str(duration_raw or "").isdigit() else 60))

        try:
            audio_meta = inspect_uploaded_audio(
                audio_file,
                expected_seconds=expected_seconds,
            )
        except InvalidSpeakingAudio as exc:
            return Response(
                {"ok": False, "code": exc.code, "error": exc.message},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            attempt = (
                TestAttempt.objects.select_related("test")
                .select_for_update()
                .filter(id=attempt_id, student=request.user)
                .first()
            )
            if not attempt:
                return Response({"ok": False, "error": "Attempt topilmadi."}, status=status.HTTP_404_NOT_FOUND)
            if attempt.status != TestAttempt.Status.IN_PROGRESS:
                return Response(
                    {"ok": False, "code": "ATTEMPT_CLOSED", "error": "Urinish allaqachon yakunlangan."},
                    status=status.HTTP_409_CONFLICT,
                )

            question = attempt.test.questions.filter(pk=question_id).first()
            if not question or question.question_type != Question.QuestionType.SPEAKING_PROMPT:
                return Response(
                    {"ok": False, "error": "Speaking savoli topilmadi."},
                    status=status.HTTP_404_NOT_FOUND,
                )

            state = dict(attempt.media_state or {})
            spk_map = dict(state.get("speaking_submissions") or {})
            existing_entry = spk_map.get(str(question.id))
            if (
                isinstance(existing_entry, dict)
                and existing_entry.get("audio_hash")
                and existing_entry.get("audio_hash") == audio_meta.get("audio_hash")
            ):
                existing_sub = SpeakingSubmission.objects.filter(pk=existing_entry.get("submission_id")).first()
                if existing_sub:
                    return Response(
                        {
                            "ok": True,
                            "duplicate": True,
                            "submission_id": existing_sub.id,
                            "status": existing_sub.status,
                            "decoded_duration_ms": existing_sub.decoded_duration_ms,
                            "audio_hash": existing_sub.audio_hash,
                        },
                        status=status.HTTP_200_OK,
                    )

            is_ml = attempt.test.exam_type == Test.ExamType.CEFR_MULTILEVEL
            topic_part = SpeakingTopic.PartChoice.MULTILEVEL if is_ml else SpeakingTopic.PartChoice.PART2
            topic, _ = SpeakingTopic.objects.get_or_create(
                title=(question.text or f"Mock Speaking Q{question.id}")[:250],
                part=topic_part,
                defaults={"prompt": question.text or "Respond clearly to the speaking prompt."},
            )
            sub = SpeakingSubmission.objects.create(
                user=request.user,
                topic=topic,
                audio_file=audio_file,
                duration_seconds=audio_meta.get("decoded_seconds") or duration,
                decoded_duration_ms=audio_meta.get("decoded_duration_ms"),
                audio_hash=audio_meta.get("audio_hash", ""),
                is_verified_audio=bool(audio_meta.get("is_verified_audio")),
                track=SpeakingSubmission.Track.CEFR_MULTILEVEL if is_ml else SpeakingSubmission.Track.IELTS,
                rubric_version="uzbmb_multilevel_speaking_2026_v2" if is_ml else "ielts_speaking_v1",
                teacher_review_requested=True,
                status=SpeakingSubmission.Status.PENDING_TEACHER,
            )

            spk_map[str(question.id)] = {
                "submission_id": sub.id,
                "audio_hash": sub.audio_hash,
                "decoded_duration_ms": sub.decoded_duration_ms,
                "status": sub.status,
            }
            state["speaking_submissions"] = spk_map
            attempt.media_state = state
            attempt.save(update_fields=["media_state"])

            StudentAnswer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={"text_answer": f"speaking_submission:{sub.id}"},
            )

        return Response(
            {
                "ok": True,
                "duplicate": False,
                "submission_id": sub.id,
                "status": sub.status,
                "decoded_duration_ms": sub.decoded_duration_ms,
                "is_verified_audio": sub.is_verified_audio,
                "audio_hash": sub.audio_hash,
            },
            status=status.HTTP_201_CREATED,
        )


# ---------------------------------------------------------------------------
# Finalize Attempt (PENDING_GRADING → COMPLETED once writing is graded)
# ---------------------------------------------------------------------------
class FinalizeAttemptView(APIView):
    """
    POST /api/tests/attempts/{id}/finalize/

    Yozma baho tayyor bo'lgach kutilayotgan attemptni yakunlash.
    Idempotent: tayyor bo'lmasa 202 + pending qaytaradi.
    """

    permission_classes = [IsAuthenticated, IsAttemptOwner]

    @extend_schema(
        summary="Kutilayotgan natijani yakunlash",
        description=(
            "PENDING_GRADING holatdagi attemptni yakunlash.\n\n"
            "- Yozma ish baholangan bo'lsa → COMPLETED + yangilangan Result\n"
            "- Hali tayyor emas bo'lsa → 202 + pending holat\n"
            "- Boshqa holatlar → 400 (noto'g'ri o'tish)"
        ),
        request=None,
        responses={
            200: {"description": "Yakunlandi"},
            202: {"description": "Hali kutilmoqda"},
        },
        tags=["Tests"],
    )
    def post(
        self, request: Request, attempt_id: int, *args: Any, **kwargs: Any
    ) -> Response:
        """Kutilayotgan baholashni yakunlash."""
        if _own_attempt_or_404(request, attempt_id) is None:
            return Response(
                {"error": "Attempt topilmadi."},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            result = SubmitAttemptService.finalize_pending_grading(
                attempt_id=attempt_id,
                student=request.user,
            )
        except ValueError as e:
            message = str(e)
            if "kutilmoqda" in message:
                return Response(
                    {"status": "pending", "detail": message},
                    status=status.HTTP_202_ACCEPTED,
                )
            logger.warning(
                "Finalize failed: attempt=%d, user=%d, error=%s",
                attempt_id,
                request.user.id,
                message,
            )
            return Response(
                {"error": message},
                status=status.HTTP_400_BAD_REQUEST,
            )

        streak_result = award_attempt_completion_xp(request.user, attempt_id, result)
        return Response(
            {
                "message": "Natija yakunlandi!",
                "result": {
                    "attempt_id": result.attempt_id,
                    "total_questions": result.total_questions,
                    "correct_answers": result.correct_answers,
                    "wrong_answers": result.wrong_answers,
                    "unanswered": result.unanswered,
                    "score": str(result.score),
                    "max_score": str(result.max_score),
                    "percentage": str(result.percentage),
                    "is_passed": result.is_passed,
                    "time_taken_seconds": result.time_taken_seconds,
                    "grading_status": result.grading_status,
                    "certificate_status": result.certificate_status,
                    "objective_score": str(result.objective_score),
                    "writing_score": str(result.writing_score),
                    "pending_written_count": result.pending_written_count,
                    "streak_info": streak_result,
                },
            },
            status=status.HTTP_200_OK,
        )


# ===========================================================================
# 24/7 AI Tutor & Mistake Diagnostics Views
# ===========================================================================


class ResultDiagnosticsView(APIView):
    """
    POST /api/tests/results/<int:result_id>/diagnostics/
    GET  /api/tests/results/<int:result_id>/diagnostics/

    Test natijasi bo'yicha zaif mavzular tahlili va shaxsiy tavsiyalar.
    """

    permission_classes = [IsAuthenticated]

    def get_or_post(self, request: Request, result_id: int) -> Response:
        from apps.results.models import Result
        from apps.tests.ai_tutor import get_result_diagnostics

        result = Result.objects.filter(id=result_id).first()
        if not result:
            return Response(
                {"error": "Natija topilmadi."}, status=status.HTTP_404_NOT_FOUND
            )

        if not (
            result.student_id == request.user.id
            or is_platform_admin(request.user)
            or (
                getattr(request.user, "role", None) == "teacher"
                and result.course.teacher_id == request.user.id
            )
        ):
            return Response(
                {"error": "Ruxsat etilmagan."}, status=status.HTTP_403_FORBIDDEN
            )

        data = get_result_diagnostics(result_id)
        return Response(data, status=status.HTTP_200_OK)

    def get(self, request: Request, result_id: int) -> Response:
        return self.get_or_post(request, result_id)

    def post(self, request: Request, result_id: int) -> Response:
        return self.get_or_post(request, result_id)


def _can_review_answers(user, result) -> bool:
    """Owner, the course's teacher or an admin — and only when answers are released."""
    is_owner = result.student_id == user.id
    is_staff = is_platform_admin(user) or (
        getattr(user, "role", None) == "teacher" and result.course.teacher_id == user.id
    )
    if not (is_owner or is_staff):
        return False
    return bool(result.test.show_results_immediately) or is_staff


def _given_and_correct(question, attempt) -> tuple[str, str]:
    """Plain-text student answer and correct answer for one question."""
    answer = attempt.answers.filter(question=question).first()
    given = ""
    if answer:
        given = ", ".join(answer.selected_choices.values_list("text", flat=True)) or (answer.text_answer or "")
    from apps.tests.explanation_drafts import correct_texts

    keys = correct_texts(question)
    return given.strip(), (", ".join(keys[:1]) if question.choices.count() == 0 else ", ".join(keys)).strip()


class ResultQuestionExplainView(APIView):
    """
    POST /api/tests/results/<result_id>/questions/<question_id>/explain/

    On-demand AI explanation for one question of a finished attempt. Paid tiers
    only, counted in the AI quota, capped per day and cached per question and
    answer. The answer and explanation are returned only to people who may
    already see them on the result page.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, result_id: int, question_id: int) -> Response:
        from apps.results.models import Result
        from apps.tests import question_review

        result = (
            Result.objects.filter(id=result_id)
            .select_related("test", "course", "attempt")
            .first()
        )
        if not result or not _can_review_answers(request.user, result):
            return Response({"error": "Ruxsat etilmagan.", "code": "forbidden"}, status=status.HTTP_403_FORBIDDEN)

        question = (
            result.test.questions.filter(id=question_id)
            .select_related("test", "section", "group", "group__passage", "reading_passage")
            .first()
        )
        if not question:
            return Response({"error": "Savol topilmadi.", "code": "not_found"}, status=status.HTTP_404_NOT_FOUND)

        lang = str(request.data.get("lang") or "uz")[:2]
        given, correct = _given_and_correct(question, result.attempt)
        try:
            data = question_review.ai_explain(
                user=request.user, question=question, given=given, correct=correct, lang=lang
            )
        except question_review.ExplainError as exc:
            return Response({"code": exc.code, **exc.extra}, status=exc.status)
        return Response(data, status=status.HTTP_200_OK)




class SocraticTutorExplainView(APIView):
    """
    POST /api/tests/socratic-tutor/

    O'quvchi xato qilgan savoli ostidagi [🧠 Nega xato qildim?] tugmasini bosganda
    DeepSeek V3 Sokratik AI tyutori orqali xatoni tushuntirish va to'g'ri xulosaga yo'naltirish.
    Kesh: 7 kunga Redis'da saqlanadi.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        from apps.payments.ai_quota import check_and_consume_ai_quota
        from apps.results.models import Result
        from apps.tests.ai_tutor import generate_socratic_explanation
        from apps.tests.models import Question

        question_id = request.data.get("question_id")
        if not question_id:
            return Response(
                {"error": "question_id ko'rsatilishi shart.", "code": "question_required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        question = (
            Question.objects.filter(id=int(question_id))
            .select_related("test", "section")
            .prefetch_related("choices")
            .first()
        )
        if not question:
            return Response(
                {"error": "Savol topilmadi.", "code": "not_found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        # Security: Never allow Socratic AI Tutor while the student has an active IN_PROGRESS attempt on this test
        if (
            not is_platform_admin(request.user)
            and getattr(request.user, "role", "") != "teacher"
            and TestAttempt.objects.filter(
                test_id=question.test_id,
                student=request.user,
                status=TestAttempt.Status.IN_PROGRESS,
            ).exists()
        ):
            return Response(
                {
                    "error": "Faol test urinishi vaqtida javob kaliti va AI tahlildan foydalanish taqiqlanadi.",
                    "code": "active_attempt_forbidden",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        # The tutor prompt embeds the correct answer, so the caller must already
        # be allowed to see this question's key. Without this any signed-in
        # student could enumerate question ids and read the whole answer bank.
        if not is_platform_admin(request.user):
            released = (
                Result.objects.filter(test__questions__id=question.id)
                .filter(Q(attempt__student=request.user) | Q(course__teacher=request.user))
                .select_related("test", "course")
                .first()
            )
            if released is None or not _can_review_answers(request.user, released):
                return Response(
                    {"error": "Ruxsat etilmagan.", "code": "forbidden"},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Quota check
        allowed, quota_err = check_and_consume_ai_quota(request.user)
        if not allowed:
            return Response(
                {
                    "error": quota_err or "Kunlik AI repetitor limitingiz tugadi.",
                    "code": "quota_exceeded",
                    "redirect_url": "/pricing/",
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        user_answer = str(request.data.get("user_answer", "")).strip()
        selected_choice_id = request.data.get("selected_choice_id")

        if selected_choice_id and not user_answer:
            ch = question.choices.filter(id=int(selected_choice_id)).first()
            if ch:
                user_answer = ch.text

        if not user_answer:
            result_id = request.data.get("result_id")
            if result_id:
                res = (
                    Result.objects.filter(id=int(result_id))
                    .select_related("attempt", "course")
                    .first()
                )
                if res and not _can_review_answers(request.user, res):
                    return Response(
                        {"error": "Ruxsat etilmagan.", "code": "forbidden"},
                        status=status.HTTP_403_FORBIDDEN,
                    )
                if res and res.attempt:
                    from apps.tests.models import StudentAnswer
                    sa = StudentAnswer.objects.filter(attempt=res.attempt, question=question).first()
                    if sa:
                        sel = sa.selected_choices.first()
                        if sel:
                            user_answer = sel.text
                        elif sa.text_answer:
                            user_answer = sa.text_answer

        correct_choice = question.choices.filter(is_correct=True).first()
        correct_text = correct_choice.text if correct_choice else (question.explanation or "To'g'ri mezon")
        subject = getattr(question.test, "subject", "uzbek") if getattr(question, "test", None) else "uzbek"

        data = generate_socratic_explanation(
            question_text=question.text,
            correct_answer=correct_text,
            user_answer=user_answer or "Noma'lum javob",
            subject=subject,
            question_id=question.id,
        )

        return Response(
            {
                "success": True,
                "question_id": question.id,
                "subject": subject,
                "explanation": data["explanation"],
                "cached": data.get("cached", False),
            },
            status=status.HTTP_200_OK,
        )

class QuestionExplainMistakeView(APIView):
    """
    POST /api/tests/questions/<int:question_id>/explain-mistake/

    Legacy tutor explanation. It returns the correct answer, so it is only
    available for a finished attempt of the caller (or their course's teacher /
    an admin) whose test releases answers — never while an attempt is running.
    Body: {"selected_choice_id": 12, "attempt_id": 34}
    """

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, question_id: int) -> Response:
        from apps.payments.ai_quota import check_and_consume_ai_quota
        from apps.results.models import Result
        from apps.tests.ai_tutor import explain_question_mistake

        try:
            attempt_id = int(request.data.get("attempt_id"))
        except (ValueError, TypeError):
            return Response({"error": "attempt_id kerak.", "code": "attempt_required"}, status=status.HTTP_400_BAD_REQUEST)

        result = (
            Result.objects.filter(attempt_id=attempt_id, test__questions__id=question_id)
            .select_related("test", "course")
            .first()
        )
        if not result or not _can_review_answers(request.user, result):
            return Response({"error": "Ruxsat etilmagan.", "code": "forbidden"}, status=status.HTTP_403_FORBIDDEN)

        allowed, quota_err = check_and_consume_ai_quota(request.user)
        if not allowed:
            return Response(
                {
                    "error": quota_err,
                    "code": "quota_exceeded",
                    "redirect_url": "/pricing/",
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        selected_choice_id = request.data.get("selected_choice_id")
        if selected_choice_id is not None:
            try:
                selected_choice_id = int(selected_choice_id)
            except (ValueError, TypeError):
                selected_choice_id = None

        data = explain_question_mistake(
            question_id=question_id,
            selected_choice_id=selected_choice_id,
            attempt_id=attempt_id,
        )
        return Response(data, status=status.HTTP_200_OK)


# ===========================================================================
# Fast Key-Based Mock Test Views
# ===========================================================================


class QuickMockCreateView(APIView):
    """
    POST /api/tests/mock/create/

    Ustoz uchun bir qatorli kalitlar bilan tezkor Mock sessiya yaratish.
    Body:
    {
        "keys": "1a2b3c4d...40b",
        "title": "Milliy Sertifikat Mock #1",
        "time_limit_minutes": 120,
        "custom_code": "#MOCK-401"
    }
    """

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        user = request.user
        role = getattr(user, "role", None)
        if not (role in ("teacher", "admin") or is_platform_admin(user)):
            return Response(
                {
                    "error": "Faqat o'qituvchilar va administratorlar mock sessiya yarata oladi."
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        keys_str = request.data.get("keys", "")
        title = request.data.get("title", "")
        # Accept both shapes: legacy `time_limit` (web wizard) and `time_limit_minutes` (API clients).
        time_limit = request.data.get("time_limit_minutes", request.data.get("time_limit", 120))
        custom_code = request.data.get("custom_code")
        is_strict_mode = bool(request.data.get("is_strict_mode", False))
        # All 5 subjects are accepted (uzbek, chemistry, biology, law, english); create_quick_mock
        # normalizes aliases and rejects unknown values with a 400.
        subject = str(request.data.get("subject", "uzbek") or "uzbek").strip().lower()
        raw_rash = request.data.get("enable_rash", False)
        enable_rash = raw_rash is True or str(raw_rash).strip().lower() in ("1", "true", "yes", "on")

        try:
            time_limit = int(time_limit)
        except (ValueError, TypeError):
            time_limit = 120

        from apps.tests.mock_service import create_quick_mock

        try:
            res = create_quick_mock(
                teacher=user,
                key_string=keys_str,
                title=title,
                time_limit_minutes=time_limit,
                custom_code=custom_code,
                is_strict_mode=is_strict_mode,
                subject=subject,
                enable_rash=enable_rash,
            )
            return Response(res, status=status.HTTP_201_CREATED)
        except ValueError as err:
            return Response({"error": str(err)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.exception("Quick mock creation failed: %s", exc)
            return Response(
                {"error": "Mock test yaratishda xatolik yuz berdi."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class QuickMockJoinView(APIView):
    """
    POST /api/tests/mock/join/

    O'quvchi #MOCK-XXX kodi orqali testga ulanadi va testni boshlaydi.
    Body: {"code": "#MOCK-401", "auto_start": true}
    """

    permission_classes = [IsAuthenticated]
    throttle_scope = "test-join"

    def post(self, request: Request) -> Response:
        code = request.data.get("code") or request.data.get("mock_code") or ""
        auto_start = bool(request.data.get("auto_start", True))

        if not code or not str(code).strip():
            return Response(
                {"error": "Mock kodi kiritilmadi."}, status=status.HTTP_400_BAD_REQUEST
            )

        code_clean = str(code).strip()
        from apps.tests.mock_service import find_mock_by_code

        test = find_mock_by_code(code_clean)
        if not test:
            return Response(
                {
                    "error": f"'{code_clean}' kodi bo'yicha faol Mock test topilmadi. Kodni tekshirib qayta kiriting."
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        attempt_id = None
        if auto_start:
            # Mavjud active attempt bormi?
            active = test.attempts.filter(
                student=request.user, status="in_progress"
            ).first()
            if active:
                attempt_id = active.id
            else:
                pin = str(request.data.get("pin", "") or "").strip()
                try:
                    attempt = StartAttemptService.execute(
                        test_id=test.id, student=request.user, pin=pin
                    )
                    attempt_id = attempt.id
                except TestPinLockedError as err:
                    locked = Response(
                        {"error": "PIN_LOCKED", "code": "PIN_LOCKED", "detail": str(err)},
                        status=status.HTTP_429_TOO_MANY_REQUESTS,
                    )
                    locked["Retry-After"] = str(err.retry_after)
                    return locked
                except (TestPinRequiredError, TestInvalidPinError) as err:
                    # A PIN problem must be reported, never papered over by returning an
                    # unrelated earlier attempt of the same test.
                    return Response(
                        {"error": str(err), "detail": str(err)},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                except QuotaDenied as err:
                    return Response(
                        {"error": err.message, "detail": "LIMIT_EXCEEDED"},
                        status=status.HTTP_403_FORBIDDEN,
                    )
                except TestAccessDeniedError as err:
                    reason_code = getattr(err, "reason_code", "ACCESS_DENIED") or "ACCESS_DENIED"
                    return Response(
                        {
                            "error": "ACCESS_DENIED",
                            "code": "ACCESS_DENIED",
                            "reason_code": reason_code,
                            "access_reason": reason_code,
                            "message": str(err),
                            "detail": str(err),
                        },
                        status=status.HTTP_403_FORBIDDEN,
                    )
                except ValueError as err:
                    # e.g. already reached max attempts
                    active = (
                        test.attempts.filter(student=request.user)
                        .order_by("-started_at")
                        .first()
                    )
                    if active:
                        attempt_id = active.id
                    else:
                        return Response(
                            {"error": str(err)}, status=status.HTTP_400_BAD_REQUEST
                        )

        # assessment_subject() reclassifies legacy English mocks stored with
        # subject="uzbek", so a joiner is never told the wrong subject.
        from apps.tests.access_policy import resolve_access_bonus
        from apps.tests.rash_architecture import assessment_subject, is_english_assessment

        return Response(
            {
                "test_id": test.id,
                "title": test.title,
                "mock_code": test.mock_code,
                "total_questions": test.total_questions,
                "time_limit_minutes": test.time_limit_minutes,
                "is_strict_mode": test.is_strict_mode,
                "subject": assessment_subject(test),
                "is_english": is_english_assessment(test),
                "attempt_id": attempt_id,
                "access_bonus": resolve_access_bonus(request.user, test),
            },
            status=status.HTTP_200_OK,
        )


class MockLeaderboardView(APIView):
    """
    GET /api/tests/mock/<int:test_id>/leaderboard/

    Mock test bo'yicha guruh reytingi va BMB darajalari taqsimoti.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, test_id: int) -> Response:
        from apps.accounts.access import is_platform_admin
        from apps.tests.mock_service import get_mock_leaderboard

        test = Test.objects.select_related("course").filter(pk=test_id).first()
        if test is None:
            return Response({"error": "Test topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        is_allowed = (
            user.is_superuser
            or is_platform_admin(user)
            or test.created_by_id == user.pk
            or (test.course_id and test.course.teacher_id == user.pk)
            or (
                getattr(user, "role", "") in ("teacher", "center_admin")
                and test.homework_assignments.filter(group__teacher=user).exists()
            )
        )
        if not is_allowed:
            return Response(
                {"error": "Ushbu mock reytingini ko'rish uchun ruxsat yo'q."},
                status=status.HTTP_403_FORBIDDEN,
            )

        data = get_mock_leaderboard(test_id)
        return Response(data, status=status.HTTP_200_OK)


class ReportViolationView(APIView):
    """Record a bounded focus-event history for authorized review."""

    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request: Request, attempt_id: int) -> Response:
        from django.utils import timezone

        attempt = TestAttempt.objects.select_for_update().filter(pk=attempt_id, student=request.user).first()
        if not attempt:
            return Response({"error": "Urinish topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        event = request.data.get("type", "tab_switch")
        if event not in ("tab_switch", "window_blur"):
            return Response({"code": "invalid_focus_event"}, status=status.HTTP_400_BAD_REQUEST)

        active = attempt.status == TestAttempt.Status.IN_PROGRESS
        if active and attempt.mode == "strict" and not attempt.is_time_expired:
            attempt.violation_count += 1
            logs = list(attempt.violation_logs or [])[-49:]
            logs.append({
                "type": event,
                "count": attempt.violation_count,
                "timestamp": timezone.now().isoformat(),
            })
            attempt.violation_logs = logs
            attempt.save(update_fields=["violation_count", "violation_logs"])
        result = getattr(attempt, "result", None) if not active else None
        return Response({
            "attempt_id": attempt.id,
            "violation_count": attempt.violation_count,
            "max_violations": None,
            "cheating_detected": attempt.cheating_detected,
            "terminated": not active and attempt.cheating_detected,
            "status": attempt.status,
            "result_id": result.id if result else None,
        })


class EvaluateWritingView(APIView):
    """
    POST /api/tests/writing/evaluate/

    Evaluates IELTS Writing (Task 1 / 2) or CEFR Multi-level Writing.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        from apps.payments.ai_quota import check_and_consume_ai_quota
        from apps.tests.evidence_feedback import (
            grade_ielts_writing_deductive,
            grade_multilevel_writing_bmb,
        )

        allowed, quota_err = check_and_consume_ai_quota(request.user)
        if not allowed:
            return Response(
                {
                    "error": quota_err,
                    "code": "quota_exceeded",
                    "redirect_url": "/pricing/",
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        text = request.data.get("essay_text", "")
        topic_title = request.data.get("topic_title", "")
        exam_type = request.data.get("exam_type", "ielts")
        task_type = request.data.get("task_type", "task2")

        if not text or len(text.strip()) < 10:
            return Response(
                {"error": "Yozma ish matni kiritilishi shart."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if exam_type == "multilevel":
            result = grade_multilevel_writing_bmb(
                essay_text=text,
                topic_title=topic_title,
                task_type=task_type,
            )
        else:
            result = grade_ielts_writing_deductive(
                essay_text=text,
                topic_title=topic_title,
                task_type=task_type,
            )

        return Response(result, status=status.HTTP_200_OK)


class CertificateCardView(APIView):
    """
    GET /api/tests/attempts/<int:attempt_id>/certificate-card/

    Generates the digital result card / certificate payload for IELTS or CEFR tests.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, attempt_id: int) -> Response:
        from apps.tests.score_converter import convert_test_score_to_english_band

        attempt = (
            TestAttempt.objects.select_related("test", "student")
            .filter(id=attempt_id)
            .first()
        )
        if not attempt:
            return Response(
                {"error": "Attempt topilmadi."},
                status=status.HTTP_404_NOT_FOUND,
            )

        user = request.user
        is_admin = is_platform_admin(user) or getattr(user, "is_superuser", False) or getattr(user, "role", "") == "admin"
        if attempt.test.exam_type == Test.ExamType.NATIONAL_CERT and hasattr(attempt.test, "rash_package"):
            from apps.tests.rash_policy import assigned_essay_reviewer

            reviewer = assigned_essay_reviewer(attempt)
            if attempt.student_id != user.pk and not is_admin and (not reviewer or reviewer.pk != user.pk):
                return Response({"error": "Ruxsat berilmagan."}, status=403)
            return Response({
                "scale": "rash_practice", "exam_type": "national_cert", "calibration_status": "pending",
                "is_valid": False, "show_estimate_notice": True,
            })
        can_view = (
            attempt.student_id == user.id
            or is_admin
            or (attempt.test.created_by_id == user.id)
            or bool(attempt.test.course and attempt.test.course.teacher_id == user.id)
            or (hasattr(user, "managed_groups") and user.managed_groups.filter(students=attempt.student).exists())
            or (getattr(user, "role", "") == "center_admin" and getattr(user, "branch_id", None) and attempt.student.branch_id == user.branch_id)
        )
        if not can_view:
            return Response(
                {"error": "Ruxsat berilmagan."},
                status=status.HTTP_403_FORBIDDEN,
            )

        student_name = (
            attempt.student.get_full_name()
            or attempt.student.username
            or attempt.student.email
        )

        if attempt.test.exam_type == Test.ExamType.CEFR_MULTILEVEL:
            # Multi-level: per-section 0–75 estimate, never an IELTS band.
            from apps.tests import cefr_multilevel

            summary = cefr_multilevel.to_json(
                cefr_multilevel.summarize(attempt.section_scores or {})
            )
            summary.update(
                grading_status="graded" if summary.get("overall") else "pending_grading",
                cefr_level=(summary.get("overall") or {}).get("level") or "",
                candidate_name=student_name,
                exam_title=attempt.test.title,
                exam_type=attempt.test.get_exam_type_display(),
                issue_date=(attempt.completed_at or attempt.started_at).strftime("%d.%m.%Y"),
                is_valid=summary["has_certificate"],
                show_estimate_notice=bool(getattr(settings, "SHOW_ESTIMATE_NOTICE", False)),
            )
            return Response(summary, status=status.HTTP_200_OK)

        score_info = convert_test_score_to_english_band(attempt)
        exam_type_str = getattr(
            attempt.test, "get_exam_type_display", lambda: "IELTS / CEFR"
        )()

        if attempt.test.exam_type in (Test.ExamType.IELTS_ACADEMIC, Test.ExamType.IELTS_GENERAL) and getattr(attempt, "section_scores", None):
            sec_map = attempt.section_scores or {}
            has_pending = any(isinstance(v, dict) and v.get("status") == "pending" for v in sec_map.values())
            overall_val = None if has_pending or attempt.band_score is None else float(attempt.band_score)
            from apps.tests.blueprints import IELTS_ESTIMATE_VERSION
            from apps.results.models import Result

            result = Result.objects.filter(attempt=attempt).only("correct_answers", "total_questions").first()
            correct = result.correct_answers if result else score_info["raw_score"]
            total = result.total_questions if result else score_info["total_questions"]
            return Response(
                {
                    "scale": "ielts_estimate",
                    "is_estimate": True,
                    "estimate_version": IELTS_ESTIMATE_VERSION,
                    "grading_status": "pending_grading" if overall_val is None else "graded",
                    "candidate_name": student_name,
                    "exam_title": attempt.test.title,
                    "exam_type": exam_type_str,
                    "issue_date": (attempt.completed_at or attempt.started_at).strftime("%d.%m.%Y"),
                    "correct_answers": correct,
                    "total_questions": total,
                    "overall_band": overall_val,
                    "sections": sec_map,
                    "is_valid": False,
                    "show_estimate_notice": bool(getattr(settings, "SHOW_ESTIMATE_NOTICE", False)),
                },
                status=status.HTTP_200_OK,
            )

        # IELTS / other English tests: the raw score and an ESTIMATED band, nothing
        # that looks like a certificate (no number, QR code, issuer or "official" title).
        from apps.results.models import Result

        result = Result.objects.filter(attempt=attempt).only("correct_answers", "total_questions").first()
        correct = result.correct_answers if result else score_info["raw_score"]
        total = result.total_questions if result else score_info["total_questions"]
        payload = {
            "scale": "ielts_estimate",
            "is_estimate": True,
            "candidate_name": student_name,
            "exam_title": attempt.test.title,
            "exam_type": exam_type_str,
            "issue_date": (attempt.completed_at or attempt.started_at).strftime("%d.%m.%Y"),
            "correct_answers": correct,
            "total_questions": total,
            "overall_band": score_info["ielts_band"],
            "is_valid": False,
            "show_estimate_notice": bool(getattr(settings, "SHOW_ESTIMATE_NOTICE", False)),
        }
        return Response(payload, status=status.HTTP_200_OK)


class EnglishBlueprintsView(APIView):
    """GET /api/tests/english/blueprints/?exam_type=..."""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        from apps.tests.blueprints import get_blueprint

        exam_type = (request.query_params.get("exam_type") or "").strip() or None
        return Response(get_blueprint(exam_type), status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Recalculate Rasch 1PL Metrics View
# ---------------------------------------------------------------------------
class RecalculateRaschView(APIView):
    """
    POST /api/tests/<int:pk>/recalculate-rasch/
    POST /api/v1/tests/<int:test_id>/recalculate-rasch/

    Test savollarining Rasch 1PL koeffitsiyentlarini va o'quvchilar
    natijalarini yangi qiyinlik darajalari bo'yicha qayta hisoblash.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Rasch IRT ko'rsatkichlarini qayta hisoblash",
        description="Barcha topshirilgan javoblar asosida savollar qiyinlik logitlarini va o'quvchilar ballarini yangilaydi.",
        tags=["Tests"],
    )
    def post(
        self, request: Request, pk: int | None = None, test_id: int | None = None, *args: Any, **kwargs: Any
    ) -> Response:
        target_id = pk or test_id
        try:
            test = Test.objects.select_related("course").get(id=target_id)
        except Test.DoesNotExist:
            return Response({"error": "Test topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        from apps.accounts.access import is_platform_admin

        is_admin = is_platform_admin(user) or user.is_superuser
        is_teacher = getattr(user, "role", "") == "teacher" and bool(
            test.course and test.course.teacher_id == user.id
        )

        if not (is_admin or is_teacher):
            return Response(
                {"error": "Faqat test yaratuvchisi yoki ma'mur qayta hisoblashi mumkin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from apps.tests.rash_architecture import is_english_assessment
        from apps.tests.rash_policy import package_for
        from apps.tests.rasch_engine import RaschEngine

        if is_english_assessment(test):
            return Response(
                {
                    "code": "english_excluded",
                    "detail": "Ingliz tili (IELTS / CEFR) testlari Rasch hisoblashidan mustasno.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if package_for(test) is not None:
            return Response(
                {
                    "code": "use_rash_calibration_governance",
                    "detail": "Boshqariladigan RASH paketlari uchun Calibration Governance 2.0 dan foydalaning.",
                },
                status=status.HTTP_409_CONFLICT,
            )

        data = RaschEngine.recalculate_test_rasch(test.id)
        return Response(data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------------------
# Teacher Gradebook & Item Analysis Views (4-Bosqich)
# ---------------------------------------------------------------------------
class TestGradebookView(APIView):
    """
    GET /api/v1/tests/<int:pk>/gradebook/
    GET /api/tests/<int:pk>/gradebook/

    Ustozlar uchun o'quvchilar natijalar vedomosti:
    - O'rin, O'quvchi F.I.Sh, Xom ball, Rasch Dinamik bali, Darajasi, Sarflangan vaqt, Topshirilgan sana
    - Umumiy xulosa statistikasi (jami o'quvchilar, o'rtacha xom ball, o'rtacha rasch ball, eng qiyin savol)
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Test natijalari vedomosti (Ustoz kabineti)",
        description="Ushbu testni topshirgan barcha o'quvchilar reytingi, xom ball, Rasch dinamik bali va eksport ma'lumotlari.",
        tags=["Tests"],
    )
    def get(
        self, request: Request, pk: int | None = None, test_id: int | None = None, *args: Any, **kwargs: Any
    ) -> Response:
        target_id = pk or test_id
        try:
            test = Test.objects.select_related("course", "course__teacher").get(id=target_id)
        except Test.DoesNotExist:
            return Response({"error": "Test topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        from apps.accounts.access import is_platform_admin

        is_admin = is_platform_admin(user) or user.is_superuser or getattr(user, "role", "") == "admin"
        can_access = (
            is_admin
            or (test.created_by_id == user.id)
            or bool(test.course and test.course.teacher_id == user.id)
            or (hasattr(user, "teacher_groups") and user.teacher_groups.filter(id=getattr(test, "group_id", None)).exists())
            or test.homework_assignments.filter(group__teacher=user).exists()
            or (getattr(user, "role", "") == "center_admin" and getattr(user, "branch_id", None) and (getattr(test, "branch_id", None) == user.branch_id or (test.course and getattr(test.course, "branch_id", None) == user.branch_id)))
        )

        if not can_access:
            return Response(
                {"error": "Ushbu vedomost faqat o'qituvchilar va ma'murlar uchun ochiq."},
                status=status.HTTP_403_FORBIDDEN,
            )

        total_questions = test.questions.count()

        attempts = (
            TestAttempt.objects.filter(
                test=test,
                is_preview=False,
                status__in=[
                    TestAttempt.Status.COMPLETED,
                    TestAttempt.Status.TIMEOUT,
                    TestAttempt.Status.PENDING_GRADING,
                    TestAttempt.Status.IN_PROGRESS,
                ],
            )
            .select_related("student")
            .prefetch_related("answers")
            .order_by("-band_score", "-score", "-rasch_score", "completed_at")
        )
        managed_rash = test.exam_type == Test.ExamType.NATIONAL_CERT and hasattr(test, "rash_package")
        if managed_rash and not is_admin:
            from apps.tests.rash_policy import assigned_teacher_q

            attempts = attempts.filter(assigned_teacher_q(user))

        seen_students = set()
        ranking = []
        rank_idx = 1

        total_raw_sum = 0
        total_rasch_sum = 0
        total_pct_sum = 0
        completed_count = 0
        in_progress_count = 0

        from apps.tests.bmb_grading import calculate_bmb_grade

        for att in attempts:
            student = att.student
            if student.id in seen_students:
                continue
            seen_students.add(student.id)

            is_in_progress = att.status == TestAttempt.Status.IN_PROGRESS
            is_pending_grading = att.status == TestAttempt.Status.PENDING_GRADING
            if is_in_progress:
                in_progress_count += 1
                answers_cnt = att.answers.count()
                progress_pct = round((answers_cnt / total_questions) * 100, 1) if total_questions > 0 else 0.0
                status_label = "Yechmoqda..."
                raw = att.raw_score
                rasch = 0.0
                pct = progress_pct
                grade = "-"
                badge_class = "badge-blue"
            elif is_pending_grading:
                answers_cnt = att.answers.count()
                progress_pct = 100.0
                raw = att.raw_score
                rasch = float(att.rasch_score) if att.rasch_score else float(att.score or 0)
                pct = float(att.percentage or 0)
                status_label = "Tekshiruv kutilmoqda (W/S)"
                grade = att.cefr_level or "Pending"
                badge_class = "badge-amber"
            else:
                completed_count += 1
                answers_cnt = total_questions
                progress_pct = 100.0
                raw = att.raw_score
                rasch = float(att.rasch_score) if att.rasch_score else float(att.score)
                pct = float(att.percentage)
                status_label = f"Yakunladi — {round(pct)}%"

                grade_info = calculate_bmb_grade(pct)
                grade = att.rasch_grade_label or grade_info["grade"]
                badge_class = grade_info.get("badge_class", "badge-gold")

                total_raw_sum += raw
                if not managed_rash:
                    total_rasch_sum += rasch
                total_pct_sum += pct

            if managed_rash:
                rasch = 0.0
                grade = "Kalibratsiya kutilmoqda" if not is_in_progress else "-"
            time_spent_secs = 0
            if att.completed_at and att.started_at:
                delta = (att.completed_at - att.started_at).total_seconds()
                time_spent_secs = max(0, int(delta))
            elif is_in_progress and att.started_at:
                from django.utils import timezone
                delta = (timezone.now() - att.started_at).total_seconds()
                time_spent_secs = max(0, int(delta))

            m = time_spent_secs // 60
            s = time_spent_secs % 60
            time_formatted = f"{m} daq {s} son" if m > 0 else f"{s} son"

            student_name = student.get_full_name() or student.username

            ranking.append(
                {
                    "rank": rank_idx,
                    "attempt_id": att.id,
                    "student_id": student.id,
                    "student_name": student_name,
                    "username": student.username,
                    "avatar": getattr(student, "avatar", None),
                    "raw_score": f"{raw} / {total_questions}" if not is_in_progress else f"{answers_cnt} / {total_questions}",
                    "raw_score_num": raw,
                    "total_questions": total_questions,
                    "percentage": round(pct, 1),
                    "rasch_score": round(rasch, 2),
                    "rasch_grade": grade,
                    "badge_class": badge_class,
                    "time_spent_seconds": time_spent_secs,
                    "time_spent_formatted": time_formatted,
                    "completed_at": (
                        att.completed_at.strftime("%d.%m.%Y %H:%M")
                        if att.completed_at
                        else (att.started_at.strftime("%d.%m.%Y %H:%M") if att.started_at else "-")
                    ),
                    "status": att.status,
                    "is_in_progress": is_in_progress,
                    "grading_status": "pending_grading" if is_pending_grading else ("in_progress" if is_in_progress else "graded"),
                    "band_score": float(att.band_score) if att.band_score is not None else None,
                    "cefr_level": att.cefr_level or "",
                    "section_scores": att.section_scores or {},
                    "status_label": status_label,
                    "answers_count": answers_cnt,
                    "progress_percentage": progress_pct,
                }
            )
            rank_idx += 1

        total_students = len(ranking)
        avg_raw = round(total_raw_sum / completed_count, 1) if completed_count > 0 else 0.0
        avg_rasch = round(total_rasch_sum / completed_count, 2) if completed_count > 0 else 0.0
        avg_pct = round(total_pct_sum / completed_count, 1) if completed_count > 0 else 0.0

        hardest_q_data = None
        questions = test.questions.all().order_by("position")
        lowest_accuracy = 101.0
        for idx, q in enumerate(questions, start=1):
            if q.total_attempts > 0:
                acc = (q.correct_attempts / q.total_attempts) * 100.0
            else:
                acc = 100.0
            if acc < lowest_accuracy:
                lowest_accuracy = acc
                hardest_q_data = {
                    "question_id": q.id,
                    "question_number": q.position or idx,
                    "text": q.text[:80] + ("..." if len(q.text) > 80 else ""),
                    "correct_percentage": round(acc, 1),
                    "rasch_weight": round(q.current_rasch_weight, 1),
                }

        teacher_name = ""
        if test.course and test.course.teacher:
            teacher_name = test.course.teacher.get_full_name() or test.course.teacher.username
        elif user:
            teacher_name = user.get_full_name() or user.username

        return Response(
            {
                "test_id": test.id,
                "test_title": test.title,
                "mock_code": test.mock_code or "",
                "subject": test.subject,
                "teacher_name": teacher_name,
                "total_questions": total_questions,
                "total_students": total_students,
                "avg_raw_score": avg_raw,
                "avg_rasch_score": avg_rasch,
                "avg_percentage": avg_pct,
                "hardest_question": hardest_q_data,
                "created_at": test.created_at.strftime("%d.%m.%Y"),
                "students": ranking,
                "ranking": ranking,
            },
            status=status.HTTP_200_OK,
        )


class TestItemAnalysisView(APIView):
    """
    GET /api/v1/tests/<int:pk>/item-analysis/
    GET /api/tests/<int:pk>/item-analysis/

    Testdagi har bir savol bo'yicha sinf statistikasi:
    - Savol raqami va qisqa matni;
    - To'g'ri topgan o'quvchilar foizi (P_i);
    - Savolning joriy Rash dinamik vazni (⭐️ 6.2 ball);
    - Eng ko'p chalg'itgan noto'g'ri variant.
    """

    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Test savollari psixometrik tahlili (Item Analysis)",
        description="Har bir savol bo'yicha to'g'ri topish foizi, Rasch vazni va chalg'ituvchi variant tahlili.",
        tags=["Tests"],
    )
    def get(
        self, request: Request, pk: int | None = None, test_id: int | None = None, *args: Any, **kwargs: Any
    ) -> Response:
        target_id = pk or test_id
        try:
            test = Test.objects.prefetch_related("questions", "questions__choices").get(id=target_id)
        except Test.DoesNotExist:
            return Response({"error": "Test topilmadi."}, status=status.HTTP_404_NOT_FOUND)

        user = request.user
        from apps.accounts.access import is_platform_admin

        is_admin = is_platform_admin(user) or user.is_superuser or getattr(user, "role", "") == "admin"
        can_access = (
            is_admin
            or (test.created_by_id == user.id)
            or bool(test.course and test.course.teacher_id == user.id)
            or (hasattr(user, "teacher_groups") and user.teacher_groups.filter(id=getattr(test, "group_id", None)).exists())
            or test.homework_assignments.filter(group__teacher=user).exists()
            or (getattr(user, "role", "") == "center_admin" and getattr(user, "branch_id", None) and (getattr(test, "branch_id", None) == user.branch_id or (test.course and getattr(test.course, "branch_id", None) == user.branch_id)))
        )

        if not can_access:
            return Response(
                {"error": "Ushbu tahlil faqat o'qituvchilar va ma'murlar uchun ochiq."},
                status=status.HTTP_403_FORBIDDEN,
            )

        from apps.tests.models import Choice
        from django.db.models import Count

        questions = list(test.questions.all().order_by("position"))
        items = []

        question_ids = [q.id for q in questions]
        distractors_by_q: dict[int, dict[str, Any]] = {}
        if question_ids:
            wrong_choices = (
                Choice.objects.filter(
                    question_id__in=question_ids,
                    selected_by__is_correct=False,
                    is_correct=False,
                )
                .annotate(pick_count=Count("selected_by"))
                .filter(pick_count__gt=0)
                .order_by("question_id", "-pick_count")
            )
            for c in wrong_choices:
                if c.question_id not in distractors_by_q:
                    distractors_by_q[c.question_id] = {
                        "id": c.id,
                        "text": c.text[:100],
                        "pick_count": c.pick_count,
                    }

        for idx, q in enumerate(questions, start=1):
            q_num = q.position or idx
            total_ans = q.total_attempts
            correct_ans = q.correct_attempts
            correct_pct = round((correct_ans / total_ans * 100), 1) if total_ans > 0 else 0.0

            distractor_info = distractors_by_q.get(q.id)
            distractor = None
            if distractor_info:
                distractor = {
                    "id": distractor_info["id"],
                    "text": distractor_info["text"],
                    "pick_count": distractor_info["pick_count"],
                    "pick_percentage": round(distractor_info["pick_count"] / max(1, total_ans) * 100, 1),
                }

            items.append(
                {
                    "question_id": q.id,
                    "question_number": q_num,
                    "text": q.text,
                    "question_type": q.question_type,
                    "total_attempts": total_ans,
                    "correct_attempts": correct_ans,
                    "correct_percentage": correct_pct,
                    "rasch_weight": round(q.current_rasch_weight, 1),
                    "difficulty_logit": round(q.difficulty_logit, 2),
                    "most_distracting_choice": distractor,
                }
            )

        return Response(
            {
                "test_id": test.id,
                "test_title": test.title,
                "total_questions": len(items),
                "items": items,
            },
            status=status.HTTP_200_OK,
        )
