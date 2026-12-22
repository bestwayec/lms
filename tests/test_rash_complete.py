import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from reportlab.pdfgen.canvas import Canvas
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.certificates.services.generation import certificate_status, generate_certificate
from apps.certificates.services.rash import revoke_rash_certificate
from apps.courses.models import Homework, StudentGroup
from apps.essays.models import EssaySubmission
from apps.essays.services import can_review_submission
from apps.results.models import Certificate, Result
from apps.tests.mock_service import _get_or_create_mock_course
from apps.tests.models import ExamWrittenBridge, Question, RashExamPackage, Test
from apps.tests.rash_import import Manifest, checked_manifest
from apps.tests.rash_calibration import approve_calibration, read_calibration, store_calibration
from apps.tests.rash_policy import combine_reviewed_scores, estimate_ability, normalize_short_answer, standardized_essay_score
from apps.tests.rash_results import recalculate_package_results, scale_mock_result, update_rash_result
from apps.tests.services import SaveAnswerService, SubmitAttemptService


def manuscript(pdf):
    return {
        "identifier": "premium-6", "revision": "test-v1", "source_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "source_pages": 1, "attribution": "Synthetic material", "title": "Synthetic Premium 6",
        "editorial_issues": [], "rights_confirmed": True, "review_confirmed": True,
        "essay_title": "Practice essay", "essay_prompt": "Synthetic essay prompt",
        "passages": [{"identifier": f"text-{i}", "title": f"Passage {i}", "text": "[1] First fragment.\n[2] Next fragment."} for i in range(3)],
        "questions": [{
            "number": i, "page": 1, "text": f"Synthetic prompt {i}?", "topic": "Imlo",
            "options": [f"Option {letter}" for letter in ("ABCD" if i <= 32 else "ABCDEF" if i <= 35 else "")],
            "answers": [["D"]] if i <= 32 else [["F"]] if i <= 35 else [[":-:"]] if i <= 39 else [["o‘rin"], ["-,-"]],
            **({"subparts": ["First field?", "Second field?"]} if i >= 40 else {}),
            **({"passage": f"text-{(i - 18) // 5}"} if 18 <= i <= 32 else {}),
            **({"fragment": "2"} if i == 26 else {}),
        } for i in range(1, 45)],
    }


@pytest.fixture
def source(tmp_path):
    pdf = tmp_path / "synthetic.pdf"
    canvas = Canvas(str(pdf))
    canvas.drawString(40, 700, "Synthetic source for import transaction validation")
    canvas.save()
    manifest = tmp_path / "manifest.json"
    return pdf, manifest


@pytest.mark.parametrize(("essay", "test", "level"), [(24, 65, "A+"), (24, 55, "A"), (24, 45, "B+"),
                                                     (24, 35, "B"), (24, 25, "C+"), (24, 17, "C"), (24, 16, "")])
def test_proposed_scale_boundaries(essay, test, level):
    assert combine_reviewed_scores(test, essay)[1] == level


def test_rash_applies_reference_scale_and_converts_each_reviewer_first():
    calibration = SimpleNamespace(difficulties={"left": -1, "right": 1}, mean=Decimal("0"), standard_deviation=Decimal("1"))
    result = scale_mock_result({"left": True, "right": False}, calibration, [0, 24])
    assert result == {"objective_standardized": Decimal("50.00"), "essay_standardized": Decimal("37.50"),
                      "score": Decimal("43.75"), "level": ""}
    with pytest.raises(ValueError):
        scale_mock_result({"left": True}, calibration, [24])


def test_scale_pending_punctuation_and_ability():
    assert standardized_essay_score("0") == 0
    for half_points in range(1, 49):
        assert standardized_essay_score(Decimal(half_points) / 2) == 27 + half_points
    assert standardized_essay_score("23,5") == 74
    with pytest.raises(ValueError):
        standardized_essay_score("23.25")
    assert combine_reviewed_scores(65, None) is None
    assert normalize_short_answer("  O‘RIN ") == normalize_short_answer("o'rin")
    assert normalize_short_answer(":-:") != normalize_short_answer(":-")
    assert estimate_ability({1: True, 2: False}, {1: 0}) is None
    difficulties = {1: -1.0, 2: 1.0}
    assert estimate_ability({1: False, 2: False}, difficulties) < 0
    assert estimate_ability({1: True, 2: True}, difficulties) > 0
    assert estimate_ability({1: True, 2: False}, difficulties) == pytest.approx(0)


def test_manifest_reports_missing_marker_and_rejects_wrong_keys(source):
    pdf, path = source
    data = manuscript(pdf)
    data["passages"][1]["text"] = "[1] Opening.\n[2] First occurrence.\n[2] Second occurrence."
    path.write_text(json.dumps(data))
    cleaned, _ = checked_manifest(path, pdf)
    assert any("Question 26" in issue for issue in cleaned["editorial_issues"])
    for invalid in ("F", "AB"):
        data["questions"][1]["answers"] = [[invalid]]
        assert not Manifest(data=data).is_valid()


@pytest.mark.django_db
def test_rash_import_access_and_grading_keep_each_subpart_independent(source):
    pdf, manifest = source
    manifest.write_text(json.dumps(manuscript(pdf)))
    teacher = User.objects.create_user(email="rash-owner@example.test", role="teacher")
    outsider_teacher = User.objects.create_user(email="rash-other-teacher@example.test", role="teacher")
    owner = User.objects.create_superuser(email="rash-super@example.test", password="Synthetic-test-only-2")
    student = User.objects.create_user(email="rash-student@example.test", role="student")
    outsider = User.objects.create_user(email="rash-outsider@example.test", role="student")
    course = _get_or_create_mock_course(teacher)
    call_command("import_rash_practice", str(manifest), str(pdf))
    assert not RashExamPackage.objects.exists()
    for _ in range(2):
        call_command("import_rash_practice", str(manifest), str(pdf), apply=True, course=course.pk, owner=teacher.pk)
    package = RashExamPackage.objects.get()
    assert not package.essay_topic.is_active
    assert package.test.questions.count() == 49
    staff = APIClient()
    staff.force_authenticate(teacher)
    studio = f"/api/v1/teacher/studio/tests/{package.test_id}/"
    assert staff.post(studio + "duplicate/").status_code == 409
    assert staff.get(studio + "package/").status_code == 409
    assert staff.get(studio + "export/").status_code == 409
    staff.force_authenticate(owner)
    assert staff.post(f"/api/v1/panel/tests/{package.test_id}/duplicate/").status_code == 409
    student_api = APIClient()
    student_api.force_authenticate(student)
    assert student_api.post(f"/api/tests/{package.test_id}/start/").status_code in (400, 403, 404)
    publication = {"manifest_sha256": package.manifest_digest, "actor": owner.pk, "reason": "Verified synthetic source fixture"}
    with pytest.raises(CommandError):
        call_command("publish_rash_practice", package.identifier, **{**publication, "actor": teacher.pk})
    call_command("publish_rash_practice", package.identifier, **publication)
    assert AdministrativeAuditEvent.objects.filter(action="rash.practice_published").count() == 1
    assert student_api.post(f"/api/tests/{package.test_id}/start/").status_code == 403

    foreign = StudentGroup.objects.create(name="Foreign classroom", teacher=outsider_teacher)
    foreign_api = APIClient()
    foreign_api.force_authenticate(outsider_teacher)
    due = timezone.now() + timedelta(days=1)
    assign_url = f"/api/v1/teacher/studio/tests/{package.test_id}/assign/"
    assert foreign_api.post(assign_url, {"group_id": foreign.pk, "due_at": due.isoformat()}, format="json").status_code in (403, 404)
    group = StudentGroup.objects.create(teacher=teacher, name="Authorized classroom")
    group.students.add(student)
    Homework.objects.create(test=package.test, group=group, created_by=teacher, title=package.test.title, due_date=due)
    started = student_api.post(f"/api/tests/{package.test_id}/start/")
    assert started.status_code == 201, started.data
    attempt_id = started.data["id"]
    attempt_url = f"/api/tests/attempts/{attempt_id}/"
    body = student_api.get(attempt_url).data
    assert len(body["questions"]) == 49
    assert not any("correct_text" in question or "is_correct" in question for question in body["questions"])
    assert student_api.get(attempt_url + "details/").status_code == 403
    foreign_api.force_authenticate(outsider)
    assert foreign_api.get(attempt_url).status_code == 404

    for label, answer in [("40a", "O'RIN"), ("40b", "-:-"), ("36", ":-:")]:
        pk = Question.objects.get(test=package.test, config__rash_label=label).pk
        SaveAnswerService.execute(attempt_id, pk, student=student, text_answer=answer)
    SubmitAttemptService.execute(attempt_id, student)
    result = Result.objects.get(attempt=attempt_id)
    assert result.correct_answers == 2
    assert result.scoring_version == "rash:test-v1"
    assert not result.rasch_grade and result.rasch_mode == "uncalibrated"
    assert certificate_status(result) == "calibration_pending"
    assert not Certificate.objects.filter(result=result).exists()

    assert Test.objects.filter(pk=package.test_id, status="published").exists()


@pytest.mark.django_db
def test_rash_unresolved_draft_can_be_superseded_without_losing_provenance(source):
    from apps.tests.admin import RashEditorialDecisionForm

    pdf, path = source
    data = manuscript(pdf)
    data["review_confirmed"] = False
    data["questions"][0]["answers"] = [[]]
    data["questions"][0]["options"][0] = ""
    path.write_text(json.dumps(data))
    owner = User.objects.create_user(email="rash-editor@example.test", role="teacher")
    course = _get_or_create_mock_course(owner)
    options = {"apply": True, "course": course.pk, "owner": owner.pk}
    call_command("import_rash_practice", str(path), str(pdf), **options)
    draft = RashExamPackage.objects.get()
    assert not draft.is_ready
    assert draft.test.questions.count() == 49
    assert not draft.test.questions.get(position=1).choices.filter(is_correct=True).exists()
    review = {"package": draft.pk, "issue": draft.editorial_issues[0], "proposal": "Check the original scan",
              "decision": "reject", "reason": "Needs a clear copy"}
    assert RashEditorialDecisionForm(review).is_valid()
    assert not RashEditorialDecisionForm({**review, "issue": "arbitrary issue"}).is_valid()
    corrected = manuscript(pdf)
    corrected["revision"] = "source-correction-v2"
    path.write_text(json.dumps(corrected))
    with pytest.raises(CommandError):
        call_command("import_rash_practice", str(path), str(pdf), **options)
    call_command("import_rash_practice", str(path), str(pdf), supersede_unreleased=True, **options)
    draft.refresh_from_db()
    assert draft.superseded_at and draft.test.status == Test.Status.ARCHIVED
    assert draft.successor.revision == corrected["revision"]
    assert draft.successor.is_ready


@pytest.mark.django_db
def test_external_claim_requires_assigned_teacher_and_keeps_score_provisional(
    source, django_capture_on_commit_callbacks, settings, tmp_path,
):
    pdf, path = source
    path.write_text(json.dumps(manuscript(pdf)))
    teacher = User.objects.create_user(email="full-teacher@example.test", role="teacher")
    unrelated = User.objects.create_user(email="full-outsider@example.test", role="teacher")
    student = User.objects.create_user(email="full-student@example.test", role="student")
    admin = User.objects.create_superuser(email="full-admin@example.test", password="Synthetic-test-only-3")
    course = _get_or_create_mock_course(teacher)
    call_command("import_rash_practice", str(path), str(pdf), apply=True, course=course.pk, owner=teacher.pk, full_draft=True)
    package = RashExamPackage.objects.get()
    options = {"manifest_sha256": package.manifest_digest, "actor": admin.pk, "reason": "Synthetic provisional exam"}
    with pytest.raises(CommandError):
        call_command("publish_rash_practice", package.identifier, **options)
    call_command("publish_rash_practice", package.identifier, provisional_full=True, **options)
    group = StudentGroup.objects.create(name="Essay group", teacher=teacher)
    group.students.add(student)
    Homework.objects.create(group=group, test=package.test, title="Full mock", created_by=teacher,
                            due_date=timezone.now() + timedelta(days=1))
    other_group = StudentGroup.objects.create(name="Other group", teacher=unrelated)
    other_group.students.add(student)
    client = APIClient()
    client.force_authenticate(student)
    attempt_id = client.post(f"/api/tests/{package.test_id}/start/").data["id"]
    SubmitAttemptService.execute(attempt_id, student)
    result = Result.objects.get(attempt=attempt_id)
    assert result.total_questions == 49 and not result.bmb_grade
    url = f"/api/tests/attempts/{attempt_id}/rash-external-essay/"
    claim = client.post(url, {"action": "claim", "score": "23,5", "revision": 0}, format="json")
    assert claim.status_code == 200 and claim.data["status"] == "pending" and claim.data["verified_score"] is None
    approval = {"action": "approve", "score": "24", "revision": 1, "reason": "Reviewed the marked paper essay"}
    assert client.post(url, approval, format="json").status_code == 403
    client.force_authenticate(unrelated)
    assert client.get(url).status_code == 404
    assert client.post(url, approval, format="json").status_code == 404
    assert client.get(f"/api/tests/attempts/{attempt_id}/certificate-card/").status_code == 403
    client.force_authenticate(teacher)
    accepted = client.post(url, approval, format="json")
    assert accepted.status_code == 200 and accepted.data["verified_score"] == "24.0"
    assert client.post(url, approval, format="json").status_code == 409
    assert AdministrativeAuditEvent.objects.filter(action="rash.essay_approve", subject_id=attempt_id).count() == 1
    assert certificate_status(result) == "calibration_pending"
    assert not Certificate.objects.filter(result=result).exists()

    online_student = User.objects.create_user(email="online-student@example.test", role="student")
    group.students.add(online_student)
    other_group.students.add(online_student)
    client.force_authenticate(online_student)
    online_id = client.post(f"/api/tests/{package.test_id}/start/").data["id"]
    question = Question.objects.get(test=package.test, question_type=Question.QuestionType.WRITTEN)
    SaveAnswerService.execute(online_id, question.pk, student=online_student, written_text="Synthetic essay draft. " * 30)
    assert client.get(f"/api/tests/attempts/{online_id}/").data["questions"][-1]["written_text"].startswith("Synthetic essay")
    SubmitAttemptService.execute(online_id, online_student, idempotency_key="synthetic-online-submit")
    SubmitAttemptService.execute(online_id, online_student, idempotency_key="synthetic-online-submit")
    submission = ExamWrittenBridge.objects.get(attempt_id=online_id).essay_submission
    assert submission.assigned_reviewer == teacher
    assert submission.status == EssaySubmission.Status.PENDING_TEACHER
    assert can_review_submission(teacher, submission)
    assert not can_review_submission(unrelated, submission)
    assert client.post(f"/api/tests/attempts/{online_id}/rash-external-essay/",
                       {"action": "claim", "score": "20", "revision": 0}, format="json").status_code == 409
    online_result = Result.objects.get(attempt_id=online_id)
    assert online_result.total_questions == 49
    assert client.get(f"/api/results/{online_result.pk}/pdf/").status_code == 409
    from apps.notifications.models import OutboxMessage
    from apps.notifications.outbox import render
    from rest_framework_simplejwt.tokens import AccessToken

    queued = OutboxMessage.objects.get(event=OutboxMessage.Event.RASH_REVIEW, recipient=teacher,
                                       payload__result_id=online_result.pk)
    assert "RASH" in render(queued).text
    queued.recipient = unrelated
    assert render(queued) is None
    mini_student = User.objects.create_user(email="mini-rash@example.test", role="student")
    group.students.add(mini_student)
    mini = APIClient()
    mini.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(mini_student)}")
    start_path = f"/tma/api/tests/{package.test_id}/start/?runner=structured"
    started = mini.post(start_path)
    assert started.status_code == 200, started.json()
    assert started.json()["structured_exam"] and "questions" not in started.json()
    assert mini.post(start_path).json()["attempt_id"] == started.json()["attempt_id"]
    assert mini.get(f"/api/tests/attempts/{started.json()['attempt_id']}/").status_code == 200
    SubmitAttemptService.execute(started.json()["attempt_id"], mini_student)

    from apps.notifications.rash_cards import render_group_summary

    group.telegram_chat_id = -10101
    group.telegram_check_status = "connected"
    group.save(update_fields=["telegram_chat_id", "telegram_check_status"])
    assignment = Homework.objects.get(group=group, test=package.test)
    group_api = f"/api/tests/rash/assignments/{assignment.pk}/telegram-summary/"
    client.force_authenticate(unrelated)
    assert client.post(group_api).status_code == 404
    client.force_authenticate(teacher)
    assert client.post(group_api).data["queued"] is True
    assert client.post(group_api).data["queued"] is False
    summary = OutboxMessage.objects.get(event=OutboxMessage.Event.RASH_GROUP_SUMMARY)
    chat_id, card = render_group_summary(summary, "en")
    assert chat_id == group.telegram_chat_id and "Completed: 3/3" in card.text
    assert student.email not in card.text
    group.telegram_chat_id = -22222
    group.save(update_fields=["telegram_chat_id"])
    assert render_group_summary(summary, "en") is None
    review_url = f"/api/v1/essays/teacher/{submission.pk}/review/"
    client.force_authenticate(unrelated)
    assert client.post(review_url, {"criteria_scores": {str(i): 2 for i in range(1, 13)}}, format="json").status_code == 403
    client.force_authenticate(teacher)
    for index, score in enumerate((2, 1.5)):
        form = {"criteria_scores": {str(i): score for i in range(1, 13)}, "expected_revision": index}
        with django_capture_on_commit_callbacks(execute=True):
            reviewed = client.post(review_url, form, format="json")
        assert reviewed.status_code == 200, reviewed.data
        assert reviewed.data["final_score"] == 12 * score
    assert client.post(review_url, form, format="json").status_code == 400
    assert list(online_result.rash_revisions.exclude(essay_raw=None).values_list("essay_raw", flat=True)) == [18, 24]
    assert online_result.rash_revisions.first().state == "calibration_pending"
    assert not Certificate.objects.filter(result=online_result).exists()

    labels = set(Question.objects.filter(test=package.test).exclude(pk=question.pk).values_list("config__rash_label", flat=True))
    payload = {"version": "synthetic-fit", "reference": "Synthetic review fixture only", "synthetic": True,
               "manifest_sha256": package.manifest_digest, "mean": -2, "standard_deviation": 2,
               "difficulties": dict.fromkeys(labels, 0), "observations": [
                   {"alias": label * 64, "items": dict.fromkeys(labels, outcome)}
                   for label, outcome in (("a", True), ("b", False))
               ]}
    path.write_text(json.dumps(payload))
    imported = read_calibration(path, package)
    assert imported["eligible_count"] == 2 and not imported["diagnostics"]["warnings"]
    assert imported["diagnostics"]["items"]["40a"]["correct"] == 1
    calibration = store_calibration(package.pk, imported)
    assert store_calibration(package.pk, imported).pk == calibration.pk
    with pytest.raises(ValueError, match="real calibration"):
        approve_calibration(calibration.pk, admin, "Synthetic approval must be rejected")
    assert update_rash_result(online_id).state == "calibration_pending"
    payload["observations"].append(payload["observations"][0])
    path.write_text(json.dumps(payload))
    with pytest.raises(ValueError, match="unique opaque"):
        read_calibration(path, package)

    # An isolated fixture exercises the production approval path. The synthetic
    # dataset above is tagged separately and never selected by that path.
    payload["observations"].pop()
    payload.update(version="approval-path-fixture", synthetic=False, mean=-8)
    path.write_text(json.dumps(payload))
    active = store_calibration(package.pk, read_calibration(path, package))
    approve_calibration(active.pk, admin, "Isolated test for administrative approval")
    assert update_rash_result(attempt_id).state == "calibration_pending"
    recalculate_package_results(package.pk, admin, "Regrade provisional fixture with approved calibration", calibration_id=active.pk, dry_run=False)
    finalized = update_rash_result(attempt_id)
    assert finalized.state == "final" and finalized.level == "A+"
    assert update_rash_result(attempt_id).pk == finalized.pk
    assert generate_certificate(result) == (None, False)

    settings.RASH_MOCK_CERTIFICATES_ENABLED = True
    settings.MEDIA_ROOT = tmp_path / "private-media"
    settings.PRIVATE_MEDIA_ACCEL_PREFIX = "/_private_media"
    cert, issued = generate_certificate(result)
    assert issued and cert.file.name.startswith("certificates/private/")
    first_number = cert.certificate_number
    assert generate_certificate(result)[1] is False
    client.force_authenticate(user=None)
    verify_url = f"/api/certificates/verify/{first_number}/"
    verified = client.get(verify_url)
    assert verified.status_code == 200 and verified.data["kind"] == "grandec_mock"
    assert "student_name" not in verified.data
    client.force_authenticate(unrelated)
    assert client.get(f"/api/certificates/{cert.pk}/download/").status_code == 403
    client.force_authenticate(student)
    downloaded = client.get(f"/api/certificates/{cert.pk}/download/")
    assert downloaded.status_code == 200 and downloaded["Cache-Control"].startswith("private")
    assert downloaded["X-Accel-Redirect"].startswith("/_private_media/certificates/private/")
    client.force_authenticate(teacher)
    revised = client.post(url, {**approval, "score": "22", "revision": 2}, format="json")
    assert revised.status_code == 200
    assert client.get(verify_url).data["status"] == "superseded"
    replacement, renewed = generate_certificate(result)
    assert renewed and replacement.certificate_number != first_number
    assert client.get(verify_url).data["status"] == "superseded"
    revoke_rash_certificate(replacement.certificate_number, admin, "Review concluded certificate should be revoked")
    assert client.get(f"/api/certificates/verify/{replacement.certificate_number}/").data["status"] == "revoked"
    assert generate_certificate(result) == (None, False)

    path.write_text(json.dumps(manuscript(pdf)))
    call_command("import_rash_practice", str(path), str(pdf), apply=True, course=course.pk, owner=teacher.pk)
    practice = RashExamPackage.objects.get(identifier=package.identifier, mode=RashExamPackage.Mode.PRACTICE)
    assert practice.test_id != package.test_id and practice.test.questions.count() == 49
    call_command("publish_rash_practice", package.identifier, **options)
    practice.refresh_from_db()
    assert practice.is_released


@pytest.mark.django_db
def test_only_licensed_premium_can_be_assigned_to_another_teachers_classroom(source):
    pdf, path = source
    data = manuscript(pdf)
    data["classroom_rights_confirmed"] = True
    path.write_text(json.dumps(data))
    owner = User.objects.create_user(email="rash-licensor@example.test", role="teacher")
    teacher = User.objects.create_user(email="rash-class-owner@example.test", role="teacher")
    admin = User.objects.create_superuser(email="rash-release@example.test", password="Synthetic-only")
    group = StudentGroup.objects.create(teacher=teacher, name="Licensed group")
    other = StudentGroup.objects.create(teacher=owner, name="Not this teacher's group")
    course = _get_or_create_mock_course(owner)
    call_command("import_rash_practice", str(path), str(pdf), apply=True, course=course.pk, owner=owner.pk)
    package = RashExamPackage.objects.get()
    call_command("publish_rash_practice", package.identifier, manifest_sha256=package.manifest_digest,
                 actor=admin.pk, reason="Synthetic classroom license")
    client = APIClient()
    client.force_authenticate(teacher)
    library = client.get("/api/v1/teacher/studio/rash-library/").data
    assert [row["id"] for row in library] == [package.test_id]
    assign = f"/api/v1/teacher/studio/tests/{package.test_id}/assign/"
    due = (timezone.now() + timedelta(days=2)).isoformat()
    assert client.post(assign, {"group_id": other.pk, "due_at": due}, format="json").status_code == 400
    response = client.post(assign, {"group_id": group.pk, "due_at": due}, format="json")
    assert response.status_code == 201, response.data
    package.test.refresh_from_db()
    assert package.test.assigned_group_id is None
    assert Homework.objects.filter(test_id=package.test_id, group=group, created_by=teacher).exists()
