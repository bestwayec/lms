"""Smart Builder written block: authoring, round trip, validation, profile and pending grading."""

import pytest

from apps.accounts.models import User
from apps.tests import studio_service as svc
from apps.tests.exam_profiles import PROFILES, check_test
from apps.tests.models import Question, StudentAnswer, TestAttempt
from apps.tests.services import SaveAnswerService, SubmitAttemptService

pytestmark = pytest.mark.django_db


@pytest.fixture
def teacher():
    return User.objects.create_user(email="wr-teacher@example.test", role="teacher")


def _uzbek_ms_blocks():
    def mcq(start, count):
        return {"type": "mcq", "questions": [
            {"number": n, "text": f"Savol {n}", "options": ["a", "b", "c", "d"], "answer": "A"}
            for n in range(start, start + count)]}
    return [
        mcq(1, 32),
        {"type": "matching", "options": ["x", "y", "z"], "questions": [
            {"number": n, "text": f"Moslang {n}", "answer": "A"} for n in (33, 34, 35)]},
        {"type": "short", "questions": [{"number": n, "text": f"Qisqa {n}", "answer": "javob"} for n in range(36, 45)]},
        {"type": "written", "questions": [{"number": 45, "text": "Vatan mavzusida matn yozing.", "points": 10,
                                           "min_words": 150, "max_words": 250, "answer": "ignored"}]},
    ]


def test_written_block_saves_loads_and_needs_no_key(teacher):
    payload = {"title": "MS ona tili", "subject": "uzbek", "assessment_category": "national_cert",
               "time_limit_minutes": 180, "blocks": _uzbek_ms_blocks()}
    test = svc.save_test(teacher, payload)
    written = Question.objects.get(test=test, question_type="written")
    assert written.config["min_words"] == 150 and written.config["max_words"] == 250 and written.points == 10
    assert not written.choices.exists() and not written.gap_blanks.exists() and written.correct_text == ""
    assert svc.validate_blocks(svc.normalize_blocks(_uzbek_ms_blocks())) == []
    loaded = svc.load_blocks(test)
    block = next(b for b in loaded if b["type"] == "written")
    assert block["questions"][0] | {} == {**block["questions"][0], "min_words": 150, "max_words": 250, "answer": ""}
    report = check_test(test, PROFILES["ms_uzbek"])
    assert report["matches"] is True, report


def test_written_word_limits_are_validated(teacher):
    blocks = [{"type": "written", "questions": [{"number": 1, "text": "Yozing", "min_words": 300, "max_words": 100}]}]
    issues = svc.validate_blocks(svc.normalize_blocks(blocks))
    assert [i["code"] for i in issues] == ["word_limits"]
    blocks[0]["questions"][0]["text"] = ""
    blocks[0]["questions"][0]["min_words"] = 5000  # out of range -> ignored
    assert [i["code"] for i in svc.validate_blocks(svc.normalize_blocks(blocks))] == ["empty_question"]


def test_written_answer_leaves_the_attempt_pending_until_graded(teacher, monkeypatch):
    from apps.tests.services import ExamBridgeService

    monkeypatch.setattr(ExamBridgeService, "_dispatch", staticmethod(lambda submission: None))
    blocks = [{"type": "mcq", "questions": [{"number": 1, "text": "Q", "options": ["a", "b"], "answer": "A"}]},
              {"type": "written", "questions": [{"number": 2, "text": "Esse yozing", "points": 6}]}]
    test = svc.save_test(teacher, {"title": "Yozma", "subject": "uzbek", "blocks": blocks})
    ok, issues = svc.publish_test(test)
    assert ok, issues
    student = User.objects.create_user(email="wr-student@example.test", role="student")
    attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
    mcq = Question.objects.get(test=test, question_type="MULTIPLE_CHOICE")
    SaveAnswerService.execute(attempt_id=attempt.pk, question_id=mcq.pk,
                              choice_ids=[mcq.choices.get(is_correct=True).pk], student=student)
    written = Question.objects.get(test=test, question_type="written")
    SaveAnswerService.execute(attempt_id=attempt.pk, question_id=written.pk, student=student,
                              written_text="Vatan " * 60)
    assert StudentAnswer.objects.get(attempt=attempt, question=written).written_word_count == 60
    SubmitAttemptService.execute(attempt.pk, student)
    attempt.refresh_from_db()
    assert attempt.status == TestAttempt.Status.PENDING_GRADING
    assert attempt.written_bridges.count() == 1
