# GRANDEC NEXT 9.2 — deployment guide (owner)

Nothing in this guide was executed against production. Production stays on v5.2.0 (`sha-ccfc82c`) until the owner deploys.

## 1. Review and merge

1. Review PR #156 (still a draft). Required on its final head: **CI** (lint, pytest SQLite and PostgreSQL, Django runner, frontend build, standard and real-Django browser suites, container runtime and nginx private-media verification) and **Security** (Gitleaks full history, Bandit, dependency audit) green.
2. Mark the PR ready, merge it into `main` manually. Nothing auto-merges (automerge needs a label; do not add it).

## 2. Release and build (automatic after merge)

1. **CI** runs on `main`.
2. **Release** (`release.yml`) verifies that CI passed for the source commit, bumps `VERSION` and pushes a `chore(release): vX.Y.Z` commit and tag. The version is decided by that workflow — do not guess it.
3. **Build** (`build.yml`) builds the image from the release commit, refuses a release commit that differs from the CI-verified commit beyond `VERSION`, and pushes `ghcr.io/bestwayec/lms:sha-<7 chars of the release commit>`, `:vX.Y.Z` and `:latest`. It uploads `build-meta` (release SHA, image tag, version).
4. **Deploy → staging** runs automatically if staging secrets exist; otherwise its summary says nothing was deployed.

The immutable tag to deploy is the `sha-xxxxxxx` printed in the Build summary / staging release report for the `chore(release)` commit. Verify it equals `sha-` + the first 7 characters of that release commit on `main`.

## 3. Production deployment (manual)

Actions → **Deploy** → *Run workflow* with `tag = sha-xxxxxxx` and `confirm = deploy grandec.uz`. The workflow:

1. Refuses mutable/malformed tags and warns if the tag is not the newest release on `main`.
2. Checks out that image's commit, syncs compose/nginx/scripts to `/opt/lms`.
3. Takes a **verified database backup** to `/opt/backups/lms/pre-deploy` (fails closed).
4. Lists pending migrations with the new image, starts the services (the entrypoint runs `migrate`), recreates the bot.
5. Waits for `web` `/healthz/`, runs `migrate --check` and `check --deploy`.
6. Runs **`ensure_telegram_webhook`** (see `NEXT_9_2_TELEGRAM_OPERATIONS.md`) and records `TELEGRAM_WEBHOOK_STATUS`.
7. Checks public `https://grandec.uz/healthz/` and the admin host, writes `.last_good_tag`.
8. Runs `smoke_test.sh` with the expected version, then the separate **Telegram integration** step, then the release report (image, version, application step outcome, Telegram status).

Migrations in this release: `courses.0019` (new table `ClassroomTelegramMember`), `notifications.0019` (event choice only), `courses.0020` (two StudentGroup columns, one with a database default). All additive and reversible; rehearsed v5.2.0 → head on PostgreSQL 16.

## 4. After deployment

- Release report: application healthy, version as expected, Telegram status `configured`, `already_correct`, `skipped_polling` or `skipped_disabled`. With the current default (`TELEGRAM_WEBHOOK_MODE=False`) expect `skipped_polling`.
- If the Telegram step failed, the release is still live; run the recovery command from the Telegram operations guide.
- Smoke: sign in as a synthetic student and teacher, open `/dashboard`, `/uzbek`, `/tma`, a classroom Telegram tab (**Check connection**), `/panel/resources` as superadmin, print a paper from a test's results page.
- Manual acceptance by the owner: native Telegram on Android and iOS (Mini App, BackButton, theme, safe areas, membership sync with the bot as administrator), real camera OMR scans, live payment providers.

## 5. Rollback

Run **Deploy** with the previous tag from `/opt/lms/.last_good_tag` (for v5.2.0: `sha-ccfc82c`). The new migrations are additive, so the previous image runs against the migrated schema; restore the pre-deploy backup only if data must be reverted (`docs/BACKUP.md`). The Telegram step is skipped for images that predate it.

## 6. Optional after release

- Orphan media: dry run first (`NEXT_9_2_FILE_CLEANUP_GUIDE.md`); deletion only with owner authorization.
- Webhook mode: only if the owner switches `TELEGRAM_WEBHOOK_MODE=True` (and sets `TELEGRAM_WEBHOOK_SECRET`); the next deploy, or the recovery command, configures it.
