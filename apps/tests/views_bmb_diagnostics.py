"""Wave A API views: Offline CBT batch sync, Teacher Psychometric Item Analysis, and Smart Error Notebook."""

from __future__ import annotations

import logging
from typing import Any

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.access import is_platform_admin
from apps.tests.bmb_diagnostics import (
    build_teacher_item_analysis,
    list_error_notebook,
    practice_error_notebook_entry,
)
from apps.tests.models import Test, TestAttempt
from apps.tests.services import (
    AttemptClosedError,
    AttemptExpiredError,
    SaveAnswerService,
    SectionExpiredError,
    SessionLockConflictError,
    StaleRevisionError,
    SubmitAttemptService,
)

logger = logging.getLogger(__name__)

_MAX_SYNC_BATCH_SIZE = 200


def _is_admin(user: Any) -> bool:
    return bool(
        is_platform_admin(user)
        or getattr(user, "is_superuser", False)
        or getattr(user, "role", "") == "admin"
    )


def _is_test_author(user: Any, test: Test) -> bool:
    return bool(
        test.created_by_id == user.id
        or (test.course_id and getattr(test.course, "teacher_id", None) == user.id)
    )


def _extract_answer_fields(item: dict[str, Any]) -> dict[str, Any]:
    """Accept both unified ``answer_payload`` dict and flat fields seamlessly."""
    payload = item.get("answer_payload")
    src = payload if isinstance(payload, dict) else item

    choice_ids = src.get("choice_ids")
    if choice_ids is None:
        choice_ids = src.get("selected_choices")
    if choice_ids is None and src.get("choice_id") is not None:
        choice_ids = [src.get("choice_id")]
    if isinstance(choice_ids, (int, str)):
        choice_ids = [int(choice_ids)] if str(choice_ids).isdigit() else []
    elif isinstance(choice_ids, list):
        choice_ids = [int(c) for c in choice_ids if str(c).isdigit()]
    else:
        choice_ids = []

    text_ans = str(src.get("text_answer") or src.get("text") or "")
    gap_ans = src.get("gap_answers") or src.get("gaps") or {}
    matching_ans = src.get("matching") or src.get("matching_answers") or {}
    written_ans = src.get("written_text") if "written_text" in src else src.get("written")

    annotations = item.get("annotations")
    if annotations is None and isinstance(payload, dict):
        annotations = payload.get("annotations")
    if not isinstance(annotations, dict):
        annotations = None

    return {
        "choice_ids": choice_ids,
        "text_answer": text_ans,
        "gap_answers": gap_ans if isinstance(gap_ans, dict) else {},
        "matching": matching_ans if isinstance(matching_ans, dict) else {},
        "written_text": written_ans,
        "annotations": annotations,
    }


class SyncAttemptAnswersView(APIView):
    """POST /api/v1/attempts/<attempt_id>/sync-answers/ — Idempotent offline-resilient batch sync."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, attempt_id: int) -> Response:
        attempt = TestAttempt.objects.select_related("test").filter(pk=attempt_id).first()
        if attempt is None:
            return Response(
                {"error": "Attempt topilmadi.", "code": "NOT_FOUND", "confirmed": False},
                status=status.HTTP_404_NOT_FOUND,
            )
        if attempt.student_id != request.user.id:
            return Response(
                {"error": "Bu urinish sizga tegishli emas.", "code": "FORBIDDEN", "confirmed": False},
                status=status.HTTP_403_FORBIDDEN,
            )

        answers = request.data.get("answers")
        if not isinstance(answers, list):
            return Response(
                {"error": "answers massiv (list) formatida bo'lishi kerak.", "code": "INVALID_PAYLOAD", "confirmed": False},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(answers) > _MAX_SYNC_BATCH_SIZE:
            return Response(
                {"error": f"Bir so'rovda maksimal {_MAX_SYNC_BATCH_SIZE} ta javob yuborish mumkin.", "code": "BATCH_TOO_LARGE", "confirmed": False},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Reject closed attempts cleanly before acquiring write locks.
        if attempt.status != TestAttempt.Status.IN_PROGRESS:
            return Response(
                {
                    "error": "Bu urinish allaqachon yakunlangan. Javob o'zgartirib bo'lmaydi.",
                    "code": "ATTEMPT_CLOSED",
                    "attempt_status": attempt.status,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Enforce live-proctor pause lock so paused attempts cannot mutate answers.
        from apps.exam_ecosystem.time_control import check_attempt_mutation_allowed

        allowed, lock_code, lock_rem = check_attempt_mutation_allowed(attempt)
        if not allowed and lock_code == "ATTEMPT_PAUSED":
            return Response(
                {
                    "error": "Imtihon vaqtincha to'xtatilgan (pauza).",
                    "code": "ATTEMPT_PAUSED",
                    "is_paused": True,
                    "remaining_seconds": lock_rem,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_409_CONFLICT,
            )

        # Server-authoritative timer check — NEVER trust client expires_at / remaining_seconds.
        if attempt.is_time_expired:
            reason = attempt.expiry_reason or "timer_expired"
            SubmitAttemptService._timeout_attempt(attempt)
            attempt.refresh_from_db()
            return Response(
                {
                    "error": "Vaqt tugadi! Imtihon avtomatik yakunlandi.",
                    "code": "DEADLINE_EXCEEDED" if reason == "scheduled_deadline_passed" else "ATTEMPT_EXPIRED",
                    "deadline_reason": reason,
                    "time_expired": True,
                    "attempt_status": attempt.status,
                    "confirmed": False,
                    "saved_count": 0,
                    "server_time": timezone.now().isoformat(),
                },
                status=status.HTTP_408_REQUEST_TIMEOUT,
            )

        req_token = (
            request.data.get("session_token")
            or request.headers.get("X-Attempt-Session-Token")
        )
        synced_ids: list[int] = []
        skipped_ids: list[int] = []

        try:
            with transaction.atomic():
                # Lock attempt row first to guarantee atomic batch consistency under concurrency
                locked_attempt = (
                    TestAttempt.objects.select_for_update(of=("self",))
                    .select_related("test")
                    .get(pk=attempt.pk, student=request.user)
                )
                if locked_attempt.status != TestAttempt.Status.IN_PROGRESS:
                    raise AttemptClosedError(
                        "Bu urinish allaqachon yakunlangan.",
                        attempt_status=locked_attempt.status,
                    )
                if locked_attempt.is_time_expired:
                    raise AttemptExpiredError(
                        "Vaqt tugadi! Imtihon avtomatik yakunlandi.",
                        deadline_reason=locked_attempt.expiry_reason or "timer_expired",
                        attempt_status=TestAttempt.Status.TIMEOUT,
                    )

                for raw_item in answers:
                    if not isinstance(raw_item, dict):
                        continue
                    q_id_raw = raw_item.get("question_id") or raw_item.get("id")
                    try:
                        q_id = int(q_id_raw)
                    except (TypeError, ValueError):
                        continue

                    fields = _extract_answer_fields(raw_item)
                    has_content = bool(
                        fields["choice_ids"]
                        or fields["text_answer"].strip()
                        or fields["gap_answers"]
                        or fields["matching"]
                        or (fields["written_text"] is not None and str(fields["written_text"]).strip())
                    )
                    if not has_content:
                        skipped_ids.append(q_id)
                        continue

                    try:
                        SaveAnswerService.execute(
                            attempt_id=locked_attempt.pk,
                            question_id=q_id,
                            choice_ids=fields["choice_ids"],
                            text_answer=fields["text_answer"],
                            gap_answers=fields["gap_answers"],
                            matching=fields["matching"],
                            written_text=fields["written_text"],
                            revision=raw_item.get("revision"),
                            session_token=raw_item.get("session_token") or req_token,
                            annotations=fields["annotations"],
                            time_spent_ms=raw_item.get("time_spent_ms"),
                            answer_changes=raw_item.get("answer_changes"),
                            student=request.user,
                        )
                    except StaleRevisionError:
                        skipped_ids.append(q_id)
                        continue

                    if q_id not in synced_ids:
                        synced_ids.append(q_id)
        except AttemptExpiredError as expired:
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
        except SessionLockConflictError as conflict:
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
        except ValueError as exc:
            return Response(
                {"error": str(exc), "code": "INVALID_ANSWER", "confirmed": False, "saved_count": 0},
                status=status.HTTP_400_BAD_REQUEST,
            )

        attempt.refresh_from_db()
        deadline = attempt.deadline
        now_iso = timezone.now().isoformat()
        return Response(
            {
                "success": True,
                "confirmed": True,
                "saved_count": len(synced_ids),
                "confirmed_question_ids": synced_ids,
                "synced_question_ids": synced_ids,
                "skipped_question_ids": skipped_ids,
                "attempt_last_revision": int(attempt.last_revision or 0),
                "remaining_seconds": attempt.remaining_seconds,
                "deadline": deadline.isoformat() if deadline else None,
                "attempt_status": attempt.status,
                "acknowledged_at": now_iso,
                "server_time": now_iso,
            },
            status=status.HTTP_200_OK,
        )


class TeacherTestItemAnalysisView(APIView):
    """GET /api/v1/teacher/tests/<test_id>/item-analysis/ — Strictly scoped psychometric item analysis."""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request, test_id: int) -> Response:
        user = request.user
        admin = _is_admin(user)
        is_teacher = getattr(user, "role", "") == "teacher"
        if not (admin or is_teacher):
            return Response(
                {"error": "FORBIDDEN", "message": "Bu tahlil faqat test muallifi (ustoz) va adminlar uchun."},
                status=status.HTTP_403_FORBIDDEN,
            )

        test = Test.objects.select_related("course").filter(pk=test_id).first()
        if test is None:
            return Response(
                {"error": "TEST_NOT_FOUND", "message": "Test topilmadi."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not admin and not _is_test_author(user, test):
            return Response(
                {"error": "FORBIDDEN", "message": "Faqat o'zingiz yaratgan test tahlilini ko'rishingiz mumkin."},
                status=status.HTTP_403_FORBIDDEN,
            )

        payload = build_teacher_item_analysis(test)
        return Response(payload, status=status.HTTP_200_OK)


class ErrorNotebookListView(APIView):
    """GET /api/v1/error-notebook/ — Student's due Smart Error Notebook entries & summary."""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        subject = (request.query_params.get("subject") or "").strip() or None
        include_upcoming = str(request.query_params.get("include_upcoming") or "").lower() in ("1", "true", "yes")
        data = list_error_notebook(
            request.user,
            subject=subject,
            include_upcoming=include_upcoming,
        )
        return Response(data, status=status.HTTP_200_OK)


class ErrorNotebookPracticeView(APIView):
    """POST /api/v1/error-notebook/<entry_id>/practice/ — Submit single-question retry & advance mastery."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request, entry_id: int) -> Response:
        if not isinstance(request.data, dict):
            return Response(
                {"error": "INVALID_PAYLOAD", "message": "Javob JSON obyekt bo'lishi kerak."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        fields = _extract_answer_fields(request.data)
        has_answer = bool(
            fields["choice_ids"]
            or fields["text_answer"].strip()
            or fields["gap_answers"]
            or any(v is not None and str(v).strip() != "" for v in fields["matching"].values())
        )
        if not has_answer:
            return Response(
                {"error": "ANSWER_REQUIRED", "message": "Kamida bitta javob kiritilishi kerak."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        outcome = practice_error_notebook_entry(request.user, entry_id, request.data)
        if outcome is None:
            return Response(
                {"error": "NOT_FOUND", "message": "Xatolar daftari yozuvi topilmadi."},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(outcome, status=status.HTTP_200_OK)
