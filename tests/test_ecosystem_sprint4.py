"""Sprint 4 verification suite: Topic Mastery EWMA/Elo, Drills, Post-Exam Homework & Center Excel."""

from __future__ import annotations

import io
from decimal import Decimal

import openpyxl
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.courses.models import Course, StudentGroup
from apps.exam_ecosystem.mastery import apply_ewma_elo_update
from apps.exam_ecosystem.models import StudentTopicMastery, TopicHomeworkAssignment, UnifiedExamResult
from apps.exam_ecosystem.services import sync_attempt_to_unified_result
from apps.organizations.models import LearningCenter
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt
from apps.tests.services import SubmitAttemptService


def _client(user=None, lang="uz"):
    c = APIClient()
    if user is not None:
        c.force_authenticate(user=user)
    c.credentials(HTTP_ACCEPT_LANGUAGE=lang)
    return c


@pytest.fixture
def s4_setup(db):
    superadmin = User.objects.create_superuser(
        email="s4_super@grandec.test",
        password="StrongPassword123!",
        first_name="Super",
        last_name="Admin",
        role=User.Role.ADMIN,
    )
    owner_a = User.objects.create_user(
        email="s4_owner_a@grandec.test",
        password="StrongPassword123!",
        first_name="Owner",
        last_name="A",
        role=User.Role.CENTER_ADMIN,
    )
    owner_b = User.objects.create_user(
        email="s4_owner_b@grandec.test",
        password="StrongPassword123!",
        first_name="Owner",
        last_name="B",
        role=User.Role.CENTER_ADMIN,
    )
    center_a = LearningCenter.objects.create(name="Center A", owner=owner_a)
    center_b = LearningCenter.objects.create(name="Center B", owner=owner_b)
    owner_a.learning_center = center_a
    owner_a.save(update_fields=["learning_center"])
    owner_b.learning_center = center_b
    owner_b.save(update_fields=["learning_center"])

    teacher = User.objects.create_user(
        email="s4_teacher@grandec.test",
        password="StrongPassword123!",
        first_name="=CMD()",
        last_name="Teacher",
        role=User.Role.TEACHER,
        learning_center=center_a,
    )
    other_teacher = User.objects.create_user(
        email="s4_other@grandec.test",
        password="StrongPassword123!",
        first_name="Other",
        last_name="Teacher",
        role=User.Role.TEACHER,
        learning_center=center_b,
    )
    student = User.objects.create_user(
        email="s4_student@grandec.test",
        password="StrongPassword123!",
        first_name="Ali",
        last_name="Karimov",
        role=User.Role.STUDENT,
        learning_center=center_a,
    )
    course = Course.objects.create(
        title="S4 Course",
        slug="s4-course",
        description="Sprint 4 course",
        teacher=teacher,
        status=Course.Status.PUBLISHED,
    )
    group = StudentGroup.objects.create(name="S4 Group", teacher=teacher, subject="uzbek")
    group.students.add(student)

    test1 = Test.objects.create(
        title="Mock 1",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        difficulty=Test.Difficulty.MEDIUM,
    )
    test2 = Test.objects.create(
        title="Mock 2",
        course=course,
        subject="uzbek",
        status=Test.Status.PUBLISHED,
        difficulty=Test.Difficulty.HARD,
    )
    qs = []
    cs_ok = []
    for idx, tag in enumerate(("Fonetika", "Sintaksis", "Morfologiya", "Fonetika"), start=1):
        q = Question.objects.create(
            test=test1,
            text=f"Q{idx}?",
            question_type=Question.QuestionType.SINGLE_CHOICE,
            points=Decimal("1.00"),
            position=idx,
            skill_tags=[tag],
        )
        ok_c = Choice.objects.create(question=q, text="A", is_correct=True, position=0)
        Choice.objects.create(question=q, text="B", is_correct=False, position=1)
        qs.append(q)
        cs_ok.append(ok_c)

    return {
        "superadmin": superadmin,
        "owner_a": owner_a,
        "owner_b": owner_b,
        "center_a": center_a,
        "center_b": center_b,
        "teacher": teacher,
        "other_teacher": other_teacher,
        "student": student,
        "group": group,
        "test1": test1,
        "test2": test2,
        "qs": qs,
        "cs_ok": cs_ok,
    }


def test_ewma_elo_mastery_and_recommended_drill(s4_setup):
    # Pure monotonic EWMA + uncertainty Elo check
    m1, th1, n1 = apply_ewma_elo_update(0.0, 0.0, 0, 1.0, item_difficulty=0.0)
    assert m1 == 1.0 and th1 > 0.0 and n1 == 1
    m2, th2, n2 = apply_ewma_elo_update(m1, th1, n1, 0.0, item_difficulty=0.0)
    assert m2 == pytest.approx(0.6, abs=1e-4) and th2 < th1 and n2 == 2
    m3, th3, n3 = apply_ewma_elo_update(m2, th2, n2, 1.0, item_difficulty=0.0)
    assert m3 > m2 and th3 > th2 and n3 == 3

    # Live attempt updates StudentTopicMastery & UnifiedExamResult.weak_topic_ids
    st = s4_setup["student"]
    att = TestAttempt.objects.create(
        test=s4_setup["test1"],
        student=st,
        status=TestAttempt.Status.IN_PROGRESS,
    )
    # Correct on Sintaksis (idx=1), wrong on Fonetika (idx=0) & Morfologiya (idx=2)
    ans_ok = StudentAnswer.objects.create(attempt=att, question=s4_setup["qs"][1], is_correct=True)
    ans_ok.selected_choices.add(s4_setup["cs_ok"][1])
    StudentAnswer.objects.create(attempt=att, question=s4_setup["qs"][0], is_correct=False)
    StudentAnswer.objects.create(attempt=att, question=s4_setup["qs"][2], is_correct=False)

    SubmitAttemptService.execute(att.pk, st)
    uni = UnifiedExamResult.objects.get(source_key=f"attempt:{att.pk}")
    assert "fonetika" in uni.weak_topic_ids
    assert StudentTopicMastery.objects.filter(user=st, subject_code="ona_tili").count() >= 3

    # Overview returns weakest topics ordered ascending
    ov = _client(st).get("/api/v1/ecosystem/topics/?subject=ona_tili")
    assert ov.status_code == 200
    assert len(ov.data["weakest_topics"]) == 3
    pcts = [w["mastery_pct"] for w in ov.data["weakest_topics"]]
    assert pcts == sorted(pcts)

    # Anti-pigeonholing recommended 70/30 drill starts runnable attempt
    drill = _client(st).post(
        "/api/v1/ecosystem/topics/start-drill/",
        {"subject": "ona_tili", "mode": "recommended", "question_count": 10},
        format="json",
    )
    assert drill.status_code == 201
    drill_att = TestAttempt.objects.get(pk=drill.data["attempt_id"])
    assert drill_att.access_source == "topic_drill"
    drill_uni = sync_attempt_to_unified_result(drill_att.pk)
    assert drill_uni.source_mode == UnifiedExamResult.SourceMode.TOPIC_DRILL


def test_post_exam_teacher_homework_growth_delta_and_rbac(s4_setup):
    group = s4_setup["group"]
    st = s4_setup["student"]
    t1 = s4_setup["test1"]
    t2 = s4_setup["test2"]

    UnifiedExamResult.objects.create(
        user=st,
        center=s4_setup["center_a"],
        teacher=s4_setup["teacher"],
        group=group,
        subject_code="ona_tili",
        source_mode="rasch_mock",
        status="GRADED",
        exam=t1,
        title="Mock 1",
        source_key="attempt:s4-m1",
        t_score_75=Decimal("54.00"),
        grade_label="C+",
        weak_topic_ids=["fonetika", "sintaksis"],
        completed_at=timezone.now(),
    )
    UnifiedExamResult.objects.create(
        user=st,
        center=s4_setup["center_a"],
        teacher=s4_setup["teacher"],
        group=group,
        subject_code="ona_tili",
        source_mode="rasch_mock",
        status="GRADED",
        exam=t2,
        title="Mock 2",
        source_key="attempt:s4-m2",
        t_score_75=Decimal("61.50"),
        grade_label="B+",
        weak_topic_ids=["fonetika"],
        completed_at=timezone.now(),
    )

    # Other teacher blocked with 403
    assert _client(s4_setup["other_teacher"]).get(
        f"/api/v1/ecosystem/teacher/groups/{group.pk}/post-exam-insights/"
    ).status_code == 403

    # Owner teacher gets top weak topics + growth delta (+7.5 T)
    ins = _client(s4_setup["teacher"]).get(
        f"/api/v1/ecosystem/teacher/groups/{group.pk}/post-exam-insights/"
    )
    assert ins.status_code == 200
    assert ins.data["weak_topics"][0]["topic_slug"] == "fonetika"
    assert ins.data["growth_delta"]["delta_t_score"] == pytest.approx(7.5, abs=0.05)

    # Assign weak-topic homework -> audit event + visible on student /topics/
    hw = _client(s4_setup["teacher"]).post(
        f"/api/v1/ecosystem/teacher/groups/{group.pk}/assign-weak-homework/",
        {"test_id": t2.pk, "question_count": 15, "difficulty": "mixed"},
        format="json",
    )
    assert hw.status_code == 201
    assert TopicHomeworkAssignment.objects.filter(pk=hw.data["id"]).exists()
    assert AdministrativeAuditEvent.objects.filter(action="weak_topic_homework_assign").exists()

    st_topics = _client(st).get("/api/v1/ecosystem/topics/?subject=ona_tili")
    assert st_topics.status_code == 200
    assert len(st_topics.data["assigned_homework"]) == 1


def test_center_analytics_isolation_and_formula_safe_excel(s4_setup):
    UnifiedExamResult.objects.create(
        user=s4_setup["student"],
        center=s4_setup["center_a"],
        teacher=s4_setup["teacher"],
        subject_code="ona_tili",
        source_mode="rasch_mock",
        status="GRADED",
        exam=s4_setup["test1"],
        title="Mock A",
        source_key="attempt:s4-ca",
        t_score_75=Decimal("66.00"),
        grade_label="A",
        completed_at=timezone.now(),
    )

    # Cross-center request strictly rejected with 403
    cross = _client(s4_setup["owner_a"]).get(
        f"/api/v1/ecosystem/center/analytics/?center_id={s4_setup['center_b'].pk}"
    )
    assert cross.status_code == 403

    # Superadmin sees platform-wide & exports 3-sheet formula-injection-safe .xlsx
    plat = _client(s4_setup["superadmin"]).get("/api/v1/ecosystem/center/analytics/?center_id=all")
    assert plat.status_code == 200
    assert plat.data["scope"] == "platform"
    assert plat.data["completed_exams"] == 1

    xlsx_resp = _client(s4_setup["superadmin"]).get("/api/v1/ecosystem/center/export-excel/?center_id=all")
    assert xlsx_resp.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
    assert len(wb.sheetnames) == 3
    ws_teachers = wb.worksheets[1]
    names = [ws_teachers.cell(r, 2).value for r in range(2, ws_teachers.max_row + 1)]
    assert any(str(n).startswith("'=") for n in names), f"Formula not escaped in center Excel: {names}"
