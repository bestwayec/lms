"""Phase 6: /newmock 5-subject parity (subject + RASH toggle) and canonical .xlsx RASH/Band exports."""

from __future__ import annotations

import io
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from asgiref.sync import async_to_sync
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.group_service import export_group_to_excel
from apps.courses.models import Course, Homework, StudentGroup
from apps.notifications.bot.handlers import (
    auth_conversation_handler,
    newmock_handler,
    newmock_mode_callback,
    newmock_subject_callback,
    teacher_excel_report_handler,
)
from apps.results.models import Result
from apps.tests.exam_analytics import (
    EXPORT_SUBJECT_LABELS,
    RESULT_EXPORT_HEADERS,
    result_mode_label,
)
from apps.tests.mock_service import (
    MOCK_SUBJECTS,
    RASH_SUBJECTS,
    create_quick_mock,
    looks_like_mock_keys,
    parse_newmock_args,
)
from apps.tests.models import (
    Choice,
    Question,
    RashCalibration,
    RashExamPackage,
    RashExternalEssayScore,
    RashResultRevision,
    StudentAnswer,
    Test,
    TestAttempt,
)
from apps.tests.rasch_core import MODEL_RASCH_1PL
from apps.tests.services import SubmitAttemptService

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _api(user) -> APIClient:
    client = APIClient()
    client.force_authenticate(user)
    return client


def _keys(n: int = 4) -> str:
    return "".join(f"{i}{'abcd'[(i - 1) % 4]}" for i in range(1, n + 1))


def _msg_update(text: str, tg_id: int):
    message = SimpleNamespace(
        text=text,
        reply_text=AsyncMock(),
        chat=SimpleNamespace(id=tg_id, type="private"),
        message_id=1,
    )
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=tg_id, first_name="Ustoz", last_name="Muallim", username="ustoz"),
        effective_chat=SimpleNamespace(id=tg_id, type="private"),
        message=message,
        callback_query=None,
    )
    return update, message


def _context(args=None):
    return SimpleNamespace(
        args=list(args or []),
        user_data={},
        bot=SimpleNamespace(send_message=AsyncMock(), send_document=AsyncMock()),
    )


def _reply_callbacks(message) -> list[str]:
    markup = message.reply_text.await_args.kwargs["reply_markup"]
    return [btn.callback_data for row in markup.inline_keyboard for btn in row if btn.callback_data]


def _make_rash_flow(
    admin,
    teacher,
    student,
    group,
    subject: str,
    *,
    mode: str = RashExamPackage.Mode.FULL,
    category: str = Test.AssessmentCategory.FULL_MOCK,
    correct_flags: tuple[bool, ...] = (True, True, True, False),
    title: str | None = None,
):
    """enable_rash test + released package + approved 1PL calibration + calibrated attempt."""
    suffix = f"{subject}-{Test.objects.count()}"
    course = Course.objects.create(
        title=f"{subject} course {suffix}", slug=f"{subject}-course-{suffix}", teacher=teacher, subject=subject
    )
    test = Test.objects.create(
        title=title or f"{subject.upper()} RASH Mock",
        course=course,
        created_by=teacher,
        subject=subject,
        exam_type=Test.ExamType.NATIONAL_CERT,
        assessment_category=category,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
        enable_rash=True,
        status=Test.Status.PUBLISHED,
        show_results_immediately=True,
    )
    questions = []
    for idx, _flag in enumerate(correct_flags, start=1):
        q = Question.objects.create(
            test=test,
            position=idx,
            text=f"Q{idx}",
            question_type=Question.QuestionType.SINGLE_CHOICE,
            points=1,
            config={"rash_label": f"Q{idx}", "topic": "imlo"},
        )
        Choice.objects.create(question=q, text="ok", is_correct=True)
        Choice.objects.create(question=q, text="no", is_correct=False)
        questions.append(q)
    now = timezone.now()
    package = RashExamPackage.objects.create(
        identifier=f"{subject}-excel-{test.pk}",
        test=test,
        subject=subject,
        profile_key=f"ms_{subject}",
        mode=mode,
        source_origin=RashExamPackage.SourceOrigin.STUDIO_PACKAGE,
        revision="1.0",
        source_digest="a" * 64,
        manifest_digest="b" * 64,
        attribution="GRANDEC",
        review_confirmed=True,
        distribution_confirmed=True,
        classroom_distribution_confirmed=True,
        published_at=now - timedelta(hours=1),
    )
    RashCalibration.objects.create(
        package=package,
        subject=subject,
        version="v1",
        status=RashCalibration.Status.APPROVED,
        approved_at=now - timedelta(minutes=30),
        approved_by=admin,
        model_type=MODEL_RASCH_1PL,
        dataset_digest="c" * 64,
        reference=f"Approved 1PL calibration for {subject}",
        mean=Decimal("0"),
        standard_deviation=Decimal("1"),
        difficulties={f"Q{i}": "-1.0" for i in range(1, len(correct_flags) + 1)},
        diagnostics={"warnings": []},
        eligible_count=50,
        synthetic=False,
    )
    hw = Homework.objects.create(
        title=f"HW {test.pk}", group=group, test=test, created_by=teacher, due_date=now + timedelta(days=2)
    )
    attempt = TestAttempt.objects.create(
        test=test, student=student, status=TestAttempt.Status.IN_PROGRESS, classroom_assignment=hw
    )
    for q, ok in zip(questions, correct_flags):
        ans = StudentAnswer.objects.create(attempt=attempt, question=q)
        ans.selected_choices.add(q.choices.get(is_correct=ok))
    if subject == "uzbek" and mode == RashExamPackage.Mode.FULL:
        RashExternalEssayScore.objects.create(
            attempt=attempt,
            verified_score=Decimal("18.0"),
            status=RashExternalEssayScore.Status.APPROVED,
            revision=1,
        )
    SubmitAttemptService.execute(attempt.pk, student)
    result = Result.objects.get(attempt=attempt)
    rev = result.rash_revisions.order_by("-number").first()
    return test, package, result, rev, hw


# ---------------------------------------------------------------------------
# 1. /newmock parsing + create_quick_mock 5-subject parity
# ---------------------------------------------------------------------------


def test_parse_newmock_args_supports_five_subjects_and_rash_flag():
    assert parse_newmock_args("1a2b3c4d") == ("uzbek", False, "1a2b3c4d")
    assert parse_newmock_args("kimyo 1a2b3c4d") == ("chemistry", False, "1a2b3c4d")
    assert parse_newmock_args("kimyo rash 1a2b3c4d") == ("chemistry", True, "1a2b3c4d")
    assert parse_newmock_args("biologiya 1pl 1a2b3c4d") == ("biology", True, "1a2b3c4d")
    assert parse_newmock_args("huquq rash 1:A, 2:B, 3:C") == ("law", True, "1:A, 2:B, 3:C")
    assert parse_newmock_args("ona_tili rash 1a2b") == ("uzbek", True, "1a2b")
    assert parse_newmock_args("rash 1a2b3c") == ("uzbek", True, "1a2b3c")
    # English is IELTS/CEFR — the RASH toggle must never leak onto it.
    assert parse_newmock_args("english rash 1a2b3c") == ("english", False, "1a2b3c")
    assert parse_newmock_args("ingliz 1a2b3c") == ("english", False, "1a2b3c")
    assert parse_newmock_args("") == ("uzbek", False, "")


def test_looks_like_mock_keys_rejects_menu_buttons_and_sentences():
    assert looks_like_mock_keys("1a2b3c4d") is True
    assert looks_like_mock_keys("1:A, 2:B, 3:C, 4:D") is True
    assert looks_like_mock_keys("A B C D A") is True
    assert looks_like_mock_keys("ABCDABCD") is True
    assert looks_like_mock_keys("📊 O'quvchilar natijalari (Excel)") is False
    assert looks_like_mock_keys("Salom ustoz, bugun dars bormi?") is False
    assert looks_like_mock_keys("") is False
    assert looks_like_mock_keys("/start") is False


@pytest.mark.django_db
@pytest.mark.parametrize("subject", MOCK_SUBJECTS)
@pytest.mark.parametrize("enable_rash", [False, True])
def test_create_quick_mock_five_subject_parity_and_subject_specific_course(subject, enable_rash):
    teacher = User.objects.create_user(
        email=f"nm-{subject}-{int(enable_rash)}@example.test", password="pw", role="teacher"
    )
    keys = _keys(4)
    res = create_quick_mock(teacher, keys, subject=subject, enable_rash=enable_rash, time_limit_minutes=45)

    test = Test.objects.select_related("course").get(pk=res["test_id"])
    expected_rash = bool(enable_rash) and subject in RASH_SUBJECTS
    label = EXPORT_SUBJECT_LABELS[subject]

    # 1) Subject + RASH toggle parity
    assert test.subject == subject
    assert res["subject"] == subject
    assert test.enable_rash is expected_rash
    assert res["enable_rash"] is expected_rash
    assert test.scoring_type == (Test.ScoringType.RASCH_DYNAMIC if expected_rash else Test.ScoringType.STANDARD)
    assert res["subject_label"] == label
    assert label in test.title and res["mock_code"] in test.title
    assert label in test.description
    assert all(label in q.text for q in test.questions.all())
    assert test.time_limit_minutes == 45
    assert test.questions.count() == 4

    # 2) Course name / description / subject match the chosen subject
    course = test.course
    assert course.subject == subject
    assert "Mock" in course.title and label in course.title
    assert label in course.description
    assert res["course_id"] == course.id

    # 3) Same subject reuses its course; a different subject gets a different course
    again = create_quick_mock(teacher, keys, subject=subject, enable_rash=False)
    assert again["course_id"] == course.id
    other_subject = "biology" if subject != "biology" else "law"
    other = create_quick_mock(teacher, keys, subject=other_subject)
    assert other["course_id"] != course.id
    other_course = Course.objects.get(pk=other["course_id"])
    assert other_course.subject == other_subject
    assert EXPORT_SUBJECT_LABELS[other_subject] in other_course.title


@pytest.mark.django_db
def test_create_quick_mock_rejects_unknown_subject():
    teacher = User.objects.create_user(email="nm-bad-subj@example.test", password="pw", role="teacher")
    with pytest.raises(ValueError):
        create_quick_mock(teacher, _keys(2), subject="astronomy")


# ---------------------------------------------------------------------------
# 2. Bot /newmock handlers — 5 subjects + RASH toggle
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_newmock_bot_wizard_and_command_cover_all_five_subjects():
    tg_id = 770011
    teacher = User.objects.create_user(
        email="nm-bot-t@example.test",
        password="pw",
        role="teacher",
        telegram_chat_id=tg_id,
        telegram_identity_verified_at=timezone.now(),
    )
    keys = _keys(4)

    # 1) /newmock without keys → 5-subject wizard with RASH-aware picker
    update, message = _msg_update("", tg_id)
    ctx = _context()
    async_to_sync(newmock_handler)(update, ctx)
    text = message.reply_text.await_args.args[0]
    assert "newmock" in text.lower() and "5 FAN" in text
    callbacks = _reply_callbacks(message)
    for subj in MOCK_SUBJECTS:
        assert f"nm_subj_{subj}" in callbacks

    # 2) Callback for a RASH subject → RASH/plain mode keyboard (no waiting yet)
    message.reply_text.reset_mock()
    async_to_sync(newmock_subject_callback)(update, ctx, "chemistry")
    assert "Kimyo" in message.reply_text.await_args.args[0]
    callbacks = _reply_callbacks(message)
    assert "nm_mode_chemistry_rash" in callbacks and "nm_mode_chemistry_plain" in callbacks
    assert not ctx.user_data.get("awaiting_newmock_keys")

    # 3) RASH chosen → awaiting keys with subject + enable_rash stored
    message.reply_text.reset_mock()
    async_to_sync(newmock_mode_callback)(update, ctx, "chemistry", "rash")
    prompt = message.reply_text.await_args.args[0]
    assert "Kimyo" in prompt and "1PL RASH" in prompt
    assert ctx.user_data["awaiting_newmock_keys"] is True
    assert ctx.user_data["newmock_subject"] == "chemistry"
    assert ctx.user_data["newmock_rash"] is True

    # 4) Teacher sends keys as the next text message → chemistry RASH test created
    key_update, key_message = _msg_update(keys, tg_id)
    async_to_sync(auth_conversation_handler)(key_update, ctx)
    reply = key_message.reply_text.await_args.args[0]
    assert "Kimyo" in reply and "1PL RASH" in reply
    created = Test.objects.filter(created_by=teacher, subject="chemistry").order_by("-pk").first()
    assert created is not None
    assert created.enable_rash is True and created.scoring_type == Test.ScoringType.RASCH_DYNAMIC
    assert created.course.subject == "chemistry" and "Kimyo" in created.course.title
    assert "awaiting_newmock_keys" not in ctx.user_data

    # 5) English via callback: no RASH toggle — straight to the IELTS/CEFR keys prompt
    message.reply_text.reset_mock()
    async_to_sync(newmock_subject_callback)(update, ctx, "english")
    prompt = message.reply_text.await_args.args[0]
    assert "Ingliz tili" in prompt and "IELTS / CEFR" in prompt
    assert ctx.user_data["awaiting_newmock_keys"] is True and ctx.user_data["newmock_rash"] is False

    # 6) Command form `/newmock kimyo rash <keys>` → RASH mock
    cmd_update, cmd_message = _msg_update("", tg_id)
    async_to_sync(newmock_handler)(cmd_update, _context(args=["kimyo", "rash", keys]))
    reply = cmd_message.reply_text.await_args.args[0]
    assert "Kimyo" in reply and "1PL RASH" in reply
    assert Test.objects.filter(created_by=teacher, subject="chemistry", enable_rash=True).count() >= 2

    # 7) Command form `/newmock english <keys>` → English, RASH never enabled
    eng_update, eng_message = _msg_update("", tg_id)
    async_to_sync(newmock_handler)(eng_update, _context(args=["english", keys]))
    reply = eng_message.reply_text.await_args.args[0]
    assert "Ingliz tili" in reply and "IELTS / CEFR" in reply
    eng_test = Test.objects.filter(created_by=teacher, subject="english").order_by("-pk").first()
    assert eng_test is not None and eng_test.enable_rash is False
    assert eng_test.scoring_type == Test.ScoringType.STANDARD

    # 8) Legacy form `/newmock <keys>` keeps working (Ona tili, plain)
    legacy_update, legacy_message = _msg_update("", tg_id)
    async_to_sync(newmock_handler)(legacy_update, _context(args=[keys]))
    assert "Ona tili" in legacy_message.reply_text.await_args.args[0]
    legacy = Test.objects.filter(created_by=teacher, subject="uzbek").order_by("-pk").first()
    assert legacy is not None and legacy.enable_rash is False


@pytest.mark.django_db
def test_newmock_wizard_waiting_state_ignores_menu_text_and_cancel_clears_it():
    tg_id = 770012
    teacher = User.objects.create_user(
        email="nm-bot-wait@example.test",
        password="pw",
        role="teacher",
        telegram_chat_id=tg_id,
        telegram_identity_verified_at=timezone.now(),
    )
    update, message = _msg_update("", tg_id)
    ctx = _context()
    async_to_sync(newmock_subject_callback)(update, ctx, "law")
    async_to_sync(newmock_mode_callback)(update, ctx, "law", "rash")
    assert ctx.user_data["awaiting_newmock_keys"] is True

    # A persistent-menu label must NOT be parsed as an answer key.
    menu_update, menu_message = _msg_update("📊 O'quvchilar natijalari (Excel)", tg_id)
    async_to_sync(auth_conversation_handler)(menu_update, ctx)
    assert "kalitiga o'xshamadi" in menu_message.reply_text.await_args.args[0]
    assert Test.objects.filter(created_by=teacher, subject="law").count() == 0

    # /cancel clears the waiting state.
    cancel_update, cancel_message = _msg_update("/cancel", tg_id)
    async_to_sync(auth_conversation_handler)(cancel_update, ctx)
    assert "bekor qilindi" in cancel_message.reply_text.await_args.args[0]
    assert "awaiting_newmock_keys" not in ctx.user_data


@pytest.mark.django_db
def test_newmock_callbacks_deny_students():
    tg_id = 770013
    User.objects.create_user(
        email="nm-bot-student@example.test",
        password="pw",
        role="student",
        telegram_chat_id=tg_id,
        telegram_identity_verified_at=timezone.now(),
    )
    update, message = _msg_update("", tg_id)
    ctx = _context()
    async_to_sync(newmock_subject_callback)(update, ctx, "chemistry")
    assert "faqat o'qituvchilar uchun" in message.reply_text.await_args.args[0]
    message.reply_text.reset_mock()
    async_to_sync(newmock_mode_callback)(update, ctx, "chemistry", "rash")
    assert "faqat o'qituvchilar uchun" in message.reply_text.await_args.args[0]
    assert "awaiting_newmock_keys" not in ctx.user_data


# ---------------------------------------------------------------------------
# 3. Canonical .xlsx exports with RASH / Band columns (Web + Bot)
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@pytest.mark.parametrize("subject", RASH_SUBJECTS)
def test_teacher_report_xlsx_has_canonical_rash_columns_for_every_rash_subject(subject):
    admin = User.objects.create_superuser(email=f"xls-admin-{subject}@example.test", password="pw")
    teacher = User.objects.create_user(email=f"xls-teacher-{subject}@example.test", password="pw", role="teacher")
    student = User.objects.create_user(
        email=f"xls-student-{subject}@example.test", password="pw", role="student", first_name="Aziza", last_name="Karimova"
    )
    group = StudentGroup.objects.create(name=f"{subject} group", subject=subject, teacher=teacher)
    group.students.add(student)

    test, _package, result, rev, _hw = _make_rash_flow(admin, teacher, student, group, subject)
    assert rev is not None and rev.state == RashResultRevision.State.FINAL
    assert rev.score is not None and rev.level in {"A+", "A", "B+", "B", "C+", "C"}
    assert result_mode_label(test) == "Exam"

    # Web teacher cabinet one-click download (XLSX)
    resp = _api(teacher).get(
        f"/api/v1/teacher/studio/tests/{test.pk}/report/export/", {"type": "xlsx", "group": group.pk}
    )
    assert resp.status_code == 200, resp.content[:200]
    assert "spreadsheetml" in resp["Content-Type"]
    wb = load_workbook(io.BytesIO(resp.content))
    assert wb.sheetnames == ["Report", "Questions"]
    rows = list(wb["Report"].iter_rows(values_only=True))
    assert list(rows[1]) == RESULT_EXPORT_HEADERS
    row = rows[2]
    assert row[0] == "Aziza Karimova"
    assert row[1] == EXPORT_SUBJECT_LABELS[subject]
    assert row[2] == test.title
    assert row[3] == "Exam"
    assert row[4] == 3  # correct answers
    assert float(row[5]) == pytest.approx(float(result.percentage), abs=0.01)
    assert Decimal(str(row[6])) == rev.score
    assert row[7] == rev.level
    assert isinstance(row[8], str) and len(row[8]) == 16  # "YYYY-MM-DD HH:MM"


@pytest.mark.django_db
def test_teacher_report_xlsx_covers_english_band_practice_and_standard_tests():
    admin = User.objects.create_superuser(email="xls-mix-admin@example.test", password="pw")
    teacher = User.objects.create_user(email="xls-mix-teacher@example.test", password="pw", role="teacher")
    student = User.objects.create_user(
        email="xls-mix-student@example.test", password="pw", role="student", first_name="Bek", last_name="Band"
    )
    group = StudentGroup.objects.create(name="Mixed group", subject="english", teacher=teacher)
    group.students.add(student)
    client = _api(teacher)

    # a) English IELTS full mock → Rejim=Exam, Daraja = Band (CEFR), RASH ball empty
    eng_course = Course.objects.create(title="English course", slug="eng-xls-mix", teacher=teacher, subject="english")
    eng_test = Test.objects.create(
        title="IELTS Academic Mock 1",
        course=eng_course,
        created_by=teacher,
        subject="english",
        exam_type=Test.ExamType.IELTS_ACADEMIC,
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        status=Test.Status.PUBLISHED,
        show_results_immediately=True,
    )
    q = Question.objects.create(test=eng_test, position=1, text="Q1", question_type=Question.QuestionType.SINGLE_CHOICE, points=1)
    right = Choice.objects.create(question=q, text="ok", is_correct=True)
    Choice.objects.create(question=q, text="no", is_correct=False)
    hw_eng = Homework.objects.create(
        title="HW IELTS", group=group, test=eng_test, created_by=teacher, due_date=timezone.now() + timedelta(days=2)
    )
    att_eng = TestAttempt.objects.create(
        test=eng_test, student=student, status=TestAttempt.Status.IN_PROGRESS, classroom_assignment=hw_eng
    )
    StudentAnswer.objects.create(attempt=att_eng, question=q).selected_choices.add(right)
    SubmitAttemptService.execute(att_eng.pk, student)
    TestAttempt.objects.filter(pk=att_eng.pk).update(band_score=Decimal("7.0"), cefr_level="C1")

    resp = client.get(f"/api/v1/teacher/studio/tests/{eng_test.pk}/report/export/", {"type": "xlsx", "group": group.pk})
    assert resp.status_code == 200
    rows = list(load_workbook(io.BytesIO(resp.content))["Report"].iter_rows(values_only=True))
    assert list(rows[1]) == RESULT_EXPORT_HEADERS
    eng_row = rows[2]
    assert eng_row[0] == "Bek Band" and eng_row[1] == "Ingliz tili" and eng_row[2] == "IELTS Academic Mock 1"
    assert eng_row[3] == "Exam"
    assert eng_row[6] in ("", None)  # no RASH calibrated score for English
    assert eng_row[7] == "7.0 (C1)"
    assert eng_row[8]

    # b) RASH practice package → Rejim=Practice, no calibrated score yet
    practice_test, _pkg, _res, practice_rev, _hw2 = _make_rash_flow(
        admin,
        teacher,
        student,
        group,
        "chemistry",
        mode=RashExamPackage.Mode.PRACTICE,
        category=Test.AssessmentCategory.CLASSROOM_QUIZ,
        title="Kimyo RASH Practice",
    )
    assert practice_rev.state != RashResultRevision.State.FINAL
    resp = client.get(f"/api/v1/teacher/studio/tests/{practice_test.pk}/report/export/", {"type": "xlsx", "group": group.pk})
    rows = list(load_workbook(io.BytesIO(resp.content))["Report"].iter_rows(values_only=True))
    practice_row = rows[2]
    assert practice_row[1] == "Kimyo" and practice_row[3] == "Practice"
    assert practice_row[6] in ("", None) and practice_row[7] in ("", None)
    assert practice_row[4] == 3 and float(practice_row[5]) == pytest.approx(75.0)

    # c) Plain non-RASH classroom test → Rejim=Practice, percentage filled, RASH columns empty
    plain_course = Course.objects.create(title="Bio plain", slug="bio-xls-plain", teacher=teacher, subject="biology")
    plain_test = Test.objects.create(
        title="Biologiya oraliq nazorat",
        course=plain_course,
        created_by=teacher,
        subject="biology",
        assessment_category=Test.AssessmentCategory.CLASSROOM_QUIZ,
        status=Test.Status.PUBLISHED,
        show_results_immediately=True,
    )
    pq = Question.objects.create(test=plain_test, position=1, text="Q1", question_type=Question.QuestionType.SINGLE_CHOICE, points=1)
    pq_right = Choice.objects.create(question=pq, text="ok", is_correct=True)
    Choice.objects.create(question=pq, text="no", is_correct=False)
    hw_plain = Homework.objects.create(
        title="HW Bio", group=group, test=plain_test, created_by=teacher, due_date=timezone.now() + timedelta(days=2)
    )
    att_plain = TestAttempt.objects.create(
        test=plain_test, student=student, status=TestAttempt.Status.IN_PROGRESS, classroom_assignment=hw_plain
    )
    StudentAnswer.objects.create(attempt=att_plain, question=pq).selected_choices.add(pq_right)
    SubmitAttemptService.execute(att_plain.pk, student)
    resp = client.get(f"/api/v1/teacher/studio/tests/{plain_test.pk}/report/export/", {"type": "xlsx", "group": group.pk})
    rows = list(load_workbook(io.BytesIO(resp.content))["Report"].iter_rows(values_only=True))
    plain_row = rows[2]
    assert plain_row[1] == "Biologiya" and plain_row[3] == "Practice"
    assert plain_row[4] == 1 and float(plain_row[5]) == pytest.approx(100.0)
    assert plain_row[6] in ("", None) and plain_row[7] in ("", None)


@pytest.mark.django_db
def test_group_excel_export_has_test_results_sheet_with_rash_and_band_columns():
    admin = User.objects.create_superuser(email="gx-admin@example.test", password="pw")
    teacher = User.objects.create_user(email="gx-teacher@example.test", password="pw", role="teacher")
    chem_student = User.objects.create_user(
        email="gx-chem@example.test", password="pw", role="student", first_name="=1+1", last_name=""
    )
    eng_student = User.objects.create_user(
        email="gx-eng@example.test", password="pw", role="student", first_name="Bek", last_name="Band"
    )
    group = StudentGroup.objects.create(name="Parity Group", subject="chemistry", teacher=teacher)
    group.students.add(chem_student, eng_student)

    _chem_test, _pkg, _chem_result, chem_rev, _hw = _make_rash_flow(
        admin, teacher, chem_student, group, "chemistry", title="Kimyo RASH Mock"
    )
    assert chem_rev.state == RashResultRevision.State.FINAL and chem_rev.level

    eng_course = Course.objects.create(title="English course", slug="eng-course-gx", teacher=teacher, subject="english")
    eng_test = Test.objects.create(
        title="IELTS Academic Mock 1",
        course=eng_course,
        created_by=teacher,
        subject="english",
        exam_type=Test.ExamType.IELTS_ACADEMIC,
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        status=Test.Status.PUBLISHED,
        show_results_immediately=True,
    )
    q = Question.objects.create(test=eng_test, position=1, text="Q1", question_type=Question.QuestionType.SINGLE_CHOICE, points=1)
    right = Choice.objects.create(question=q, text="ok", is_correct=True)
    Choice.objects.create(question=q, text="no", is_correct=False)
    att = TestAttempt.objects.create(test=eng_test, student=eng_student, status=TestAttempt.Status.IN_PROGRESS)
    StudentAnswer.objects.create(attempt=att, question=q).selected_choices.add(right)
    SubmitAttemptService.execute(att.pk, eng_student)
    TestAttempt.objects.filter(pk=att.pk).update(band_score=Decimal("7.0"), cefr_level="C1")

    # Web cabinet one-click download for the group workbook
    resp = _api(teacher).get(f"/api/v1/school/groups/{group.id}/export/excel/")
    assert resp.status_code == 200
    assert "spreadsheetml" in resp["Content-Type"]

    wb = load_workbook(io.BytesIO(resp.content))
    assert wb.sheetnames == ["Guruh Monitoringi", "Test natijalari"]
    rows = list(wb["Test natijalari"].iter_rows(values_only=True))
    assert list(rows[1]) == RESULT_EXPORT_HEADERS
    by_test = {row[2]: row for row in rows[2:] if row[2]}

    chem_row = by_test["Kimyo RASH Mock"]
    assert chem_row[0] == "'=1+1"  # formula-injection neutralized
    assert chem_row[1] == "Kimyo"
    assert chem_row[3] == "Exam"
    assert chem_row[4] == 3
    assert float(chem_row[5]) == pytest.approx(75.0)
    assert Decimal(str(chem_row[6])) == chem_rev.score
    assert chem_row[7] == chem_rev.level
    assert chem_row[8]

    eng_row = by_test["IELTS Academic Mock 1"]
    assert eng_row[0] == "Bek Band"
    assert eng_row[1] == "Ingliz tili"
    assert eng_row[3] == "Exam"
    assert eng_row[6] in ("", None)
    assert eng_row[7] == "7.0 (C1)"

    # Direct service call yields the same canonical structure (used by /school/groups/<id>/export/excel/)
    direct = load_workbook(io.BytesIO(export_group_to_excel(group)))
    assert direct.sheetnames == ["Guruh Monitoringi", "Test natijalari"]
    assert list(next(direct["Test natijalari"].iter_rows(min_row=2, max_row=2, values_only=True))) == RESULT_EXPORT_HEADERS


@pytest.mark.django_db
def test_bot_teacher_excel_report_sends_workbook_with_rash_columns():
    admin = User.objects.create_superuser(email="bot-xls-admin@example.test", password="pw")
    tg_id = 770022
    teacher = User.objects.create_user(
        email="bot-xls-t@example.test",
        password="pw",
        role="teacher",
        first_name="Ustoz",
        last_name="Excel",
        telegram_chat_id=tg_id,
        telegram_identity_verified_at=timezone.now(),
    )
    student = User.objects.create_user(
        email="bot-xls-s@example.test", password="pw", role="student", first_name="Dilnoza", last_name="Test"
    )
    group = StudentGroup.objects.create(name="Bot Excel Group", subject="biology", teacher=teacher)
    group.students.add(student)
    _test, _pkg, _result, rev, _hw = _make_rash_flow(
        admin, teacher, student, group, "biology", title="Biologiya RASH Mock"
    )

    update, _message = _msg_update("", tg_id)
    ctx = _context()
    async_to_sync(teacher_excel_report_handler)(update, ctx)

    # Single group → document is sent immediately (one click).
    assert ctx.bot.send_document.await_count == 1
    kwargs = ctx.bot.send_document.await_args.kwargs
    assert kwargs["filename"].endswith(".xlsx")
    wb = load_workbook(io.BytesIO(kwargs["document"].getvalue()))
    assert wb.sheetnames == ["Guruh Monitoringi", "Test natijalari"]
    rows = list(wb["Test natijalari"].iter_rows(values_only=True))
    assert list(rows[1]) == RESULT_EXPORT_HEADERS
    data = rows[2]
    assert data[0] == "Dilnoza Test"
    assert data[1] == "Biologiya"
    assert data[2] == "Biologiya RASH Mock"
    assert data[3] == "Exam"
    assert data[4] == 3
    assert float(data[5]) == pytest.approx(75.0)
    assert Decimal(str(data[6])) == rev.score
    assert data[7] == rev.level
    assert data[8]

@pytest.mark.django_db
def test_web_quick_mock_api_accepts_five_subjects_rash_toggle_and_time_limit():
    """POST /api/tests/mock/create/ — same 5-subject + enable_rash parity as the bot wizard."""
    teacher = User.objects.create_user(email="nm-api-t@example.test", password="pw", role="teacher")
    client = _api(teacher)
    keys = "1a2b3c4d"

    res = client.post(
        "/api/tests/mock/create/",
        {"keys": keys, "subject": "chemistry", "enable_rash": True, "time_limit": 75},
        format="json",
    )
    assert res.status_code == 201, res.data
    body = res.json()
    assert body["subject"] == "chemistry"
    assert body["enable_rash"] is True
    assert body["time_limit_minutes"] == 75
    test = Test.objects.get(pk=body["test_id"])
    assert test.subject == "chemistry" and test.enable_rash is True
    assert test.scoring_type == Test.ScoringType.RASCH_DYNAMIC
    assert test.time_limit_minutes == 75
    assert test.created_by_id == teacher.pk
    assert test.course.subject == "chemistry" and "Kimyo" in test.course.title

    # English is graded with IELTS/CEFR bands — enable_rash is ignored
    res_eng = client.post(
        "/api/tests/mock/create/",
        {"keys": keys, "subject": "english", "enable_rash": True, "time_limit_minutes": 50},
        format="json",
    )
    assert res_eng.status_code == 201, res_eng.data
    eng = Test.objects.get(pk=res_eng.json()["test_id"])
    assert eng.subject == "english" and eng.enable_rash is False
    assert eng.scoring_type == Test.ScoringType.STANDARD
    assert eng.time_limit_minutes == 50

    # Unknown subject is rejected instead of silently falling back to Ona tili
    bad = client.post("/api/tests/mock/create/", {"keys": keys, "subject": "astronomy"}, format="json")
    assert bad.status_code == 400

    # Students cannot create quick mocks
    student = User.objects.create_user(email="nm-api-s@example.test", password="pw", role="student")
    assert _api(student).post("/api/tests/mock/create/", {"keys": keys}, format="json").status_code == 403
