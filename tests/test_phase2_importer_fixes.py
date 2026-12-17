import json

import pytest
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.tests.import_extract import extract

pytestmark = pytest.mark.django_db
User = get_user_model()


def test_pasted_plain_text_and_nontabular_csv_parse_questions_cleanly():
    sample_text = (
        "1. O'zbek tilida nechta unli tovush bor?\n"
        "A) 6 ta\n"
        "B) 8 ta\n"
        "C) 10 ta\n"
        "D) 5 ta\n"
        "Javob: A\n\n"
        "2. Qaysi so'zda tutuq belgisi to'g'ri qo'yilgan?\n"
        "A) ma'no\n"
        "B) mano'\n"
        "C) m'ano\n"
        "D) maon'\n"
        "Javob: A\n"
    )
    ex = extract(sample_text.encode("utf-8"), "pasted.csv")
    assert ex.kind == "text"
    assert ex.rows is None

    teacher = User.objects.create_user(email="imp_t@example.com", password="p", role="teacher")
    api = APIClient()
    api.force_authenticate(teacher)
    res = api.post(
        "/api/v1/teacher/studio/import-file/",
        data=json.dumps({"content": sample_text}),
        content_type="application/json",
    )
    assert res.status_code == 200, res.data
    assert res.data["source"]["kind"] == "text"
    assert res.data["report"]["total_questions"] == 2
    assert len(res.data["blocks"][0]["questions"]) == 2
    assert res.data["blocks"][0]["questions"][0]["answer"] == "A"


def test_tabular_csv_still_parses_as_csv_table():
    csv_text = (
        "question,choice_a,choice_b,choice_c,choice_d,correct\n"
        "Ona tili nechta unli?,6 ta,8 ta,5 ta,10 ta,A\n"
        "Poytaxt qaysi?,Toshkent,Samarqand,Buxoro,Xiva,A\n"
    )
    teacher = User.objects.create_user(email="imp_csv@example.com", password="p", role="teacher")
    api = APIClient()
    api.force_authenticate(teacher)
    res = api.post(
        "/api/v1/teacher/studio/import-file/",
        {"file": SimpleUploadedFile("questions.csv", csv_text.encode("utf-8"))},
        format="multipart",
    )
    assert res.status_code == 200, res.data
    assert res.data["source"]["kind"] == "csv"
    assert res.data["report"]["total_questions"] == 2
