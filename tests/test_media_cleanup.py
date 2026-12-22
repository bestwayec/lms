"""Orphan media cleanup: references, shared files, uncertainty, symlinks, races, dry run and deletion."""

import os
import time
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from rest_framework.test import APIClient

from apps.accounts.models import AdministrativeAuditEvent, User
from apps.core import media_cleanup as mc
from apps.tests.mock_service import _get_or_create_mock_course
from apps.tests.models import ExamPart, ExamSection, Test

pytestmark = pytest.mark.django_db
OLD = time.time() - 30 * 86400


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    root = tmp_path / "media"
    root.mkdir()
    settings.MEDIA_ROOT = root
    return root


def put(root: Path, name: str, *, old=True, data=b"x" * 10) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if old:
        os.utime(path, (OLD, OLD))
    return path


@pytest.fixture
def teacher():
    return User.objects.create_user(email="mc-teacher@example.test", role="teacher")


def part_with_audio(teacher, name):
    test = Test.objects.create(title="L", course=_get_or_create_mock_course(teacher), created_by=teacher)
    section = ExamSection.objects.create(test=test, code="LISTENING", name="Listening", order=1)
    part = ExamPart.objects.create(section=section, number="1")
    part.audio.name = name
    part.save(update_fields=["audio"])
    return test, part


def test_dry_run_reports_only_true_orphans(media, teacher):
    put(media, "exams/audio/used.mp3")
    put(media, "exams/audio/shared.mp3")
    put(media, "exams/audio/orphan.mp3", data=b"y" * 100)
    put(media, "exams/audio/fresh.mp3", old=False)
    put(media, "reports/generated.pdf")          # unmanaged prefix: never scanned
    put(media, "exams/images/in-config.png")
    part_with_audio(teacher, "exams/audio/used.mp3")
    part_with_audio(teacher, "exams/audio/shared.mp3")   # duplicated test sharing the same file
    part_with_audio(teacher, "exams/audio/shared.mp3")
    test, _ = part_with_audio(teacher, "exams/audio/used.mp3")
    test.questions.create(text="Q", config={"image": "/media/exams/images/in-config.png"})

    report = mc.scan(dry_run=True)
    assert report.eligible == ["exams/audio/orphan.mp3"] and report.eligible_bytes == 100
    assert "exams/audio/fresh.mp3" in report.protected
    assert "exams/images/in-config.png" in report.uncertain
    assert report.referenced == 2
    assert all(not n.startswith("reports/") for n in report.eligible + report.protected + report.uncertain)
    assert (media / "exams/audio/orphan.mp3").exists()  # dry run deletes nothing
    assert not AdministrativeAuditEvent.objects.filter(action="media.orphan_cleanup").exists()


def test_symlinks_and_escapes_are_never_deleted(media, tmp_path):
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"secret")
    os.utime(outside, (OLD, OLD))
    (media / "exams/audio").mkdir(parents=True)
    os.symlink(outside, media / "exams/audio/link.mp3")
    os.symlink(tmp_path, media / "exams/audio/dirlink")
    report = mc.scan(dry_run=False)
    assert "exams/audio/link.mp3" in report.protected and report.deleted == []
    assert outside.exists()


def test_deletion_rechecks_references_and_is_idempotent(media, teacher, monkeypatch):
    put(media, "exams/audio/a.mp3")
    put(media, "exams/audio/b.mp3")
    real_is_referenced = mc.is_referenced

    def racing(name):  # a new row references b.mp3 between the scan and the deletion
        if name == "exams/audio/b.mp3":
            part_with_audio(teacher, name)
        return real_is_referenced(name)

    monkeypatch.setattr(mc, "is_referenced", racing)
    report = mc.scan(dry_run=False, actor_id=7)
    assert report.deleted == ["exams/audio/a.mp3"] and "exams/audio/b.mp3" in report.uncertain
    assert not (media / "exams/audio/a.mp3").exists() and (media / "exams/audio/b.mp3").exists()
    event = AdministrativeAuditEvent.objects.get(action="media.orphan_cleanup")
    assert event.actor_id == 7 and event.details["deleted"] == 1
    again = mc.scan(dry_run=False, actor_id=7)
    assert again.deleted == []


def test_limit_bounds_a_batch(media):
    for i in range(5):
        put(media, f"exams/audio/o{i}.mp3")
    report = mc.scan(dry_run=True, limit=2)
    assert len(report.eligible) == 2 and report.truncated is True


def test_management_command_requires_confirmation_and_admin(media):
    put(media, "speaking/audio/2026/01/x.webm")
    out = StringIO()
    call_command("cleanup_orphan_media", stdout=out)
    assert '"eligible": 1' in out.getvalue() and '"dry_run": true' in out.getvalue()
    with pytest.raises(CommandError):
        call_command("cleanup_orphan_media", "--delete", stdout=StringIO())
    with pytest.raises(CommandError):
        call_command("cleanup_orphan_media", "--delete", "--confirm", "DELETE ORPHAN MEDIA",
                     "--actor-email", "nobody@example.test", stdout=StringIO())
    admin = User.objects.create_superuser(email="mc-admin@example.test", password="Fixture-password-1")
    call_command("cleanup_orphan_media", "--delete", "--confirm", "DELETE ORPHAN MEDIA",
                 "--actor-email", admin.email, stdout=StringIO())
    assert not (media / "speaking/audio/2026/01/x.webm").exists()


def test_report_endpoint_is_admin_only_and_read_only(media):
    put(media, "exams/audio/orphan.mp3")
    admin = User.objects.create_superuser(email="mc-admin2@example.test", password="Fixture-password-1")
    teacher = User.objects.create_user(email="mc-t2@example.test", role="teacher")
    client = APIClient()
    client.force_authenticate(teacher)
    assert client.get("/api/v1/panel/media-cleanup/").status_code == 403
    client.force_authenticate(admin)
    data = client.get("/api/v1/panel/media-cleanup/").json()
    assert data["dry_run"] is True and data["eligible"] == 1
    assert (media / "exams/audio/orphan.mp3").exists()


def test_saved_draft_and_conversion_review_keep_their_media(media, teacher):
    from uuid import uuid4

    from apps.tests.models import ConversionJob, StudioDraftRevision

    historical = "exams/images/history.png"
    review = "exams/images/review.png"
    paths = [put(media, name) for name in (historical, review)]
    test = Test.objects.create(title="Stored draft", course=_get_or_create_mock_course(teacher), created_by=teacher)
    StudioDraftRevision.objects.create(test=test, saved_by=teacher, snapshot={"blocks": [{"image_path": historical}]})
    ConversionJob.objects.create(
        owner=teacher, request_key=uuid4(), subject="biology", mode="quick", total_sources=1,
        review_draft={"blocks": [{"image_path": review}]},
    )

    report = mc.scan(dry_run=False)
    assert set(report.uncertain) >= {historical, review}
    assert all(path.exists() for path in paths)
