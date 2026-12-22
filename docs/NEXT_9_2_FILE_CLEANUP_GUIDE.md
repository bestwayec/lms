# GRANDEC NEXT 9.2 — orphan media cleanup

Nothing runs automatically. Deletion needs an explicit command, an exact confirmation phrase and a platform-admin actor.

## What is scanned

Only directories that a `FileField` uploads into (`avatars`, `centers/logos`, `centers/stamps`, `courses/thumbnails`, `lessons/attachments`, `exams/audio`, `exams/images`, `certificates`, `essays/stimuli`, `essays/audio`, `receipts`, `tuition/proofs`, `speaking/audio`). Generated reports and any other storage object are never touched.

## When a file counts as an orphan

No `FileField` of any model stores its path (shared files of duplicated tests and historical rows keep it), no URL/JSON/text column that can embed media mentions it (`Test.audio_url`, `ExamSection.audio_url`, `ReadingPassage.audio_url/content`, `Question.config/text`, `Lesson.content_url/content_body`, `EssayTopic.stimulus_data` — a mention makes it *uncertain* and it is kept), it is a regular file (not a symlink) resolving inside `MEDIA_ROOT`, and it is older than the minimum age (default 7 days). References are re-checked immediately before each deletion; batches are bounded (default 500); one audit event `media.orphan_cleanup` records the result.

## Commands (production, `/opt/lms`)

Dry run report (safe):

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web python manage.py cleanup_orphan_media
```

Deletion (owner-authorized only, after reviewing the dry run and a backup):

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web python manage.py cleanup_orphan_media --delete --confirm "DELETE ORPHAN MEDIA" --actor-email OWNER_ADMIN_EMAIL
```

Superadmins can also read the dry-run summary at `GET /api/v1/panel/media-cleanup/`.

The report lists eligible files and bytes, referenced, protected (too new, symlink, outside root), uncertain and errors. Private media uploaded before PR #137 should be treated as previously exposed regardless of cleanup.
