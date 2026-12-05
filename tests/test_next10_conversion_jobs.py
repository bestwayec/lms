import uuid
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.tests.converter_batch import answer_key, combine_converted
from apps.tests.ai_converter import VISION_COOLDOWN_KEY, _transcribe_pages, convert_document_to_test_data
from apps.essays.ocr import OCRFailed, OCRResult, OCRUnavailable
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


def test_spreadsheet_keeps_printed_numbers_and_missing_option_slots():
    source = b"number,question,choice_a,choice_b,choice_c,correct\n27,Question?,First,,Third,\n"
    extracted = convert_document_to_test_data(source, "questions.csv", "", mode="quick")
    result = combine_converted([extracted], key=answer_key(b"27,B\n", "answers.csv"))
    question = result["blocks"][0]["questions"][0]
    assert question["number"] == 27
    assert question["options"] == ["First", "", "Third"]
    assert question["answer"] == ""
    result = combine_converted([extracted], key=answer_key(b"27,C\n", "answers.csv"))
    assert result["blocks"][0]["questions"][0]["answer"] == "C"


def test_auto_recovers_locally_and_vision_requests_cool_down(settings):
    settings.CONVERTER_OCR_PROVIDER = "openrouter_vision"
    cache.delete(VISION_COOLDOWN_KEY)
    recovered = OCRResult(text="Local transcript")

    def extract(*args, provider, **kwargs):
        if provider == "openrouter_vision":
            assert kwargs["vision_timeout"] == 35
            raise OCRFailed("Upstream failure")
        assert provider == "tesseract"
        return recovered

    try:
        with (
            patch("apps.tests.ai_converter.ocr.extract_text", side_effect=extract) as called,
            patch("apps.tests.ai_converter.ocr.get_provider") as available,
            patch("apps.tests.ai_converter.record_ai_failure", return_value=3),
        ):
            available.return_value.is_available.return_value = True
            assert _transcribe_pages([b"scan"]) is recovered
            assert cache.get(VISION_COOLDOWN_KEY)
            assert _transcribe_pages([b"scan"]) is recovered
            with pytest.raises(OCRUnavailable):
                _transcribe_pages([b"scan"], provider="openrouter_vision")
            assert [call.kwargs["provider"] for call in called.call_args_list] == [
                "openrouter_vision", "tesseract", "tesseract",
            ]
    finally:
        cache.delete(VISION_COOLDOWN_KEY)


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


@pytest.mark.django_db(transaction=True)
def test_pdf_retry_checkpoints_and_reprocesses_only_the_selected_page():
    from apps.essays.ocr import OCRFailed

    cache.clear()
    owner = User.objects.create_user(email="converter-pages@example.test", role="teacher")
    client = APIClient()
    client.force_authenticate(owner)
    with (
        patch("apps.tests.views_conversion_jobs.consume_feature_cap", return_value=(True, None)),
        patch("apps.tests.views_conversion_jobs.enqueue_conversion"),
        patch("apps.tests.tasks.enqueue_conversion"),
        patch("apps.tests.converter_pdf._scan_pdf", side_effect=[
            ["1. First scan question?\nA) One\nB) Two\nANSWER: A"],
            OCRFailed("Simulated page failure"),
            ["2. Second scan question?\nA) One\nB) Two\nANSWER: B"],
            ["1. Corrected OCR question?\nA) One\nB) Two\nANSWER: A"],
        ]) as scan,
    ):
        response = client.post(URL, {
            "request_key": str(uuid.uuid4()), "mode": "ocr",
            "file": SimpleUploadedFile("scan.pdf", digital_pdf(2, 1)),
        }, format="multipart")
        assert response.status_code == 202
        job_id = response.data["id"]
        url = f"{URL}{job_id}/"
        for _ in range(3):
            process_conversion_source(job_id)
        failed = client.get(url).data
        assert failed["status"] == "failed"
        assert failed["sources"][0]["completed_pages"] == 1
        assert failed["sources"][0]["pending_page"] == 2
        assert client.post(url, {"action": "retry"}, format="json").status_code == 200
        for _ in range(3):
            process_conversion_source(job_id)
        finished = client.get(url).data
        assert finished["status"] == "complete"
        assert finished["sources"][0]["completed_pages"] == 2
        blocks = deepcopy(finished["output"]["blocks"])
        blocks[0]["questions"][0]["text"] = "Editorial correction"
        review = {"blocks": blocks, "revision": 0, "based_on_retry": 1, "extraction_retry": 1}
        review_url = f"{url}review/"
        assert client.put(review_url, review, format="json").data == {"revision": 1}
        assert client.put(review_url, review, format="json").data == {"revision": 1}
        conflicting = deepcopy(review)
        conflicting["blocks"][0]["questions"][0]["text"] = "Stale correction"
        assert client.put(review_url, conflicting, format="json").status_code == 409
        malformed = {**review, "blocks": [{"questions": [{"options": []}]}]}
        assert client.put(review_url, malformed, format="json").status_code == 400

        updated = client.post(url, {"action": "reprocess_page", "source_id": finished["sources"][0]["id"], "page": 1}, format="json")
        assert updated.status_code == 200 and updated.data["sources"][0]["completed_pages"] == 1
        assert "review" not in updated.data
        for _ in range(3):
            process_conversion_source(job_id)
        refreshed = client.get(url).data
        output = refreshed["output"]
        assert refreshed["review"] == {"blocks": blocks, "revision": 1, "based_on_retry": 1}
        assert client.put(review_url, {**review, "revision": 1}, format="json").status_code == 409
        replacement = {"blocks": output["blocks"], "revision": 1, "based_on_retry": 2, "extraction_retry": 2}
        assert client.put(review_url, replacement, format="json").data == {"revision": 2}
        assert [call.args[1] for call in scan.call_args_list] == [[0], [1], [1], [0]]
        assert [(row["source_page"], row["text"]) for block in output["blocks"] for row in block["questions"]] == [
            (1, "Corrected OCR question?"), (2, "Second scan question?"),
        ]
        other = User.objects.create_user(email="converter-review-other@example.test", role="teacher")
        client.force_authenticate(other)
        assert client.get(url).status_code == 404
        assert client.put(review_url, replacement, format="json").status_code == 404


@pytest.mark.django_db(transaction=True)
def test_schema_json_runs_through_durable_teacher_review_and_preserves_keys():
    import json

    cache.clear()
    owner = User.objects.create_user(email="schema-json-owner@example.test", role="teacher")
    client = APIClient()
    client.force_authenticate(owner)
    payload = {
        "schemaVersion": "1.0",
        "title": "Practice from JSON",
        "sections": [{"code": "READING", "parts": [{"groups": [{
            "passage": {"content": "Cells carry out biological processes."},
            "questions": [
                {"number": 17, "text": "Choose two.", "type": "MCQ", "options": ["One", "Two", "Three"], "answer": "A,C"},
                {"number": 18, "text": "Why?", "type": "SHORT", "acceptedAnswers": ["Because", "Since"], "points": 2},
                {"number": 19, "text": "Choose one.", "type": "SINGLE", "options": ["First", "Second"]},
                {"number": 20, "text": "Explain the experiment.", "type": "WRITTEN", "minWords": 20},
            ],
        }]}]}],
    }
    data = json.dumps(payload).encode()

    def check(output):
        assert output["test_title"] == payload["title"]
        assert output["report"]["missing_answers"] == 1
        assert [b["type"] for b in output["blocks"]] == ["mcq", "short", "mcq", "written"]
        questions = [q for b in output["blocks"] for q in b["questions"]]
        assert [(q["source_number"], q["answer"]) for q in questions] == [(17, "A,C"), (18, "Because|Since"), (19, ""), (20, "")]
        assert questions[1]["points"] == 2
        assert questions[3]["min_words"] == 20
        assert all(b["passage"] == "Cells carry out biological processes." for b in output["blocks"])

    check(convert_document_to_test_data(data, "exam.json", "application/json", "biology"))
    with (
        patch("apps.tests.views_conversion_jobs.consume_feature_cap", return_value=(True, None)),
        patch("apps.tests.views_conversion_jobs.enqueue_conversion"),
        patch("apps.tests.tasks.enqueue_conversion"),
    ):
        created = client.post(URL, {"request_key": str(uuid.uuid4()), "mode": "quick",
                                    "file": SimpleUploadedFile("exam.json", data)}, format="multipart")
        assert created.status_code == 202
        job_id = created.data["id"]
        process_conversion_source(job_id)
        process_conversion_source(job_id)
    result = client.get(f"{URL}{job_id}/").data
    assert result["status"] == "complete"
    check(result["output"])

    payload["sections"][0]["parts"][0]["groups"][0]["imagePath"] = "exams/images/private.png"
    from apps.tests.studio_service import StudioError

    with pytest.raises(StudioError, match="json_studio_layout_unsupported"):
        convert_document_to_test_data(json.dumps(payload).encode(), "exam.json", "application/json")


@pytest.mark.django_db(transaction=True)
def test_conversion_job_checkpoints_two_hundred_digital_pages():
    import shutil

    cache.clear()
    owner = User.objects.create_user(email="converter-capacity@example.test", role="teacher")
    client = APIClient()
    client.force_authenticate(owner)
    with (
        patch("apps.tests.views_conversion_jobs.consume_feature_cap", return_value=(True, None)),
        patch("apps.tests.views_conversion_jobs.enqueue_conversion"),
        patch("apps.tests.tasks.enqueue_conversion"),
    ):
        created = client.post(URL, {"request_key": str(uuid.uuid4()), "mode": "quick",
                                   "file": SimpleUploadedFile("exam.pdf", digital_pdf(200, 1))}, format="multipart")
        assert created.status_code == 202
        job_id = created.data["id"]
        job = f"{URL}{job_id}/"
        process_conversion_source(job_id)
        checkpoint = client.get(job).data
        assert checkpoint["sources"][0]["completed_pages"] == 200
        process_conversion_source(job_id)
        process_conversion_source(job_id)
    result = client.get(job).data
    assert result["status"] == "complete"
    assert result["output"]["questions_count"] == 200
    assert result["output"]["blocks"][-1]["questions"][-1]["source_page"] == 200
    source_id = result["sources"][0]["id"]
    if shutil.which("pdftoppm"):
        preview = client.get(f"{job}sources/{source_id}/pages/200/")
        assert preview.status_code == 200 and preview.content.startswith(b"\xff\xd8")
    assert client.get(f"{job}sources/{source_id}/pages/201/").status_code == 400


@pytest.mark.django_db(transaction=True)
def test_digital_diagram_suggests_single_question_and_protects_image_preview():
    import io

    from PIL import Image

    from tests.test_next93_document_converter import diagram_pdf

    cache.clear()
    owner = User.objects.create_user(email="converter-diagram@example.test", role="teacher")
    client = APIClient()
    client.force_authenticate(owner)
    with (
        patch("apps.tests.views_conversion_jobs.consume_feature_cap", return_value=(True, None)),
        patch("apps.tests.views_conversion_jobs.enqueue_conversion"),
        patch("apps.tests.tasks.enqueue_conversion"),
    ):
        created = client.post(URL, {"request_key": str(uuid.uuid4()), "mode": "quick",
                                   "file": SimpleUploadedFile("diagram.pdf", diagram_pdf())}, format="multipart")
        assert created.status_code == 202
        job_id = created.data["id"]
        for _ in range(3):
            process_conversion_source(job_id)
    payload = client.get(f"{URL}{job_id}/").data
    assert payload["status"] == "complete"
    candidates = payload["output"]["source"]["diagrams"]
    assert [(row["page"], row["suggested_number"]) for row in candidates] == [(1, 1), (2, None)]
    assert all(len(row["bounds"]) == 4 for row in candidates)
    assert not any(block.get("image_path") for block in payload["output"]["blocks"])
    source_id = payload["sources"][0]["id"]
    path = f"{URL}{job_id}/sources/{source_id}/diagrams/1/"
    preview = client.get(path)
    assert preview.status_code == 200
    assert preview["Cache-Control"] == "private, no-store"
    with Image.open(io.BytesIO(preview.content)) as review_image:
        assert review_image.size == (220, 100)
    other = User.objects.create_user(email="converter-diagram-outsider@example.test", role="teacher")
    client.force_authenticate(other)
    assert client.get(path).status_code == 404
