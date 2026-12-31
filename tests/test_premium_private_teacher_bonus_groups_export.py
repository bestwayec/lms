"""End-to-end backend tests for:
- Stage 1: Premium-only private/paid test visibility, Assigned-Teacher Bonus Banner payload,
  and atomic/idempotent auto-group-join Teacher Access Code redemption.
- Stage 3: Post-exam 1PL+PCM Rasch finalization (A+..C grades), AI essay grading integration
  (mocked OpenRouter), and PII-free live leaderboard + RBAC.
- Stage 4: Teacher Excel (.xlsx, formula-injection-safe, 2 sheets incl. dual-open a/b) &
  UTF-8 PDF export endpoints (strict RBAC) + @grandec_uz_bot Telegram delivery & token redaction.
"""

from __future__ import annotations

import io
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import openpyxl
import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from apps.courses.models import Course, GroupEnrollment, StudentGroup
from apps.essays.models import EssayRubric, EssayRubricCriterion
from apps.exam_ecosystem.live_pin import create_live_session, join_live_session, start_live_session
from apps.payments.models import SubscriptionPlan, UserSubscription
from apps.tests.models import (
    Choice,
    Question,
    StudentAnswer,
    TeacherTestAccessCode,
    TeacherTestAccessRedemption,
    Test,
    TestAttempt,
)

User = get_user_model()


def _create_user(email: str, *, role: str = "student", first_name: str = "Ali", last_name: str = "Valiyev", tg_chat_id: int | None = None):
    user = User.objects.create_user(
        email=email,
        password="TestPassword123!",
        role=role,
        first_name=first_name,
        last_name=last_name,
    )
    if tg_chat_id is not None and hasattr(user, "telegram_chat_id"):
        user.telegram_chat_id = tg_chat_id
        user.save(update_fields=["telegram_chat_id"])
    return user


def _grant_premium(user):
    plan, _ = SubscriptionPlan.objects.get_or_create(
        plan_type=SubscriptionPlan.PlanType.PREMIUM,
        defaults={
            "name": "Premium",
            "price_monthly": Decimal("49000.00"),
            "duration_days": 30,
            "is_unlimited_tests": True,
            "is_unlimited_text_essays": True,
            "is_unlimited_image_essays": True,
            "is_active": True,
            "is_public": True,
        },
    )
    return UserSubscription.objects.create(
        user=user,
        plan=plan,
        status=UserSubscription.Status.ACTIVE,
        started_at=timezone.now() - timedelta(days=1),
        expires_at=timezone.now() + timedelta(days=29),
    )


def _make_paid_test(
    teacher,
    *,
    title: str = "Ona tili Milliy Sertifikat Mock",
    assigned_teacher=None,
    assigned_group=None,
    audience_mode: str = Test.AudienceMode.SUBSCRIBERS_ONLY,
    with_essay: bool = False,
    with_dual_open: bool = False,
):
    course = Course.objects.create(
        title=f"Course {title}",
        slug=f"course-{abs(hash((title, teacher.pk, with_essay))) % 999999}",
        teacher=teacher,
    )
    test = Test.objects.create(
        title=title,
        course=course,
        subject="uzbek",
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        status=Test.Status.PUBLISHED,
        is_active=True,
        is_free=False,
        audience_mode=audience_mode,
        access_type=Test.AccessType.PRO_ONLY if audience_mode == Test.AudienceMode.SUBSCRIBERS_ONLY else Test.AccessType.PUBLIC,
        created_by=teacher,
        assigned_teacher=assigned_teacher or teacher,
        assigned_group=assigned_group,
        time_limit_minutes=90,
        max_attempts=3,
    )
    questions = []
    for pos in range(1, 5):
        q = Question.objects.create(
            test=test,
            text=f"Savol {pos} matni (O‘zbek tili)?",
            question_type="single_choice",
            position=pos,
            points=1,
        )
        c_ok = Choice.objects.create(question=q, text="To'g'ri javob", is_correct=True, position=0)
        c_bad = Choice.objects.create(question=q, text="Noto'g'ri javob", is_correct=False, position=1)
        questions.append((q, c_ok, c_bad))

    if with_dual_open:
        q_dual = Question.objects.create(
            test=test,
            text="36. a) Birinchi qism b) Ikkinchi qism",
            question_type="dual_open_calc",
            correct_text="12 | 24",
            position=36,
            points=2,
        )
        questions.append((q_dual, None, None))

    essay_q = None
    if with_essay:
        essay_q = Question.objects.create(
            test=test,
            text="45. Esse mavzusi: Ilm-fan va yoshlar kelajagi",
            question_type="essay",
            position=45,
            points=24,
        )

    return test, questions, essay_q


@pytest.mark.django_db
class TestStage1PrivateVisibilityBonusBannerAndAutoGroupJoin:
    def test_private_paid_test_visibility_and_teacher_bonus_banner(self):
        lola = _create_user(
            "lola.mansurova@example.com",
            role="teacher",
            first_name="Lola",
            last_name="Mansurova",
        )
        free_outsider = _create_user("free.outsider@example.com", first_name="Hasan", last_name="Husanov")
        premium_student = _create_user("prem.student@example.com", first_name="Malika", last_name="Karimova")
        _grant_premium(premium_student)
        group_student = _create_user("group.student@example.com", first_name="Sardor", last_name="Rustamov")

        group = StudentGroup.objects.create(teacher=lola, name="Lola 11-A", subject="uzbek")
        group.students.add(group_student)

        paid_test, _, _ = _make_paid_test(
            lola,
            title="Lola Ustoz Private Mock",
            assigned_teacher=lola,
            assigned_group=group,
            audience_mode=Test.AudienceMode.GROUP_AND_SUBSCRIBERS,
        )

        # 1. Free outsider cannot browse private/paid test in catalog or start it
        c_free = APIClient()
        c_free.force_authenticate(user=free_outsider)
        list_resp = c_free.get("/api/tests/")
        assert list_resp.status_code == 200
        rows = list_resp.data["results"] if isinstance(list_resp.data, dict) else list_resp.data
        assert all(r["id"] != paid_test.pk for r in rows)
        assert c_free.get(f"/api/tests/{paid_test.pk}/").status_code == 404
        assert c_free.post(f"/api/v1/tests/{paid_test.pk}/start/").status_code == 403

        # 2. Premium student can see and access the test (no teacher bonus banner)
        c_prem = APIClient()
        c_prem.force_authenticate(user=premium_student)
        prem_detail = c_prem.get(f"/api/tests/{paid_test.pk}/")
        assert prem_detail.status_code == 200
        assert prem_detail.data["access"]["has_access"] is True
        assert prem_detail.data.get("access_bonus") is None

        # 3. Group member student sees test AND receives structured Teacher Bonus payload
        c_grp = APIClient()
        c_grp.force_authenticate(user=group_student)
        grp_detail = c_grp.get(f"/api/tests/{paid_test.pk}/")
        assert grp_detail.status_code == 200
        assert grp_detail.data["access"]["has_access"] is True
        bonus = grp_detail.data["access_bonus"]
        assert bonus is not None
        assert bonus["is_teacher_bonus"] is True
        assert bonus["teacher_name"] == "Lola Mansurova"
        assert bonus["group_name"] == "Lola 11-A"
        assert bonus["original_is_paid"] is True
        assert ".tma" not in bonus["teacher_name"]

    def test_code_redemption_auto_joins_target_group_atomically_and_idempotently(self):
        lola = _create_user(
            "lola.code@example.com",
            role="teacher",
            first_name="Lola",
            last_name="Mansurova",
        )
        student = _create_user("student.join@example.com", first_name="Dilnoza", last_name="Qodirova")
        group = StudentGroup.objects.create(teacher=lola, name="Ona tili Pro", subject="uzbek")
        paid_test, _, _ = _make_paid_test(
            lola,
            title="Lola Bonus Mock",
            assigned_teacher=lola,
            audience_mode=Test.AudienceMode.SUBSCRIBERS_ONLY,
        )

        # Teacher creates a code bound to target_group via API
        c_teacher = APIClient()
        c_teacher.force_authenticate(user=lola)
        create_resp = c_teacher.post(
            "/api/v1/teacher/access-codes/",
            {"target_group_id": group.pk, "test_id": paid_test.pk, "note": "Lola bonus"},
            format="json",
        )
        assert create_resp.status_code == 201
        code_str = create_resp.data["code"]
        assert create_resp.data["target_group_id"] == group.pk
        assert create_resp.data["target_group_name"] == "Ona tili Pro"

        # Student redeems code -> unlocks test + auto-joins group
        c_student = APIClient()
        c_student.force_authenticate(user=student)
        r1 = c_student.post("/api/v1/tests/access-codes/redeem/", {"code": f"  {code_str.lower()}  "}, format="json")
        assert r1.status_code == 200
        assert r1.data["already_redeemed"] is False
        assert r1.data["teacher_name"] == "Lola Mansurova"
        assert r1.data["unlocked_test_count"] >= 1
        assert r1.data["joined_group"] == {"id": group.pk, "name": "Ona tili Pro"}

        assert group.students.filter(pk=student.pk).exists()
        assert GroupEnrollment.objects.filter(group=group, student=student, is_active=True).count() == 1

        # Idempotent re-redemption: does NOT duplicate membership or double-increment uses_count
        r2 = c_student.post("/api/v1/tests/access-codes/redeem/", {"code": code_str}, format="json")
        assert r2.status_code == 200
        assert r2.data["already_redeemed"] is True
        assert GroupEnrollment.objects.filter(group=group, student=student, is_active=True).count() == 1
        assert TeacherTestAccessCode.objects.get(code=code_str).uses_count == 1
        assert TeacherTestAccessRedemption.objects.filter(student=student).count() == 1

        # Student now gets Teacher Bonus banner on TestDetail!
        detail = c_student.get(f"/api/tests/{paid_test.pk}/")
        assert detail.status_code == 200
        assert detail.data["access_bonus"]["is_teacher_bonus"] is True
        assert detail.data["access_bonus"]["teacher_name"] == "Lola Mansurova"


@pytest.mark.django_db
class TestStage3And4RaschEssayLeaderboardAndExports:
    def _setup_session_with_students(self, *, with_essay: bool = True):
        teacher = _create_user(
            "teacher.rasch@example.com",
            role="teacher",
            first_name="Lola",
            last_name="Mansurova",
            tg_chat_id=555000111,
        )
        other_teacher = _create_user(
            "other.teacher@example.com",
            role="teacher",
            first_name="Boshqa",
            last_name="Ustoz",
        )
        # Include a formula-injection student name AND a synthetic .tma email student to verify sanitization!
        s1 = _create_user("tg_991122@telegram.tma", first_name="=CMD|'/C calc'!A0", last_name="Alimov")
        s2 = _create_user("tg_991133@telegram.tma", first_name="Zarina", last_name="To‘xtayeva")
        s3 = _create_user("student3@example.com", first_name="Bobur", last_name="Islomov")
        outsider = _create_user("outsider@example.com", first_name="Begona", last_name="Talaba")

        group = StudentGroup.objects.create(teacher=teacher, name="O‘zbek tili 2026", subject="uzbek")
        group.students.add(s1, s2, s3)

        test, questions, essay_q = _make_paid_test(
            teacher,
            title="Milliy Sertifikat O‘zbek tili #1",
            assigned_teacher=teacher,
            assigned_group=group,
            with_essay=with_essay,
            with_dual_open=True,
        )

        # Create active essay rubric for Uzbek
        rubric = EssayRubric.objects.create(
            slug="uzbek-bmb-24",
            name="Ona tili BMB 24",
            subject="uzbek",
            language="uz",
            is_active=True,
        )
        EssayRubricCriterion.objects.create(
            rubric=rubric,
            code="mazmun",
            name="Mazmun va mantiq",
            max_score=Decimal("24.00"),
            order=1,
            is_active=True,
        )

        session = create_live_session(host_teacher=teacher, test=test, group=group, duration_minutes=60)
        join_live_session(session.pin_code, s1)
        join_live_session(session.pin_code, s2)
        join_live_session(session.pin_code, s3)
        start_live_session(session, teacher)

        # Populate answers: s1 gets 4/4 + dual 12|24 + essay, s2 gets 2/4 + essay, s3 gets 1/4
        parts = {p.user_id: p for p in session.participants.select_related("attempt").all()}
        scores_plan = {
            s1.pk: (4, "12 | 24", "Ilm-fan insoniyat taraqqiyotining asosiy tayanchidir va yoshlar kelajagini belgilaydi."),
            s2.pk: (2, "12 | 99", "Yoshlar ta'lim olishi jamiyat ravnaqi uchun juda muhim ahamiyatga ega."),
            s3.pk: (1, "0 | 0", ""),
        }
        for uid, (n_ok, dual_txt, essay_txt) in scores_plan.items():
            att = parts[uid].attempt
            assert att is not None
            TestAttempt.objects.filter(pk=att.pk).update(
                started_at=timezone.now() - timedelta(minutes=30),
                integrity_score=100,
            )
            att.refresh_from_db()

            mcq_qs = [item for item in questions if item[1] is not None]
            for idx, (q, c_ok, c_bad) in enumerate(mcq_qs):
                ans = StudentAnswer.objects.create(
                    attempt=att,
                    question=q,
                    is_correct=(idx < n_ok),
                )
                ans.selected_choices.add(c_ok if idx < n_ok else c_bad)

            dual_q = next(item[0] for item in questions if item[1] is None)
            StudentAnswer.objects.create(
                attempt=att,
                question=dual_q,
                text_answer=dual_txt,
                is_correct=(dual_txt == "12 | 24"),
            )
            if essay_q is not None and essay_txt:
                StudentAnswer.objects.create(
                    attempt=att,
                    question=essay_q,
                    written_text=essay_txt,
                    written_word_count=len(essay_txt.split()),
                )

        return teacher, other_teacher, s1, s2, s3, outsider, group, test, session

    def test_finalize_rasch_with_mocked_ai_essay_and_pii_free_leaderboard(self):
        teacher, other_teacher, s1, s2, _s3, outsider, _group, _test, session = self._setup_session_with_students()

        mock_ai_grade = {
            "ok": True,
            "status": "graded",
            "total_score": 21.0,
            "max_total_score": 24.0,
            "overall_feedback": "Mazmunli va savodli esse.",
            "criteria_scores": [{"code": "mazmun", "name": "Mazmun", "score": 21.0, "comment": "Yaxshi"}],
        }

        # Student & unrelated teacher forbidden from finalizing
        c_stu = APIClient()
        c_stu.force_authenticate(user=s1)
        assert c_stu.post(f"/api/v1/teacher/sessions/{session.pk}/finalize-rasch/").status_code == 403
        # Before finalization, student cannot view leaderboard yet
        assert c_stu.get(f"/api/v1/teacher/sessions/{session.pk}/leaderboard/").status_code == 403

        c_other = APIClient()
        c_other.force_authenticate(user=other_teacher)
        assert c_other.post(f"/api/v1/teacher/sessions/{session.pk}/finalize-rasch/").status_code == 403

        # Host teacher finalizes -> auto-submits, grades essays via mocked AI, runs 1PL+PCM Rasch
        c_teacher = APIClient()
        c_teacher.force_authenticate(user=teacher)
        with (
            patch("apps.essays.rubric_grader.grade_essay_with_rubric_safe", return_value=mock_ai_grade) as mock_grade,
            patch("apps.results.tasks.send_teacher_exam_report_telegram_task.delay") as mock_tg_task,
        ):
            resp = c_teacher.post(f"/api/v1/teacher/sessions/{session.pk}/finalize-rasch/", format="json")
            assert resp.status_code == 200
            assert mock_grade.call_count == 2  # s1 & s2 submitted essays; s3 did not
            assert mock_tg_task.call_count == 0 or mock_tg_task.call_count == 1  # transaction.on_commit in test txn

        board = resp.data["leaderboard"]
        assert len(board) == 3
        assert board[0]["rank"] == 1
        assert board[0]["rasch_grade"] in ("A+", "A", "B+", "B", "C+", "C", "NO_CERT")
        assert board[0]["essay_score"] == 21.0
        assert board[0]["trust_score"] == 100
        # ZERO .tma email leakage in leaderboard
        serialized = str(resp.data)
        assert ".tma" not in serialized
        assert "tg_991122" not in serialized

        # After finalization: enrolled participant can read leaderboard; outsider still gets 403
        lb_stu = c_stu.get(f"/api/v1/teacher/sessions/{session.pk}/leaderboard/")
        assert lb_stu.status_code == 200
        assert len(lb_stu.data["leaderboard"]) == 3
        assert ".tma" not in str(lb_stu.data)

        c_out = APIClient()
        c_out.force_authenticate(user=outsider)
        assert c_out.get(f"/api/v1/teacher/sessions/{session.pk}/leaderboard/").status_code == 403

    def test_excel_and_pdf_exports_rbac_formula_sanitization_and_utf8(self):
        teacher, other_teacher, s1, _s2, _s3, _outsider, group, test, session = self._setup_session_with_students()

        # Finalize first
        c_teacher = APIClient()
        c_teacher.force_authenticate(user=teacher)
        with patch(
            "apps.essays.rubric_grader.grade_essay_with_rubric_safe",
            return_value={"ok": True, "total_score": 20.0, "max_total_score": 24.0, "overall_feedback": "Ok", "criteria_scores": []},
        ):
            assert c_teacher.post(f"/api/v1/teacher/sessions/{session.pk}/finalize-rasch/", {"auto_deliver_telegram": False}, format="json").status_code == 200

        # Student & other teacher -> 403 on export
        c_stu = APIClient()
        c_stu.force_authenticate(user=s1)
        assert c_stu.get(f"/api/v1/teacher/tests/{test.pk}/export/?format=xlsx").status_code == 403
        assert c_stu.get(f"/api/v1/teacher/tests/{test.pk}/export/?format=pdf").status_code == 403

        c_other = APIClient()
        c_other.force_authenticate(user=other_teacher)
        assert c_other.get(f"/api/v1/teacher/tests/{test.pk}/export/?format=xlsx").status_code == 403

        # Teacher downloads valid .xlsx
        rx = c_teacher.get(f"/api/v1/teacher/tests/{test.pk}/export/?format=xlsx&session_id={session.pk}")
        assert rx.status_code == 200
        assert "spreadsheetml" in rx["Content-Type"]
        assert "attachment;" in rx["Content-Disposition"]

        wb = openpyxl.load_workbook(io.BytesIO(rx.content))
        assert wb.sheetnames == ["Leaderboard", "Savollar kesimida"]
        ws1 = wb["Leaderboard"]
        all_cells_s1 = [str(cell.value or "") for row in ws1.iter_rows() for cell in row]
        joined_s1 = " | ".join(all_cells_s1)
        assert "Lola Mansurova" in joined_s1
        assert "Zarina To‘xtayeva" in joined_s1
        assert ".tma" not in joined_s1
        assert "tg_991122" not in joined_s1
        # Formula-injection check: =CMD... MUST be neutralized with leading single-quote!
        formula_cells = [v for v in all_cells_s1 if "CMD" in v]
        assert formula_cells and all(v.startswith("'") for v in formula_cells)

        ws2 = wb["Savollar kesimida"]
        header_s2 = [str(c.value or "") for c in ws2[1]]
        assert "36a" in header_s2 and "36b" in header_s2

        # Teacher downloads valid UTF-8 %PDF-
        rp = c_teacher.get(f"/api/v1/teacher/tests/{test.pk}/export/?format=pdf&group_id={group.pk}")
        assert rp.status_code == 200
        assert rp["Content-Type"] == "application/pdf"
        assert rp.content.startswith(b"%PDF-")
        assert len(rp.content) > 1500
        assert b".tma" not in rp.content

    def test_telegram_report_delivery_and_token_redaction(self):
        teacher, other_teacher, s1, _s2, _s3, _outsider, group, test, session = self._setup_session_with_students(with_essay=False)
        c_teacher = APIClient()
        c_teacher.force_authenticate(user=teacher)

        assert c_teacher.post(
            f"/api/v1/teacher/sessions/{session.pk}/finalize-rasch/",
            {"auto_deliver_telegram": False},
            format="json",
        ).status_code == 200

        # Student & other teacher -> 403
        c_stu = APIClient()
        c_stu.force_authenticate(user=s1)
        assert c_stu.post(f"/api/v1/teacher/tests/{test.pk}/send-report-telegram/", {"format": "both"}, format="json").status_code == 403

        # Teacher dispatches both PDF + XLSX to Telegram
        with patch(
            "apps.notifications.services.telegram_service.TelegramService._send_document",
            return_value={"success": True, "message_id": 777, "error": None},
        ) as mock_send:
            res = c_teacher.post(
                f"/api/v1/teacher/tests/{test.pk}/send-report-telegram/",
                {"format": "both", "session_id": session.pk, "group_id": group.pk},
                format="json",
            )
            assert res.status_code == 200
            assert res.data["sent"] is True
            assert mock_send.call_count == 2
            sent_filenames = [call.kwargs.get("filename", "") for call in mock_send.call_args_list]
            assert any(f.endswith(".pdf") for f in sent_filenames)
            assert any(f.endswith(".xlsx") for f in sent_filenames)
            assert all(call.kwargs.get("chat_id") == 555000111 for call in mock_send.call_args_list)

        # Simulated bot failure containing a fake secret token MUST redact token completely
        secret_tok = "123456789:AAFakeSecretTokenValueForAudit999"
        with patch(
            "apps.notifications.services.telegram_service.TelegramService._send_document",
            side_effect=RuntimeError(f"POST https://api.telegram.org/bot{secret_tok}/sendDocument failed"),
        ):
            fail_res = c_teacher.post(
                f"/api/v1/teacher/tests/{test.pk}/send-report-telegram/",
                {"format": "pdf", "session_id": session.pk},
                format="json",
            )
            assert fail_res.status_code == 502
            assert fail_res.data["sent"] is False
            assert secret_tok not in str(fail_res.data)

        # Teacher without telegram_chat_id receives clean graceful response
        no_tg_teacher = _create_user("notg.teacher@example.com", role="teacher", first_name="NoTg", last_name="Teacher", tg_chat_id=None)
        test_notg, _, _ = _make_paid_test(no_tg_teacher, title="No TG Test", assigned_teacher=no_tg_teacher)
        c_notg = APIClient()
        c_notg.force_authenticate(user=no_tg_teacher)
        res_notg = c_notg.post(
            f"/api/v1/teacher/tests/{test_notg.pk}/send-report-telegram/",
            {"format": "pdf"},
            format="json",
        )
        assert res_notg.status_code == 400
        assert res_notg.data["sent"] is False
        assert res_notg.data["code"] == "NO_TELEGRAM_LINKED"
