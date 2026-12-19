"""Teacher Studio JSON API (``/api/v1/teacher/studio/…``).

Teachers (and platform admins) only; a teacher sees and edits only tests
they created. Errors carry a machine-readable ``code`` the UI translates.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.tests import studio_service as svc
from apps.tests.content_integrity import ContentLocked, assert_test_duplicable
from apps.tests.models import Test, TestAttempt
from apps.tests.rash_policy import assigned_teacher_q, package_for
from apps.accounts.access import is_platform_admin
from apps.tests.studio_parser import MAX_TEXT_CHARS, parse_smart_paste


class IsStudioTeacher(BasePermission):
    message = "Teacher access required."

    def has_permission(self, request, view) -> bool:
        return svc.is_teacher(request.user)


class _MediaThrottle(UserRateThrottle):
    rate = "60/hour"


def _err(e: svc.StudioError) -> Response:
    code = status.HTTP_409_CONFLICT if isinstance(e, svc.StudioConflict) else status.HTTP_400_BAD_REQUEST
    detail = str(e.extra.get("detail") or str(e))
    extra = {k: v for k, v in e.extra.items() if k != "detail"}
    return Response({"code": e.code, "detail": detail, **extra}, status=code)


def _own_test(request, test_id: int) -> Test:
    return get_object_or_404(svc.teacher_tests(request.user), id=test_id)


def _report_test(request, test_id):
    owned = svc.teacher_tests(request.user).filter(id=test_id).first()
    if owned:
        return owned
    return get_object_or_404(
        Test.objects.filter(rash_package__isnull=False).filter(
            Q(homework_assignments__group__teacher=request.user)
            | Q(homework_assignments__group__isnull=True, homework_assignments__created_by=request.user)
        ).distinct(), pk=test_id,
    )


def _reviewable_attempts(request, test, group=None):
    attempts = TestAttempt.objects.select_related("student").filter(
        test=test, is_preview=False, voided_at__isnull=True,
    ).exclude(status=TestAttempt.Status.CANCELLED)
    protected = package_for(test) is not None
    if protected and not is_platform_admin(request.user):
        attempts = attempts.filter(assigned_teacher_q(request.user))
    if group is not None:
        group_attempts = Q(classroom_assignment__group=group)
        if not protected:
            group_attempts |= Q(classroom_assignment__isnull=True, student__in=group.students.all())
        attempts = attempts.filter(group_attempts)
    return attempts


def _detail(test: Test) -> dict[str, Any]:
    blocks = svc.load_blocks(test)
    detailed = svc.validate_blocks_detailed(svc.normalize_blocks(_without_urls(blocks)), subject=test.subject)
    return {
        "test": svc.summarize_test(test),
        "blocks": blocks,
        "issues": detailed["issues"],
        "diagnostics": detailed["diagnostics"],
        "assignments": svc.assignments_for(test, teacher=test.created_by if package_for(test) else None),
        "links": svc.share_links(test),
    }


def _without_urls(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return svc._strip_block_urls(blocks)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_parse_view(request):
    text = request.data.get("text", "")
    if not isinstance(text, str) or not text.strip():
        return Response({"code": "text_required"}, status=400)
    if len(text) > MAX_TEXT_CHARS:
        return Response({"code": "text_too_long", "max": MAX_TEXT_CHARS}, status=400)
    from apps.tests.import_extract import build_report

    result = parse_smart_paste(text, str(request.data.get("section") or "GENERAL"))
    return Response({**result, "report": build_report(result["blocks"], result["warnings"])})


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_validate_view(request):
    try:
        blocks = svc.normalize_blocks(request.data.get("blocks"))
    except svc.StudioError as e:
        return _err(e)
    subject = str(request.data.get("subject") or "uzbek").strip().lower()
    return Response(svc.validate_blocks_detailed(blocks, subject=subject))


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_tests_view(request):
    if request.method == "POST":
        try:
            test = svc.save_test(request.user, request.data)
        except svc.StudioError as e:
            return _err(e)
        return Response(_detail(test), status=201)

    from django.db.models import Count, Q

    search = request.query_params.get("q", "").strip()
    status_filter = request.query_params.get("status", "").strip().lower()
    subject_filter = request.query_params.get("subject", "").strip().lower()
    category_filter = (
        request.query_params.get("category", "")
        or request.query_params.get("assessment_category", "")
    ).strip().lower()

    qs = svc.teacher_tests(request.user)
    if search:
        qs = qs.filter(Q(title__icontains=search) | Q(mock_code__icontains=search))
    if status_filter and status_filter != "all":
        qs = qs.filter(status=status_filter)
    if subject_filter and subject_filter != "all":
        qs = qs.filter(subject=subject_filter)
    if category_filter and category_filter != "all":
        qs = qs.filter(assessment_category=category_filter)

    tests = (
        qs.annotate(
            question_count=Count("questions", distinct=True),
            attempt_count=Count(
                "attempts",
                filter=Q(attempts__is_preview=False, attempts__status__in=["completed", "timeout", "pending_grading"]),
                distinct=True,
            ),
            foreign_count=Count(
                "questions", filter=~Q(questions__config__has_key="studio_type"), distinct=True
            ),
        )
        .order_by("-updated_at")[:100]
    )
    return Response(
        [
            {
                "id": t.id,
                "title": t.title,
                "subject": t.subject,
                "assessment_category": getattr(t, "assessment_category", "classroom_quiz") or "classroom_quiz",
                "status": t.status,
                "mock_code": t.mock_code or "",
                "time_limit_minutes": t.time_limit_minutes,
                "is_timed": bool(getattr(t, "has_time_limit", t.time_limit_minutes > 0)),
                "questions": t.question_count,
                "attempts": t.attempt_count,
                "is_studio": t.foreign_count == 0,
                "updated_at": t.updated_at.isoformat() if t.updated_at else None,
            }
            for t in tests
        ]
    )


@api_view(["GET", "PUT", "DELETE"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_test_detail_view(request, test_id: int):
    test = _own_test(request, test_id)
    if request.method == "DELETE":
        try:
            svc.delete_draft_test(request.user, test)
        except svc.StudioError as e:
            return _err(e)
        return Response({"deleted": True}, status=200)
    if request.method == "PUT":
        try:
            test = svc.save_test(request.user, request.data, test=test)
        except svc.StudioError as e:
            return _err(e)
    return Response(_detail(test))


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_draft_history_view(request, test_id: int):
    test = _own_test(request, test_id)
    if request.method == "POST":
        revision_id = request.data.get("revision_id")
        expected = request.data.get("expected_updated_at")
        if type(revision_id) is not int or revision_id < 1 or not isinstance(expected, str):
            return Response({"code": "invalid_draft_revision"}, status=400)
        try:
            restored = svc.restore_draft_revision(request.user, test, revision_id, expected)
        except svc.StudioError as exc:
            return _err(exc)
        return Response(_detail(restored))

    history = test.studio_draft_revisions.order_by("-pk").values("id", "created_at", "snapshot__title")[:svc.MAX_DRAFT_REVISIONS]
    return Response({"revisions": [
        {"id": entry["id"], "created_at": entry["created_at"], "title": entry["snapshot__title"]}
        for entry in history
    ]})


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_duplicate_view(request, test_id: int):
    test = _own_test(request, test_id)
    try:
        new_test = svc.duplicate_test(request.user, test, reorder_questions=request.data.get("reorder_questions") is True)
    except svc.StudioError as e:
        return _err(e)
    return Response(_detail(new_test), status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_export_view(request, test_id: int):
    from django.http import HttpResponse

    test = _own_test(request, test_id)
    try:
        assert_test_duplicable(test)
    except ContentLocked as exc:
        return Response(exc.payload(), status=409)
    csv_data = svc.export_test_questions_csv(test)
    response = HttpResponse(csv_data, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="test_{test.id}_questions.csv"'
    return response


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def studio_import_file_view(request):
    """Smart Import Pro: CSV/XLSX/DOCX/text-PDF/plain text → preview only (nothing saved)."""
    from apps.tests.import_extract import MAX_UPLOAD_BYTES

    section = str(request.data.get("section") or "GENERAL")
    upload = request.FILES.get("file")
    if upload is not None:
        if upload.size and upload.size > MAX_UPLOAD_BYTES:
            return Response({"code": "file_too_large", "limit_mb": MAX_UPLOAD_BYTES // (1024 * 1024)}, status=400)
        data = upload.read(MAX_UPLOAD_BYTES + 1)
        name = upload.name or ""
    elif "content" in request.data:
        import json as _json

        raw_payload = request.data["content"]
        if isinstance(raw_payload, (dict, list)):
            raw_content = _json.dumps(raw_payload, ensure_ascii=False)
        else:
            raw_content = str(raw_payload)
        data = raw_content.encode("utf-8")
        stripped = raw_content.lstrip("\ufeff \t\r\n")
        if stripped.startswith("{") or stripped.startswith("["):
            name = str(request.data.get("filename") or "").strip() or "pasted.json"
        else:
            first_line = stripped.splitlines()[0].lower() if stripped else ""
            looks_delimited = any(tok in first_line for tok in ("question", "savol", "вопрос", "choice_a", "\t", ";"))
            name = str(request.data.get("filename") or "").strip() or ("pasted.csv" if looks_delimited else "pasted.txt")
    else:
        return Response({"code": "file_or_content_required"}, status=400)
    try:
        result = svc.import_test_file(data, name, default_section=section)
    except svc.StudioError as e:
        return _err(e)
    return Response(result, status=200)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_publish_view(request, test_id: int):
    test = _own_test(request, test_id)
    ok, issues = svc.publish_test(test, actor=request.user)
    if not ok:
        return Response({"code": "invalid", "issues": issues}, status=400)
    test.refresh_from_db()
    return Response(_detail(test))


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_assign_view(request, test_id: int):
    test = svc.teacher_tests(request.user).filter(pk=test_id).first()
    if not test:
        test = get_object_or_404(Test.objects.filter(
            rash_package__classroom_distribution_confirmed=True, rash_package__published_at__isnull=False,
            rash_package__superseded_at__isnull=True, status=Test.Status.PUBLISHED,
        ), pk=test_id)
    try:
        group_ids = request.data.get("group_ids")
        student_ids = request.data.get("student_ids")
        if isinstance(group_ids, list) or isinstance(student_ids, list):
            payload = svc.assign_test_targets(
                user=request.user,
                test=test,
                group_id=request.data.get("group_id"),
                group_ids=group_ids if isinstance(group_ids, list) else None,
                student_id=request.data.get("student_id"),
                student_ids=student_ids if isinstance(student_ids, list) else None,
                due_at=request.data.get("due_at"),
                time_limit_minutes=request.data.get("time_limit_minutes"),
                max_attempts=request.data.get("max_attempts"),
                idempotency_key=request.data.get("idempotency_key"),
                available_from=request.data.get("available_from"),
                show_results_immediately=request.data.get("show_results_immediately"),
                unlock_retake=bool(request.data.get("unlock_retake", False)),
            )
        else:
            payload = svc.assign_test(
                user=request.user,
                test=test,
                group_id=request.data.get("group_id"),
                due_at=request.data.get("due_at"),
                student_id=request.data.get("student_id"),
                time_limit_minutes=request.data.get("time_limit_minutes"),
                max_attempts=request.data.get("max_attempts"),
                idempotency_key=request.data.get("idempotency_key"),
                available_from=request.data.get("available_from"),
                show_results_immediately=request.data.get("show_results_immediately"),
                unlock_retake=bool(request.data.get("unlock_retake", False)),
            )
    except svc.StudioError as e:
        return _err(e)
    return Response(payload, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_rash_library_view(request):
    from apps.tests.models import RashExamPackage

    packages = RashExamPackage.objects.filter(
        classroom_distribution_confirmed=True, distribution_confirmed=True, review_confirmed=True,
        editorial_issues=[], superseded_at__isnull=True, published_at__isnull=False, test__status=Test.Status.PUBLISHED,
    ).select_related("test")
    return Response([
        {"id": package.test_id, "title": package.test.title, "links": svc.share_links(package.test),
         "assignments": svc.assignments_for(package.test, teacher=request.user)}
        for package in packages
    ])


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_analysis_view(request, test_id: int):
    test = _report_test(request, test_id)
    group = None
    group_id = request.query_params.get("group")
    if group_id:
        from apps.courses.models import StudentGroup

        try:
            group = svc.teacher_groups(request.user).get(id=int(group_id))
        except (TypeError, ValueError, StudentGroup.DoesNotExist):
            return Response({"code": "group_not_found"}, status=404)
    staff = None if is_platform_admin(request.user) else request.user
    data = svc.item_analysis(test, group=group, teacher=staff)
    data["assignments"] = svc.assignments_for(test) if not package_for(test) or staff is None else []
    return Response(data)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
@parser_classes([MultiPartParser, FormParser, JSONParser])
@throttle_classes([_MediaThrottle])
def studio_media_view(request):
    upload = request.FILES.get("file")
    if upload is None:
        return Response({"code": "file_required"}, status=400)
    try:
        stored = svc.store_media(upload, str(request.data.get("kind") or ""))
    except svc.StudioError as e:
        return _err(e)
    return Response(stored, status=201)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_package_validate_view(request):
    from apps.tests.package_service import validate_exam_package

    allow_keyless = str(request.query_params.get("template") or request.data.get("isTemplate") or "").lower() in ("1", "true")
    report = validate_exam_package(request.data, allow_keyless=allow_keyless)
    return Response(report, status=200 if report["valid"] else 400)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_package_import_view(request):
    from apps.tests.package_service import PackageValidationError, import_exam_package

    allow_keyless = str(request.query_params.get("template") or request.data.get("isTemplate") or "").lower() in ("1", "true")
    try:
        test = import_exam_package(request.user, request.data, allow_keyless=allow_keyless)
    except PackageValidationError as exc:
        return Response({"code": "package_invalid", "errors": exc.errors}, status=400)
    return Response(_detail(test), status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_package_export_view(request, test_id: int):
    from apps.tests.package_service import export_exam_package

    test = _own_test(request, test_id)
    try:
        assert_test_duplicable(test)
    except ContentLocked as exc:
        return Response(exc.payload(), status=409)
    as_template = str(request.query_params.get("template") or "").lower() in ("1", "true")
    return Response(export_exam_package(test, template=as_template), status=200)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_readiness_view(request, test_id: int):
    from apps.tests.package_service import check_mock_publish_readiness

    test = _own_test(request, test_id)
    issues = check_mock_publish_readiness(test)
    return Response({"ready": len(issues) == 0, "issues": issues}, status=200)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_question_bank_view(request):
    exclude = request.GET.get("exclude_test")
    return Response({"results": svc.question_bank(
        request.user,
        subject=(request.GET.get("subject") or "")[:20],
        query=request.GET.get("q") or "",
        block_type=(request.GET.get("type") or "")[:20],
        topic=(request.GET.get("topic") or "")[:40],
        exclude_test=int(exclude) if exclude and exclude.isdecimal() and len(exclude) < 12 else None,
    )})


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def exam_profiles_view(request):
    """Versioned National Certificate and Attestation profiles with their sources."""
    from apps.tests.exam_profiles import list_profiles

    track = request.GET.get("track")
    return Response({"profiles": list_profiles(track if track in ("national_certificate", "attestation") else None)})


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_profile_check_view(request, test_id: int):
    """Compare a teacher's test with the official (or practice) exam profile."""
    from apps.tests.exam_profiles import check_test, get_profile, profile_for_test

    test = _own_test(request, test_id)
    key = request.GET.get("profile")
    profile = get_profile(key) if key else profile_for_test(test)
    if profile is None:
        return Response({"profile": None, "matches": None, "issues": []})
    return Response(check_test(test, profile))


def _analytics_scope(request, test_id: int):
    test = _report_test(request, test_id)
    group = None
    group_id = request.query_params.get("group")
    if group_id:
        from apps.courses.models import StudentGroup

        try:
            group = svc.teacher_groups(request.user).get(id=int(group_id))
        except (TypeError, ValueError, StudentGroup.DoesNotExist):
            return test, None, Response({"code": "group_not_found"}, status=404)
    return test, group, None


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_exam_report_view(request, test_id: int):
    """Completion, distributions, option analysis and most-missed questions for the teacher's test."""
    from apps.tests.exam_analytics import exam_report

    test, group, error = _analytics_scope(request, test_id)
    if error:
        return error
    return Response(exam_report(test, group, teacher=None if is_platform_admin(request.user) else request.user))


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_student_review_view(request, test_id: int, attempt_id: int):
    """Every question of one student's attempt with the student's answer and the key."""
    from apps.tests.exam_analytics import student_review

    test, group, error = _analytics_scope(request, test_id)
    if error:
        return error
    attempts = _reviewable_attempts(request, test, group)
    attempt = get_object_or_404(attempts, pk=attempt_id)
    if attempt.status == TestAttempt.Status.IN_PROGRESS:
        return Response({"code": "rash_attempt_in_progress"}, status=409)
    recent = (
        attempts.filter(student_id=attempt.student_id).exclude(status=TestAttempt.Status.IN_PROGRESS)
        .order_by("-started_at", "-pk").values("id", "started_at")[:100]
    )
    return Response({**student_review(test, attempt), "recent_attempts": list(recent)})


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_exam_export_view(request, test_id: int):
    """?type=csv|xlsx|pdf [&group=id] [&attempt=id] — group or individual report."""
    from django.http import HttpResponse

    from apps.tests.exam_analytics import exam_report, export, student_review

    fmt = request.query_params.get("type", "csv")
    if fmt not in ("csv", "xlsx", "pdf"):
        return Response({"code": "bad_format"}, status=400)
    test, group, error = _analytics_scope(request, test_id)
    if error:
        return error
    attempt_id = request.query_params.get("attempt")
    if attempt_id:
        try:
            attempt = _reviewable_attempts(request, test, group).get(pk=int(attempt_id))
        except (TypeError, ValueError, TestAttempt.DoesNotExist):
            return Response({"code": "attempt_not_found"}, status=404)
        if attempt.status == TestAttempt.Status.IN_PROGRESS:
            return Response({"code": "rash_attempt_in_progress"}, status=409)
        review = student_review(test, attempt)
        content, ctype, ext = export("student", fmt, f"{test.title} — {review['student']}", review)
        name = f"test-{test.pk}-attempt-{attempt.pk}.{ext}"
    else:
        content, ctype, ext = export(
            "group", fmt, test.title, exam_report(test, group, teacher=None if is_platform_admin(request.user) else request.user),
        )
        name = f"test-{test.pk}-report.{ext}"
    response = HttpResponse(content, content_type=ctype)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "private, no-store"
    return response


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_print_view(request, test_id: int):
    """?kind=paper|sheet|key — printable PDFs for the teacher's own test (key is a separate document)."""
    from django.http import HttpResponse

    from apps.tests.print_service import KINDS, version_code

    kind = request.query_params.get("kind", "paper")
    if kind not in KINDS:
        return Response({"code": "bad_kind"}, status=400)
    test = _own_test(request, test_id)
    try:
        content = KINDS[kind](test)
    except RuntimeError as exc:
        return Response({"code": "font_missing", "detail": str(exc)}, status=503)
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{version_code(test)}-{kind}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_convert_to_rash_view(request, test_id: int):
    """Non-destructively convert an owned legacy Uzbek test into a draft RASH package."""
    from apps.tests.rash_architecture import UzbekRashModeError, convert_legacy_uzbek_test_to_rash

    test = _own_test(request, test_id)
    mode = str(request.data.get("mode") or "practice").strip().lower()
    dry_run = bool(request.data.get("dry_run", True))
    try:
        report = convert_legacy_uzbek_test_to_rash(
            test,
            request.user,
            mode=mode,
            dry_run=dry_run,
            essay_title=str(request.data.get("essay_title") or ""),
            essay_prompt=str(request.data.get("essay_prompt") or ""),
        )
    except UzbekRashModeError as exc:
        return Response({"code": exc.code, "detail": str(exc)}, status=400)
    return Response(report, status=200 if dry_run else 201)


@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_rash_revisions_view(request, test_id: int):
    """GET: list RASH revision history. POST: create a new editable draft revision from a published RASH exam."""
    from apps.tests.rash_architecture import UzbekRashModeError, create_rash_revision, list_rash_revisions

    test = _own_test(request, test_id)
    if request.method == "GET":
        return Response({"revisions": list_rash_revisions(test)})
    try:
        new_test, new_pkg = create_rash_revision(
            test,
            request.user,
            reason=str(request.data.get("reason") or ""),
            new_revision=str(request.data.get("revision") or ""),
        )
    except UzbekRashModeError as exc:
        return Response({"code": exc.code, "detail": str(exc)}, status=409)
    return Response({
        "test_id": new_test.pk,
        "package_id": new_pkg.pk,
        "revision": new_pkg.revision,
        "revisions": list_rash_revisions(new_test),
    }, status=201)


# ---------------------------------------------------------------------------
# Phase 2B — Teacher Fast Paster & Smart Builder 3.0 Endpoints
# ---------------------------------------------------------------------------
@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_fast_paste_preview_view(request):
    """Deterministic (<100ms, 0 AI) Word/Telegram fast paste + optional bulk answer-key reconciliation."""
    from apps.tests.fast_paster import fast_paste_preview

    raw_text = request.data.get("text", "")
    answer_key_text = request.data.get("answer_key", "")
    if not isinstance(raw_text, str):
        return Response({"code": "text_required"}, status=400)
    if answer_key_text is not None and not isinstance(answer_key_text, str):
        return Response({"code": "invalid_answer_key"}, status=400)
    subject = str(request.data.get("subject") or "uzbek").strip().lower()
    section = str(request.data.get("section") or "GENERAL").strip().upper()
    auto_format_chem = bool(request.data.get("auto_format_chemistry", False))
    rash_mode = bool(request.data.get("rash_mode", False))
    try:
        result = fast_paste_preview(
            raw_text,
            answer_key_text=answer_key_text or "",
            subject=subject,
            section=section,
            auto_format_chemistry=auto_format_chem,
            rash_mode=rash_mode,
        )
    except svc.StudioError as exc:
        return _err(exc)
    return Response(result, status=200)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_format_chemistry_view(request):
    """Format plain-text chemistry notation or editor blocks cleanly into Unicode formulas & arrows."""
    from apps.tests.chemistry_formatter import format_chemistry_blocks, format_chemistry_text

    if "blocks" in request.data and isinstance(request.data.get("blocks"), list):
        return Response(format_chemistry_blocks(request.data["blocks"]), status=200)
    text = request.data.get("text")
    if not isinstance(text, str):
        return Response({"code": "text_required"}, status=400)
    if len(text) > MAX_TEXT_CHARS:
        return Response({"code": "text_too_long", "max": MAX_TEXT_CHARS}, status=400)
    return Response(format_chemistry_text(text), status=200)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
@parser_classes([MultiPartParser, FormParser])
def studio_clipboard_image_view(request):
    """Direct Ctrl+V clipboard screenshot/diagram upload with strict magic-byte & Pillow EXIF-strip validation."""
    upload = request.FILES.get("file") or request.FILES.get("image")
    if upload is None:
        return Response({"code": "file_required"}, status=400)
    raw_test_id = request.data.get("test_id")
    test_id: int | None = None
    if raw_test_id not in (None, ""):
        try:
            test_id = int(raw_test_id)
        except (TypeError, ValueError):
            return Response({"code": "invalid_test_id"}, status=400)
    target = str(request.data.get("target") or "question").strip().lower()
    try:
        payload = svc.store_clipboard_image(request.user, upload, test_id=test_id, target=target)
    except svc.StudioError as exc:
        if exc.code == "not_found":
            return Response({"code": "not_found"}, status=404)
        return _err(exc)
    return Response(payload, status=201)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_templates_view(request):
    """Subject-specific Smart Builder 3.0 templates & topic taxonomies across all 5 subjects."""
    subject = (request.GET.get("subject") or "").strip().lower() or None
    try:
        return Response(svc.subject_templates(subject), status=200)
    except svc.StudioError as exc:
        return _err(exc)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_link_passage_view(request, test_id: int):
    """Atomically attach ONE shared passage to a question range (e.g. Q15–Q20) without duplicating text."""
    _own_test(request, test_id)
    try:
        out = svc.link_shared_passage(
            request.user,
            test_id,
            passage_title=str(request.data.get("title") or request.data.get("passage_title") or ""),
            passage_text=str(request.data.get("passage") or request.data.get("passage_text") or ""),
            question_numbers=request.data.get("question_numbers"),
            from_question=request.data.get("from_question"),
            to_question=request.data.get("to_question"),
            stimulus_ref=str(request.data.get("stimulus_ref") or ""),
            section=request.data.get("section"),
        )
    except svc.StudioError as exc:
        return _err(exc)
    return Response(out, status=200)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_reorder_questions_view(request, test_id: int):
    """Reorder questions via drag-and-drop or keyboard move while preserving keys and passages."""
    _own_test(request, test_id)
    try:
        out = svc.reorder_test_questions(request.user, test_id, order=request.data.get("order"))
    except svc.StudioError as exc:
        return _err(exc)
    return Response(out, status=200)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_duplicate_question_view(request, test_id: int):
    """Duplicate a single question card right after the source and renumber sequentially."""
    _own_test(request, test_id)
    try:
        out = svc.duplicate_test_question(
            request.user,
            test_id,
            question_number=request.data.get("question_number"),
        )
    except svc.StudioError as exc:
        return _err(exc)
    return Response(out, status=200)


@api_view(["POST"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_bulk_edit_view(request, test_id: int):
    """Atomically apply points/topic/explanation/section/delete to a list of question numbers."""
    _own_test(request, test_id)
    try:
        out = svc.bulk_edit_test_questions(
            request.user,
            test_id,
            question_numbers=request.data.get("question_numbers"),
            updates=request.data.get("updates"),
        )
    except svc.StudioError as exc:
        return _err(exc)
    return Response(out, status=200)


@api_view(["GET"])
@permission_classes([IsAuthenticated, IsStudioTeacher])
def studio_live_preview_view(request, test_id: int):
    """Return exact student-facing Live Preview payload (strictly zero answer keys leaked)."""
    _own_test(request, test_id)
    try:
        out = svc.live_student_preview(request.user, test_id)
    except svc.StudioError as exc:
        return _err(exc)
    return Response(out, status=200)

