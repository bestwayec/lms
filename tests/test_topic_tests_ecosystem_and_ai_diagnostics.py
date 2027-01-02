"""Comprehensive verification suite for Topic Tests Ecosystem, AI Diagnostics & Dashboard Consistency."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

import httpx
import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.essays.models import AICallLog
from apps.exam_ecosystem.mastery import normalize_topic_slug
from apps.exam_ecosystem.models import (
    CurriculumTopic,
    LivePinSession,
    StudentTopicMastery,
    UnifiedExamResult,
)
from apps.tests.models import (
    Choice,
    ErrorNotebookEntry,
    Question,
    Test,
    TestAttempt,
)


def _client(user=None, lang: str = "uz") -> APIClient:
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    client.credentials(HTTP_ACCEPT_LANGUAGE=lang)
    return client


@pytest.fixture
def eco_users(db):
    admin = User.objects.create_superuser(
        email="topic_admin@grandec.test",
        password="StrongPassword123!",
        first_name="Admin",
        last_name="User",
        role=User.Role.ADMIN,
    )
    teacher = User.objects.create_user(
        email="topic_teacher@grandec.test",
        password="StrongPassword123!",
        first_name="Ustoz",
        last_name="Karimov",
        role=User.Role.TEACHER,
    )
    student = User.objects.create_user(
        email="topic_student@grandec.test",
        password="StrongPassword123!",
        first_name="Dilshod",
        last_name="Aliyev",
        role=User.Role.STUDENT,
    )
    course = Course.objects.create(
        title="Ona tili kursi",
        slug="ona-tili-topic-eco",
        description="Ona tili fanidan tayyorgarlik",
        teacher=teacher,
        status=Course.Status.PUBLISHED,
    )
    return {"admin": admin, "teacher": teacher, "student": student, "course": course}


def _make_mcq_question(
    test: Test,
    order: int,
    topic_slug: str,
    explanation: str = "Fonetik tahlil bo‘yicha to‘g‘ri javob A.",
) -> tuple[Question, Choice, Choice]:
    q = Question.objects.create(
        test=test,
        question_type=Question.QuestionType.SINGLE_CHOICE,
        text=f"Savol #{order} ({topic_slug})",
        position=order,
        points=Decimal("1.00"),
        skill_tags=[topic_slug],
        explanation=explanation,
    )
    c_right = Choice.objects.create(question=q, text="To‘g‘ri variant", is_correct=True, position=1)
    c_wrong = Choice.objects.create(question=q, text="Noto‘g‘ri variant", is_correct=False, position=2)
    return q, c_right, c_wrong


@pytest.mark.django_db
def test_topic_slug_alias_normalization_and_merged_mastery(eco_users):
    """Legacy aliases (imlo, punktuatsiya, uslubiyat) merge into canonical topics with zero raw duplicates."""
    assert normalize_topic_slug("imlo", "ona_tili") == "fonetika"
    assert normalize_topic_slug("Imlo va orfografiya", "ona_tili") == "fonetika"
    assert normalize_topic_slug("punktuatsiya", "ona_tili") == "sintaksis"
    assert normalize_topic_slug("uslubiyat", "ona_tili") == "leksikologiya"
    assert normalize_topic_slug("  So'z   turkumlari ", "ona_tili") == "morfologiya"

    student = eco_users["student"]
    # Seed raw legacy alias mastery rows alongside canonical rows
    StudentTopicMastery.objects.create(
        user=student,
        subject_code="ona_tili",
        topic_slug="fonetika",
        topic_title="Fonetika va imlo",
        mastery_score=0.80,
        attempts_count=4,
        correct_sum=3.0,
    )
    StudentTopicMastery.objects.create(
        user=student,
        subject_code="ona_tili",
        topic_slug="imlo",
        topic_title="imlo",
        mastery_score=0.40,
        attempts_count=6,
        correct_sum=2.0,
    )
    StudentTopicMastery.objects.create(
        user=student,
        subject_code="ona_tili",
        topic_slug="uslubiyat",
        topic_title="uslubiyat",
        mastery_score=0.35,
        attempts_count=5,
        correct_sum=2.0,
    )

    resp = _client(student).get("/api/v1/ecosystem/topics/?subject=ona_tili")
    assert resp.status_code == 200
    data = resp.json()
    slugs = [row["topic_slug"] for row in data["topics"]]

    # Zero duplicate legacy alias cards
    assert "imlo" not in slugs
    assert "uslubiyat" not in slugs
    assert "punktuatsiya" not in slugs
    assert "fonetika" in slugs
    assert "leksikologiya" in slugs

    # Weighted merge: fonetika (4 attempts @ 0.80) + imlo (6 attempts @ 0.40) => 10 attempts, 56.0%
    fon = next(row for row in data["topics"] if row["topic_slug"] == "fonetika")
    assert fon["attempts_count"] == 10
    assert fon["mastery_pct"] == pytest.approx(56.0, abs=0.2)
    assert fon["topic_title"] == "Fonetika va imlo"

    # Weak topics never leak raw lowercase slug labels
    for wt in data["weakest_topics"]:
        assert wt["topic_slug"] not in {"imlo", "uslubiyat", "punktuatsiya"}
        assert wt["topic_title"] != wt["topic_slug"]


@pytest.mark.django_db
def test_admin_curriculum_topic_manager_crud_and_permissions(eco_users):
    """Admin can create/rename/reorder CurriculumTopic entries; student receives 403."""
    admin = eco_users["admin"]
    student = eco_users["student"]

    # Student forbidden
    r_forbid = _client(student).get("/api/v1/panel/curriculum-topics/?subject=ona_tili")
    assert r_forbid.status_code == 403

    # Admin creates custom topic
    r_create = _client(admin).post(
        "/api/v1/panel/curriculum-topics/",
        {
            "subject_code": "ona_tili",
            "slug": "badiiy-sanat",
            "title_uz": "Badiiy san’atlar",
            "title_ru": "Художественные средства",
            "title_en": "Literary Devices",
            "section_title": "Adabiyot",
            "sort_order": 70,
        },
        format="json",
    )
    assert r_create.status_code == 201
    topic_id = r_create.json()["id"]

    # Custom topic appears in student /topics with human-readable title
    r_topics = _client(student).get("/api/v1/ecosystem/topics/?subject=ona_tili")
    assert r_topics.status_code == 200
    custom = next((x for x in r_topics.json()["topics"] if x["topic_slug"] == "badiiy-sanat"), None)
    assert custom is not None
    assert custom["topic_title"] == "Badiiy san’atlar"

    # Admin renames custom topic
    r_patch = _client(admin).patch(
        f"/api/v1/panel/curriculum-topics/{topic_id}/",
        {"title_uz": "Badiiy san’atlar va she’riyat"},
        format="json",
    )
    assert r_patch.status_code == 200
    assert CurriculumTopic.objects.get(pk=topic_id).title_uz == "Badiiy san’atlar va she’riyat"


@pytest.mark.django_db
def test_smart_paste_topic_practice_upload_visible_on_topics(eco_users):
    """SmartPaste grandec.exam.v2 supports topic_practice, test-level topic_slug alias, explanation, difficulty & is_free."""
    admin = eco_users["admin"]
    student = eco_users["student"]

    payload = {
        "schema": "grandec.exam.v2",
        "title": "Fonetika va imlo — Starter to‘plam",
        "subject": "ona_tili",
        "exam_type": "topic_practice",
        "topic_slug": "imlo",  # legacy alias — should normalize cleanly to fonetika with zero warnings
        "difficulty": "easy",
        "is_free": True,
        "duration_minutes": 15,
        "questions": [
            {
                "number": 1,
                "type": "single_choice",
                "text": "Qaysi so‘z imlo qoidasiga ko‘ra to‘g‘ri yozilgan?",
                "difficulty": "easy",
                "explanation": "O‘zbek imlo qoidalariga ko‘ra «muallim» qo‘sh undosh bilan yoziladi.",
                "options": [
                    {"key": "A", "text": "muallim"},
                    {"key": "B", "text": "mualim"},
                    {"key": "C", "text": "muvallim"},
                    {"key": "D", "text": "molim"},
                ],
                "correct_option": "A",
            },
            {
                "number": 2,
                "type": "single_choice",
                "text": "Unli tovushlar nechta?",
                "difficulty": "medium",
                "explanation": "Hozirgi o‘zbek adabiy tilida 6 ta unli tovush bor.",
                "options": [
                    {"key": "A", "text": "6 ta"},
                    {"key": "B", "text": "5 ta"},
                    {"key": "C", "text": "8 ta"},
                    {"key": "D", "text": "10 ta"},
                ],
                "correct_option": "A",
            },
        ],
    }

    r_val = _client(admin).post(
        "/api/v1/ecosystem/smart-paste/validate/",
        payload,
        format="json",
    )
    assert r_val.status_code == 200
    val = r_val.json()
    assert val["valid"] is True
    assert val["normalized_exam"]["exam_type"] == Test.ExamType.TOPIC_PRACTICE
    assert val["normalized_exam"]["topic_slug"] == "fonetika"
    assert val["normalized_exam"]["is_free"] is True
    assert val["warnings"] == []

    r_pub = _client(admin).post(
        "/api/v1/ecosystem/smart-paste/publish/",
        {
            "normalized_exam": val["normalized_exam"],
            "publish_status": "published",
        },
        format="json",
    )
    assert r_pub.status_code in (200, 201)
    created_id = r_pub.json()["test_id"]
    t_obj = Test.objects.get(pk=created_id)
    assert t_obj.exam_type == Test.ExamType.TOPIC_PRACTICE
    assert t_obj.topic_slug == "fonetika"
    assert t_obj.is_free is True
    assert all(q.skill_tags == ["fonetika"] for q in t_obj.questions.all())
    assert all(bool(q.explanation) for q in t_obj.questions.all())

    # Student /topics sees the pack & exact counts
    r_topics = _client(student).get("/api/v1/ecosystem/topics/?subject=ona_tili")
    assert r_topics.status_code == 200
    fon = next(x for x in r_topics.json()["topics"] if x["topic_slug"] == "fonetika")
    assert fon["topic_tests_count"] == 1
    assert fon["available_questions_count"] == 2
    assert fon["locked_questions_count"] == 0
    assert len(fon["packs"]) == 1
    assert fon["packs"][0]["id"] == created_id
    assert fon["packs"][0]["is_free"] is True
    assert fon["packs"][0]["is_locked"] is False


@pytest.mark.django_db
def test_topic_drill_paywall_instant_feedback_and_timed_exam_anti_leak(eco_users):
    """
    1. Free student gets DRILL_REQUIRES_PLAN (403) when topic only has paid questions,
       and NO_DRILL_QUESTIONS (400) when topic has zero questions.
    2. Free topic_practice pack allows topic drill + instant check-answer + ErrorNotebook logging.
    3. Timed Milliy Sertifikat and Live PIN exams STRICTLY reject check-answer (403) and strip explanations.
    """
    student = eco_users["student"]
    course = eco_users["course"]

    # Paid-only sintaksis test (not free)
    paid_test = Test.objects.create(
        title="Pro Sintaksis Pack",
        course=course,
        subject="uzbek",
        exam_type=Test.ExamType.TOPIC_PRACTICE,
        topic_slug="sintaksis",
        status=Test.Status.PUBLISHED,
        is_free=False,
        audience_mode=Test.AudienceMode.SUBSCRIBERS_ONLY,
    )
    _make_mcq_question(paid_test, 1, "punktuatsiya")  # alias -> sintaksis

    # Free fonetika topic_practice pack
    free_pack = Test.objects.create(
        title="Bepul Fonetika Pack",
        course=course,
        subject="uzbek",
        exam_type=Test.ExamType.TOPIC_PRACTICE,
        topic_slug="fonetika",
        status=Test.Status.PUBLISHED,
        is_free=True,
        audience_mode=Test.AudienceMode.PUBLIC_FREE,
    )
    q1, c1_right, c1_wrong = _make_mcq_question(free_pack, 1, "imlo", "Unli tovushlar qoidasi.")
    q2, c2_right, _ = _make_mcq_question(free_pack, 2, "fonetika", "Undoshlar tasnifi.")

    # 1a. Paid-only topic -> 403 DRILL_REQUIRES_PLAN
    r_paid = _client(student).post(
        "/api/v1/ecosystem/topics/start-drill/",
        {"subject": "ona_tili", "topic_slug": "sintaksis", "question_count": 10},
        format="json",
    )
    assert r_paid.status_code == 403
    assert r_paid.json()["code"] == "DRILL_REQUIRES_PLAN"

    # 1b. Empty topic -> 400 NO_DRILL_QUESTIONS
    r_empty = _client(student).post(
        "/api/v1/ecosystem/topics/start-drill/",
        {"subject": "ona_tili", "topic_slug": "adabiyot", "question_count": 10},
        format="json",
    )
    assert r_empty.status_code == 400
    assert r_empty.json()["code"] == "NO_DRILL_QUESTIONS"

    # 2. Free topic drill succeeds & supports instant check-answer
    r_drill = _client(student).post(
        "/api/v1/ecosystem/topics/start-drill/",
        {"subject": "ona_tili", "topic_slug": "imlo", "question_count": 10},
        format="json",
    )
    assert r_drill.status_code == 201
    drill_attempt_id = r_drill.json()["attempt_id"]
    assert r_drill.json()["topic_slug"] == "fonetika"
    assert r_drill.json()["question_count"] == 2

    # Attempt detail exposes instant_feedback_enabled=True
    r_detail = _client(student).get(f"/api/tests/attempts/{drill_attempt_id}/")
    assert r_detail.status_code == 200
    assert r_detail.json()["instant_feedback_enabled"] is True

    # Instant check wrong answer -> reveals explanation & logs ErrorNotebookEntry
    r_chk_wrong = _client(student).post(
        f"/api/tests/attempts/{drill_attempt_id}/check-answer/",
        {"question_id": q1.id, "choice_ids": [c1_wrong.id]},
        format="json",
    )
    assert r_chk_wrong.status_code == 200
    body_w = r_chk_wrong.json()
    assert body_w["is_correct"] is False
    assert c1_right.id in body_w["correct_choice_ids"]
    assert "Unli tovushlar qoidasi" in body_w["explanation"]
    assert ErrorNotebookEntry.objects.filter(user=student, question=q1).exists()

    # Instant check right answer -> updates topic mastery
    r_chk_right = _client(student).post(
        f"/api/tests/attempts/{drill_attempt_id}/check-answer/",
        {"question_id": q2.id, "choice_ids": [c2_right.id]},
        format="json",
    )
    assert r_chk_right.status_code == 200
    assert r_chk_right.json()["is_correct"] is True
    assert StudentTopicMastery.objects.filter(
        user=student, subject_code="ona_tili", topic_slug="fonetika"
    ).exists()

    # 3a. Strict timed Milliy Sertifikat exam MUST NEVER allow check-answer or leak explanations
    timed_exam = Test.objects.create(
        title="Milliy Sertifikat Full Mock",
        course=course,
        subject="uzbek",
        exam_type=Test.ExamType.NATIONAL_CERT,
        status=Test.Status.PUBLISHED,
        is_free=True,
        audience_mode=Test.AudienceMode.PUBLIC_FREE,
        time_limit_minutes=150,
    )
    tq, tc_right, _ = _make_mcq_question(timed_exam, 1, "fonetika", "MAXFIY TUSHUNTIRISH")
    timed_attempt = TestAttempt.objects.create(
        student=student,
        test=timed_exam,
        mode=TestAttempt.Mode.STRICT,
        status=TestAttempt.Status.IN_PROGRESS,
    )

    r_timed_detail = _client(student).get(f"/api/tests/attempts/{timed_attempt.id}/")
    assert r_timed_detail.status_code == 200
    timed_payload = r_timed_detail.json()
    assert timed_payload["instant_feedback_enabled"] is False
    assert "MAXFIY TUSHUNTIRISH" not in str(timed_payload)

    r_timed_check = _client(student).post(
        f"/api/tests/attempts/{timed_attempt.id}/check-answer/",
        {"question_id": tq.id, "choice_ids": [tc_right.id]},
        format="json",
    )
    assert r_timed_check.status_code == 403
    assert r_timed_check.json()["code"] == "INSTANT_CHECK_FORBIDDEN"

    # 3b. Live PIN exam (even if mode=practice somehow) MUST ALSO be blocked from check-answer
    live_pack = Test.objects.create(
        title="Live PIN Practice Pack",
        course=course,
        subject="uzbek",
        exam_type=Test.ExamType.TOPIC_PRACTICE,
        topic_slug="fonetika",
        status=Test.Status.PUBLISHED,
        is_free=True,
        audience_mode=Test.AudienceMode.PUBLIC_FREE,
    )
    lq, lc_right, _ = _make_mcq_question(live_pack, 1, "fonetika", "LIVE MAXFIY")
    live_session = LivePinSession.objects.create(
        host_teacher=eco_users["teacher"],
        test=live_pack,
        pin_code="654321",
        subject_code="ona_tili",
        title="Live PIN Test",
        status=LivePinSession.Status.RUNNING,
    )
    live_attempt = TestAttempt.objects.create(
        student=student,
        test=live_pack,
        mode=TestAttempt.Mode.PRACTICE,
        status=TestAttempt.Status.IN_PROGRESS,
        media_state={"live_session_id": live_session.id, "instant_feedback": True},
    )
    r_live_check = _client(student).post(
        f"/api/tests/attempts/{live_attempt.id}/check-answer/",
        {"question_id": lq.id, "choice_ids": [lc_right.id]},
        format="json",
    )
    assert r_live_check.status_code == 403
    assert r_live_check.json()["code"] == "INSTANT_CHECK_FORBIDDEN"


@pytest.mark.django_db
def test_ai_diagnostics_structured_zero_pii_and_call_journal(eco_users, settings):
    """AI test-connection returns structured zero-PII 200 JSON for all error states & records AICallLog without leaking keys."""
    admin = eco_users["admin"]
    url = "/api/v1/panel/ai-config/test-connection/"
    secret_key = "sk-or-v1-supersecretkeyvalue999999999999999"

    # 1. MISSING_API_KEY
    settings.OPENROUTER_API_KEY = ""
    r_miss = _client(admin).post(url, {}, format="json")
    assert r_miss.status_code == 200
    b_miss = r_miss.json()
    assert b_miss["ok"] is False
    assert b_miss["key_configured"] is False
    assert b_miss["error_code"] == "MISSING_API_KEY"
    assert AICallLog.objects.filter(error_code="MISSING_API_KEY").exists()

    req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")

    # 2. HTTP 401 INVALID_API_KEY (must NOT leak secret_key anywhere in response or DB)
    settings.OPENROUTER_API_KEY = secret_key
    resp_401 = httpx.Response(
        401,
        json={"error": {"message": f"Invalid key Bearer {secret_key}"}},
        request=req,
    )
    with patch("apps.essays.ai_router.httpx.Client") as mock_cli:
        mock_cli.return_value.post.return_value = resp_401
        r_401 = _client(admin).post(url, {}, format="json")
    assert r_401.status_code == 200
    b_401 = r_401.json()
    assert b_401["ok"] is False
    assert b_401["key_configured"] is True
    assert b_401["error_code"] == "INVALID_API_KEY"
    assert b_401["provider_status_code"] == 401
    assert secret_key not in str(b_401)
    assert not AICallLog.objects.filter(error_code__contains="sk-or-").exists()

    # 3. HTTP 402 INSUFFICIENT_CREDITS
    resp_402 = httpx.Response(402, json={"error": {"message": "Insufficient credits"}}, request=req)
    with patch("apps.essays.ai_router.httpx.Client") as mock_cli:
        mock_cli.return_value.post.return_value = resp_402
        r_402 = _client(admin).post(url, {}, format="json")
    assert r_402.status_code == 200
    assert r_402.json()["error_code"] == "INSUFFICIENT_CREDITS"
    assert r_402.json()["provider_status_code"] == 402

    # 4. HTTP 429 RATE_LIMITED
    resp_429 = httpx.Response(429, json={"error": {"message": "Rate limited"}}, request=req)
    with patch("apps.essays.ai_router.httpx.Client") as mock_cli:
        mock_cli.return_value.post.return_value = resp_429
        r_429 = _client(admin).post(url, {}, format="json")
    assert r_429.status_code == 200
    assert r_429.json()["error_code"] == "RATE_LIMITED"
    assert r_429.json()["provider_status_code"] == 429

    # 5. Timeout -> MODEL_TIMEOUT
    with patch("apps.essays.ai_router.httpx.Client") as mock_cli:
        mock_cli.return_value.post.side_effect = httpx.ReadTimeout("timed out")
        r_to = _client(admin).post(url, {}, format="json")
    assert r_to.status_code == 200
    assert r_to.json()["error_code"] == "MODEL_TIMEOUT"

    # 6. 200 OK
    resp_200 = httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": "OK"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
        },
        request=req,
    )
    with patch("apps.essays.ai_router.httpx.Client") as mock_cli:
        mock_cli.return_value.post.return_value = resp_200
        r_ok = _client(admin).post(url, {}, format="json")
    assert r_ok.status_code == 200
    b_ok = r_ok.json()
    assert b_ok["ok"] is True
    assert b_ok["error_code"] == ""
    assert b_ok["provider_status_code"] == 200

    # Zero-PII call logs API returns recorded probes
    r_logs = _client(admin).get("/api/v1/panel/ai-call-logs/?limit=10")
    assert r_logs.status_code == 200
    logs_data = r_logs.json()
    assert logs_data["count"] >= 6
    assert len(logs_data["results"]) >= 6
    assert secret_key not in str(logs_data)


@pytest.mark.django_db
def test_student_dashboard_consistency_with_topics_and_unified_results(eco_users):
    """Dashboard summary reconciles latest Rasch grade/score/date and normalized weak_topics with /topics."""
    student = eco_users["student"]
    now = timezone.now()

    UnifiedExamResult.objects.create(
        user=student,
        subject_code="ona_tili",
        source_mode=UnifiedExamResult.SourceMode.RASCH_MOCK,
        title="Milliy Sertifikat Mock #1",
        raw_score=Decimal("12.00"),
        max_score=Decimal("45.00"),
        score_pct=26.7,
        t_score_75=38.4,
        grade_label="Fail",
        completed_at=now,
    )
    StudentTopicMastery.objects.create(
        user=student,
        subject_code="ona_tili",
        topic_slug="imlo",
        topic_title="imlo",
        mastery_score=0.32,
        attempts_count=5,
        correct_sum=2.0,
    )

    r_dash = _client(student).get("/api/v1/dashboard/?subject=uzbek")
    assert r_dash.status_code == 200
    dash = r_dash.json()

    # Latest attempt grade & score populated from UnifiedExamResult (never empty!)
    assert dash["indicators"]["latest_rasch_grade"] == "Fail"
    assert dash["indicators"]["latest_rasch_score"] == pytest.approx(38.4, abs=0.1)
    assert dash["indicators"]["latest_attempt_at"] is not None
    assert dash["indicators"]["tests_taken"] >= 1

    # Weak topics match /topics exactly (normalized canonical slug & human-readable title)
    r_topics = _client(student).get("/api/v1/ecosystem/topics/?subject=ona_tili")
    assert r_topics.status_code == 200
    topics_weak = r_topics.json()["weakest_topics"]

    assert len(dash["weak_topics"]) >= 1
    assert dash["weak_topics"][0]["topic_slug"] == "fonetika"
    assert dash["weak_topics"][0]["topic_title"] == "Fonetika va imlo"
    assert dash["weak_topics"][0]["topic_slug"] == topics_weak[0]["topic_slug"]
