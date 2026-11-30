"""Smart Builder question bank: only the teacher's own Studio questions, with keys and context."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tests import studio_service as svc

pytestmark = pytest.mark.django_db


def _block(btype, questions, options=None, passage=""):
    return {"type": btype, "section": "GENERAL", "title": "", "instructions": "", "passage": passage,
            "gap_text": "", "options": options or [], "questions": questions}


@pytest.fixture
def teacher():
    return User.objects.create_user(email="bank-teacher@example.test", role="teacher", password="x-Fixture-1")


@pytest.fixture
def other():
    return User.objects.create_user(email="bank-other@example.test", role="teacher", password="x-Fixture-1")


@pytest.fixture
def sources(teacher, other):
    chem = svc.save_test(teacher, {"title": "Chemistry A", "subject": "chemistry", "blocks": [
        _block("mcq", [{"number": 1, "text": "Atomic number of carbon?", "options": ["6", "12", "14"], "answer": "A"},
                       {"number": 2, "text": "Symbol of sodium?", "options": ["S", "Na", "So"], "answer": "B"}]),
        _block("matching", [{"number": 3, "text": "NaCl", "options": [], "answer": "A"}], options=["Salt", "Sugar"]),
    ]})
    svc.save_test(teacher, {"title": "Law A", "subject": "law", "blocks": [
        _block("mcq", [{"number": 1, "text": "Constitution adopted?", "options": ["1992", "1991"], "answer": "A"}]),
    ]})
    svc.save_test(other, {"title": "Other teacher", "subject": "chemistry", "blocks": [
        _block("mcq", [{"number": 1, "text": "Secret chemistry question", "options": ["a", "b"], "answer": "A"}]),
    ]})
    return chem


def _bank(user, **params):
    client = APIClient()
    client.force_authenticate(user)
    return client.get("/api/v1/teacher/studio/bank/", params)


def test_bank_lists_only_own_questions_with_keys_and_context(teacher, sources):
    response = _bank(teacher, subject="chemistry")
    assert response.status_code == 200
    items = response.json()["results"]
    texts = {i["question"]["text"] for i in items}
    assert texts == {"Atomic number of carbon?", "Symbol of sodium?", "NaCl"}
    sodium = next(i for i in items if i["question"]["text"] == "Symbol of sodium?")
    assert sodium["question"]["answer"] == "B" and sodium["type"] == "mcq"
    matching = next(i for i in items if i["type"] == "matching")
    assert matching["block_options"] == ["Salt", "Sugar"]


def test_bank_filters_by_query_type_and_excluded_test(teacher, sources):
    assert [i["question"]["text"] for i in _bank(teacher, q="sodium").json()["results"]] == ["Symbol of sodium?"]
    assert {i["type"] for i in _bank(teacher, subject="chemistry", type="matching").json()["results"]} == {"matching"}
    assert _bank(teacher, subject="chemistry", exclude_test=sources.pk).json()["results"] == []


def test_students_cannot_use_the_bank(sources):
    student = User.objects.create_user(email="bank-student@example.test", role="student")
    assert _bank(student).status_code == 403
