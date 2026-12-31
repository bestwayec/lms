"""Printable exam paper, answer sheet and separate teacher key; OMR consistency with online grading."""

import io

import pytest
from pypdf import PdfReader
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tests import studio_service as svc
from apps.tests.print_service import answer_key, answer_sheet, exam_paper, version_code

pytestmark = pytest.mark.django_db


@pytest.fixture
def teacher():
    return User.objects.create_user(email="print-teacher@example.test", role="teacher")


@pytest.fixture
def test(teacher):
    blocks = [
        {"type": "mcq", "passage": "Matn: Vatan — ona demakdir.", "questions": [
            {"number": 1, "text": "Qaysi so‘z to‘g‘ri yozilgan?", "options": ["bog‘bon", "bogbon"], "answer": "A"},
            {"number": 2, "text": "Ўзлаштирма сўзни топинг.", "options": ["мактаб", "она"], "answer": "B"},
        ]},
        {"type": "short", "questions": [{"number": 3, "text": "H₂O formulasi nima?", "answer": "suv"}]},
        {"type": "written", "questions": [{"number": 4, "text": "Esse yozing.", "min_words": 150}]},
    ]
    return svc.save_test(teacher, {"title": "Ona tili mock", "subject": "uzbek", "assessment_category": "national_cert",
                                   "time_limit_minutes": 60, "audience": "PUBLIC_FREE", "blocks": blocks})


def _text(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


def test_paper_has_numbered_unicode_content_and_no_keys(test):
    text = _text(exam_paper(test))
    for needle in ("Ona tili mock", "1.", "Qaysi so‘z to‘g‘ri yozilgan?", "Ўзлаштирма сўзни топинг.", "A) bog‘bon",
                   "Б" if False else "B) она", "Matn: Vatan", "H₂O", "150", version_code(test), "practice"):
        assert needle in text, needle
    assert text.count("Matn: Vatan") == 1  # shared passage printed once
    assert "suv" not in text and "Key" not in text  # no answers on the student paper


def test_answer_sheet_and_separate_key_share_the_version_code(test):
    code = version_code(test)
    sheet = _text(answer_sheet(test))
    key = _text(answer_key(test))
    assert code in sheet and code in key
    assert "○ A" in sheet and "suv" not in sheet
    assert "TEACHER ONLY" in key and "suv" in key and "teacher-graded" in key
    assert __import__("re").search(r"\b1\s*A\s*1\b", key) and __import__("re").search(r"\b2\s*B\s*1\b", key), key


def test_version_code_changes_when_content_changes(test):
    before = version_code(test)
    q = test.questions.order_by("position").first()
    q.text = q.text + " (tahrir)"
    q.save(update_fields=["text"])
    assert version_code(test) != before


def test_print_endpoint_is_owner_scoped(test, teacher):
    client = APIClient()
    client.force_authenticate(teacher)
    for kind in ("paper", "sheet", "key"):
        resp = client.get(f"/api/v1/teacher/studio/tests/{test.pk}/print/", {"kind": kind})
        assert resp.status_code == 200 and resp.content.startswith(b"%PDF") and resp["Cache-Control"] == "private, no-store"
    assert client.get(f"/api/v1/teacher/studio/tests/{test.pk}/print/", {"kind": "zip"}).status_code == 400
    other = User.objects.create_user(email="print-other@example.test", role="teacher")
    client.force_authenticate(other)
    assert client.get(f"/api/v1/teacher/studio/tests/{test.pk}/print/", {"kind": "key"}).status_code == 404
    student = User.objects.create_user(email="print-student@example.test", role="student")
    client.force_authenticate(student)
    assert client.get(f"/api/v1/teacher/studio/tests/{test.pk}/print/", {"kind": "key"}).status_code == 403


def test_omr_confirmation_grades_like_the_online_pipeline(test, teacher):
    from apps.results.models import Result
    from apps.tests.models import Question, TestAttempt
    from apps.tests.omr_service import confirm_sheet
    from apps.tests.services import SaveAnswerService, SubmitAttemptService

    ok, issues = svc.publish_test(test)
    assert ok, issues
    test.is_free = True
    test.save(update_fields=["is_free"])
    test.questions.filter(question_type="written").delete()  # OMR covers objective items only
    online = User.objects.create_user(email="print-online@example.test", role="student")
    paper = User.objects.create_user(email="print-paper@example.test", role="student")
    attempt = TestAttempt.objects.create(test=test, student=online, status=TestAttempt.Status.IN_PROGRESS)
    q1, q2 = Question.objects.filter(test=test, question_type="MULTIPLE_CHOICE").order_by("position")
    SaveAnswerService.execute(attempt_id=attempt.pk, question_id=q1.pk, choice_ids=[q1.choices.order_by("position")[0].pk], student=online)
    SaveAnswerService.execute(attempt_id=attempt.pk, question_id=q2.pk, choice_ids=[q2.choices.order_by("position")[0].pk], student=online)
    SubmitAttemptService.execute(attempt.pk, online)
    online_result = Result.objects.get(attempt=attempt)

    q3 = Question.objects.get(test=test, question_type="INLINE_GAP_FILL")
    outcome = confirm_sheet(test.pk, {str(q1.pk): "A", str(q2.pk): "A", str(q3.pk): ""}, paper)
    paper_result = Result.objects.get(student=paper, test=test)
    assert float(paper_result.percentage) == float(online_result.percentage)
    assert outcome is not None
