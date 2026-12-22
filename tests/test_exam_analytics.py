"""Advanced exam analytics 3.0: completion, option distribution, drill-down, exports and release gating."""

import io

import pytest
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.courses.group_service import add_student_to_group
from apps.courses.models import Course, StudentGroup
from apps.results.models import Result
from apps.tests.models import Choice, Question, StudentAnswer, Test, TestAttempt
from apps.tests.services import SubmitAttemptService

pytestmark = pytest.mark.django_db


@pytest.fixture
def world():
    teacher = User.objects.create_user(email="an-teacher@example.test", role="teacher")
    course = Course.objects.create(title="An", slug="an-course", teacher=teacher)
    test = Test.objects.create(title="Imlo nazorati", course=course, status="published", created_by=teacher,
                               subject="uzbek", show_results_immediately=False, access_type="PUBLIC",
                               audience_mode="PUBLIC_FREE")
    questions = []
    for i in range(3):
        q = Question.objects.create(test=test, text=f"Savol {i + 1}", question_type="single", position=i + 1,
                                    config={"topic": "imlo"}, explanation=f"Izoh {i + 1}")
        right = Choice.objects.create(question=q, text="to'g'ri", is_correct=True, position=0)
        wrong = Choice.objects.create(question=q, text="xato", is_correct=False, position=1)
        questions.append((q, right, wrong))
    group = StudentGroup.objects.create(teacher=teacher, name="An-guruh")
    students = [User.objects.create_user(email=f"an-s{i}@example.test", role="student") for i in range(5)]
    for s in students:
        add_student_to_group(group, s, actor=teacher, reason="manual_add")

    def take(student, picks, *, finish=True):
        attempt = TestAttempt.objects.create(test=test, student=student, status=TestAttempt.Status.IN_PROGRESS)
        for (q, right, wrong), pick in zip(questions, picks):
            if pick is None:
                continue
            StudentAnswer.objects.create(attempt=attempt, question=q).selected_choices.add(right if pick else wrong)
        if finish:
            SubmitAttemptService.execute(attempt.pk, student)
        attempt.refresh_from_db()
        return attempt

    done = take(students[0], [True, False, None])
    expired = take(students[1], [True, True, True])
    TestAttempt.objects.filter(pk=expired.pk).update(status=TestAttempt.Status.TIMEOUT)
    take(students[2], [False], finish=False)
    voided = take(students[4], [False, False, False])
    TestAttempt.objects.filter(pk=voided.pk).update(voided_at=timezone.now())
    return {"teacher": teacher, "test": test, "group": group, "students": students, "done": done,
            "questions": questions}


def _client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def _report(world, **params):
    return _client(world["teacher"]).get(
        f"/api/v1/teacher/studio/tests/{world['test'].pk}/report/", {"group": world["group"].pk, **params})


def test_completion_statuses_and_voided_excluded(world):
    data = _report(world).json()
    assert data["completion"]["counts"] == {
        "completed": 1, "pending_grading": 0, "expired": 1, "in_progress": 1, "not_started": 2,
    }
    assert data["students"] == 2  # finished, non-voided latest attempts
    first = next(i for i in data["items"] if i["number"] == 1)
    assert first["correct"] == 2 and first["total"] == 2


def test_option_distribution_and_most_missed(world):
    data = _report(world).json()
    q2 = next(o for o in data["options"] if o["number"] == 2)
    assert [(o["letter"], o["count"], o["is_correct"]) for o in q2["options"]] == [("A", 1, True), ("B", 1, False)]
    q3 = next(o for o in data["options"] if o["number"] == 3)
    assert q3["blank"] == 1
    assert data["most_missed"][0]["missed"] >= data["most_missed"][-1]["missed"]
    assert data["topics"][0]["topic"] == "imlo"


def test_student_drill_down_lists_every_mistake_with_key(world):
    attempt = world["done"]
    previous = TestAttempt.objects.create(test=world["test"], student=attempt.student, status=TestAttempt.Status.TIMEOUT)
    TestAttempt.objects.filter(pk=previous.pk).update(started_at=attempt.started_at - timezone.timedelta(days=1))
    client = _client(world["teacher"])
    base = f"/api/v1/teacher/studio/tests/{world['test'].pk}/report"
    data = client.get(f"{base}/students/{attempt.pk}/", {"group": world["group"].pk}).json()
    assert data["counts"] == {"correct": 1, "incorrect": 1, "unanswered": 1, "written": 0}
    wrong = next(m for m in data["mistakes"] if m["state"] == "incorrect")
    assert wrong["answer"] == "B) xato" and wrong["key"] == "A) to'g'ri" and wrong["explanation"] == "Izoh 2"
    assert [float(q["awarded_points"]) for q in data["questions"]] == [1.0, 0.0, 0.0]
    assert [row["id"] for row in data["recent_attempts"]] == [attempt.pk, previous.pk]
    assert all(q["awarded_points"] is None for q in client.get(f"{base}/students/{previous.pk}/").json()["questions"])
    unrelated = StudentGroup.objects.create(teacher=world["teacher"], name="Unrelated analytics group")
    assert client.get(f"{base}/students/{attempt.pk}/", {"group": unrelated.pk}).status_code == 404
    assert client.get(f"{base}/export/", {"group": unrelated.pk, "attempt": attempt.pk}).status_code == 404


def test_exports_csv_xlsx_pdf(world):
    client = _client(world["teacher"])
    base = f"/api/v1/teacher/studio/tests/{world['test'].pk}/report/export/"
    csv_resp = client.get(base, {"type": "csv", "group": world["group"].pk})
    text = csv_resp.content.decode("utf-8-sig")
    assert csv_resp.status_code == 200 and text.splitlines()[0].startswith("Student,Status")
    assert text.count("not_started") == 2
    xlsx = client.get(base, {"type": "xlsx", "group": world["group"].pk})
    book = load_workbook(io.BytesIO(xlsx.content))
    assert book.sheetnames == ["Report", "Questions"] and book["Questions"].max_row == 4
    pdf = client.get(base, {"type": "pdf", "attempt": world["done"].pk})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    student_csv = client.get(base, {"type": "csv", "group": world["group"].pk, "attempt": world["done"].pk})
    assert student_csv.status_code == 200 and student_csv["Cache-Control"] == "private, no-store"
    assert "Maximum points,Awarded points" in student_csv.content.decode("utf-8-sig")
    assert client.get(base, {"type": "exe"}).status_code == 400


def test_ownership_and_center_isolation(world):
    other = User.objects.create_user(email="an-other@example.test", role="teacher")
    client = _client(other)
    test_id = world["test"].pk
    assert client.get(f"/api/v1/teacher/studio/tests/{test_id}/report/").status_code == 404
    assert client.get(f"/api/v1/teacher/studio/tests/{test_id}/report/export/", {"type": "csv"}).status_code == 404
    other_group = StudentGroup.objects.create(teacher=other, name="Other")
    resp = _client(world["teacher"]).get(f"/api/v1/teacher/studio/tests/{test_id}/report/", {"group": other_group.pk})
    assert resp.status_code == 404
    assert _client(world["students"][0]).get(f"/api/v1/teacher/studio/tests/{test_id}/report/").status_code == 403


def test_student_result_withholds_points_and_correctness_until_release(world):
    student = world["students"][0]
    result = Result.objects.get(attempt=world["done"])
    client = _client(student)
    details = client.get(f"/api/results/{result.pk}/detail/").json()["question_details"]
    assert all(q["status"] == "hidden" and q["earned_points"] is None and q["correct_choices"] == [] for q in details)
    world["test"].show_results_immediately = True
    world["test"].save(update_fields=["show_results_immediately"])
    details = client.get(f"/api/results/{result.pk}/detail/").json()["question_details"]
    assert [q["status"] for q in details] == ["correct", "wrong", "blank"]
    assert [q["earned_points"] for q in details][0] == float(details[0]["points"])
    assert details[0]["topic"] == "imlo"
