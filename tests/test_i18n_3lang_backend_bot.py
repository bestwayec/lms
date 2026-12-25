"""3-language (uz / ru / en) backend & Telegram bot regression tests."""

from __future__ import annotations

import io

import openpyxl
import pytest
from django.test import RequestFactory
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.accounts.models import Profile, User
from apps.core.locale import resolve_lang
from apps.courses.models import Course, StudentGroup
from apps.notifications.bot.entitlement_gate import (
    bot_can_use_titul,
    bot_format_exam_summary,
)
from apps.tests.group_rasch_service import (
    build_group_rasch_excel,
    build_group_rasch_report,
)
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt
from apps.webapi.permissions_entitlements import (
    RequiresProOrPremium,
    RequiresTitulPermission,
)


@pytest.mark.django_db
class TestBackendAndBotThreeLanguages:
    def test_resolve_lang_priority(self):
        rf = RequestFactory()
        user = User.objects.create_user(
            email="lang_user@example.com",
            password="pw",
            first_name="Lang",
            last_name="User",
            language="ru",
        )
        req_default = rf.get("/api/v1/auth/target/")
        req_default.user = user
        assert resolve_lang(req_default) == "ru"

        req_header = rf.get("/api/v1/auth/target/", HTTP_ACCEPT_LANGUAGE="en-US,en;q=0.9")
        req_header.user = user
        assert resolve_lang(req_header) == "en"

        assert resolve_lang(req_header, explicit="uz") == "uz"

    def test_entitlement_permissions_localize_uz_ru_en(self):
        rf = RequestFactory()
        free_user = User.objects.create_user(
            email="free_lang@example.com",
            password="pw",
            first_name="Free",
            last_name="Student",
            role="student",
        )
        pro_perm = RequiresProOrPremium()
        titul_perm = RequiresTitulPermission()

        for lang, expected_pro, expected_titul in (
            ("uz", "PRO yoki Premium", "admin ruxsati"),
            ("ru", "PRO или Premium", "одобрением администратора"),
            ("en", "PRO or Premium", "approved by an administrator"),
        ):
            req = rf.get("/api/v1/test/", HTTP_ACCEPT_LANGUAGE=lang)
            req.user = free_user

            with pytest.raises(PermissionDenied) as pro_exc:
                pro_perm.has_permission(req, None)
            assert str(pro_exc.value.detail["lang"]) == lang
            assert expected_pro in str(pro_exc.value.detail["message"])

            with pytest.raises(PermissionDenied) as titul_exc:
                titul_perm.has_permission(req, None)
            assert str(titul_exc.value.detail["lang"]) == lang
            assert expected_titul in str(titul_exc.value.detail["message"])

    def test_student_target_api_returns_localized_labels(self):
        user = User.objects.create_user(
            email="target_lang@example.com",
            password="pw",
            first_name="Target",
            last_name="Student",
            role="student",
        )
        Profile.objects.get_or_create(user=user)
        client = APIClient()
        client.force_authenticate(user=user)

        res_ru = client.patch(
            "/api/v1/auth/target/",
            {"target_exam_type": "milliy_sertifikat", "target_subject": "kimyo", "target_grade": "A+"},
            format="json",
            HTTP_ACCEPT_LANGUAGE="ru",
        )
        assert res_ru.status_code == 200
        assert res_ru.data["lang"] == "ru"
        assert res_ru.data["subject_label"] == "Химия"
        assert "labels" in res_ru.data and {"uz", "ru", "en"} <= set(res_ru.data["labels"].keys())

        res_en = client.get("/api/v1/auth/target/", HTTP_ACCEPT_LANGUAGE="en")
        assert res_en.status_code == 200
        assert res_en.data["lang"] == "en"
        assert res_en.data["subject_label"] == "Chemistry"

    def test_bot_entitlement_gate_uz_ru_en(self):
        teacher = User.objects.create_user(
            email="bot_lang_teacher@example.com",
            password="pw",
            first_name="Teacher",
            last_name="Bot",
            role="teacher",
            language="en",
        )
        pro_student = User.objects.create_user(
            email="bot_lang_student@example.com",
            password="pw",
            first_name="Student",
            last_name="Bot",
            role="student",
        )
        admin_user = User.objects.create_user(
            email="bot_lang_admin@example.com",
            password="pw",
            first_name="Admin",
            last_name="Bot",
            role="admin",
            is_staff=True,
        )

        allowed, msg_default = bot_can_use_titul(teacher)
        assert allowed is False
        assert "administrator" in msg_default.lower()

        _, msg_ru = bot_can_use_titul(teacher, lang="ru")
        assert "администратор" in msg_ru.lower()

        _, msg_uz = bot_can_use_titul(teacher, lang="uz")
        assert "admin" in msg_uz.lower()

        summary_en = bot_format_exam_summary(
            admin_user,
            raw_score=32,
            max_score=45,
            percentage=71.1,
            grade="B+",
            reason="Strong work",
            missed_items=["4", "12"],
            study_plan=["Review acids"],
            lang="en",
        )
        assert "Exam result:" in summary_en
        assert "Reason:" in summary_en
        assert "3-day study plan:" in summary_en

        summary_ru = bot_format_exam_summary(
            pro_student,
            raw_score=32,
            max_score=45,
            percentage=71.1,
            grade="B+",
            lang="ru",
        )
        assert "Результат экзамена:" in summary_ru
        assert "PRO" in summary_ru

    def test_group_rasch_report_and_excel_localized(self):
        teacher = User.objects.create_user(
            email="gr_lang_t@example.com",
            password="pw",
            first_name="Gr",
            last_name="Teacher",
            role="teacher",
        )
        student = User.objects.create_user(
            email="gr_lang_s@example.com",
            password="pw",
            first_name="Ali",
            last_name="Valiyev",
            role="student",
        )
        course = Course.objects.create(
            title="Kimyo 3Lang Course",
            teacher=teacher,
            subject="chemistry",
        )
        group = StudentGroup.objects.create(name="Chem 3Lang", subject="chemistry", teacher=teacher)
        group.students.add(student)
        tst = Test.objects.create(
            course=course,
            created_by=teacher,
            title="Kimyo 3Lang Test",
            subject="chemistry",
            status=Test.Status.PUBLISHED,
            is_active=True,
        )
        q1 = Question.objects.create(test=tst, text="Q1?", position=1)
        c1 = Choice.objects.create(question=q1, text="A", is_correct=True, position=0)
        q2 = Question.objects.create(test=tst, text="Q2?", position=2)
        Choice.objects.create(question=q2, text="A", is_correct=True, position=0)

        att = TestAttempt.objects.create(
            test=tst,
            student=student,
            status=TestAttempt.Status.COMPLETED,
        )
        a1 = StudentAnswer.objects.create(attempt=att, question=q1, is_correct=True)
        a1.selected_choices.add(c1)

        rep_ru = build_group_rasch_report(group, tst, lang="ru")
        assert rep_ru["stats"]["calibration_mode"] == "Предварительный расчёт"
        wb_ru = openpyxl.load_workbook(io.BytesIO(build_group_rasch_excel(rep_ru, lang="ru")))
        assert wb_ru.sheetnames == ["Результаты", "Анализ вопросов", "Сводка группы"]

        rep_en = build_group_rasch_report(group, tst, lang="en")
        assert rep_en["stats"]["calibration_mode"] == "Preliminary estimate"
        wb_en = openpyxl.load_workbook(io.BytesIO(build_group_rasch_excel(rep_en, lang="en")))
        assert wb_en.sheetnames == ["Results", "Item Analysis", "Group Summary"]

        rep_uz = build_group_rasch_report(group, tst, lang="uz")
        assert rep_uz["stats"]["calibration_mode"] == "Dastlabki hisob"
        wb_uz = openpyxl.load_workbook(io.BytesIO(build_group_rasch_excel(rep_uz, lang="uz")))
        assert wb_uz.sheetnames == ["Natijalar", "Savollar tahlili", "Guruh xulosasi"]
