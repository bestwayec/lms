import uuid
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tests.converter_batch import answer_key, combine_converted
from apps.tests.ai_converter import convert_document_to_test_data
from apps.tests.models import ConversionJob
from apps.tests.tasks import MAX_LEASE_RECOVERIES, _claim, process_conversion_source
from tests.test_next93_document_converter import digital_pdf

URL = "/api/v1/tests/conversion-jobs/"
EXAM = b"1. A sample question with a missing key?\nA) First choice\nB) Second choice"


def test_separate_key_conflicts_stay_unanswered():
    extracted = convert_document_to_test_data(EXAM, "questions.txt", "", mode="quick")
    key = answer_key(b"1,A\n1,B\n", "answers.csv")
    result = combine_converted([extracted], key=key)
    assert result["detected_answers"] == 0
    assert {"code": "conflicting_answer", "number": 1} in result["warnings"]


def test_pdf_page_mapping_and_separate_key():
    extracted = convert_document_to_test_data(digital_pdf(4, 1), "questions.pdf", "", mode="quick")
    questions = [q for block in extracted["blocks"] for q in block["questions"]]
    assert [question["source_page"] for question in questions] == [1, 2, 3, 4]
    assert not combine_converted([extracted], key=answer_key(b"1,B\n", "answers.csv"))["report"]["missing_answers"]


@pytest.mark.django_db
def test_repeat_worker_losses_make_a_job_retryable():
    owner = User.objects.create_user(email="converter-lease@example.test", role="teacher")
    job = ConversionJob.objects.create(
        owner=owner, request_key=uuid.uuid4(), subject="english", mode="quick", total_sources=1,
    )
    first = _claim(job.pk)
    assert _claim(job.pk) is None
    for _ in range(MAX_LEASE_RECOVERIES):
        ConversionJob.objects.filter(pk=job.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        resumed = _claim(job.pk)
        assert resumed.run_id != first.run_id
    ConversionJob.objects.filter(pk=job.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert _claim(job.pk) is None
    job.refresh_from_db()
    assert job.status == ConversionJob.Status.FAILED
    assert job.error_code == "conversion_timeout"


@pytest.mark.django_db(transaction=True)
def test_job_restarts_from_checkpoint_and_requires_owner():
    cache.clear()
    owner = User.objects.create_user(email="converter-owner@example.test", role="teacher")
    unrelated = User.objects.create_user(email="converter-unrelated@example.test", role="teacher")
    client = APIClient()
    client.force_authenticate(owner)
    request_id = uuid.uuid4()

    def submit():
        return client.post(URL, {
            "request_key": str(request_id), "mode": "quick",
            "file": SimpleUploadedFile("exam.txt", EXAM),
            "answer_key": SimpleUploadedFile("key.csv", b"1,B"),
        }, format="multipart")

    with patch("apps.tests.views_conversion_jobs.consume_feature_cap", return_value=(True, None)),          patch("apps.tests.views_conversion_jobs.enqueue_conversion"), patch("apps.tests.tasks.enqueue_conversion"):
        first = submit()
        assert first.status_code == 202
        job_id = first.data["id"]
        assert submit().data["id"] == job_id
        assert ConversionJob.objects.filter(owner=owner).count() == 1
        process_conversion_source(job_id)
        job_url = f"{URL}{job_id}/"
        interim = client.get(job_url).data
        assert interim["completed_sources"] == 1
        assert interim["partial"][0]["questions_count"] == 1

        assert client.post(job_url, {"action": "cancel"}).data["status"] == "cancelled"
        assert client.post(job_url, {"action": "retry"}).data["status"] == "queued"
        process_conversion_source(job_id)
        final = client.get(job_url).data
        assert final["status"] == "complete"
        assert final["output"]["blocks"][0]["questions"][0]["answer"] == "B"
        source_id = final["sources"][0]["id"]
        source_url = f"{job_url}sources/{source_id}/"
        assert client.get(source_url)["Cache-Control"] == "private, no-store"
        client.force_authenticate(unrelated)
        assert client.get(source_url).status_code == 404
        assert client.get(job_url).status_code == 404
