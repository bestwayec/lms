"""Reconcile assessment records before a reviewed Resource Center deletion."""

from datetime import timedelta

from django.core.cache import cache
from django.db import transaction
from django.db.models import CharField, Exists, OuterRef, Q, Value
from django.db.models.functions import Cast, Concat
from django.utils import timezone

from apps.accounts.gamification import _invalidate_gamification_caches
from apps.accounts.models import EducationalXPEvent, Profile
from apps.courses.models import HomeworkSubmission
from apps.results.models import Result
from apps.tests.learning_service import released_answers
from apps.tests.mock_service import invalidate_mock_leaderboard_cache
from apps.tests.models import ReviewCard, StudentAnswer, TestAttempt


def related_attempts(resource, obj):
    queryset = TestAttempt.objects.all()
    if resource == "tests":
        return queryset.filter(test_id=obj.pk)
    if resource == "groups":
        return queryset.filter(Q(classroom_group_id=obj.pk) | Q(classroom_assignment__group_id=obj.pk))
    if resource == "results":
        return queryset.filter(pk=obj.attempt_id)
    return queryset.filter(pk=obj.pk)


def side_effects(attempts):
    """Queryable records affected outside Django's deletion collector."""
    result_ids = Result.all_objects.filter(attempt__in=attempts).values("pk")
    submissions = HomeworkSubmission.objects.filter(
        Q(test_attempt__in=attempts) | Q(result_id__in=result_ids),
    )
    matching_attempts = attempts.annotate(reference=Concat(Value("attempt_"), Cast("pk", CharField()))).filter(
        student_id=OuterRef("user_id"), reference=OuterRef("reference_id"),
    )
    rewards = EducationalXPEvent.objects.filter(Exists(matching_attempts), event_type="test_completed")
    return {"homework_submissions_reset": submissions, "exam_xp_awards_reversed": rewards}


def discard_derived_outcomes(attempts, reason):
    """Uncount the selected outcomes and reset homework linked to them."""
    from apps.tests.reconciliation import reconcile_academic_change

    now = timezone.now()
    discarded_attempts: list[int] = []
    affected_tests: set[int] = set()
    affected_students: set[int] = set()
    for attempt in attempts.iterator():
        discarded_attempts.append(attempt.pk)
        affected_tests.add(attempt.test_id)
        affected_students.add(attempt.student_id)
        result_ids = list(Result.all_objects.filter(attempt_id=attempt.pk).values_list("pk", flat=True))
        HomeworkSubmission.objects.filter(
            Q(test_attempt_id=attempt.pk) | Q(result_id__in=result_ids),
        ).update(
            test_attempt=None, result=None, score=None, max_score=None, percentage=None,
            score_display="", grading_error="", status=HomeworkSubmission.Status.NOT_STARTED,
            started_at=None, completed_at=None, is_completed=False,
            attempts_count=0, updated_at=now,
        )

        TestAttempt.objects.filter(pk=attempt.pk).update(
            status=TestAttempt.Status.CANCELLED, voided_at=now,
            void_reason=reason[:500], is_passed=False,
        )
        if result_ids:
            from apps.results.models import VOIDED

            Result.all_objects.filter(pk__in=result_ids).update(
                grading_status=VOIDED,
                is_passed=False,
                certificate_withheld=True,
            )
        questions = StudentAnswer.objects.filter(attempt_id=attempt.pk, is_correct=False).values("question_id")
        remaining = released_answers(attempt.student_id).filter(is_correct=False).values("question_id")
        ReviewCard.objects.filter(student_id=attempt.student_id, question_id__in=questions).exclude(
            question_id__in=remaining,
        ).delete()

        event = EducationalXPEvent.objects.select_for_update().filter(
            user_id=attempt.student_id, event_type="test_completed", reference_id=f"attempt_{attempt.pk}",
        ).first()
        if event and event.xp_amount:
            profile = Profile.objects.select_for_update().filter(user_id=attempt.student_id).first()
            if profile:
                profile.xp_points = max(0, profile.xp_points - event.xp_amount)
                today = timezone.localdate()
                monday = today - timedelta(days=today.weekday())
                if timezone.localtime(event.created_at).date() >= monday:
                    profile.weekly_xp = max(0, profile.weekly_xp - event.xp_amount)
                profile.save(update_fields=["xp_points", "weekly_xp"])
            event.delete()
        transaction.on_commit(lambda student=attempt.student_id, test=attempt.test_id, ids=result_ids: _invalidate(student, test, ids))

    if discarded_attempts:
        reconcile_academic_change(
            attempt_ids=discarded_attempts,
            test_ids=affected_tests,
            student_ids=affected_students,
            reason=reason,
        )


def _invalidate(student_id, test_id, result_ids):
    _invalidate_gamification_caches(user_id=student_id)
    invalidate_mock_leaderboard_cache(test_id)
    cache.delete_many([f"ai_tutor_diagnostics_r{result_id}" for result_id in result_ids])
