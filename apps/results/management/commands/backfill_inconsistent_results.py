"""
Safe read-only-by-default audit & repair command for historical attempt/result inconsistencies.

Usage:
    # Default read-only dry-run (0 DB writes)
    python manage.py backfill_inconsistent_results
    python manage.py backfill_inconsistent_results --format=json
    python manage.py backfill_inconsistent_results --subject=uzbek --json

    # Explicit opt-in repair (NEVER run blindly on production without reviewing dry-run output)
    python manage.py backfill_inconsistent_results --apply --format=json
"""

from __future__ import annotations

import json
import logging
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)


def _extract_speaking_ids(media_state: Any) -> list[int]:
    if not isinstance(media_state, dict):
        return []
    spk_map = media_state.get("speaking_submissions")
    if not isinstance(spk_map, dict):
        return []
    ids: list[int] = []
    for raw in spk_map.values():
        if isinstance(raw, dict):
            sid = raw.get("submission_id")
            if str(sid or "").isdigit():
                ids.append(int(sid))
        elif str(raw or "").isdigit():
            ids.append(int(raw))
    return ids


def _attempt_has_pending_grading(attempt: Any) -> bool:
    """Return True if any linked written essay or speaking submission is still ungraded."""
    from apps.essays.services import essay_has_grade_result
    from apps.tests.models import ExamWrittenBridge

    bridges = list(
        ExamWrittenBridge.objects.select_related("essay_submission").filter(attempt_id=attempt.pk)
    )
    for bridge in bridges:
        if bridge.essay_submission is None or not essay_has_grade_result(bridge.essay_submission):
            return True

    spk_ids = _extract_speaking_ids(attempt.media_state)
    if spk_ids:
        from apps.speaking.models import SpeakingSubmission

        subs = list(SpeakingSubmission.objects.filter(pk__in=spk_ids))
        if len(subs) < len(set(spk_ids)):
            return True
        for spk in subs:
            done = spk.status == SpeakingSubmission.Status.COMPLETED and (
                spk.final_score is not None
                or spk.overall_band is not None
                or spk.teacher_score is not None
            )
            if not done:
                return True
    return False


def audit_inconsistent_results(
    *,
    apply: bool = False,
    subject: str = "",
    limit: int | None = None,
    sample_limit: int = 50,
) -> dict[str, Any]:
    """Scan (and optionally repair when ``apply=True``) inconsistent attempts, results, and certificates."""
    from apps.results.models import VOIDED, Certificate, Result
    from apps.tests.models import TestAttempt
    from apps.tests.reconciliation import reconcile_academic_change
    from apps.tests.services import SubmitAttemptService

    clean_subject = (subject or "").strip().lower()
    attempt_qs = TestAttempt.objects.select_related("test", "student").order_by("pk")
    result_qs = Result.all_objects.select_related("attempt", "test", "student").order_by("pk")
    cert_qs = Certificate.objects.select_related("result", "result__attempt", "test").order_by("pk")

    if clean_subject:
        attempt_qs = attempt_qs.filter(test__subject=clean_subject)
        result_qs = result_qs.filter(test__subject=clean_subject)
        cert_qs = cert_qs.filter(test__subject=clean_subject)

    if limit is not None and limit > 0:
        attempt_qs = attempt_qs[:limit]
        result_qs = result_qs[:limit]
        cert_qs = cert_qs[:limit]

    attempts = list(attempt_qs)
    results = list(result_qs)
    certs = list(cert_qs)
    results_by_attempt_id = {r.attempt_id: r for r in results}

    counts = {
        "stale_pending_grading": 0,
        "status_mismatch": 0,
        "orphaned_completed_attempts": 0,
        "score_mismatch": 0,
        "invalid_active_certificates": 0,
    }
    repaired_breakdown = {k: 0 for k in counts}
    samples: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    reconcile_attempts: set[int] = set()
    reconcile_tests: set[int] = set()
    reconcile_students: set[int] = set()

    def _record(category: str, *, attempt_id: int | None = None, result_id: int | None = None,
                certificate_id: int | None = None, subj: str = "", detail: str = "") -> None:
        counts[category] += 1
        if len(samples) < sample_limit:
            samples.append(
                {
                    "category": category,
                    "attempt_id": attempt_id,
                    "result_id": result_id,
                    "certificate_id": certificate_id,
                    "subject": subj,
                    "detail": detail,
                }
            )

    # 1. Orphaned completed/timeout attempts missing a Result row & stale pending_grading
    for att in attempts:
        res = results_by_attempt_id.get(att.pk)
        subj = getattr(att.test, "subject", "") or ""
        is_voided = att.voided_at is not None or att.status == TestAttempt.Status.CANCELLED

        if (
            not is_voided
            and not att.is_preview
            and att.status in (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT)
            and res is None
        ):
            _record(
                "orphaned_completed_attempts",
                attempt_id=att.pk,
                subj=subj,
                detail=f"attempt.status={att.status} has no Result row",
            )
            if apply:
                try:
                    with transaction.atomic():
                        locked = (
                            TestAttempt.objects.select_related("test", "test__course", "test__rash_package")
                            .select_for_update(of=("self",))
                            .get(pk=att.pk)
                        )
                        orig_status = locked.status
                        orig_completed_at = locked.completed_at
                        locked.is_preview = True
                        try:
                            outcome = SubmitAttemptService._grade_attempt(locked)
                        finally:
                            locked.is_preview = False
                        restore = {}
                        if orig_completed_at is not None:
                            restore["completed_at"] = orig_completed_at
                        if outcome.grading_status == "graded":
                            restore["status"] = orig_status
                        if restore:
                            TestAttempt.objects.filter(pk=locked.pk).update(**restore)
                    repaired_breakdown["orphaned_completed_attempts"] += 1
                    reconcile_attempts.add(att.pk)
                    reconcile_tests.add(att.test_id)
                    reconcile_students.add(att.student_id)
                except Exception as exc:
                    errors.append({"category": "orphaned_completed_attempts", "attempt_id": att.pk, "error": str(exc)})
            continue

        if not is_voided and (
            att.status == TestAttempt.Status.PENDING_GRADING
            or (res is not None and res.grading_status == "pending_grading")
        ):
            if not _attempt_has_pending_grading(att):
                _record(
                    "stale_pending_grading",
                    attempt_id=att.pk,
                    result_id=res.pk if res else None,
                    subj=subj,
                    detail="All linked written/speaking items are already graded (or none pending)",
                )
                if apply:
                    try:
                        with transaction.atomic():
                            locked = (
                                TestAttempt.objects.select_related("test", "test__course", "test__rash_package")
                                .select_for_update(of=("self",))
                                .get(pk=att.pk)
                            )
                            if locked.status == TestAttempt.Status.PENDING_GRADING:
                                SubmitAttemptService.finalize_pending_grading(locked.pk, locked.student)
                            else:
                                locked.is_preview = True
                                try:
                                    SubmitAttemptService._grade_attempt(locked)
                                finally:
                                    locked.is_preview = False
                        repaired_breakdown["stale_pending_grading"] += 1
                        reconcile_attempts.add(att.pk)
                        reconcile_tests.add(att.test_id)
                        reconcile_students.add(att.student_id)
                    except Exception as exc:
                        errors.append({"category": "stale_pending_grading", "attempt_id": att.pk, "error": str(exc)})
                continue

    # 2. Status & score mismatches between TestAttempt and Result
    for res in results:
        att = res.attempt
        subj = getattr(res.test, "subject", "") or ""
        att_voided = att.voided_at is not None or att.status == TestAttempt.Status.CANCELLED
        res_voided = res.grading_status == VOIDED

        mismatch_detail = ""
        if att_voided and not res_voided:
            mismatch_detail = f"attempt voided/cancelled ({att.status}) but result.grading_status={res.grading_status}"
        elif res_voided and not att_voided:
            mismatch_detail = f"result.grading_status=voided but attempt.status={att.status}"
        elif not att_voided and not res_voided:
            if att.status in (TestAttempt.Status.COMPLETED, TestAttempt.Status.TIMEOUT) and res.grading_status == "pending_grading":
                mismatch_detail = f"attempt.status={att.status} but result.grading_status=pending_grading"
            elif att.status == TestAttempt.Status.PENDING_GRADING and res.grading_status == "graded":
                mismatch_detail = "attempt.status=pending_grading but result.grading_status=graded"

        if mismatch_detail:
            _record(
                "status_mismatch",
                attempt_id=att.pk,
                result_id=res.pk,
                subj=subj,
                detail=mismatch_detail,
            )
            if apply:
                try:
                    now = timezone.now()
                    with transaction.atomic():
                        if att_voided or res_voided:
                            TestAttempt.objects.filter(pk=att.pk).update(
                                status=TestAttempt.Status.CANCELLED,
                                voided_at=att.voided_at or now,
                                is_passed=False,
                            )
                            Result.all_objects.filter(pk=res.pk).update(
                                grading_status=VOIDED,
                                is_passed=False,
                                certificate_withheld=True,
                            )
                        elif _attempt_has_pending_grading(att):
                            TestAttempt.objects.filter(pk=att.pk).update(
                                status=TestAttempt.Status.PENDING_GRADING,
                                is_passed=False,
                            )
                            Result.all_objects.filter(pk=res.pk).update(
                                grading_status="pending_grading",
                                is_passed=False,
                            )
                        else:
                            TestAttempt.objects.filter(pk=att.pk).update(
                                status=TestAttempt.Status.COMPLETED
                                if att.status == TestAttempt.Status.PENDING_GRADING
                                else att.status,
                                completed_at=att.completed_at or now,
                            )
                            Result.all_objects.filter(pk=res.pk).update(grading_status="graded")
                    repaired_breakdown["status_mismatch"] += 1
                    reconcile_attempts.add(att.pk)
                    reconcile_tests.add(att.test_id)
                    reconcile_students.add(att.student_id)
                except Exception as exc:
                    errors.append({"category": "status_mismatch", "result_id": res.pk, "error": str(exc)})
            continue

        if (
            not att_voided
            and not res_voided
            and res.grading_status == "graded"
            and not (res.scoring_version or "").startswith("rash:")
            and (
                att.score != res.score
                or att.percentage != res.percentage
                or att.is_passed != res.is_passed
            )
        ):
            _record(
                "score_mismatch",
                attempt_id=att.pk,
                result_id=res.pk,
                subj=subj,
                detail=(
                    f"attempt=({att.score}, {att.percentage}%, passed={att.is_passed}) "
                    f"vs result=({res.score}, {res.percentage}%, passed={res.is_passed})"
                ),
            )
            if apply:
                try:
                    with transaction.atomic():
                        Result.all_objects.filter(pk=res.pk).update(
                            score=att.score,
                            percentage=att.percentage,
                            is_passed=att.is_passed,
                        )
                    repaired_breakdown["score_mismatch"] += 1
                    reconcile_attempts.add(att.pk)
                    reconcile_tests.add(att.test_id)
                    reconcile_students.add(att.student_id)
                except Exception as exc:
                    errors.append({"category": "score_mismatch", "result_id": res.pk, "error": str(exc)})

    # 3. Invalid active certificates
    for cert in certs:
        if cert.status != Certificate.Status.GENERATED:
            continue
        res = cert.result
        att = getattr(res, "attempt", None)
        subj = getattr(cert.test, "subject", "") or ""
        is_rash_cert = bool(cert.rash_revision_id or (res.scoring_version or "").startswith("rash:"))
        invalid_reason = ""
        if att is not None and (att.voided_at is not None or att.status == TestAttempt.Status.CANCELLED):
            invalid_reason = "linked attempt is voided/cancelled"
        elif res.grading_status in (VOIDED, "pending_grading"):
            invalid_reason = f"linked result.grading_status={res.grading_status}"
        elif res.certificate_withheld:
            invalid_reason = "linked result has certificate_withheld=True"
        elif not is_rash_cert and not res.is_passed:
            invalid_reason = "linked non-RASH result has is_passed=False"

        if invalid_reason:
            _record(
                "invalid_active_certificates",
                attempt_id=att.pk if att else None,
                result_id=res.pk,
                certificate_id=cert.pk,
                subj=subj,
                detail=invalid_reason,
            )
            if apply:
                try:
                    now = timezone.now()
                    with transaction.atomic():
                        Certificate.objects.filter(pk=cert.pk).update(
                            status=Certificate.Status.REVOKED,
                            revoked_at=now,
                            revocation_reason=f"Backfill integrity audit: {invalid_reason}"[:500],
                        )
                        Result.all_objects.filter(pk=res.pk).update(certificate_withheld=True)
                    repaired_breakdown["invalid_active_certificates"] += 1
                except Exception as exc:
                    errors.append(
                        {"category": "invalid_active_certificates", "certificate_id": cert.pk, "error": str(exc)}
                    )

    if apply and reconcile_attempts:
        reconcile_academic_change(
            attempt_ids=reconcile_attempts,
            test_ids=reconcile_tests,
            student_ids=reconcile_students,
            reason="backfill_inconsistent_results",
        )

    return {
        "mode": "apply" if apply else "dry_run",
        "subject_filter": clean_subject or "all",
        "checked_attempts": len(attempts),
        "checked_results": len(results),
        "checked_certificates": len(certs),
        "counts": counts,
        "total_inconsistent": sum(counts.values()),
        "repaired_count": sum(repaired_breakdown.values()),
        "repaired_breakdown": repaired_breakdown,
        "errors": errors,
        "samples": samples,
    }


class Command(BaseCommand):
    help = (
        "Detect (and with explicit --apply, repair) historical inconsistent pending_grading, "
        "orphaned, mismatched, or invalid-certificate results. Defaults to read-only --dry-run."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=False,
            help="Explicit read-only dry-run mode (default behavior when --apply is omitted).",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            default=False,
            help="Apply transactional repairs. Omit for safe read-only dry-run.",
        )
        parser.add_argument(
            "--format",
            choices=("text", "json"),
            default="text",
            help="Output summary format (text or json).",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            default=False,
            help="Shorthand for --format=json.",
        )
        parser.add_argument(
            "--subject",
            type=str,
            default="",
            help="Optional subject filter (uzbek, chemistry, biology, law, english).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Optional maximum rows per entity to scan.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        if options["dry_run"] and options["apply"]:
            raise CommandError("Cannot combine --dry-run and --apply.")

        apply_mode = bool(options["apply"])
        output_format = "json" if options["json"] else options["format"]
        summary = audit_inconsistent_results(
            apply=apply_mode,
            subject=options["subject"],
            limit=options["limit"],
        )

        if output_format == "json":
            self.stdout.write(json.dumps(summary, indent=2, sort_keys=True))
            return

        lines = [
            f"=== Backfill Inconsistent Results ({summary['mode'].upper()}) ===",
            f"Subject filter       : {summary['subject_filter']}",
            f"Checked attempts     : {summary['checked_attempts']}",
            f"Checked results      : {summary['checked_results']}",
            f"Checked certificates : {summary['checked_certificates']}",
            f"Total inconsistent   : {summary['total_inconsistent']}",
            f"Repaired             : {summary['repaired_count']}",
            "Breakdown:",
        ]
        for key, value in summary["counts"].items():
            lines.append(f"  - {key}: detected={value}, repaired={summary['repaired_breakdown'][key]}")
        if summary["samples"]:
            lines.append("Samples:")
            for sample in summary["samples"][:20]:
                lines.append(
                    f"  * [{sample['category']}] subject={sample['subject']} "
                    f"attempt={sample['attempt_id']} result={sample['result_id']} "
                    f"cert={sample['certificate_id']}: {sample['detail']}"
                )
        if summary["errors"]:
            lines.append(f"Errors: {len(summary['errors'])}")
        self.stdout.write("\n".join(lines))
