"""Phase 3B Verification Suite: Teacher Analytics 3.0, Cross-Subject Revision, Safe Exports & Telegram 6.0.

Note: Telegram Bot API delivery in this suite is verified via mocked HTTP/bot-call
integration tests rather than a live native Telegram client.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import time
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import urlencode

import pytest
from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from openpyxl import load_workbook
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.group_service import add_student_to_group
from apps.courses.models import Course, GroupJoinRequest, Homework, StudentGroup
from apps.courses.telegram_check import check_connection
from apps.courses.telegram_classroom import sync_chat_member
from apps.essays.models import EssayAssignment, EssaySubmission, EssayTopic, TeacherReview
from apps.notifications.bot.group_assistant import group_results_leaderboard_command
from apps.notifications.bot.handlers import start_handler
from apps.notifications.bot.menu_i18n import set_menu_lang
from apps.notifications.models import NotificationLog, OutboxMessage
from apps.notifications.outbox import deliver, enqueue, process_batch
from apps.notifications.rash_cards import (
    enqueue_group_summary,
    enqueue_rash_result,
    group_public_privacy_allows_individual_data,
    render_group_summary,
    render_rash_card,
)
from apps.notifications.services.telegram_service import TelegramService
from apps.notifications.telegram_webhook import ensure_webhook
from apps.results.models import Result
from apps.tests.attempt_admin_service import regrade_attempt
from apps.tests.exam_analytics import exam_report, export
from apps.tests.models import (
    Choice,
    ExamWrittenBridge,
    Question,
    RashExamPackage,
    RashResultRevision,
    ReviewCard,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rasch_core import SCORING_STATE_OFFICIAL_EQUIVALENT
from apps.tests.reconciliation import reconcile_academic_change
from apps.tests.services import SubmitAttemptService
from apps.weekly_reports.models import WeeklyGroupReport, WeeklyStudentReport
from apps.weekly_reports.services import generate_group_report, generate_student_report

pytestmark = pytest.mark.django_db


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user)
    return client


def _build_signed_init_data(bot_token: str, user_payload: dict, *, auth_date: int | None = None, query_id: str = "AAHdF6IQAAAAAN0XohDhrOrc") -> str:
    fields = {
        "auth_date": str(int(auth_date if auth_date is not None else time.time())),
        "query_id": query_id,
        "user": json.dumps(user_payload, separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    sig = hmac.new(secret_key, data_check.encode(), hashlib.sha256).hexdigest()
    fields["hash"] = sig
    return urlencode(fields)


def _create_mcq_test(teacher, course, *, title: str, subject: str, exam_type: str = "standard", released: bool = True, q_count: int = 3):
    test = Test.objects.create(
        title=title,
        course=course,
        created_by=teacher,
        subject=subject,
        exam_type=exam_type,
        status=Test.Status.PUBLISHED,
        is_active=True,
        show_results_immediately=released,
        access_type=Test.AccessType.PUBLIC,
        audience_mode=Test.AudienceMode.PUBLIC_FREE,
    )
    qs = []
    for i in range(q_count):
        q = Question.objects.create(
            test=test,
            text=f"{title} Savol {i + 1}",
            question_type=Question.QuestionType.SINGLE_CHOICE,
            position=i + 1,
            config={"topic": f"{subject}_topic_{(i % 2) + 1}", "number": i + 1},
            explanation=f"Izoh {i + 1}",
        )
        right = Choice.objects.create(question=q, text="To'g'ri javob", is_correct=True, position=0)
        wrong = Choice.objects.create(question=q, text="Noto'g'ri javob", is_correct=False, position=1)
        qs.append((q, right, wrong))
    return test, qs


def _take_mcq(test, qs, student, picks: list[bool | None], *, elapsed_seconds: int = 120):
    attempt = TestAttempt.objects.create(
        test=test,
        student=student,
        status=TestAttempt.Status.IN_PROGRESS,
        started_at=timezone.now() - timedelta(seconds=elapsed_seconds),
    )
    for (q, right, wrong), pick in zip(qs, picks):
        if pick is None:
            continue
        ans = StudentAnswer.objects.create(attempt=attempt, question=q)
        ans.selected_choices.add(right if pick else wrong)
    SubmitAttemptService.execute(attempt.pk, student)
    attempt.refresh_from_db()
    return attempt


# ===========================================================================
# 1. Teacher Analytics 3.0 — All 5 Subjects, Honest scoring_state, Isolation & N+1
# ===========================================================================
def test_all_five_subjects_matrix_honest_scoring_state_and_english_isolation():
    teacher = User.objects.create_user(email="p3b-t1@example.test", role="teacher")
    course = Course.objects.create(title="All-5", slug="p3b-all-5", teacher=teacher)
    group = StudentGroup.objects.create(teacher=teacher, name="All-5 Group")
    s1 = User.objects.create_user(email="p3b-s1@example.test", role="student", first_name="Ali", last_name="Valiyev")
    s2 = User.objects.create_user(email="p3b-s2@example.test", role="student", first_name="Dilnoza", last_name="Karimova")
    add_student_to_group(group, s1, actor=teacher, reason="manual_add")
    add_student_to_group(group, s2, actor=teacher, reason="manual_add")
    client = _api(teacher)

    # 4 Rasch-eligible subjects: Uzbek, Chemistry, Biology, Law
    for subj in ("uzbek", "chemistry", "biology", "law"):
        test, qs = _create_mcq_test(teacher, course, title=f"{subj.title()} Exam", subject=subj)
        a1 = _take_mcq(test, qs, s1, [True, True, False], elapsed_seconds=180)
        _take_mcq(test, qs, s2, [True, None, False], elapsed_seconds=240)

        resp = client.get(f"/api/v1/teacher/studio/tests/{test.pk}/report/", {"group": group.pk})
        assert resp.status_code == 200
        data = resp.json()
        assert data["subject"] == subj
        assert data["is_english"] is False
        assert data["scoring_state"] != SCORING_STATE_OFFICIAL_EQUIVALENT
        assert data["scoring_state"] in ("RAW", "EXPERIMENTAL_DYNAMIC_WEIGHTED", "UNCALIBRATED_RASCH", "CALIBRATED_GRANDEC_MOCK")
        assert data["average_time_seconds"] is not None
        assert len(data["historical_progress"]) >= 1
        assert all("difficulty_p" in item and "difficulty_label" in item for item in data["items"])

        matrix = data["student_question_matrix"]
        assert len(matrix["columns"]) == 3
        assert len(matrix["rows"]) == 2
        row_s1 = next(r for r in matrix["rows"] if r["student_id"] == s1.pk)
        row_s2 = next(r for r in matrix["rows"] if r["student_id"] == s2.pk)
        assert row_s1["correct"] == 2 and row_s1["incorrect"] == 1 and row_s1["unanswered"] == 0
        assert row_s2["correct"] == 1 and row_s2["incorrect"] == 1 and row_s2["unanswered"] == 1
        assert row_s1["scoring_state"] != SCORING_STATE_OFFICIAL_EQUIVALENT

        drill = client.get(f"/api/v1/teacher/studio/tests/{test.pk}/report/students/{a1.pk}/", {"group": group.pk}).json()
        assert drill["subject"] == subj
        assert drill["is_english"] is False
        assert drill["is_official"] is False
        assert drill["time_spent_seconds"] is not None

    # 5th subject: English (IELTS Academic) — MUST NEVER be converted into Rasch!
    eng_test, eng_qs = _create_mcq_test(
        teacher, course, title="IELTS Academic Mock 1", subject="english", exam_type=Test.ExamType.IELTS_ACADEMIC,
    )
    ea1 = _take_mcq(eng_test, eng_qs, s1, [True, True, True], elapsed_seconds=300)
    ea2 = _take_mcq(eng_test, eng_qs, s2, [True, False, False], elapsed_seconds=360)
    TestAttempt.objects.filter(pk=ea1.pk).update(
        band_score=Decimal("7.5"),
        cefr_level="C1",
        section_scores={"listening": {"band": 8.0}, "reading": {"band": 7.5}},
    )
    TestAttempt.objects.filter(pk=ea2.pk).update(
        band_score=Decimal("6.0"),
        cefr_level="B2",
        section_scores={"listening": {"band": 6.0}, "reading": {"band": 6.0}},
    )

    eng_data = client.get(f"/api/v1/teacher/studio/tests/{eng_test.pk}/report/", {"group": group.pk}).json()
    assert eng_data["subject"] == "english"
    assert eng_data["is_english"] is True
    assert eng_data["scoring_mode"] == "english_skill"
    assert eng_data["scoring_state"] is None
    assert "rash_summary" not in eng_data
    assert eng_data["english_summary"]["average_band_score"] == 6.75
    assert eng_data["english_summary"]["cefr_distribution"] == {"B2": 1, "C1": 1}
    assert eng_data["english_summary"]["skill_averages"]["listening"] == 7.0
    for row in eng_data["student_question_matrix"]["rows"]:
        assert row["rash"] is None
        assert row["scoring_state"] is None
        assert row["english_skills"]["cefr_level"] in ("B2", "C1")

    eng_drill = client.get(f"/api/v1/teacher/studio/tests/{eng_test.pk}/report/students/{ea1.pk}/", {"group": group.pk}).json()
    assert eng_drill["is_english"] is True
    assert eng_drill["rash_assessment"] is None
    assert eng_drill["scoring_state"] is None
    assert eng_drill["english_skills"]["band_score"] == 7.5
    assert eng_drill["english_skills"]["cefr_level"] == "C1"


def test_pending_grading_queue_essay_criteria_isolation_unreleased_key_and_bounded_queries():
    teacher_a = User.objects.create_user(email="p3b-ta@example.test", role="teacher")
    teacher_b = User.objects.create_user(email="p3b-tb@example.test", role="teacher")
    course_a = Course.objects.create(title="Uzbek A", slug="p3b-uz-a", teacher=teacher_a)
    group_a = StudentGroup.objects.create(teacher=teacher_a, name="Group A")
    test_a, qs_a = _create_mcq_test(teacher_a, course_a, title="Secret Key Exam", subject="uzbek", released=False)

    students = [User.objects.create_user(email=f"p3b-q-{i}@example.test", role="student") for i in range(6)]
    for s in students:
        add_student_to_group(group_a, s, actor=teacher_a, reason="manual_add")

    # Add 3 extra homework groups to verify batched assignment lookup (zero N+1)
    for g_idx in range(3):
        extra_g = StudentGroup.objects.create(teacher=teacher_a, name=f"Extra G{g_idx}")
        add_student_to_group(extra_g, students[g_idx], actor=teacher_a, reason="manual_add")
        Homework.objects.create(
            title=f"HW {g_idx}",
            group=extra_g,
            test=test_a,
            created_by=teacher_a,
            due_date=timezone.now() + timedelta(days=3),
        )

    att0 = _take_mcq(test_a, qs_a, students[0], [True, False, True])
    att1 = _take_mcq(test_a, qs_a, students[1], [False, False, True])

    # Mark att1 pending grading + bridge an essay review with criterion scores
    TestAttempt.objects.filter(pk=att1.pk).update(status=TestAttempt.Status.PENDING_GRADING)
    topic = EssayTopic.objects.create(title="Insho mavzusi", description="Matn yozing", subject="uzbek", is_active=True)
    esub = EssaySubmission.objects.create(student=students[0], topic=topic, essay_text="Test insho " * 20, status="graded")
    TeacherReview.objects.create(
        submission=esub,
        teacher=teacher_a,
        final_score=Decimal("20.0"),
        criteria_scores={"1": 2.0, "2": 1.5},
    )
    ans0 = StudentAnswer.objects.get(attempt=att0, question=qs_a[0][0])
    ExamWrittenBridge.objects.create(attempt=att0, question=qs_a[0][0], answer=ans0, essay_submission=esub)

    # Measure queries for 2 finished attempts
    with CaptureQueriesContext(connection) as ctx_small:
        exam_report(test_a, group_a, teacher=teacher_a)

    # Now add 4 more finished attempts and verify query count does NOT grow linearly (zero N+1!)
    for s in students[2:]:
        _take_mcq(test_a, qs_a, s, [True, True, False])

    with CaptureQueriesContext(connection) as ctx_large:
        rep_large = exam_report(test_a, group_a, teacher=teacher_a)

    assert len(rep_large["pending_grading_queue"]) == 1
    assert rep_large["pending_grading_queue"][0]["attempt_id"] == att1.pk
    assert any(c["criterion"] == 1 and c["average"] == 2.0 for c in rep_large["essay_criterion_averages"])
    # Query count should remain strictly bounded (delta <= 2 queries when tripling students!)
    assert len(ctx_large) <= len(ctx_small) + 2, f"N+1 detected: small={len(ctx_small)}, large={len(ctx_large)}"
    assert len(ctx_large) <= 35, f"Too many queries in exam_report: {len(ctx_large)}"

    # Cross-teacher & student isolation
    assert _api(students[0]).get(f"/api/v1/teacher/studio/tests/{test_a.pk}/report/").status_code == 403
    assert _api(teacher_b).get(f"/api/v1/teacher/studio/tests/{test_a.pk}/report/").status_code == 404
    assert _api(teacher_b).get(f"/api/v1/teacher/studio/tests/{test_a.pk}/report/export/", {"type": "csv"}).status_code == 404

    # Zero unreleased answer-key leakage to student (Web Result Detail + Mistake Vault)
    res0 = Result.objects.get(attempt=att0)
    detail = _api(students[0]).get(f"/api/results/{res0.pk}/detail/").json()
    assert all(q["status"] == "hidden" and q["correct_choices"] == [] for q in detail["question_details"])
    vault = _api(students[0]).get("/api/v1/tests/mistake-vault/").json()
    assert vault["mistakes"] == []


# ===========================================================================
# 2. Cross-Subject Mistake Notebook & Leitner Spaced Repetition
# ===========================================================================
def test_cross_subject_mistake_notebook_and_leitner_spaced_repetition():
    teacher = User.objects.create_user(email="p3b-rev-t@example.test", role="teacher")
    student = User.objects.create_user(email="p3b-rev-s@example.test", role="student")
    course = Course.objects.create(title="Sciences", slug="p3b-sci", teacher=teacher)

    # Chemistry TEXT_MATCH with Unicode formula H₂SO₄
    chem_test = Test.objects.create(
        title="Kimyo Kislotalar", course=course, created_by=teacher, subject="chemistry",
        status=Test.Status.PUBLISHED, is_active=True, show_results_immediately=True,
        access_type=Test.AccessType.PUBLIC, audience_mode=Test.AudienceMode.PUBLIC_FREE,
    )
    q_chem = Question.objects.create(
        test=chem_test, text="Sulfat kislota formulasi?", question_type=Question.QuestionType.TEXT_MATCH,
        correct_text="H₂SO₄", position=1, config={"topic": "Kislotalar"},
    )
    att_chem = TestAttempt.objects.create(test=chem_test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    StudentAnswer.objects.create(attempt=att_chem, question=q_chem, text_answer="HCl")
    SubmitAttemptService.execute(att_chem.pk, student)

    # Law single choice
    law_test, law_qs = _create_mcq_test(teacher, course, title="Huquq Asoslari", subject="law", q_count=1)
    _take_mcq(law_test, law_qs, student, [False])

    # Historical mislabeled English test (stored subject='uzbek', exam_type='ielts_academic')
    eng_test, eng_qs = _create_mcq_test(
        teacher, course, title="IELTS Legacy", subject="uzbek", exam_type=Test.ExamType.IELTS_ACADEMIC, q_count=1,
    )
    _take_mcq(eng_test, eng_qs, student, [False])

    client = _api(student)

    # Mistake vault spans Chemistry, Law, and canonical English (zero Uzbek-only assumption)
    vault = client.get("/api/v1/tests/mistake-vault/").json()
    assert vault["subject_counts"]["chemistry"] == 1
    assert vault["subject_counts"]["law"] == 1
    assert vault["subject_counts"]["english"] == 1
    assert "uzbek" not in vault["subject_counts"]

    # Cross-subject Leitner queue (?subject=all) syncs all 3 subjects accurately
    due_resp = client.get("/api/v1/learning/review/", {"subject": "all"}).json()["results"]
    assert {c["subject"] for c in due_resp} == {"chemistry", "law", "english"}

    # Chemistry Leitner short-answer card evaluates ASCII "H2SO4" as matching "H₂SO₄"!
    chem_card = next(c for c in due_resp if c["subject"] == "chemistry")
    ans_resp = client.post(
        f"/api/v1/learning/review/{chem_card['id']}/answer/",
        {"text": "H2SO4"},
        format="json",
    )
    assert ans_resp.status_code == 200
    ans_data = ans_resp.json()
    assert ans_data["correct"] is True
    assert ans_data["box"] == 2
    assert ans_data["subject"] == "chemistry"

    # Marking Law mistake resolved removes it from due Leitner queue
    law_qid = law_qs[0][0].pk
    patch_resp = client.patch(f"/api/v1/tests/mistake-vault/{law_qid}/", {"is_resolved": True}, format="json")
    assert patch_resp.status_code == 200
    due_after = client.get("/api/v1/learning/review/", {"subject": "law"}).json()["results"]
    assert due_after == []

    # Reconcile academic change keeps canonical ReviewCard subjects consistent
    ReviewCard.objects.filter(student=student, question=eng_qs[0][0]).delete()
    rec = reconcile_academic_change(test_ids=[eng_test.pk], student_ids=[student.pk], reason="test_sync")
    assert rec["review_cards_created"] == 1
    assert ReviewCard.objects.get(student=student, question=eng_qs[0][0]).subject == "english"


# ===========================================================================
# 3. Safe Exports (Unicode PDF/XLSX/CSV, Formula Injection & Stale Rebuilds)
# ===========================================================================
def test_exports_unicode_formula_injection_and_stale_report_regeneration():
    teacher = User.objects.create_user(email="p3b-exp-t@example.test", role="teacher")
    admin = User.objects.create_user(email="p3b-exp-a@example.test", role="admin", is_staff=True, is_superuser=True)
    course = Course.objects.create(title="Kimyo Oʻzbekiston", slug="p3b-exp-chem", teacher=teacher)
    group = StudentGroup.objects.create(teacher=teacher, name="Kimyo H₂SO₄")

    # Malicious formula-injection student names + Unicode names
    s_formula = User.objects.create_user(
        email="p3b-f1@example.test", role="student",
        first_name="=CMD|' /C calc'!A0", last_name="",
    )
    s_ws_formula = User.objects.create_user(
        email="p3b-f2@example.test", role="student",
        first_name="  =HYPERLINK(\"http://evil\")", last_name="",
    )
    s_plus = User.objects.create_user(email="p3b-f3@example.test", role="student", first_name="+1+1", last_name="")
    s_minus = User.objects.create_user(email="p3b-f4@example.test", role="student", first_name="-2", last_name="")
    s_at = User.objects.create_user(email="p3b-f5@example.test", role="student", first_name="@SUM(A1:A2)", last_name="")
    s_tab = User.objects.create_user(email="p3b-f6@example.test", role="student", first_name="\t=1+1", last_name="")
    s_unicode = User.objects.create_user(
        email="p3b-uni@example.test", role="student",
        first_name="Oʻzbekiston Қўқон", last_name="H₂SO₄ Fe³⁺",
    )
    for s in (s_formula, s_ws_formula, s_plus, s_minus, s_at, s_tab, s_unicode):
        add_student_to_group(group, s, actor=teacher, reason="manual_add")

    test, qs = _create_mcq_test(teacher, course, title="Oʻzbekiston Қўқон H₂SO₄ Fe³⁺", subject="chemistry", q_count=2)
    att_u = _take_mcq(test, qs, s_unicode, [True, False])

    rep = exam_report(test, group, teacher=teacher)
    # Also inject unstripped leading-whitespace/CR/TAB formula rows to test raw export sanitization
    rep["completion"]["students"].append(
        {
            "student_id": 999901,
            "student": "  =HYPERLINK(\"http://evil\")",
            "state": "not_started",
            "attempt_id": None,
            "percentage": None,
            "started_at": None,
            "completed_at": None,
        }
    )
    rep["completion"]["students"].append(
        {
            "student_id": 999902,
            "student": "\t=1+1",
            "state": "not_started",
            "attempt_id": None,
            "percentage": None,
            "started_at": None,
            "completed_at": None,
        }
    )
    rep["completion"]["students"].append(
        {
            "student_id": 999903,
            "student": "\r=2+2",
            "state": "not_started",
            "attempt_id": None,
            "percentage": None,
            "started_at": None,
            "completed_at": None,
        }
    )

    from apps.core.spreadsheet import safe_cell

    for ws_payload in ("  =HYPERLINK(\"http://evil\")", "\t=1+1", "\r=2+2", "\u00a0+1+1", " -2", " @SUM(A1)"):
        assert safe_cell(ws_payload) == "'" + ws_payload

    # CSV formula injection neutralization + Unicode preservation
    csv_bytes, _, _ = export("group", "csv", test.title, rep)
    csv_rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    student_col = [r[0] for r in csv_rows[1:]]
    for payload in ("=CMD|' /C calc'!A0", "  =HYPERLINK(\"http://evil\")", "+1+1", "-2", "@SUM(A1:A2)", "\t=1+1", "\r=2+2"):
        assert f"'{payload}" in student_col, f"Formula payload was NOT neutralized in CSV: {payload!r}"
    assert any("Oʻzbekiston Қўқон" in name and "H₂SO₄ Fe³⁺" in name for name in student_col)

    # XLSX formula injection neutralization + Unicode preservation
    xlsx_bytes, _, _ = export("group", "xlsx", test.title, rep)
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert wb.sheetnames == ["Report", "Questions"]
    sheet_vals = [row[0] for row in wb["Report"].iter_rows(min_row=3, values_only=True)]
    for payload in ("=CMD|' /C calc'!A0", "  =HYPERLINK(\"http://evil\")", "+1+1", "-2", "@SUM(A1:A2)", "\t=1+1"):
        assert f"'{payload}" in sheet_vals, f"Formula payload was NOT neutralized in XLSX: {payload!r}"
    assert any("H₂SO₄ Fe³⁺" in str(v) for v in sheet_vals)

    # PDF full Unicode rendering (Uzbek Latin ʻ, Cyrillic Қўқон, Chemistry H₂SO₄ Fe³⁺)
    pdf_bytes, _, _ = export("group", "pdf", test.title, rep)
    assert pdf_bytes.startswith(b"%PDF")
    extracted = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_bytes)).pages)
    assert "Oʻzbekiston" in extracted
    assert "Қўқон" in extracted
    assert "H₂SO₄" in extracted
    assert "Fe³⁺" in extracted

    # Stale weekly report invalidation + automatic rebuild after approved regrade!
    p_start = timezone.now() - timedelta(days=7)
    p_end = timezone.now() - timedelta(minutes=1)
    grp_rep = generate_group_report(group, period_start=p_start, period_end=p_end, actor=teacher, regenerate=True)
    stu_rep = generate_student_report(s_unicode, period_start=p_start, period_end=p_end, actor=teacher, regenerate=True)
    assert grp_rep.is_stale is False and stu_rep.is_stale is False

    # Fix Q2 answer key so s_unicode's answer becomes correct, then perform official admin regrade
    q2, q2_right, q2_wrong = qs[1]
    Choice.objects.filter(pk=q2_right.pk).update(is_correct=False)
    Choice.objects.filter(pk=q2_wrong.pk).update(is_correct=True)
    regrade_attempt(att_u.pk, actor=admin, reason="Approved answer key correction for Q2")

    grp_rep.refresh_from_db()
    stu_rep.refresh_from_db()
    assert grp_rep.is_stale is True
    assert stu_rep.is_stale is True

    # Live CSV export immediately reflects updated 100.0% score
    fresh_csv_resp = _api(teacher).get(
        f"/api/v1/teacher/studio/tests/{test.pk}/report/export/",
        {"type": "csv", "group": group.pk},
    )
    assert fresh_csv_resp.status_code == 200
    assert fresh_csv_resp["Cache-Control"] == "private, no-store"
    assert "100.0" in fresh_csv_resp.content.decode("utf-8-sig")

    # Fetching stale weekly group report with ?auto_rebuild=1 regenerates cleanly (version 2, is_stale=False)
    rebuilt_resp = _api(teacher).get(f"/api/v1/school/weekly-reports/{grp_rep.pk}/", {"auto_rebuild": "1"})
    assert rebuilt_resp.status_code == 200
    rebuilt_data = rebuilt_resp.json()
    assert rebuilt_data["version"] == 2
    assert rebuilt_data["is_stale"] is False

    # Batch rebuild endpoint regenerates remaining stale student report
    rebuild_all = _api(admin).post("/api/v1/school/weekly-reports/rebuild-stale/", {"reason": "post_regrade"}, format="json")
    assert rebuild_all.status_code == 200
    assert rebuild_all.json()["rebuilt_student_reports"] >= 1
    assert WeeklyStudentReport.objects.filter(student=s_unicode, is_current=True, is_stale=False, version=2).exists()


# ===========================================================================
# 4. Telegram 6.0 — Linking, Permissions, Sync, Deep Links, TMA Auth + Cards, Privacy, Outbox, Webhook/Polling
# ===========================================================================
def test_telegram_group_check_membership_sync_and_deep_links():
    teacher = User.objects.create_user(
        email="p3b-tg-t@example.test", role="teacher", language="en",
        telegram_chat_id=71001, telegram_identity_verified_at=timezone.now(),
    )
    student_tg = User.objects.create_user(
        email="p3b-tg-s1@example.test", role="student", language="en",
        telegram_chat_id=71002, telegram_identity_verified_at=timezone.now(),
    )
    student_manual = User.objects.create_user(
        email="p3b-tg-s2@example.test", role="student", language="ru",
        telegram_chat_id=71003, telegram_identity_verified_at=timezone.now(),
    )
    outsider = User.objects.create_user(
        email="p3b-tg-out@example.test", role="student", language="ru",
        telegram_chat_id=71004, telegram_identity_verified_at=timezone.now(),
    )
    group = StudentGroup.objects.create(
        teacher=teacher, name="Bio TG 6.0", invite_code="GR-BIO6",
        telegram_chat_id=-1007770001, telegram_chat_title="Bio 11-B",
    )
    add_student_to_group(group, student_manual, actor=teacher, reason="manual_add")

    # Bot permission verification (not_admin -> connected)
    def _mock_not_admin(method, payload=None):
        if method == "getMe":
            return {"id": 999, "username": "grandec_bot"}
        if method == "getChat":
            return {"id": group.telegram_chat_id, "title": "Bio 11-B"}
        if method == "getChatMember":
            return {"status": "member", "can_send_messages": True}
        return {}

    res_na = check_connection(group, call=_mock_not_admin, sleep=lambda _: None)
    assert res_na["state"] == "not_admin" and res_na["operations"]["membership_sync"] is False

    def _mock_admin(method, payload=None):
        if method == "getChatMember":
            return {"status": "administrator"}
        return _mock_not_admin(method, payload)

    res_ok = check_connection(group, call=_mock_admin, sleep=lambda _: None)
    assert res_ok["state"] == "connected" and res_ok["operations"]["membership_sync"] is True

    # Join/leave membership sync: Telegram-origin join request -> approve -> leave removes; manual kept!
    join_evt = sync_chat_member(group.telegram_chat_id, student_tg.telegram_chat_id, "member")
    assert join_evt["action"] == "join_request" and join_evt["created"] is True
    # Replay is idempotent
    replay_evt = sync_chat_member(group.telegram_chat_id, student_tg.telegram_chat_id, "member")
    assert replay_evt["action"] == "join_request" and replay_evt["created"] is False

    req = GroupJoinRequest.objects.get(pk=join_evt["request_id"])
    add_student_to_group(group, student_tg, actor=teacher, reason="join_request_approved", metadata={"request_id": req.pk})
    req.status = GroupJoinRequest.Status.APPROVED
    req.save(update_fields=["status"])

    left_tg = sync_chat_member(group.telegram_chat_id, student_tg.telegram_chat_id, "left")
    assert left_tg["action"] == "removed"
    assert not group.students.filter(pk=student_tg.pk).exists()

    # Manual member leaving Telegram chat is KEPT in classroom roster
    sync_chat_member(group.telegram_chat_id, student_manual.telegram_chat_id, "member")
    left_manual = sync_chat_member(group.telegram_chat_id, student_manual.telegram_chat_id, "left")
    assert left_manual["action"] == "kept_manual"
    assert group.students.filter(pk=student_manual.pk).exists()

    # Deep links: /start exam_<id>, /start hw_<id>, /start essay_<id> (authorized vs unauthorized + localized!)
    course = Course.objects.create(title="Bio Course", slug="p3b-bio-dl", teacher=teacher)
    group_test = Test.objects.create(
        title="Biologiya Yakuniy", course=course, created_by=teacher, subject="biology",
        status=Test.Status.PUBLISHED, is_active=True, assigned_group=group,
        access_type=Test.AccessType.STUDENTS_ONLY, audience_mode=Test.AudienceMode.GROUP_ONLY,
    )
    Question.objects.create(test=group_test, text="DNK?", question_type=Question.QuestionType.SINGLE_CHOICE, position=1)
    hw = Homework.objects.create(
        title="Biologiya Vazifa 1", group=group, test=group_test, created_by=teacher,
        due_date=timezone.now() + timedelta(days=2),
    )
    essay_topic = EssayTopic.objects.create(title="Ekologiya Insho", description="Yozing", subject="uzbek", is_active=True)
    essay_assign = EssayAssignment.objects.create(
        group=group, topic=essay_topic, assigned_by=teacher,
        due_at=timezone.now() + timedelta(days=2),
    )

    def _run_start(tg_user_id: int, lang: str, arg: str):
        reply_mock = AsyncMock()
        upd = SimpleNamespace(
            effective_chat=SimpleNamespace(type="private", id=tg_user_id),
            effective_user=SimpleNamespace(id=tg_user_id, first_name="U", last_name="", username="", language_code=lang),
            message=SimpleNamespace(reply_text=reply_mock, text=f"/start {arg}"),
        )
        ctx = SimpleNamespace(args=[arg], user_data={})
        set_menu_lang(lang)
        async_to_sync(start_handler)(upd, ctx)
        return reply_mock

    # Authorized student (RU) gets Russian exam & homework & essay deep-link cards
    r_exam = _run_start(student_manual.telegram_chat_id, "ru", f"exam_{group_test.pk}")
    assert "Biologiya Yakuniy" in r_exam.await_args[0][0]
    assert "Начать тест в Telegram" in r_exam.await_args[1]["reply_markup"].inline_keyboard[0][0].text

    r_hw = _run_start(student_manual.telegram_chat_id, "ru", f"hw_{hw.pk}")
    assert "Biologiya Vazifa 1" in r_hw.await_args[0][0]
    assert "Открыть задание" in r_hw.await_args[1]["reply_markup"].inline_keyboard[0][0].text

    r_essay = _run_start(student_manual.telegram_chat_id, "ru", f"essay_{essay_assign.pk}")
    assert "Ekologiya Insho" in r_essay.await_args[0][0]

    # Unauthorized outsider does NOT see group-only homework or test title!
    r_denied = _run_start(outsider.telegram_chat_id, "ru", f"hw_{hw.pk}")
    assert "Biologiya Vazifa 1" not in r_denied.await_args[0][0]
    assert "не найдено" in r_denied.await_args[0][0]


def test_tma_hmac_auth_replay_protection_and_all_subject_distinct_result_cards(settings):
    bot_token = "123456:TEST-PHASE3B-HMAC-SECRET-TOKEN"
    settings.TELEGRAM_BOT_TOKEN = bot_token
    cache.clear()

    tg_user = {"id": 88442211, "first_name": "Malika", "last_name": "Toshmatova", "username": "malika_tg", "language_code": "uz"}
    valid_init = _build_signed_init_data(bot_token, tg_user)

    anon = APIClient()

    # Tampered hash -> 401
    tampered = valid_init[:-4] + "dead"
    assert anon.post("/tma/api/auth/", {"init_data": tampered}, format="json").status_code == 401

    # Expired auth_date (> 24h) -> 401
    expired_init = _build_signed_init_data(bot_token, tg_user, auth_date=int(time.time()) - 90000)
    assert anon.post("/tma/api/auth/", {"init_data": expired_init}, format="json").status_code == 401

    # First valid initData succeeds -> JWT access token issued
    auth_resp = anon.post("/tma/api/auth/", {"init_data": valid_init}, format="json")
    assert auth_resp.status_code == 200
    auth_data = auth_resp.json()
    assert auth_data["success"] is True
    token = auth_data["tokens"]["access"]

    # Immediate replay of identical initData -> REJECTED 401!
    replay_resp = anon.post("/tma/api/auth/", {"init_data": valid_init}, format="json")
    assert replay_resp.status_code == 401

    student = User.objects.get(pk=auth_data["user"]["id"])
    teacher = User.objects.create_user(email="p3b-tma-t@example.test", role="teacher")
    course = Course.objects.create(title="TMA All-5", slug="p3b-tma-all5", teacher=teacher)
    tma_group = StudentGroup.objects.create(teacher=teacher, name="TMA Chem Group")
    add_student_to_group(tma_group, student, actor=teacher, reason="manual_add")

    chem_test, chem_qs = _create_mcq_test(teacher, course, title="TMA Kimyo", subject="chemistry", q_count=2)
    eng_test, eng_qs = _create_mcq_test(
        teacher, course, title="TMA IELTS", subject="english", exam_type=Test.ExamType.IELTS_ACADEMIC, q_count=2,
    )
    RashExamPackage.objects.create(
        identifier="tma-chem-p3b",
        test=chem_test,
        subject="chemistry",
        mode=RashExamPackage.Mode.PRACTICE,
        revision="r1",
        source_digest="sd1",
        manifest_digest="md1",
        attribution="GRANDEC",
        distribution_confirmed=True,
        review_confirmed=True,
        published_at=timezone.now(),
    )
    Homework.objects.create(
        title="TMA Chem Assignment",
        group=tma_group,
        test=chem_test,
        created_by=teacher,
        due_date=timezone.now() + timedelta(days=3),
    )

    a_chem = _take_mcq(chem_test, chem_qs, student, [True, False])
    a_eng = _take_mcq(eng_test, eng_qs, student, [True, True])
    TestAttempt.objects.filter(pk=a_eng.pk).update(
        band_score=Decimal("7.0"), cefr_level="C1", section_scores={"reading": {"band": 7.0}},
    )

    # All-subject TMA test filtering
    tma_client = APIClient()
    tma_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    chem_list = tma_client.get("/tma/api/tests/", {"subject": "chemistry"}).json()["tests"]
    assert any(t["id"] == chem_test.pk and t["subject"] == "chemistry" and t["is_english"] is False for t in chem_list)
    assert not any(t["id"] == eng_test.pk for t in chem_list)

    eng_list = tma_client.get("/tma/api/tests/", {"subject": "english"}).json()["tests"]
    assert any(t["id"] == eng_test.pk and t["is_english"] is True and t["scoring_mode"] == "english_skill" for t in eng_list)

    # Distinct TMA result cards: Rasch card for Chemistry vs English skill card for IELTS
    res_all = tma_client.get("/tma/api/results/").json()["results"]
    chem_card = next(r for r in res_all if r["attempt_id"] == a_chem.pk)
    eng_card = next(r for r in res_all if r["attempt_id"] == a_eng.pk)
    assert chem_card["is_english"] is False
    assert chem_card["scoring_state"] is not None and chem_card["scoring_state"] != SCORING_STATE_OFFICIAL_EQUIVALENT
    assert chem_card["english_skills"] is None

    assert eng_card["is_english"] is True
    assert eng_card["is_rash"] is False
    assert eng_card["result_card_type"] == "english_skill"
    assert eng_card["scoring_state"] is None
    assert eng_card["rash_assessment"] is None
    assert eng_card["english_skills"]["band_score"] == 7.0
    assert eng_card["english_skills"]["cefr_level"] == "C1"

    # Attempt detail endpoint bounded SQL queries (no N+1) + distinct card fields
    with CaptureQueriesContext(connection) as ctx:
        eng_detail = tma_client.get(f"/tma/api/attempts/{a_eng.pk}/result/").json()
    assert eng_detail["result_card_type"] == "english_skill"
    assert eng_detail["is_rash"] is False
    assert eng_detail["english_skills"]["cefr_level"] == "C1"
    assert len(ctx) <= 15


def test_telegram_localized_group_summaries_default_privacy_guard_outbox_retry_and_webhook_polling(settings):
    settings.TELEGRAM_BOT_TOKEN = "123456:TEST-TOKEN-SECRET"
    settings.TELEGRAM_WEBHOOK_SECRET = "SUPER-WEBHOOK-SECRET"
    settings.TELEGRAM_GROUP_ALLOW_PUBLIC_INDIVIDUAL_GRADES = False

    assert group_public_privacy_allows_individual_data() is False

    admin = User.objects.create_user(email="p3b-adm@example.test", role="admin", is_staff=True, is_superuser=True)
    teacher = User.objects.create_user(
        email="p3b-grp-t@example.test", role="teacher", language="uz",
        telegram_chat_id=91001, telegram_identity_verified_at=timezone.now(),
    )
    course = Course.objects.create(title="Group Course", slug="p3b-grp-c", teacher=teacher)
    group = StudentGroup.objects.create(
        teacher=teacher, name="11-A Kimyo",
        telegram_chat_id=-10099112233, telegram_chat_title="11-A", telegram_check_status="connected",
    )
    students = [
        User.objects.create_user(
            email=f"p3b-gs{i}@example.test", role="student",
            first_name=f"PrivateStudentName{i}", last_name=f"SecretLast{i}",
            telegram_chat_id=92000 + i, telegram_identity_verified_at=timezone.now(),
        )
        for i in range(3)
    ]
    for s in students:
        add_student_to_group(group, s, actor=teacher, reason="manual_add")

    # 1. RASH Chemistry group assignment with 3 completed students
    chem_test, chem_qs = _create_mcq_test(teacher, course, title="Kimyo Sinov 1", subject="chemistry", q_count=2)
    RashExamPackage.objects.create(
        identifier="grp-chem-p3b",
        test=chem_test,
        subject="chemistry",
        mode=RashExamPackage.Mode.PRACTICE,
        revision="r1",
        source_digest="sd2",
        manifest_digest="md2",
        attribution="GRANDEC",
        distribution_confirmed=True,
        review_confirmed=True,
        published_at=timezone.now(),
    )
    hw_chem = Homework.objects.create(
        title="Kimyo HW", group=group, test=chem_test, created_by=teacher,
        due_date=timezone.now() - timedelta(hours=1),
    )
    for idx, s in enumerate(students):
        att = _take_mcq(chem_test, chem_qs, s, [True, idx % 2 == 0])
        TestAttempt.objects.filter(pk=att.pk).update(classroom_assignment=hw_chem)

    # Default Group Privacy Guard: requesting individual grades or mistakes is BLOCKED!
    with pytest.raises(PermissionError):
        enqueue_group_summary(hw_chem.pk, teacher, include_individual_grades=True)
    with pytest.raises(PermissionError):
        enqueue_group_summary(hw_chem.pk, teacher, include_mistakes=True)
    with pytest.raises(PermissionError):
        enqueue_group_summary(hw_chem.pk, teacher, share_mode="individual")

    # API endpoint returns 403 group_privacy_blocked when teacher requests private grades in group summary
    api_blocked = _api(teacher).post(
        f"/api/tests/rash/assignments/{hw_chem.pk}/telegram-summary/",
        {"include_individual_grades": True},
        format="json",
    )
    assert api_blocked.status_code == 403
    assert api_blocked.json()["code"] == "group_privacy_blocked"

    # Aggregate localized summaries in UZ, RU, EN never leak any student name or individual mistake!
    msg = enqueue_group_summary(hw_chem.pk, teacher, language="uz")
    assert msg is not None
    for lang_code, expected_phrase in (
        ("uz", "Yakunlaganlar: 3/3"),
        ("ru", "Завершили: 3/3"),
        ("en", "Completed: 3/3"),
    ):
        msg.payload["language"] = lang_code
        rendered = render_group_summary(msg, lang_code)
        assert rendered is not None
        chat_id, card = rendered
        assert chat_id == group.telegram_chat_id
        assert expected_phrase in card.text
        for s in students:
            assert s.first_name not in card.text
            assert s.last_name not in card.text
            assert s.email not in card.text

    # 2. English group summary: independent English percentage/band (NEVER Rasch) + UZ/RU/EN localized
    eng_test, eng_qs = _create_mcq_test(
        teacher, course, title="IELTS Group Mock", subject="english", exam_type=Test.ExamType.IELTS_ACADEMIC, q_count=2,
    )
    hw_eng = Homework.objects.create(
        title="IELTS HW", group=group, test=eng_test, created_by=teacher,
        due_date=timezone.now() - timedelta(hours=1),
    )
    eng_att = None
    for s in students:
        att = _take_mcq(eng_test, eng_qs, s, [True, True])
        TestAttempt.objects.filter(pk=att.pk).update(
            classroom_assignment=hw_eng, band_score=Decimal("7.5"), cefr_level="C1",
            section_scores={"listening": {"band": 7.5}},
        )
        att.refresh_from_db()
        eng_att = att

    eng_msg = enqueue_group_summary(hw_eng.pk, teacher, language="en", allow_all_subjects=True)
    assert eng_msg is not None
    _, eng_card = render_group_summary(eng_msg, "en")
    assert "Completed: 3/3" in eng_card.text
    assert "Average IELTS/CEFR band: 7.5" in eng_card.text
    assert "RASH" not in eng_card.text.upper()
    assert "PrivateStudentName0" not in eng_card.text

    # RASH card guard: English attempt MUST NEVER enqueue or render a RASH card
    eng_res = Result.objects.get(attempt=eng_att)
    fake_rev = RashResultRevision.objects.create(
        result=eng_res, number=1, state=RashResultRevision.State.PRACTICE, objective_raw=2,
    )
    enqueue_rash_result(eng_att, fake_rev)
    assert not OutboxMessage.objects.filter(dedup_key=f"rash_result:{fake_rev.pk}:student").exists()
    fake_msg = OutboxMessage(recipient=students[0], event=OutboxMessage.Event.RASH_RESULT, payload={"result_id": eng_res.pk, "revision": 1})
    assert render_rash_card(fake_msg, "en", lambda p: []) is None

    # 3. TelegramService.send_test_result: English skill card + Phase 2C dedup_key idempotency
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"ok": True, "result": {"message_id": 55501}}
    with patch("apps.notifications.services.telegram_service.httpx.Client") as mock_http:
        mock_http.return_value.__enter__.return_value.post.return_value = mock_resp
        r1 = TelegramService.send_test_result(
            chat_id=students[0].telegram_chat_id,
            student_name="Malika",
            test_title=eng_test.title,
            percentage=100.0,
            is_passed=True,
            score="2.00",
            max_score="2.00",
            recipient=students[0],
            attempt=eng_att,
            lang="en",
        )
        r2 = TelegramService.send_test_result(
            chat_id=students[0].telegram_chat_id,
            student_name="Malika",
            test_title=eng_test.title,
            percentage=100.0,
            is_passed=True,
            score="2.00",
            max_score="2.00",
            recipient=students[0],
            attempt=eng_att,
            lang="en",
        )
        assert r1["success"] is True and r2["deduplicated"] is True
        assert mock_http.return_value.__enter__.return_value.post.call_count == 1
        sent_text = mock_http.return_value.__enter__.return_value.post.call_args[1]["json"]["text"]
        assert "IELTS Band: *7.5*" in sent_text and "CEFR Level: *C1*" in sent_text
        assert "Rasch" not in sent_text and "BMB" not in sent_text
        assert NotificationLog.objects.filter(dedup_key=f"tg:test_result:attempt:{eng_att.pk}").count() == 1

    # 4. Group leaderboard command NEVER posts individual grades into group chat (DM teacher only)
    group_reply = AsyncMock()
    dm_send = AsyncMock()
    upd = SimpleNamespace(
        effective_chat=SimpleNamespace(type="supergroup", id=group.telegram_chat_id),
        effective_user=SimpleNamespace(id=teacher.telegram_chat_id, language_code="en"),
        message=SimpleNamespace(reply_text=group_reply),
    )
    ctx = SimpleNamespace(bot=SimpleNamespace(send_message=dm_send))
    set_menu_lang("en")
    async_to_sync(group_results_leaderboard_command)(upd, ctx)
    dm_send.assert_awaited_once()
    assert dm_send.await_args[1]["chat_id"] == teacher.telegram_chat_id
    group_notice = group_reply.await_args[0][0]
    assert "individual grades are not posted" in group_notice.lower()
    assert "PrivateStudentName0" not in group_notice

    # 5. Outbox diagnostics & retry-safe idempotent delivery
    dup_msg = enqueue(teacher, OutboxMessage.Event.RASH_GROUP_SUMMARY, f"rash_group_summary:{hw_chem.pk}", {})
    assert dup_msg is None  # dedup_key enforced

    msg.max_attempts = 1
    msg.save(update_fields=["max_attempts"])

    def _failing_sender(_cid, _card):
        raise RuntimeError("Telegram 503 temporary")

    stats_fail = process_batch(limit=10, sender=_failing_sender)
    assert stats_fail.get(OutboxMessage.Status.DEAD, 0) >= 1
    msg.refresh_from_db()
    assert msg.status == OutboxMessage.Status.DEAD

    # Admin diagnostics sees DEAD row & safely retries it -> SENT on next batch
    diag = _api(admin).get("/api/v1/panel/rash/telegram-outbox/", {"scope": "all"}).json()
    assert "counts_by_status" in diag and "counts_by_event" in diag
    assert any(r["id"] == msg.pk and r["can_retry"] is True for r in diag["results"])

    retry_resp = _api(admin).post(
        f"/api/v1/panel/rash/telegram-outbox/{msg.pk}/retry/",
        {"reason": "Recover after Telegram 503", "scope": "all"},
        format="json",
    )
    assert retry_resp.status_code == 200 and retry_resp.json()["status"] == OutboxMessage.Status.PENDING

    delivered_calls = []
    stats_ok = process_batch(limit=10, sender=lambda cid, c: (delivered_calls.append((cid, c.text)), "tg-msg-42")[1])
    assert stats_ok.get(OutboxMessage.Status.SENT, 0) >= 1
    msg.refresh_from_db()
    assert msg.status == OutboxMessage.Status.SENT and msg.external_id == "tg-msg-42"

    # Retrying an already-SENT message is blocked (409 already_sent)
    assert _api(admin).post(f"/api/v1/panel/rash/telegram-outbox/{msg.pk}/retry/", {}, format="json").status_code == 409
    # Re-delivering with stale worker_id is fenced
    assert deliver(msg.pk, "stale-worker", sender=lambda _c, _k: "dup") == "not_owner"

    # 6. Webhook auto-configuration + Polling compatibility
    settings.TELEGRAM_WEBHOOK_MODE = False
    poll_out = ensure_webhook(domain="grandec.uz", settings_obj=settings, sleep=lambda _: None)
    assert poll_out.status == "skipped_polling" and poll_out.ok is True

    settings.TELEGRAM_WEBHOOK_MODE = True
    api_calls: list[tuple[str, dict | None]] = []

    def _webhook_api(method, payload=None):
        api_calls.append((method, payload))
        if method == "getWebhookInfo":
            if any(m == "setWebhook" for m, _ in api_calls):
                return {
                    "url": "https://grandec.uz/api/notifications/telegram/webhook/",
                    "allowed_updates": ["message", "callback_query", "inline_query", "my_chat_member", "chat_member"],
                    "pending_update_count": 0,
                }
            return {"url": "", "allowed_updates": []}
        return {"ok": True}

    wh_out = ensure_webhook(domain="grandec.uz", settings_obj=settings, call=_webhook_api, sleep=lambda _: None)
    assert wh_out.status == "configured" and wh_out.ok is True
    set_payload = next(p for m, p in api_calls if m == "setWebhook")
    assert set_payload["drop_pending_updates"] is False
    assert settings.TELEGRAM_BOT_TOKEN not in wh_out.line()
    assert settings.TELEGRAM_WEBHOOK_SECRET not in wh_out.line()
