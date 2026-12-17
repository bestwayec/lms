from __future__ import annotations

import json
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.models import Course
from apps.results.models import Result
from apps.results.serializers import ResultDetailSerializer
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt
from apps.tests.services import SubmitAttemptService


def _client(user: User) -> APIClient:
    c = APIClient()
    c.force_authenticate(user=user)
    return c


@pytest.mark.django_db
def test_simple_json_import_file_valid_and_invalid_errors():
    teacher = User.objects.create_user(email="json-teacher@example.test", password="pw", role="teacher")
    client = _client(teacher)

    valid_payload = {
        "title": "Kimyo nazorat JSON",
        "subject": "chemistry",
        "duration_minutes": 40,
        "enable_rash": True,
        "questions": [
            {
                "text": "Suv formulasi?",
                "options": {"A": "H2O", "B": "CO2", "C": "NaCl", "D": "O2"},
                "correct": "A",
                "explanation": "Oddiy suv",
                "points": 2,
            },
            {
                "text": "Kislorod atom massasi?",
                "options": {"A": "12", "B": "14", "C": "16", "D": "32"},
                "correct": "C",
            },
        ],
    }
    f = SimpleUploadedFile(
        "kimyo.json",
        json.dumps(valid_payload).encode("utf-8"),
        content_type="application/json",
    )
    resp = client.post("/api/v1/teacher/studio/import-file/", {"file": f}, format="multipart")
    assert resp.status_code == status.HTTP_200_OK
    data = resp.json()
    assert data["questions_count"] == 2
    assert data["enable_rash"] is True
    assert data["duration_minutes"] == 40
    assert data["subject"] == "chemistry"
    assert data["title"] == "Kimyo nazorat JSON"

    # Malformed JSON
    bad_syntax = SimpleUploadedFile("bad.json", b"{not valid json", content_type="application/json")
    resp_bad = client.post("/api/v1/teacher/studio/import-file/", {"file": bad_syntax}, format="multipart")
    assert resp_bad.status_code == status.HTTP_400_BAD_REQUEST

    # Invalid correct answer letter on 2nd question
    invalid_q = {
        "title": "Xato test",
        "questions": [
            {"text": "Savol 1", "options": {"A": "1", "B": "2", "C": "3", "D": "4"}, "correct": "A"},
            {"text": "Savol 2", "options": {"A": "1", "B": "2", "C": "3", "D": "4"}, "correct": "Z"},
        ],
    }
    f_bad_q = SimpleUploadedFile(
        "invalid_q.json",
        json.dumps(invalid_q).encode("utf-8"),
        content_type="application/json",
    )
    resp_bad_q = client.post("/api/v1/teacher/studio/import-file/", {"file": f_bad_q}, format="multipart")
    assert resp_bad_q.status_code == status.HTTP_400_BAD_REQUEST
    assert "2-savolda 'correct' maydoni A/B/C/D bo'lishi kerak" in resp_bad_q.json().get("detail", "")


@pytest.mark.django_db
def test_smart_create_json_payload_and_enable_rash():
    teacher = User.objects.create_user(email="smart-json@example.test", password="pw", role="teacher")
    client = _client(teacher)

    resp = client.post(
        "/api/tests/smart-create/",
        {
            "test_title": "Biologiya 1-Toggle RASH",
            "subject": "biology",
            "duration_minutes": 45,
            "enable_rash": True,
            "questions": [
                {
                    "text": "Hujayra nazariyasini kimlar yaratgan?",
                    "options": {
                        "A": "Shleyden va Shvann",
                        "B": "Darvin",
                        "C": "Mendel",
                        "D": "Lamarck",
                    },
                    "correct": "A",
                    "explanation": "1839-yil",
                    "points": 1,
                },
                {
                    "text": "DNK qo‘sh spiral modeli?",
                    "options": {
                        "A": "1953-yil",
                        "B": "1920-yil",
                        "C": "1990-yil",
                        "D": "2001-yil",
                    },
                    "correct": "A",
                },
            ],
        },
        format="json",
    )
    assert resp.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED)
    body = resp.json()
    assert body["enable_rash"] is True
    assert body["questions_count"] == 2

    test = Test.objects.get(pk=body["test_id"])
    assert test.enable_rash is True
    assert test.scoring_type == Test.ScoringType.RASCH_DYNAMIC
    assert test.time_limit_minutes == 45
    assert test.questions.count() == 2


@pytest.mark.django_db
def test_enable_rash_results_for_multilevel_english_and_isolation_without_toggle():
    teacher = User.objects.create_user(email="en-rash-t@example.test", password="pw", role="teacher")
    student = User.objects.create_user(email="en-rash-s@example.test", password="pw", role="student")
    course = Course.objects.create(title="Multilevel Course", slug="ml-course", teacher=teacher)

    # 1. Multilevel English WITH enable_rash=True computes RASH grade + difficulty breakdown
    en_rash_test = Test.objects.create(
        title="Multilevel RASH Mock",
        course=course,
        created_by=teacher,
        subject="english",
        exam_type=Test.ExamType.CEFR_MULTILEVEL,
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        scoring_type=Test.ScoringType.RASCH_DYNAMIC,
        enable_rash=True,
        status=Test.Status.PUBLISHED,
        show_results_immediately=True,
    )
    q1 = Question.objects.create(test=en_rash_test, position=1, text="Reading Q1", points=1)
    c1 = Choice.objects.create(question=q1, text="Option A", is_correct=True)
    Choice.objects.create(question=q1, text="Option B", is_correct=False)

    q2 = Question.objects.create(test=en_rash_test, position=2, text="Reading Q2", points=1)
    Choice.objects.create(question=q2, text="Option A", is_correct=True)
    c2_wrong = Choice.objects.create(question=q2, text="Option B", is_correct=False)

    att1 = TestAttempt.objects.create(test=en_rash_test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    sa1 = StudentAnswer.objects.create(attempt=att1, question=q1)
    sa1.selected_choices.add(c1)
    sa2 = StudentAnswer.objects.create(attempt=att1, question=q2)
    sa2.selected_choices.add(c2_wrong)

    SubmitAttemptService.execute(att1.pk, student)
    res1 = Result.objects.get(attempt=att1)
    assert res1.rasch_score > Decimal("0.00")
    assert res1.rasch_grade != ""

    detail1 = ResultDetailSerializer(res1).data
    assert detail1["enable_rash"] is True
    assert float(detail1["rasch_score"]) > 0
    assert detail1["rasch_grade"]
    assert "rasch_explanation" in detail1
    for q_row in detail1["question_details"]:
        assert "difficulty_level" in q_row
        assert q_row["difficulty_level"] in ("easy", "medium", "hard")
        assert "accuracy_pct" in q_row

    # 2. Multilevel English WITHOUT enable_rash keeps Rasch disabled
    en_plain_test = Test.objects.create(
        title="Multilevel Standard Mock",
        course=course,
        created_by=teacher,
        subject="english",
        exam_type=Test.ExamType.CEFR_MULTILEVEL,
        assessment_category=Test.AssessmentCategory.FULL_MOCK,
        scoring_type=Test.ScoringType.STANDARD,
        enable_rash=False,
        status=Test.Status.PUBLISHED,
        show_results_immediately=True,
    )
    pq1 = Question.objects.create(test=en_plain_test, position=1, text="Plain Q1", points=1)
    pc1 = Choice.objects.create(question=pq1, text="Yes", is_correct=True)
    att2 = TestAttempt.objects.create(test=en_plain_test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    psa1 = StudentAnswer.objects.create(attempt=att2, question=pq1)
    psa1.selected_choices.add(pc1)

    SubmitAttemptService.execute(att2.pk, student)
    res2 = Result.objects.get(attempt=att2)
    assert res2.rasch_score == Decimal("0.00")
    assert res2.rasch_grade == ""
