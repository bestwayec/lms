"""
TMA Test-taking API endpoints.

Endpoints:
    POST /api/telegram/tests/{id}/start/   — Start test attempt
    GET  /api/telegram/tests/{id}/question/ — Get current question
    POST /api/telegram/tests/{id}/answer/   — Submit answer for current question
    GET  /api/telegram/attempts/{id}/result/ — Get attempt result
"""

from __future__ import annotations

import logging
import json
import random

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

logger = logging.getLogger(__name__)


def _jwt_auth(request):
    """
    Authenticate via SimpleJWT Bearer token first, or fall back to an active
    Django session user only when CSRF checks succeed on unsafe methods.
    """
    try:
        from apps.accounts.services.session_tokens import SessionJWTAuthentication

        authenticated = SessionJWTAuthentication().authenticate(request)
        if authenticated:
            return authenticated[0]
    except Exception:
        return None

    raw_request = getattr(request, "_request", request)
    django_user = getattr(raw_request, "user", None)
    if django_user is not None and getattr(django_user, "is_authenticated", False):
        if request.method not in ("GET", "HEAD", "OPTIONS", "TRACE"):
            from rest_framework.authentication import SessionAuthentication
            from rest_framework.exceptions import PermissionDenied

            try:
                SessionAuthentication().enforce_csrf(request)
            except PermissionDenied as exc:
                raise PermissionError(str(exc)) from exc
        return django_user
    return None


def _auth_user_or_error(request):
    try:
        user = _jwt_auth(request)
    except PermissionError as exc:
        return None, JsonResponse({"error": str(exc), "detail": str(exc)}, status=403)
    if not user:
        return None, JsonResponse({"error": "Unauthorized"}, status=401)
    return user, None


# ---------------------------------------------------------------------------
# Start Test
# ---------------------------------------------------------------------------


@csrf_exempt
@require_POST
def tma_test_start_view(request, test_id: int) -> JsonResponse:
    """
    POST /api/telegram/tests/{id}/start/

    Start a new test attempt.

    Returns: {attempt_id, questions: [...], time_limit_minutes, started_at}
    """
    user, err_resp = _auth_user_or_error(request)
    if err_resp is not None:
        return err_resp

    from apps.payments.entitlements import QuotaDenied
    from apps.tests.models import Test, TestAttempt, Question
    from apps.tests.rash_policy import package_for
    from apps.tests.services import (
        StartAttemptService,
        TestAccessDeniedError,
        UnsupportedQuestionTypeError,
    )

    try:
        test = Test.objects.get(id=test_id, is_active=True)
    except Test.DoesNotExist:
        return JsonResponse({"error": "Test topilmadi"}, status=404)

    structured_rash = package_for(test) and request.GET.get("runner") == "structured"
    supported = (
        Question.QuestionType.SINGLE_CHOICE,
        Question.QuestionType.MULTIPLE_CHOICE,
        Question.QuestionType.TEXT_MATCH,
    )
    try:
        attempt = StartAttemptService.execute(
            test_id=test_id,
            student=user,
            supported_question_types=None if structured_rash else supported,
        )
    except UnsupportedQuestionTypeError as exc:
        return JsonResponse({"error": str(exc), "code": "unsupported_question_type"}, status=400)
    except QuotaDenied as exc:
        return JsonResponse(
            {
                "detail": "LIMIT_EXCEEDED",
                "error": exc.message,
                "message": exc.message,
                "upgrade_url": "/pricing",
                "quota": exc.remaining.get("test", exc.remaining),
            },
            status=403,
        )
    except TestAccessDeniedError as exc:
        return JsonResponse({"error": str(exc), "detail": "ACCESS_DENIED"}, status=403)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    from django.utils import timezone

    try:
        req_body = json.loads(request.body) if request.body else {}
    except Exception:
        req_body = {}
    if not isinstance(req_body, dict):
        req_body = {}

    if req_body.get("takeover") and attempt.status == TestAttempt.Status.IN_PROGRESS:
        from apps.tests.services import AttemptExpiredError, TakeoverSessionService

        try:
            TakeoverSessionService.execute(
                attempt_id=attempt.id,
                student=user,
                channel="telegram",
            )
            attempt.refresh_from_db()
        except AttemptExpiredError:
            attempt.refresh_from_db()

    if structured_rash:
        result = getattr(attempt, "result", None)
        return JsonResponse({"attempt_id": attempt.pk, "attempt_status": attempt.status, "structured_exam": True,
                             "session_token": attempt.session_token if attempt.status == TestAttempt.Status.IN_PROGRESS else "",
                             "attempt_last_revision": int(attempt.last_revision or 0),
                             "result_id": result.pk if result else None})

    # Get questions
    questions = (
        list(test.questions.prefetch_related("choices").order_by("position"))
        if attempt.status == TestAttempt.Status.IN_PROGRESS else []
    )

    # Seeded per attempt: stable across Mini App reloads (same rule as the web runner).
    if test.shuffle_questions:
        random.Random(f"q:{attempt.pk}").shuffle(questions)

    # Preload saved answers in bulk (eliminates N+1 queries per question)
    from apps.tests.models import StudentAnswer

    saved_answers_by_qid = {
        sa.question_id: sa
        for sa in StudentAnswer.objects.filter(attempt=attempt).prefetch_related("selected_choices")
    }

    # Build question data (without correct answers)
    questions_data = []
    for q in questions:
        choices = list(q.choices.all())
        if test.shuffle_choices:
            random.Random(f"c:{attempt.pk}:{q.id}").shuffle(choices)

        sa = saved_answers_by_qid.get(q.id)
        selected_ids = {c.id for c in sa.selected_choices.all()} if sa else set()
        saved_text = sa.text_answer if sa else ""

        questions_data.append(
            {
                "id": q.id,
                "text": q.text,
                "question_type": q.question_type,
                "points": q.points,
                "position": q.position,
                "choices": [{"id": c.id, "text": c.text} for c in choices],
                "selected_choice_ids": list(selected_ids),
                "text_answer": saved_text,
                "revision": int(sa.revision or 0) if sa else 0,
            }
        )

    from apps.tests.rash_architecture import assessment_subject, is_english_assessment

    deadline = attempt.deadline
    return JsonResponse(
        {
            "attempt_id": attempt.id,
            "attempt_status": attempt.status,
            "session_token": attempt.session_token if attempt.status == TestAttempt.Status.IN_PROGRESS else "",
            "attempt_last_revision": int(attempt.last_revision or 0),
            "confirmed_question_ids": sorted(saved_answers_by_qid.keys()),
            "test_title": test.title,
            "test_description": test.description,
            "subject": assessment_subject(test),
            "is_english": bool(is_english_assessment(test)),
            "exam_type": test.exam_type,
            "time_limit_minutes": test.time_limit_minutes,
            "is_timed": bool(test.has_time_limit and attempt.remaining_seconds is not None),
            "total_questions": len(questions_data),
            "started_at": attempt.started_at.isoformat()
            if attempt.started_at
            else None,
            "remaining_seconds": attempt.remaining_seconds,
            "deadline": deadline.isoformat() if deadline else None,
            "server_time": timezone.now().isoformat(),
            "questions": questions_data,
        }
    )


# ---------------------------------------------------------------------------
# Submit Answer (single question)
# ---------------------------------------------------------------------------


@csrf_exempt
@require_POST
def tma_test_answer_view(request, test_id: int) -> JsonResponse:
    """
    POST /api/telegram/tests/{id}/answer/

    Submit answer for a single question.

    Request body: {attempt_id, question_id, choice_ids: [int]}
    """
    user, err_resp = _auth_user_or_error(request)
    if err_resp is not None:
        return err_resp

    from django.utils import timezone

    from apps.tests.models import TestAttempt
    from apps.tests.services import (
        AttemptClosedError,
        AttemptExpiredError,
        SaveAnswerService,
        SessionLockConflictError,
        StaleRevisionError,
    )

    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({"error": "Invalid JSON", "confirmed": False}, status=400)

    if not isinstance(data, dict):
        return JsonResponse({"error": "Invalid JSON", "confirmed": False}, status=400)
    attempt_id = data.get("attempt_id")
    question_id = data.get("question_id")
    choice_ids = data.get("choice_ids", [])
    expected = data.get("expected_revision")
    revision = data.get("revision")
    session_token = data.get("session_token") or request.headers.get("X-Attempt-Session-Token")
    if expected is not None and (type(expected) is not int or expected < 0):
        return JsonResponse({"error": "Invalid revision", "confirmed": False}, status=400)
    if revision is not None and (type(revision) is not int or revision < 0):
        return JsonResponse({"error": "Invalid revision", "confirmed": False}, status=400)
    if session_token is not None and not isinstance(session_token, str):
        return JsonResponse({"error": "Invalid session", "confirmed": False}, status=400)

    if not attempt_id or not question_id:
        return JsonResponse({"error": "attempt_id va question_id kerak", "confirmed": False}, status=400)

    try:
        attempt = TestAttempt.objects.get(
            id=attempt_id,
            student=user,
            test_id=test_id,
        )
        from apps.tests.models import Question as _Question

        _unsupported = (
            _Question.objects.filter(
                id=int(question_id),
                test_id=test_id,
            )
            .exclude(
                question_type__in=(
                    _Question.QuestionType.SINGLE_CHOICE,
                    _Question.QuestionType.MULTIPLE_CHOICE,
                    _Question.QuestionType.TEXT_MATCH,
                )
            )
            .exists()
        )
        if _unsupported:
            return JsonResponse(
                {
                    "error": "Bu savol turi TMA da qo'llab-quvvatlanmaydi.",
                    "code": "unsupported_question_type",
                    "confirmed": False,
                },
                status=400,
            )
        answer = SaveAnswerService.execute(
            attempt_id=attempt.id,
            question_id=int(question_id),
            choice_ids=choice_ids if isinstance(choice_ids, list) else [],
            text_answer=str(data.get("text_answer", "")),
            student=user,
            allow_clear=True,
            revision=revision,
            expected_revision=expected,
            session_token=session_token,
        )
    except TestAttempt.DoesNotExist:
        return JsonResponse({"error": "Attempt topilmadi", "confirmed": False}, status=404)
    except (SessionLockConflictError, StaleRevisionError) as exc:
        return JsonResponse(
            {"error": str(exc), "code": exc.code, "server_revision": exc.server_revision, "confirmed": False},
            status=409,
        )
    except AttemptExpiredError as exc:
        return JsonResponse(
            {
                "error": str(exc),
                "code": exc.code,
                "deadline_reason": exc.deadline_reason,
                "time_expired": True,
                "deadline_exceeded": exc.deadline_reason == "scheduled_deadline_passed",
                "attempt_status": exc.attempt_status,
                "confirmed": False,
                "server_time": timezone.now().isoformat(),
            },
            status=408,
        )
    except AttemptClosedError as exc:
        return JsonResponse(
            {
                "error": str(exc),
                "code": exc.code,
                "attempt_status": exc.attempt_status,
                "time_expired": False,
                "confirmed": False,
                "server_time": timezone.now().isoformat(),
            },
            status=400,
        )
    except (TypeError, ValueError) as exc:
        is_timeout = "Vaqt tugadi" in str(exc)
        return JsonResponse(
            {"error": str(exc), "time_expired": is_timeout, "confirmed": False},
            status=408 if is_timeout else 400,
        )

    attempt.refresh_from_db()
    ack = SaveAnswerService.build_confirmation_payload(
        answer,
        attempt=attempt,
        question_id=int(question_id),
    )
    return JsonResponse({"success": True, "saved": True, **ack})


# ---------------------------------------------------------------------------
# Submit Test (finish)
# ---------------------------------------------------------------------------


@csrf_exempt
@require_POST
def tma_test_submit_view(request, test_id: int) -> JsonResponse:
    """
    POST /api/telegram/tests/{id}/submit/

    Submit all answers and finish the test.

    Request body: {attempt_id, answers: {question_id: [choice_id, ...]}}
    """
    user, err_resp = _auth_user_or_error(request)
    if err_resp is not None:
        return err_resp

    from apps.results.models import Result
    from apps.tests.models import TestAttempt
    from apps.tests.services import (
        AttemptClosedError,
        AttemptExpiredError,
        SaveAnswerService,
        SessionLockConflictError,
        StaleRevisionError,
        SubmitAttemptService,
        award_attempt_completion_xp,
    )

    try:
        data = json.loads(request.body)
    except Exception:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    if not isinstance(data, dict):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    attempt_id = data.get("attempt_id")
    answers = data.get("answers", {})
    session_token = data.get("session_token") or request.headers.get("X-Attempt-Session-Token")
    idem_key = request.headers.get("Idempotency-Key") or data.get("idempotency_key")

    if not attempt_id:
        return JsonResponse({"error": "attempt_id kerak"}, status=400)
    if not isinstance(answers, dict):
        return JsonResponse({"error": "answers obyekt bo'lishi kerak"}, status=400)

    try:
        with transaction.atomic():
            attempt = TestAttempt.objects.select_for_update().get(
                id=attempt_id,
                student=user,
                test_id=test_id,
            )
            clean_idem = (str(idem_key or "")).strip()
            if (
                clean_idem
                and attempt.status != TestAttempt.Status.IN_PROGRESS
                and isinstance(attempt.media_state, dict)
                and attempt.media_state.get("submit_idempotency_key") == clean_idem
            ):
                outcome = SubmitAttemptService._build_result_from_attempt(attempt)
                result = Result.objects.get(attempt_id=outcome.attempt_id)
            else:
                if attempt.status != TestAttempt.Status.IN_PROGRESS:
                    raise AttemptClosedError("Attempt allaqachon yakunlangan", attempt_status=attempt.status)

                from apps.tests.models import Question as _Question2

                if (
                    _Question2.objects.filter(test_id=test_id)
                    .exclude(
                        question_type__in=(
                            _Question2.QuestionType.SINGLE_CHOICE,
                            _Question2.QuestionType.MULTIPLE_CHOICE,
                            _Question2.QuestionType.TEXT_MATCH,
                        )
                    )
                    .exists()
                ):
                    return JsonResponse(
                        {
                            "error": "Bu testda TMA qo'llab-quvvatlamaydigan savol turlari bor.",
                            "code": "unsupported_question_type",
                        },
                        status=400,
                    )

                for q_id_str, c_ids in answers.items():
                    q_id = int(q_id_str)
                    if isinstance(c_ids, dict):
                        choice_ids = c_ids.get("choice_ids", [])
                        text_answer = str(c_ids.get("text_answer", ""))
                    else:
                        choice_ids = c_ids
                        text_answer = ""
                    if not isinstance(choice_ids, list):
                        raise ValueError("choice_ids ro'yxat bo'lishi kerak")
                    SaveAnswerService.execute(
                        attempt_id=attempt.id,
                        question_id=q_id,
                        choice_ids=choice_ids,
                        text_answer=text_answer,
                        student=user,
                        allow_clear=True,
                        session_token=session_token,
                    )

                outcome = SubmitAttemptService.execute(
                    attempt_id=attempt.id,
                    student=user,
                    idempotency_key=clean_idem or None,
                    session_token=session_token,
                )
                result = Result.objects.get(attempt_id=outcome.attempt_id)
    except TestAttempt.DoesNotExist:
        return JsonResponse({"error": "Attempt topilmadi"}, status=404)
    except (SessionLockConflictError, StaleRevisionError) as exc:
        return JsonResponse(
            {"error": str(exc), "code": exc.code, "server_revision": exc.server_revision},
            status=409,
        )
    except AttemptExpiredError as exc:
        # The failed batch has rolled back. Finalize in a fresh transaction
        # so a timeout cannot be rolled back with its response.
        try:
            outcome = SubmitAttemptService.execute(
                attempt_id=attempt_id,
                student=user,
            )
            return JsonResponse(
                {
                    "error": str(exc),
                    "code": exc.code,
                    "deadline_reason": exc.deadline_reason,
                    "time_expired": True,
                    "deadline_exceeded": exc.deadline_reason == "scheduled_deadline_passed",
                    "result_id": Result.objects.get(attempt_id=outcome.attempt_id).id,
                },
                status=408,
            )
        except ValueError:
            return JsonResponse({"error": str(exc), "code": exc.code, "time_expired": True}, status=408)
    except AttemptClosedError as exc:
        return JsonResponse(
            {"error": str(exc), "code": exc.code, "attempt_status": exc.attempt_status},
            status=400,
        )
    except (TypeError, ValueError) as exc:
        if isinstance(exc, ValueError) and "Vaqt tugadi" in str(exc):
            try:
                outcome = SubmitAttemptService.execute(
                    attempt_id=attempt_id,
                    student=user,
                )
                return JsonResponse(
                    {
                        "error": "Vaqt tugadi! Test avtomatik yakunlandi.",
                        "time_expired": True,
                        "result_id": Result.objects.get(
                            attempt_id=outcome.attempt_id
                        ).id,
                    },
                    status=408,
                )
            except ValueError:
                pass
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        logger.exception("TMA submit failed: attempt=%s", attempt_id)
        return JsonResponse({"error": "Topshirishda ichki xatolik."}, status=500)

    # Award idempotent educational XP only for verified, non-preview, graded attempts
    award_attempt_completion_xp(user, outcome.attempt_id, outcome)
    card_meta = _tma_result_card_meta(attempt, result)

    return JsonResponse(
        {
            "success": True,
            "result_id": result.id if result else None,
            "percentage": float(result.percentage) if result else 0,
            "is_passed": result.is_passed if result else False,
            "correct_answers": result.correct_answers if result else 0,
            "total_questions": result.total_questions if result else 0,
            "score": str(result.score) if result else "0",
            "max_score": str(result.max_score) if result else "0",
            **card_meta,
        }
    )


def _tma_result_card_meta(attempt, result) -> dict:
    """Build distinct all-subject TMA result card metadata (Rasch vs English skills)."""
    from apps.tests.rasch_core import resolve_scoring_state
    from apps.tests.rash_architecture import assessment_subject, is_english_assessment
    from apps.tests.rash_results import assessment_payload

    test_obj = attempt.test
    english = is_english_assessment(test_obj)
    canon_subject = assessment_subject(test_obj)
    if english:
        return {
            "subject": canon_subject,
            "is_english": True,
            "is_rash": False,
            "result_card_type": "english_skill",
            "grading_status": result.grading_status if result else "graded",
            "scoring_state": None,
            "rash_assessment": None,
            "english_skills": {
                "band_score": float(attempt.band_score) if attempt.band_score is not None else None,
                "cefr_level": attempt.cefr_level or "",
                "section_scores": dict(attempt.section_scores or {}),
            },
        }
    latest_rev = (
        result.rash_revisions.select_related("calibration").order_by("-number", "-pk").first()
        if result is not None
        else None
    )
    is_rash = bool(
        (result is not None and result.scoring_version.startswith("rash:"))
        or latest_rev is not None
    )
    if latest_rev is not None:
        scoring_state = resolve_scoring_state(
            scoring_tier=latest_rev.scoring_tier or "",
            official_national_equivalence=bool(latest_rev.official_national_equivalence),
        )
    else:
        scoring_state = resolve_scoring_state(
            rasch_mode=(result.rasch_mode if result else attempt.rasch_mode) or "",
            official_national_equivalence=False,
            has_rasch_score=bool(
                (result is not None and float(result.rasch_score or 0) > 0)
                or float(attempt.rasch_score or 0) > 0
            ),
        )
    return {
        "subject": canon_subject,
        "is_english": False,
        "is_rash": is_rash,
        "result_card_type": "rash" if is_rash else "standard",
        "grading_status": result.grading_status if result else "graded",
        "scoring_state": scoring_state,
        "rash_assessment": assessment_payload(latest_rev),
        "english_skills": None,
    }


# ---------------------------------------------------------------------------
# Get Result
# ---------------------------------------------------------------------------


@csrf_exempt
@require_GET
def tma_attempt_result_view(request, attempt_id: int) -> JsonResponse:
    """
    GET /api/telegram/attempts/{id}/result/

    Get detailed result for a completed attempt.
    """
    user, err_resp = _auth_user_or_error(request)
    if err_resp is not None:
        return err_resp

    from apps.tests.models import StudentAnswer, TestAttempt

    try:
        attempt = (
            TestAttempt.objects.select_related("test")
            .get(id=attempt_id, student=user, voided_at__isnull=True)
        )
    except TestAttempt.DoesNotExist:
        return JsonResponse({"error": "Attempt topilmadi"}, status=404)

    result = getattr(attempt, "result", None)
    if not result:
        return JsonResponse({"error": "Natija hali tayyor emas"}, status=404)

    # Keep feedback consistent with the instructor's result-release setting.
    # This endpoint is for the taking student, never a staff review surface.
    reveal_answers = attempt.test.show_results_immediately

    # Prefetch all questions, choices, and student answers in bounded queries (zero N+1)
    questions = list(attempt.test.questions.prefetch_related("choices").order_by("position"))
    answers_by_qid = {
        sa.question_id: sa
        for sa in StudentAnswer.objects.filter(attempt=attempt).prefetch_related("selected_choices")
    }
    question_details = []
    for q in questions:
        sa = answers_by_qid.get(q.pk)
        selected_ids = {c.id for c in sa.selected_choices.all()} if sa else set()
        is_correct = sa.is_correct if sa else None

        choices = []
        for c in q.choices.all():
            choices.append(
                {
                    "id": c.id,
                    "text": c.text,
                    **({"is_correct": c.is_correct} if reveal_answers else {}),
                }
            )

        correct_text = ""
        if reveal_answers and q.correct_text:
            raw_keys = [k.strip() for k in q.correct_text.split("|") if k.strip()]
            correct_text = raw_keys[0] if raw_keys else q.correct_text
            if not choices:
                choices.append({"id": 0, "text": correct_text, "is_correct": True})

        student_text = (sa.text_answer or "") if sa else ""
        if student_text and not selected_ids:
            choices.append(
                {
                    "id": -1,
                    "text": student_text,
                    **({"is_correct": bool(is_correct)} if reveal_answers else {}),
                }
            )
            selected_ids.add(-1)

        question_details.append(
            {
                "question_text": q.text,
                "question_type": q.question_type,
                "points": q.points,
                "correct_text": correct_text,
                "text_answer": student_text,
                **({"is_correct": is_correct} if reveal_answers else {}),
                "choices": choices,
                "selected_ids": list(selected_ids),
            }
        )

    card_meta = _tma_result_card_meta(attempt, result)
    return JsonResponse(
        {
            "result_id": result.id,
            "test_title": attempt.test.title,
            "percentage": float(result.percentage),
            "is_passed": result.is_passed,
            "correct_answers": result.correct_answers,
            "total_questions": result.total_questions,
            "score": str(result.score),
            "max_score": str(result.max_score),
            "time_taken_seconds": result.time_taken_seconds,
            **card_meta,
            "question_details": question_details,
        }
    )
