"""Derived-state academic reconciliation engine for RASH 2.0 Superadmin 6.0.

Whenever an attempt is voided/terminated/regraded, an answer key is fixed,
a calibration recalculates results, or a manual assessment changes, this
idempotent module reconciles all downstream derived state:
- Question ``total_attempts`` & ``correct_attempts`` difficulty counters
- ``EducationalXPEvent`` & ``Profile`` XP/weekly leaderboard caches
- Linked ``HomeworkSubmission`` state (reset on void, re-sync on regrade)
- ``Certificate`` validity & ``Result.certificate_withheld`` flags
- ``WeeklyGroupReport`` & ``WeeklyStudentReport`` stale flags
- Mock leaderboard and AI Tutor diagnostic caches
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Iterable

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

logger = logging.getLogger(__name__)


def _to_id_set(values: Iterable[int] | None) -> set[int]:
    if not values:
        return set()
    return {int(v) for v in values if v is not None}


def _invalidate_caches(
    student_ids: set[int],
    test_ids: set[int],
    result_ids: set[int],
    package_ids: set[int] | None = None,
) -> None:
    try:
        from apps.accounts.gamification import _invalidate_gamification_caches

        for sid in student_ids:
            _invalidate_gamification_caches(user_id=sid)
    except Exception:
        logger.warning("Failed gamification cache invalidation", exc_info=True)
    try:
        from apps.tests.mock_service import invalidate_mock_leaderboard_cache

        for tid in test_ids:
            invalidate_mock_leaderboard_cache(tid)
    except Exception:
        logger.warning("Failed mock leaderboard cache invalidation", exc_info=True)
    if result_ids:
        cache.delete_many([f"ai_tutor_diagnostics_r{rid}" for rid in result_ids])
    if package_ids:
        keys = []
        for pid in package_ids:
            keys.append(f"rash_calibration_readiness_{pid}")
            keys.append(f"rash_cohort_stats_{pid}")
        cache.delete_many(keys)


def reconcile_academic_change(
    *,
    attempt_ids: Iterable[int] | None = None,
    test_ids: Iterable[int] | None = None,
    student_ids: Iterable[int] | None = None,
    group_ids: Iterable[int] | None = None,
    actor: Any = None,
    reason: str = "academic_reconciliation",
) -> dict[str, int]:
    """Idempotently recompute all downstream academic state for the affected scope."""
    from apps.accounts.models import EducationalXPEvent, Profile
    from apps.courses.models import HomeworkSubmission, StudentGroup
    from apps.results.models import Certificate, Result
    from apps.tests.learning_service import ENGLISH_EXAM_TYPES, released_answers
    from apps.tests.models import (
        Question,
        RashCalibration,
        RashExamPackage,
        ReviewCard,
        StudentAnswer,
        Test,
        TestAttempt,
    )
    from apps.weekly_reports.models import WeeklyGroupReport, WeeklyStudentReport

    aids = _to_id_set(attempt_ids)
    tids = _to_id_set(test_ids)
    sids = _to_id_set(student_ids)
    gids = _to_id_set(group_ids)

    now = timezone.now()
    stale_note = (reason or "academic_reconciliation").strip()[:255]

    affected_attempts = list(
        TestAttempt.objects.filter(pk__in=aids).values(
            "pk",
            "test_id",
            "student_id",
            "voided_at",
            "classroom_group_id",
            "status",
        )
    ) if aids else []

    for row in affected_attempts:
        tids.add(row["test_id"])
        sids.add(row["student_id"])
        if row["classroom_group_id"]:
            gids.add(row["classroom_group_id"])

    if sids:
        gids.update(
            StudentGroup.objects.filter(students__id__in=sids).values_list("pk", flat=True)
        )

    result_ids: set[int] = set()
    if aids or tids:
        res_qs = Result.all_objects.all()
        if aids and tids:
            res_qs = res_qs.filter(Q(attempt_id__in=aids) | Q(test_id__in=tids))
        elif aids:
            res_qs = res_qs.filter(attempt_id__in=aids)
        else:
            res_qs = res_qs.filter(test_id__in=tids)
        result_ids = set(res_qs.values_list("pk", flat=True))

    # 1. Recompute Question difficulty counters from non-preview, non-voided finished answers
    questions_recomputed = 0
    if tids:
        q_objs = list(Question.objects.select_for_update(no_key=True).filter(test_id__in=tids)
                      .only("pk", "total_attempts", "correct_attempts").order_by("pk"))
        agg_rows = {
            row["question_id"]: (row["total"], row["correct"])
            for row in StudentAnswer.objects.filter(
                question__test_id__in=tids,
                attempt__is_preview=False,
                attempt__voided_at__isnull=True,
                attempt__status__in=(TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT),
            )
            .values("question_id")
            .annotate(
                total=Count("id"),
                correct=Count("id", filter=Q(is_correct=True)),
            )
        }
        to_update: list[Question] = []
        for q in q_objs:
            new_tot, new_cor = agg_rows.get(q.pk, (0, 0))
            if q.total_attempts != new_tot or q.correct_attempts != new_cor:
                q.total_attempts = new_tot
                q.correct_attempts = new_cor
                to_update.append(q)
        if to_update:
            Question.objects.bulk_update(to_update, ["total_attempts", "correct_attempts"])
            questions_recomputed = len(to_update)

    # 2. Voided attempts -> XP reversal, homework reset, certificate revocation
    voided_attempts = [r for r in affected_attempts if r["voided_at"] is not None]
    voided_aids = {r["pk"] for r in voided_attempts}
    xp_reversed = 0
    homework_reset = 0
    certs_revoked = 0

    if voided_aids:
        voided_rids = list(
            Result.all_objects.filter(attempt_id__in=voided_aids).values_list("pk", flat=True)
        )
        homework_reset = HomeworkSubmission.objects.filter(
            Q(test_attempt_id__in=voided_aids) | Q(result_id__in=voided_rids),
        ).update(
            test_attempt=None,
            result=None,
            score=None,
            max_score=None,
            percentage=None,
            score_display="",
            grading_error="",
            status=HomeworkSubmission.Status.NOT_STARTED,
            started_at=None,
            completed_at=None,
            is_completed=False,
            attempts_count=0,
            updated_at=now,
        )

        # Revoke any active certificates tied to voided attempts/results
        Result.all_objects.filter(attempt_id__in=voided_aids, certificate_withheld=False).update(
            certificate_withheld=True
        )
        certs_revoked = Certificate.objects.filter(
            Q(result__attempt_id__in=voided_aids) | Q(result_id__in=voided_rids)
        ).exclude(status=Certificate.Status.REVOKED).update(
            status=Certificate.Status.REVOKED,
            revoked_at=now,
            revoked_by=actor if getattr(actor, "pk", None) else None,
            revocation_reason=(reason or "Linked attempt voided")[:500],
        )

        today = timezone.localdate()
        monday = today - timedelta(days=today.weekday())
        refs = [f"attempt_{aid}" for aid in voided_aids]
        xp_events = list(
            EducationalXPEvent.objects.select_for_update().filter(
                event_type="test_completed",
                reference_id__in=refs,
            )
        )
        for ev in xp_events:
            if ev.xp_amount:
                profile = Profile.objects.select_for_update().filter(user_id=ev.user_id).first()
                if profile:
                    profile.xp_points = max(0, profile.xp_points - ev.xp_amount)
                    if timezone.localtime(ev.created_at).date() >= monday:
                        profile.weekly_xp = max(0, profile.weekly_xp - ev.xp_amount)
                    profile.save(update_fields=["xp_points", "weekly_xp"])
            ev.delete()
            xp_reversed += 1

    # 3. Non-voided finished attempts -> re-sync linked homework grades & certificate validity
    homework_resynced = 0
    active_aids = [
        r["pk"]
        for r in affected_attempts
        if r["voided_at"] is None
        and r["status"] in (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT)
    ]
    non_voided_aids = [r["pk"] for r in affected_attempts if r["voided_at"] is None]
    if non_voided_aids:
        ineligible_rids = list(
            Result.all_objects.filter(attempt_id__in=non_voided_aids)
            .filter(
                Q(grading_status="pending_grading")
                | (
                    Q(is_passed=False)
                    & ~Q(scoring_version__startswith="rash:")
                )
            )
            .values_list("pk", flat=True)
        )
        if ineligible_rids:
            Result.all_objects.filter(pk__in=ineligible_rids, certificate_withheld=False).update(
                certificate_withheld=True
            )
            certs_revoked += Certificate.objects.filter(
                result_id__in=ineligible_rids,
                rash_revision__isnull=True,
            ).exclude(status=Certificate.Status.REVOKED).update(
                status=Certificate.Status.REVOKED,
                revoked_at=now,
                revoked_by=actor if getattr(actor, "pk", None) else None,
                revocation_reason=(reason or "Result no longer eligible after regrade")[:500],
            )
    if active_aids:
        linked_aids = list(
            HomeworkSubmission.objects.filter(test_attempt_id__in=active_aids)
            .values_list("test_attempt_id", flat=True)
            .distinct()
        )
        if linked_aids:
            from apps.courses.homework_service import sync_homework_for_attempt

            for aid in linked_aids:
                try:
                    with transaction.atomic():
                        sync_homework_for_attempt(aid)
                    homework_resynced += 1
                except Exception:
                    logger.warning("Homework sync failed during reconciliation: attempt=%s", aid, exc_info=True)

    # 3b. Reconcile Smart Revision cards (prune stale cards from voided/now-correct answers,
    #     and create cards for newly-wrong released answers after key corrections/regrades).
    review_cards_removed = 0
    review_cards_created = 0
    if sids and tids:
        test_meta = {
            row["pk"]: (row["subject"], row["exam_type"])
            for row in Test.objects.filter(pk__in=tids).values("pk", "subject", "exam_type")
        }
        q_to_test = dict(
            Question.objects.filter(test_id__in=tids).values_list("pk", "test_id")
        )
        if q_to_test:
            scoped_qids = set(q_to_test.keys())
            for sid in sorted(sids):
                still_wrong_qids = set(
                    released_answers(sid)
                    .filter(is_correct=False, question_id__in=scoped_qids)
                    .values_list("question_id", flat=True)
                )
                removed_count, _ = (
                    ReviewCard.objects.filter(student_id=sid, question_id__in=scoped_qids)
                    .exclude(question_id__in=still_wrong_qids)
                    .delete()
                )
                review_cards_removed += removed_count
                if still_wrong_qids:
                    existing_qids = set(
                        ReviewCard.objects.filter(student_id=sid, question_id__in=still_wrong_qids)
                        .values_list("question_id", flat=True)
                    )
                    missing_qids = sorted(still_wrong_qids - existing_qids)
                    if missing_qids:
                        new_cards = []
                        for qid in missing_qids:
                            subj, exam_type = test_meta.get(q_to_test[qid], ("uzbek", "standard"))
                            card_subject = "english" if exam_type in ENGLISH_EXAM_TYPES else subj
                            new_cards.append(
                                ReviewCard(
                                    student_id=sid,
                                    question_id=qid,
                                    subject=card_subject,
                                    due_at=now,
                                )
                            )
                        ReviewCard.objects.bulk_create(new_cards, ignore_conflicts=True)
                        review_cards_created += len(new_cards)

    # 3c. Reconcile Rash calibration eligibility for affected non-English packages
    calibration_packages_checked = 0
    calibration_drafts_flagged = 0
    package_ids: set[int] = set()
    if tids:
        from apps.tests.rash_architecture import is_english_assessment
        from apps.tests.rash_calibration import build_eligible_cohort

        packages = list(
            RashExamPackage.objects.select_related("test").filter(test_id__in=tids).order_by("pk")
        )
        for pkg in packages:
            if is_english_assessment(pkg.test):
                continue
            package_ids.add(pkg.pk)
            calibration_packages_checked += 1
            try:
                _rows, stats = build_eligible_cohort(pkg.pk)
                live_eligible = int(stats.get("eligible", 0))
            except Exception:
                logger.warning("Calibration eligibility check failed for package=%s", pkg.pk, exc_info=True)
                continue
            draft_cals = list(
                RashCalibration.objects.select_for_update().filter(
                    package_id=pkg.pk,
                    status=RashCalibration.Status.DRAFT,
                    approved_at__isnull=True,
                )
            )
            for cal in draft_cals:
                diag = dict(cal.diagnostics or {})
                drifted = cal.eligible_count != live_eligible
                prev_drifted = bool(diag.get("cohort_drifted", False))
                prev_live = diag.get("live_eligible_count")
                if prev_drifted != drifted or prev_live != live_eligible:
                    diag["cohort_drifted"] = drifted
                    diag["live_eligible_count"] = live_eligible
                    if drifted:
                        diag["drift_reason"] = stale_note
                    cal.diagnostics = diag
                    cal.save(update_fields=["diagnostics"])
                    if drifted:
                        calibration_drafts_flagged += 1

    # 4. Mark affected persisted weekly reports stale
    group_reports_stale = 0
    student_reports_stale = 0
    if gids:
        group_reports_stale = WeeklyGroupReport.objects.filter(
            group_id__in=gids, is_current=True
        ).update(is_stale=True, stale_reason=stale_note)
    if sids:
        student_reports_stale = WeeklyStudentReport.objects.filter(
            student_id__in=sids, is_current=True
        ).update(is_stale=True, stale_reason=stale_note)

    # 5. Cache invalidations on commit
    s_copy, t_copy, r_copy, p_copy = set(sids), set(tids), set(result_ids), set(package_ids)
    transaction.on_commit(lambda: _invalidate_caches(s_copy, t_copy, r_copy, p_copy))

    return {
        "questions_recomputed": questions_recomputed,
        "xp_events_reversed": xp_reversed,
        "homework_reset": homework_reset,
        "homework_resynced": homework_resynced,
        "certificates_revoked": certs_revoked,
        "review_cards_removed": review_cards_removed,
        "review_cards_created": review_cards_created,
        "calibration_packages_checked": calibration_packages_checked,
        "calibration_drafts_flagged": calibration_drafts_flagged,
        "weekly_group_reports_marked_stale": group_reports_stale,
        "weekly_student_reports_marked_stale": student_reports_stale,
    }
