"""Safe orphan media cleanup (dry run by default).

Scope
-----
Only directories that a ``FileField`` uploads into are scanned (their
``upload_to`` roots under ``MEDIA_ROOT``). Files anywhere else — generated
reports, unknown objects, static files — are never touched.

A file is an *orphan* only when all of these hold:

* no ``FileField`` / ``ImageField`` of any installed model stores its path
  (this covers duplicated tests that share a file and historical versions,
  which keep their own rows);
* no URL or JSON column that may embed media paths mentions it (otherwise it
  is *uncertain* and kept);
* it is a regular file, not a symlink, and its resolved path stays inside
  ``MEDIA_ROOT``;
* it is older than ``min_age_days`` (fresh uploads may not be saved yet).

Deletion re-checks the references for every file immediately before removing
it, is bounded by ``limit``, and writes one append-only audit event.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Iterable

from django.apps import apps
from django.conf import settings
from django.core import signing
from django.db import models

#: Columns that may contain media paths as text (URLs, JSON configs). A hit keeps the file.
TEXT_REFERENCES: tuple[tuple[str, str], ...] = (
    ("tests.Test", "audio_url"),
    ("tests.ExamSection", "audio_url"),
    ("tests.ReadingPassage", "audio_url"),
    ("tests.ReadingPassage", "content"),
    ("tests.Question", "config"),
    ("tests.Question", "text"),
    ("tests.StudioDraftRevision", "snapshot"),
    ("tests.ConversionJob", "review_draft"),
    ("courses.Lesson", "content_url"),
    ("courses.Lesson", "content_body"),
    ("essays.EssayTopic", "stimulus_data"),
)
DEFAULT_MIN_AGE_DAYS = 7
DEFAULT_LIMIT = 500
CLEANUP_TOKEN_SALT = "reviewed-media-cleanup"


@dataclass
class CleanupReport:
    dry_run: bool
    scanned: int = 0
    eligible: list[str] = field(default_factory=list)
    eligible_bytes: int = 0
    referenced: int = 0
    protected: list[str] = field(default_factory=list)   # too new, symlink, outside root
    uncertain: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    truncated: bool = False
    min_age_days: int = DEFAULT_MIN_AGE_DAYS
    limit: int = DEFAULT_LIMIT

    def impact_digest(self) -> str:
        h = sha256()
        for name in sorted(self.eligible):
            h.update(f"|{name}".encode("utf-8"))
        return h.hexdigest()

    def review_token(self) -> str:
        return signing.dumps(
            {
                "digest": self.impact_digest(),
                "count": len(self.eligible),
                "min_age_days": self.min_age_days,
                "limit": self.limit,
            },
            salt=CLEANUP_TOKEN_SALT,
        )

    def summary(self) -> dict:
        data = {
            "dry_run": self.dry_run,
            "scanned": self.scanned,
            "eligible": len(self.eligible),
            "eligible_bytes": self.eligible_bytes,
            "referenced": self.referenced,
            "protected": len(self.protected),
            "uncertain": len(self.uncertain),
            "deleted": len(self.deleted),
            "errors": len(self.errors),
            "truncated": self.truncated,
            "impact_digest": self.impact_digest(),
            "samples": {"eligible": self.eligible[:20], "uncertain": self.uncertain[:20], "errors": self.errors[:20]},
        }
        if self.dry_run:
            data["review_token"] = self.review_token()
        return data


def verify_cleanup_review_token(token: str, report: CleanupReport, *, max_age: int = 900) -> bool:
    """Verify that a signed media cleanup preview token matches the live eligible file set."""
    if not isinstance(token, str) or not token:
        return False
    try:
        payload = signing.loads(token, salt=CLEANUP_TOKEN_SALT, max_age=max_age)
    except (signing.BadSignature, TypeError, ValueError):
        return False
    return (
        isinstance(payload, dict)
        and payload.get("digest") == report.impact_digest()
        and payload.get("count") == len(report.eligible)
    )


def file_fields() -> list[tuple[type[models.Model], models.FileField]]:
    return [(m, f) for m in apps.get_models() for f in m._meta.concrete_fields if isinstance(f, models.FileField)]


def managed_roots() -> list[str]:
    roots = {"exams/images"}
    for _model, fld in file_fields():
        upload_to = fld.upload_to if isinstance(fld.upload_to, str) else ""
        first = upload_to.split("%", 1)[0].strip("/").split("/")
        # keep up to two literal segments, e.g. "exams/audio", "centers/logos"
        literal = [p for p in first if p][:2]
        if literal:
            roots.add("/".join(literal))
    return sorted(roots)


def referenced_names() -> set[str]:
    names: set[str] = set()
    for model, fld in file_fields():
        names.update(
            n for n in model._default_manager.exclude(**{fld.name: ""}).exclude(**{f"{fld.name}__isnull": True})
            .values_list(fld.name, flat=True).iterator() if n
        )
    return names


def _text_reference(name: str) -> bool:
    for label, column in TEXT_REFERENCES:
        try:
            model = apps.get_model(label)
            model._meta.get_field(column)
        except (LookupError, Exception):  # noqa: BLE001 - optional apps/fields
            continue
        if model._default_manager.filter(**{f"{column}__icontains": name}).exists():
            return True
    return False


def is_referenced(name: str) -> bool:
    for model, fld in file_fields():
        if model._default_manager.filter(**{fld.name: name}).exists():
            return True
    return False


def _media_root() -> Path:
    return Path(settings.MEDIA_ROOT).resolve()


def _iter_candidates(root: Path, roots: Iterable[str]) -> Iterable[tuple[str, Path]]:
    for prefix in roots:
        base = (root / prefix)
        if not base.is_dir() or base.is_symlink():
            continue
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
            for filename in filenames:
                path = Path(dirpath) / filename
                yield path.relative_to(root).as_posix(), path


def _safe(root: Path, path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        return False
    return resolved == path.absolute() and root in resolved.parents


def scan(*, min_age_days: int = DEFAULT_MIN_AGE_DAYS, limit: int = DEFAULT_LIMIT, dry_run: bool = True,
         actor_id: int = 0, now: float | None = None, reason: str = "",
         selected_files: Iterable[str] | None = None) -> CleanupReport:
    report = CleanupReport(dry_run=dry_run, min_age_days=int(min_age_days), limit=int(limit))
    root = _media_root()
    if not root.is_dir():
        report.errors.append("MEDIA_ROOT does not exist")
        return report
    selected_set = {str(item).strip().lstrip("/") for item in selected_files} if selected_files is not None else None
    references = referenced_names()
    cutoff = (now or time.time()) - max(int(min_age_days), 0) * 86400
    for name, path in _iter_candidates(root, managed_roots()):
        if selected_set is not None and name not in selected_set:
            continue
        report.scanned += 1
        if not _safe(root, path):
            report.protected.append(name)
            continue
        if name in references:
            report.referenced += 1
            continue
        try:
            stat = path.stat()
        except OSError as exc:
            report.errors.append(f"{name}: {type(exc).__name__}")
            continue
        if stat.st_mtime > cutoff:
            report.protected.append(name)
            continue
        if _text_reference(name):
            report.uncertain.append(name)
            continue
        if len(report.eligible) >= limit:
            report.truncated = True
            break
        report.eligible.append(name)
        report.eligible_bytes += stat.st_size
    if not dry_run:
        _delete(report, root, actor_id, reason=reason)
    return report


def _delete(report: CleanupReport, root: Path, actor_id: int, *, reason: str = "") -> None:
    from apps.accounts.models import AdministrativeAuditEvent

    for name in report.eligible:
        path = (root / name)
        # Re-check right before deleting: a new upload or row may reference it now.
        if not _safe(root, path) or is_referenced(name) or _text_reference(name):
            report.uncertain.append(name)
            continue
        try:
            path.unlink()
        except FileNotFoundError:
            continue  # already gone: idempotent
        except OSError as exc:
            report.errors.append(f"{name}: {type(exc).__name__}")
            continue
        report.deleted.append(name)
    AdministrativeAuditEvent.objects.create(
        actor_id=actor_id, subject_id=0, action="media.orphan_cleanup",
        reason=(reason or "Orphan media cleanup (explicitly confirmed)")[:500],
        details={"deleted": len(report.deleted), "bytes": report.eligible_bytes, "sample": report.deleted[:50],
                 "errors": report.errors[:20]},
    )
