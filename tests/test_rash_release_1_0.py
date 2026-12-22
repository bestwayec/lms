"""Comprehensive RASH Complete 1.0 engineering release verification suite.

Covers all 20 synthetic end-to-end lifecycle steps plus RASH-only Uzbek mode
enforcement, safe legacy Uzbek conversion, Smart RASH Builder 2.0, Universal RASH
Import (JSON/TXT/PDF/DOCX + separate keys + dry-run + rollback), examination
revision control, classroom entitlement edge cases, Essay Review Studio 2.0
(inline annotations, criterion feedback, exceptional decisions, multi-reviewer,
private supporting evidence), Calibration Administration + impact preview +
recalculation, Student Mistake Notebook + Retry Mistakes, Live Classroom 6 states,
Advanced Teacher Workspace + PDF/XLSX exports, Certificate Center, Release
Readiness Dashboard, and Telegram 2.0 configurable summaries.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from reportlab.pdfgen.canvas import Canvas
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.certificates.services.generation import generate_certificate
from apps.courses.models import Homework, StudentGroup
from apps.essays.models import EssayReviewerAssessment, EssaySubmission
from apps.notifications.models import OutboxMessage
from apps.notifications.outbox import render as render_outbox
from apps.notifications.rash_cards import render_group_summary
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.results.models import Certificate, Result
from apps.tests.mock_service import _get_or_create_mock_course
from apps.tests.models import (
    Choice,
    ExamWrittenBridge,
    Question,
    RashCalibration,
    RashExamPackage,
    RashImportRecord,
    Test,
    TestAttempt,
)
from apps.tests.rash_calibration import approve_calibration, store_calibration
from apps.tests.rash_policy import resolve_scoring_policy
from apps.tests.rash_results import scale_mock_result, update_rash_result
from apps.tests.services import SaveAnswerService, SubmitAttemptService

SAMPLE_MANIFEST_PATH = Path(__file__).resolve().parent.parent / "docs" / "examples" / "rash_synthetic_manifest.json"


def _load_sample_manifest() -> dict:
    return json.loads(SAMPLE_MANIFEST_PATH.read_text(encoding="utf-8"))


def _client(user=None) -> APIClient:
    c = APIClient()
    if user is not None:
        c.force_authenticate(user)
    return c


def _make_docx_bytes(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        paragraphs = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.splitlines())
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{paragraphs}</w:body></w:document>"
        )
        zf.writestr("word/document.xml", xml.encode("utf-8"))
    return buf.getvalue()


def _make_pdf_bytes(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    canvas = Canvas(buf)
    y = 750
    for line in lines:
        canvas.drawString(40, y, line)
        y -= 18
    canvas.save()
    return buf.getvalue()


def _grant_pro(student: User, *, expired: bool = False) -> None:
    plan = SubscriptionPlan.objects.filter(plan_type=SubscriptionPlan.PlanType.PRO).first()
    if plan is None:
        plan = SubscriptionPlan.objects.create(
            name="PRO Synthetic",
            plan_type=SubscriptionPlan.PlanType.PRO,
            price_monthly=15000,
            duration_days=30,
        )
    delta = timedelta(days=-2) if expired else timedelta(days=30)
    UserSubscription.objects.update_or_create(
        user=student,
        defaults={
            "plan": plan,
            "status": UserSubscription.Status.ACTIVE,
            "started_at": timezone.now() - timedelta(days=35 if expired else 1),
            "expires_at": timezone.now() + delta,
        },
    )


# ---------------------------------------------------------------------------
# 1. RASH-Only Uzbek Mode & Safe Non-Destructive Legacy Conversion (§2)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_uzbek_rash_only_mode_enforcement_and_safe_legacy_conversion():
    teacher = User.objects.create_user(email="uz-rash-t@example.test", role="teacher")
    student = User.objects.create_user(email="uz-rash-s@example.test", role="student")
    tclient = _client(teacher)

    # Uzbek Studio test rejects foreign English exam_type (IELTS/CEFR)
    bad_payload = {
        "title": "Forbidden IELTS Uzbek",
        "subject": "uzbek",
        "exam_type": "ielts_academic",
        "time_limit_minutes": 60,
        "blocks": [{"type": "mcq", "section": "GENERAL", "questions": [{"number": 1, "text": "Q1?", "options": ["A", "B"], "answer": "A"}]}],
    }
    resp = tclient.post("/api/v1/teacher/studio/tests/", bad_payload, format="json")
    assert resp.status_code == 400 and resp.data["code"] == "uzbek_rash_mode_only"

    # Valid Uzbek RASH practice creation via Studio enforces NATIONAL_CERT
    good_payload = {**bad_payload, "title": "Valid Uzbek RASH Practice", "exam_type": "national_cert", "rash_mode": "practice"}
    created = tclient.post("/api/v1/teacher/studio/tests/", good_payload, format="json")
    assert created.status_code == 201
    test_obj = Test.objects.get(pk=created.data["test"]["id"])
    assert test_obj.exam_type == Test.ExamType.NATIONAL_CERT
    assert test_obj.assessment_category == Test.AssessmentCategory.NATIONAL_CERT

    # Non-Uzbek subjects (English, Chemistry) remain unaffected
    chem = tclient.post(
        "/api/v1/teacher/studio/tests/",
        {**bad_payload, "title": "Chemistry Quiz", "subject": "chemistry", "exam_type": "general"},
        format="json",
    )
    assert chem.status_code == 201
    assert Test.objects.get(pk=chem.data["test"]["id"]).subject == "chemistry"

    # Attempt start blocks RASH-packaged Uzbek test misconfigured with IELTS exam_type
    course = _get_or_create_mock_course(teacher)
    bad_test = Test.objects.create(
        course=course, created_by=teacher, title="Bad Uzbek", subject="uzbek",
        exam_type=Test.ExamType.IELTS_ACADEMIC, status=Test.Status.PUBLISHED, is_active=True,
    )
    from apps.essays.models import EssayTopic

    bad_topic = EssayTopic.objects.create(title="Bad Rash Topic", description="Prompt", is_active=False)
    RashExamPackage.objects.create(
        test=bad_test, essay_topic=bad_topic, identifier="bad-misconfigured-rash",
        mode=RashExamPackage.Mode.PRACTICE, revision="v1",
        source_digest="b" * 64, manifest_digest="c" * 64,
        review_confirmed=True, distribution_confirmed=True,
    )
    sclient = _client(student)
    assert sclient.post(f"/api/tests/{bad_test.pk}/start/").status_code in (400, 403)

    # Legacy ordinary Uzbek test with historical attempt is safely converted without mutating original
    legacy = Test.objects.create(
        course=course, created_by=teacher, title="Legacy Ordinary Uzbek", subject="uzbek",
        exam_type=Test.ExamType.GENERAL, status=Test.Status.PUBLISHED, is_active=True,
    )
    lq = Question.objects.create(test=legacy, text="Eski savol?", question_type=Question.QuestionType.SINGLE_CHOICE, position=1)
    Choice.objects.create(question=lq, text="A javob", position=1, is_correct=True)
    Choice.objects.create(question=lq, text="B javob", position=2, is_correct=False)
    legacy_attempt = TestAttempt.objects.create(test=legacy, student=student, status=TestAttempt.Status.COMPLETED)

    dry = tclient.post(f"/api/v1/teacher/studio/tests/{legacy.pk}/convert-to-rash/", {"mode": "practice", "dry_run": True}, format="json")
    assert dry.status_code == 200 and dry.data["dry_run"] is True and dry.data["legacy_attempts_preserved"] == 1

    applied = tclient.post(f"/api/v1/teacher/studio/tests/{legacy.pk}/convert-to-rash/", {"mode": "full", "dry_run": False}, format="json")
    assert applied.status_code == 201 and applied.data["created"] is True
    new_test = Test.objects.get(pk=applied.data["new_test_id"])
    assert new_test.pk != legacy.pk and new_test.exam_type == Test.ExamType.NATIONAL_CERT
    assert new_test.rash_package.source_origin == RashExamPackage.SourceOrigin.LEGACY_CONVERSION
    # Original legacy test and attempt remain untouched
    legacy.refresh_from_db()
    assert legacy.status == Test.Status.PUBLISHED
    assert TestAttempt.objects.filter(pk=legacy_attempt.pk, test=legacy).exists()

    # Management command also works in dry-run
    call_command("convert_legacy_uzbek_to_rash", str(legacy.pk), actor=teacher.pk, mode="practice")


# ---------------------------------------------------------------------------
# 2. Smart RASH Builder 2.0 + Examination Revision Control (§3, §5)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_smart_rash_builder_scaffold_validation_publish_and_revision_control():
    teacher = User.objects.create_user(email="builder-t@example.test", role="teacher")
    api = _client(teacher)

    # 1. Generate 44-question / 49-field scaffold
    scaf = api.get("/api/v1/rash/builder/scaffold/?mode=full&title=Builder+Mock").json()
    assert len(scaf["questions"]) == 44
    assert sum(len(q["answers"]) for q in scaf["questions"]) == 49
    assert len(scaf["passages"]) == 3

    # 2. Save incomplete draft (missing answer keys) -> draft saves, publish blocked!
    saved = api.post("/api/v1/rash/builder/save/", scaf, format="json")
    assert saved.status_code == 201, saved.data
    test_id = saved.data["test_id"]
    pub_blocked = api.post(f"/api/v1/rash/builder/{test_id}/publish/")
    assert pub_blocked.status_code == 400 and pub_blocked.data["code"] == "rash_publish_validation_failed"

    # 3. Complete valid synthetic manifest via builder -> publish succeeds!
    valid_manifest = _load_sample_manifest()
    valid_manifest["identifier"] = "builder-mock-1"
    valid_manifest["mode"] = "full"
    updated = api.put(f"/api/v1/rash/builder/{test_id}/save/", valid_manifest, format="json")
    assert updated.status_code == 200, updated.data
    pub = api.post(f"/api/v1/rash/builder/{test_id}/publish/")
    assert pub.status_code == 200 and pub.data["published"] is True

    # 4. Export versioned JSON manifest round-trips cleanly
    exported = api.get(f"/api/v1/rash/builder/{test_id}/export/")
    assert exported.status_code == 200 and exported.data["schema_version"] == "rash-manifest-1.0"
    assert len(exported.data["questions"]) == 44

    # 5. Editing published exam requires creating a new revision (preserving v1!)
    direct_edit = api.put(f"/api/v1/rash/builder/{test_id}/save/", {**valid_manifest, "title": "Silent overwrite"}, format="json")
    assert direct_edit.status_code == 409 and direct_edit.data["code"] == "published_revision_required"

    branched = api.post(f"/api/v1/teacher/studio/tests/{test_id}/revisions/", {"reason": "Improve question 3 wording"}, format="json")
    assert branched.status_code == 201
    v2_test_id = branched.data["test_id"]
    assert v2_test_id != test_id
    revs = api.get(f"/api/v1/teacher/studio/tests/{v2_test_id}/revisions/").data["revisions"]
    assert len(revs) == 2 and revs[0]["is_current"] is False and revs[1]["is_current"] is True
    assert Test.objects.get(pk=test_id).status == Test.Status.PUBLISHED


# ---------------------------------------------------------------------------
# 3. Universal RASH Import (JSON, TXT+Key, DOCX, Text PDF, Scanned PDF, Rollback) (§4)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_universal_rash_import_formats_dry_run_duplicates_and_rollback():
    teacher = User.objects.create_user(email="imp-t@example.test", role="teacher")
    api = _client(teacher)

    # 1. Reserved Premium identifiers cannot be faked via universal import
    fake_prem = _load_sample_manifest()
    fake_prem["identifier"] = "premium-1"
    bad = api.post("/api/v1/rash/imports/commit/", {"manifest": fake_prem, "mode": "practice"}, format="json")
    assert bad.status_code == 400 and bad.data["code"] == "manifest_invalid"

    # 2. Plain text + separate answer key preview
    txt = (
        "MATN: Ilmiy namuna\n[1] Suv hayot manbai.\n"
        "1. Birinchi savol?\nA) Bir\nB) Ikki\nC) Uch\nD) To'rt\n"
        "40. Ikki qismli savol\na) Birinchi\nb) Ikkinchi\n"
        "ESSE: Kitobxonlik\nKitob haqida yozing.\n"
    )
    key_txt = "1: B\n40a: o'rin\n40b: payt\n"
    prev_txt = api.post(
        "/api/v1/rash/imports/preview/",
        {
            "text": txt,
            "answer_key": SimpleUploadedFile("keys.txt", key_txt.encode("utf-8"), content_type="text/plain"),
            "identifier": "txt-sample",
            "title": "Text Sample",
        },
        format="multipart",
    )
    assert prev_txt.status_code == 200
    assert prev_txt.data["source_format"] == "text"
    q1 = next(q for q in prev_txt.data["manifest"]["questions"] if q["number"] == 1)
    q40 = next(q for q in prev_txt.data["manifest"]["questions"] if q["number"] == 40)
    assert q1["answers"] == [["B"]] and q40["answers"] == [["o'rin"], ["payt"]]

    # 3. DOCX preview
    docx_file = SimpleUploadedFile("exam.docx", _make_docx_bytes(txt), content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    prev_docx = api.post("/api/v1/rash/imports/preview/", {"file": docx_file, "identifier": "docx-sample"}, format="multipart")
    assert prev_docx.status_code == 200 and prev_docx.data["source_format"] == "docx"

    # 4. Selectable-text PDF preview (with page references)
    pdf_file = SimpleUploadedFile("exam.pdf", _make_pdf_bytes(["1. PDF question text here for extraction test?", "A) Opt1", "B) Opt2", "C) Opt3", "D) Opt4"]), content_type="application/pdf")
    prev_pdf = api.post("/api/v1/rash/imports/preview/", {"file": pdf_file, "identifier": "pdf-sample"}, format="multipart")
    assert prev_pdf.status_code == 200 and prev_pdf.data["source_format"] == "pdf_text"
    assert prev_pdf.data["pages_preview"][0]["page"] == 1

    # 5. Scanned (image-only / empty text) PDF safely flagged ocr_required
    blank_pdf = SimpleUploadedFile("scan.pdf", _make_pdf_bytes([]), content_type="application/pdf")
    prev_scan = api.post("/api/v1/rash/imports/preview/", {"file": blank_pdf, "identifier": "scan-sample"}, format="multipart")
    assert prev_scan.status_code == 200 and prev_scan.data["source_format"] == "pdf_scan" and prev_scan.data["ocr_required"] is True

    # 6. Structured JSON dry-run -> transactional commit -> idempotent duplicate -> safe rollback
    sample = _load_sample_manifest()
    sample["identifier"] = "universal-sample-1"
    dry = api.post("/api/v1/rash/imports/commit/", {"manifest": sample, "mode": "full", "dry_run": True}, format="json")
    assert dry.status_code == 200 and dry.data["dry_run"] is True
    assert not RashExamPackage.objects.filter(identifier="universal-sample-1").exists()

    committed = api.post("/api/v1/rash/imports/commit/", {"manifest": sample, "mode": "full", "dry_run": False}, format="json")
    assert committed.status_code == 201 and committed.data["created"] is True
    rec_id = committed.data["import_record_id"]

    # Duplicate commit reuses cleanly
    dup = api.post("/api/v1/rash/imports/commit/", {"manifest": sample, "mode": "full", "dry_run": False}, format="json")
    assert dup.status_code == 200 and dup.data["reused"] is True

    # Import history lists records
    hist = api.get("/api/v1/rash/imports/").data["results"]
    assert any(r["id"] == rec_id for r in hist)

    # Safe rollback archives unreleased draft
    rb = api.post(f"/api/v1/rash/imports/{rec_id}/rollback/", {"reason": "Testing safe rollback"}, format="json")
    assert rb.status_code == 200 and rb.data["rolled_back"] is True
    assert RashImportRecord.objects.get(pk=rec_id).status == RashImportRecord.Status.ROLLED_BACK
    assert Test.objects.get(pk=committed.data["test_id"]).status == Test.Status.ARCHIVED


# ---------------------------------------------------------------------------
# 4. FULL 20-STEP SYNTHETIC RASH E2E LIFECYCLE (§20 + §6-§15 + §19)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_full_20_step_synthetic_rash_lifecycle(django_capture_on_commit_callbacks, settings, tmp_path):
    settings.RASH_MOCK_CERTIFICATES_ENABLED = True
    settings.MEDIA_ROOT = tmp_path / "private-media"
    settings.PRIVATE_MEDIA_ACCEL_PREFIX = "/_private_media"

    admin = User.objects.create_superuser(email="e2e-admin@example.test", password="Synthetic-Admin-Password-123")
    teacher = User.objects.create_user(email="e2e-teacher@example.test", role="teacher", first_name="Ustoz", last_name="One")
    outsider_teacher = User.objects.create_user(email="e2e-outsider-t@example.test", role="teacher")
    student_online = User.objects.create_user(email="e2e-online@example.test", role="student", first_name="Ali", last_name="Valiyev")
    student_ext = User.objects.create_user(email="e2e-ext@example.test", role="student", first_name="Zuhra", last_name="Karimova")
    student_third = User.objects.create_user(email="e2e-third@example.test", role="student", first_name="Bobur", last_name="Saidov")
    student_free = User.objects.create_user(email="e2e-free@example.test", role="student")
    student_pro = User.objects.create_user(email="e2e-pro@example.test", role="student")
    student_expired = User.objects.create_user(email="e2e-expired@example.test", role="student")
    _grant_pro(student_pro, expired=False)
    _grant_pro(student_expired, expired=True)

    admin_api = _client(admin)
    teacher_api = _client(teacher)
    outsider_api = _client(outsider_teacher)

    # Step 1: Administrator imports original 44Q / 49-field / 3-passage / essay synthetic RASH exam
    sample = _load_sample_manifest()
    sample["identifier"] = "synthetic-e2e-lifecycle"
    imp = admin_api.post("/api/v1/rash/imports/commit/", {"manifest": sample, "mode": "full", "dry_run": False}, format="json")
    assert imp.status_code == 201, imp.data
    test_id = imp.data["test_id"]
    pkg = RashExamPackage.objects.get(pk=imp.data["package_id"])
    assert pkg.test.questions.exclude(question_type=Question.QuestionType.WRITTEN).count() == 49
    assert pkg.test.passages.count() == 3

    # Publish the synthetic exam (via builder publish endpoint)
    pub = admin_api.post(f"/api/v1/rash/builder/{test_id}/publish/")
    assert pub.status_code == 200 and pub.data["published"] is True

    # Step 2: Authorized teacher previews library and assigns it to their classroom group
    lib = teacher_api.get("/api/v1/teacher/studio/rash-library/").data
    assert any(row["id"] == test_id for row in lib)
    group = StudentGroup.objects.create(
        name="11-A RASH", teacher=teacher, subject="uzbek",
        telegram_chat_id=-998877, telegram_check_status="connected",
    )
    group.students.add(student_online, student_ext, student_third)
    other_group = StudentGroup.objects.create(name="Foreign Group", teacher=outsider_teacher, subject="uzbek")
    other_group.students.add(student_online)  # Multiple group memberships test (§6)

    due = (timezone.now() + timedelta(days=2)).isoformat()
    assign_resp = teacher_api.post(f"/api/v1/teacher/studio/tests/{test_id}/assign/", {"group_id": group.pk, "due_at": due}, format="json")
    assert assign_resp.status_code == 201, assign_resp.data
    hw = Homework.objects.get(test_id=test_id, group=group)

    # Cross-group isolation: outsider teacher cannot assign to teacher's group
    assert outsider_api.post(f"/api/v1/teacher/studio/tests/{test_id}/assign/", {"group_id": group.pk, "due_at": due}, format="json").status_code == 400

    # Step 3: Eligible student without PRO accesses the assigned exam (retains originating assignment)
    s_online_api = _client(student_online)
    start_online = s_online_api.post(f"/api/tests/{test_id}/start/")
    assert start_online.status_code == 201, start_online.data
    att_online_id = start_online.data["id"]
    att_online = TestAttempt.objects.get(pk=att_online_id)
    assert att_online.classroom_assignment_id == hw.pk

    # Step 4: Unassigned FREE user and expired-PRO user are denied
    assert _client(student_free).post(f"/api/tests/{test_id}/start/").status_code == 403
    assert _client(student_expired).post(f"/api/tests/{test_id}/start/").status_code == 403

    # Step 5: Active PRO student accesses eligible published content
    start_pro = _client(student_pro).post(f"/api/tests/{test_id}/start/")
    assert start_pro.status_code == 201

    # Check Live Classroom shows in_progress vs not_started before submission (§13)
    live_before = teacher_api.get(f"/api/v1/school/teacher/homeworks/{hw.pk}/live/")
    assert live_before.status_code == 200 and live_before.data["is_rash"] is True
    by_sid = {row["student_id"]: row for row in live_before.data["students"]}
    assert by_sid[student_online.pk]["rash_live_state"] == "in_progress"
    assert by_sid[student_ext.pk]["rash_live_state"] == "not_started"
    etag = live_before["ETag"]
    assert teacher_api.get(f"/api/v1/school/teacher/homeworks/{hw.pk}/live/", HTTP_IF_NONE_MATCH=etag).status_code == 304

    # Step 6 & 7: Student completes objective questions (leaving 40b wrong and 41a unanswered!) + submits online essay
    obj_questions = list(pkg.test.questions.exclude(question_type=Question.QuestionType.WRITTEN).prefetch_related("choices").order_by("position"))
    for q in obj_questions:
        lbl = q.config["rash_label"]
        if lbl == "41a":
            continue  # deliberately unanswered for mistake notebook test
        choices = list(q.choices.all())
        if choices:
            correct_c = next(c for c in choices if c.is_correct)
            SaveAnswerService.execute(att_online_id, q.pk, student=student_online, choice_ids=[correct_c.pk])
        else:
            val = "noto'g'ri" if lbl == "40b" else q.correct_text.split("|")[0]
            SaveAnswerService.execute(att_online_id, q.pk, student=student_online, text_answer=val)

    written_q = pkg.test.questions.get(question_type=Question.QuestionType.WRITTEN)
    SaveAnswerService.execute(att_online_id, written_q.pk, student=student_online, written_text="Kitobxonlik madaniyati haqida sintetik insho matni. " * 35)

    # Step 19: Repeated submissions with idempotency key produce zero duplicates
    with django_capture_on_commit_callbacks(execute=True):
        SubmitAttemptService.execute(att_online_id, student_online, idempotency_key="e2e-online-key")
        SubmitAttemptService.execute(att_online_id, student_online, idempotency_key="e2e-online-key")
    assert Result.objects.filter(attempt_id=att_online_id).count() == 1
    res_online = Result.objects.get(attempt_id=att_online_id)
    assert res_online.correct_answers == 47  # 49 - 1 wrong (40b) - 1 unanswered (41a)

    # Step 8: Teacher grades online essay with inline annotations + criterion feedback; Admin adds 2nd independent review (Multi-Reviewer!)
    sub = ExamWrittenBridge.objects.get(attempt_id=att_online_id).essay_submission
    review_url = f"/api/v1/essays/teacher/{sub.pk}/review/"
    with django_capture_on_commit_callbacks(execute=True):
        rev1 = teacher_api.post(
            review_url,
            {
                "criteria_scores": {str(i): 2 for i in range(1, 13)},
                "criterion_feedback": {"1": "Mavzu to'liq yoritilgan", "12": "Imlo xatolari yo'q"},
                "annotations": [{"start": 0, "end": 20, "quote": "Kitobxonlik", "comment": "Yaxshi kirish", "criterion_id": 1, "severity": "praise"}],
                "teacher_comments": "A'lo darajada yozilgan.",
                "expected_revision": 0,
            },
            format="json",
        )
    assert rev1.status_code == 200 and rev1.data["final_score"] == 24.0
    # Second authorized reviewer (admin) submits 20/24 -> independent multi-reviewer records!
    with django_capture_on_commit_callbacks(execute=True):
        rev2 = admin_api.post(
            review_url,
            {
                "criteria_scores": {str(i): (2 if i <= 8 else 1) for i in range(1, 13)},
                "teacher_comments": "Ikkinchi ekspert bahosi",
                "expected_revision": 1,
            },
            format="json",
        )
    assert rev2.status_code == 200 and rev2.data["reviewer_count"] == 2
    assert EssayReviewerAssessment.objects.filter(submission=sub).count() == 2

    # Step 9 & 10: Second student completes objective + submits external essay claim + private evidence -> teacher approves!
    s_ext_api = _client(student_ext)
    att_ext_id = s_ext_api.post(f"/api/tests/{test_id}/start/").data["id"]
    for q in obj_questions:
        choices = list(q.choices.all())
        if choices:
            SaveAnswerService.execute(att_ext_id, q.pk, student=student_ext, choice_ids=[next(c for c in choices if c.is_correct).pk])
        else:
            SaveAnswerService.execute(att_ext_id, q.pk, student=student_ext, text_answer=q.correct_text.split("|")[0])
    SubmitAttemptService.execute(att_ext_id, student_ext)
    res_ext = Result.objects.get(attempt_id=att_ext_id)

    ext_url = f"/api/tests/attempts/{att_ext_id}/rash-external-essay/"
    claim = s_ext_api.post(ext_url, {"action": "claim", "score": "23.5", "revision": 0}, format="json")
    assert claim.status_code == 200 and claim.data["status"] == "pending"

    # Upload private supporting evidence & verify outsider gets 404 while student/teacher get 200 X-Accel-Redirect
    ev_url = f"/api/tests/attempts/{att_ext_id}/rash-external-essay/evidence/"
    ev_up = s_ext_api.post(ev_url, {"file": SimpleUploadedFile("paper.pdf", b"%PDF-1.4 synthetic evidence", content_type="application/pdf")}, format="multipart")
    assert ev_up.status_code == 201 and ev_up.data["has_evidence"] is True
    assert outsider_api.get(ev_url).status_code == 404
    ev_dl = teacher_api.get(ev_url)
    assert ev_dl.status_code == 200 and ev_dl["X-Accel-Redirect"].startswith("/_private_media/essays/private/evidence/")

    # Live Classroom shows awaiting_score_verification before teacher approves!
    live_mid = teacher_api.get(f"/api/v1/school/teacher/homeworks/{hw.pk}/live/").data
    assert {r["student_id"]: r["rash_live_state"] for r in live_mid["students"]}[student_ext.pk] == "awaiting_score_verification"

    # Teacher approves external score
    approved_ext = teacher_api.post(ext_url, {"action": "approve", "score": "24", "revision": 1, "reason": "Verified marked paper essay copy"}, format="json")
    assert approved_ext.status_code == 200 and approved_ext.data["verified_score"] == "24.0" and len(approved_ext.data["history"]) >= 2

    # Third student submits so group has 3/3 completed for Telegram aggregate summary
    s_third_api = _client(student_third)
    att_third_id = s_third_api.post(f"/api/tests/{test_id}/start/").data["id"]
    SubmitAttemptService.execute(att_third_id, student_third)

    # Step 11 & 12: Calibration Administration (cohort export -> import -> impact preview -> approve -> recalculate -> A+ band!)
    cohort = admin_api.post(f"/api/v1/panel/rash/packages/{pkg.pk}/calibrations/export-cohort/")
    assert cohort.status_code == 200 and cohort.data["eligible_count"] >= 3

    labels = [q.config["rash_label"] for q in obj_questions]
    cal_payload = {
        "version": "e2e-cal-v1",
        "reference": "Isolated synthetic E2E verification cohort",
        "synthetic": False,
        "manifest_sha256": pkg.manifest_digest,
        "mean": -4,
        "standard_deviation": 2,
        "difficulties": dict.fromkeys(labels, 0),
        "observations": [
            {"alias": ch * 64, "items": dict.fromkeys(labels, out)}
            for ch, out in (("a", True), ("b", False))
        ],
    }
    cal_imp = admin_api.post(f"/api/v1/panel/rash/packages/{pkg.pk}/calibrations/import/", cal_payload, format="json")
    assert cal_imp.status_code == 201
    cal_id = cal_imp.data["id"]

    # Impact preview before approval
    impact = admin_api.get(f"/api/v1/panel/rash/calibrations/{cal_id}/impact/")
    assert impact.status_code == 200 and impact.data["changed_count"] >= 2

    # Superuser approves calibration & runs authorized recalculation
    app_cal = admin_api.post(f"/api/v1/panel/rash/calibrations/{cal_id}/approve/", {"reason": "Approved isolated E2E fixture calibration"}, format="json")
    assert app_cal.status_code == 200 and app_cal.data["is_approved"] is True

    with django_capture_on_commit_callbacks(execute=True):
        recalc = admin_api.post(
            f"/api/v1/panel/rash/packages/{pkg.pk}/recalculate/",
            {"calibration_id": cal_id, "dry_run": False, "reason": "Apply approved calibration to E2E cohort"},
            format="json",
        )
    assert recalc.status_code == 200 and recalc.data["recalculated"] >= 2
    final_ext = res_ext.rash_revisions.first()
    final_online = res_online.rash_revisions.first()
    assert final_ext.state == "final" and final_ext.level == "A+"
    assert final_online.state == "final" and final_online.level == "A+"

    # Live Classroom now shows finalized!
    live_after = teacher_api.get(f"/api/v1/school/teacher/homeworks/{hw.pk}/live/").data
    assert {r["student_id"]: r["rash_live_state"] for r in live_after["students"]}[student_ext.pk] == "finalized"

    # Step 13 & 14: Certificate generated, private download works, QR public verification works, teacher sees authorized certificate
    cert = Certificate.objects.get(result=res_ext)
    first_cert_no = cert.certificate_number
    verify_resp = _client().get(f"/api/certificates/verify/{first_cert_no}/")
    assert verify_resp.status_code == 200 and verify_resp.data["kind"] == "grandec_mock" and verify_resp.data["valid"] is True and verify_resp.data["status"] == "generated"
    teacher_certs = teacher_api.get("/api/v1/rash/certificates/").data["results"]
    assert any(c["certificate_number"] == first_cert_no for c in teacher_certs)
    assert len(outsider_api.get("/api/v1/rash/certificates/").data["results"]) == 0

    # Step 15: Teacher reviews detailed mistakes + group analytics + PDF & XLSX exports + Teacher Workspace
    ws = teacher_api.get("/api/v1/rash/teacher/workspace/").data
    assert ws["counts"]["completed_attempts"] >= 3
    review_detail = teacher_api.get(f"/api/v1/teacher/studio/tests/{test_id}/report/students/{att_online_id}/").data
    assert review_detail["rash_assessment"]["level"] == "A+"
    assert any(m["number"] == "40b" for m in review_detail["mistakes"])
    assert any(m["number"] == "41a" and m["state"] == "unanswered" for m in review_detail["mistakes"])

    grp_report = teacher_api.get(f"/api/v1/teacher/studio/tests/{test_id}/report/?group={group.pk}").data
    assert grp_report["rash_summary"]["calibrated_count"] == 2
    assert grp_report["rash_summary"]["grade_distribution"]["A+"] == 2
    assert len(grp_report["rash_summary"]["essay_criterion_averages"]) == 12
    assert teacher_api.get(f"/api/v1/teacher/studio/tests/{test_id}/report/export/?type=xlsx&group={group.pk}").status_code == 200
    assert teacher_api.get(f"/api/v1/teacher/studio/tests/{test_id}/report/export/?type=pdf&group={group.pk}").status_code == 200

    # Step 16: Mistake Notebook collects 40b (wrong) and 41a (unanswered), supports bookmark/resolve + Retry Mistakes without mutating original Result!
    vault = s_online_api.get("/api/v1/tests/mistake-vault/?subject=uzbek").data
    mistake_labels = {m["rash_label"] for m in vault["mistakes"]}
    assert "40b" in mistake_labels and "41a" in mistake_labels
    q40b_id = next(m["question_id"] for m in vault["mistakes"] if m["rash_label"] == "40b")
    bm = s_online_api.patch(f"/api/v1/tests/mistake-vault/{q40b_id}/", {"is_bookmarked": True, "note": "Takrorlash kerak"}, format="json")
    assert bm.status_code == 200 and bm.data["is_bookmarked"] is True
    retry = s_online_api.post("/api/v1/tests/mistake-vault/retry/", {"subject": "uzbek", "bookmarked_only": True}, format="json")
    assert retry.status_code == 201 and retry.data["total_questions"] == 1
    retry_att_id = retry.data["attempt_id"]
    SubmitAttemptService.execute(retry_att_id, student_online)
    # Original RASH result & certificate untouched!
    assert res_online.rash_revisions.first().pk == final_online.pk

    # Smart Revision UzbekCenter separates calibrated vs raw practice cleanly
    center = s_online_api.get("/api/v1/subjects/uzbek/center/").data
    assert len(center["calibrated_grade_history"]) == 1 and center["calibrated_grade_history"][0]["rash_level"] == "A+"

    # Step 17: Mock Telegram notifications reach only authorized recipients & configurable group summary works
    queued_sum = teacher_api.post(
        f"/api/tests/rash/assignments/{hw.pk}/telegram-summary/",
        {"include_topics": True, "include_pending": True},
        format="json",
    )
    assert queued_sum.status_code == 202 and queued_sum.data["queued"] is True
    sum_msg = OutboxMessage.objects.get(event=OutboxMessage.Event.RASH_GROUP_SUMMARY)
    chat_id, card = render_group_summary(sum_msg, "en")
    assert chat_id == group.telegram_chat_id and "Completed: 3/3" in card.text
    assert student_online.email not in card.text  # privacy preserved!
    priv_msg = OutboxMessage.objects.filter(event=OutboxMessage.Event.RASH_RESULT, recipient=student_ext).order_by("-pk").first()
    assert priv_msg is not None and render_outbox(priv_msg) is not None
    priv_msg.recipient = student_free
    assert render_outbox(priv_msg) is None  # unauthorized recipient blocked!

    # Step 18: Grade revision supersedes the certificate cleanly!
    with django_capture_on_commit_callbacks(execute=True):
        revised = teacher_api.post(ext_url, {"action": "approve", "score": "22", "revision": 2, "reason": "Re-checked rubric deductions"}, format="json")
    assert revised.status_code == 200
    assert _client().get(f"/api/certificates/verify/{first_cert_no}/").data["status"] == "superseded"
    cert.refresh_from_db()
    assert cert.certificate_number != first_cert_no
    new_verify = _client().get(f"/api/certificates/verify/{cert.certificate_number}/").data
    assert new_verify["valid"] is True and new_verify["status"] == "generated"

    # Release Readiness Dashboard separates engineering readiness from content readiness (§19)
    readiness = admin_api.get("/api/v1/panel/rash/readiness/").data
    assert readiness["engineering_readiness"]["status"] == "ready"
    assert readiness["content_readiness"]["total_active_packages"] >= 1
    assert readiness["telegram_readiness"]["connected_groups"] >= 1

    # Removed group member retains historical attempt access, cannot start new attempts without PRO (§6)
    group.students.remove(student_ext)
    assert s_ext_api.get(f"/api/results/{res_ext.pk}/detail/").status_code == 200
    assert s_ext_api.post(f"/api/tests/{test_id}/start/").status_code == 403

    # Step 20: Other GRANDEC subjects (English, Chemistry) remain functional
    eng_test = Test.objects.create(
        course=_get_or_create_mock_course(teacher), created_by=teacher, title="English IELTS Check",
        subject="english", exam_type=Test.ExamType.IELTS_ACADEMIC, status=Test.Status.PUBLISHED,
        is_active=True, access_type=Test.AccessType.PUBLIC, audience_mode=Test.AudienceMode.PUBLIC_FREE,
    )
    eq = Question.objects.create(test=eng_test, text="English Q?", question_type=Question.QuestionType.SINGLE_CHOICE, position=1)
    ec = Choice.objects.create(question=eq, text="Yes", position=1, is_correct=True)
    eng_start = _client(student_pro).post(f"/api/tests/{eng_test.pk}/start/")
    assert eng_start.status_code == 201
    SaveAnswerService.execute(eng_start.data["id"], eq.pk, student=student_pro, choice_ids=[ec.pk])
    eng_out = SubmitAttemptService.execute(eng_start.data["id"], student_pro)
    assert eng_out.correct_answers == 1
    _ = (Decimal, hashlib, AdministrativeAuditEvent, RashCalibration, approve_calibration, store_calibration, resolve_scoring_policy, scale_mock_result, update_rash_result, generate_certificate)
