# RASH Complete 1.0 Deployment Guide

This guide covers safe staging validation, additive migrations, Nginx private-media hardening, content import, calibration approval, mock certificate rollout, and Telegram verification for `feat/rash-complete-1-0` (PR #159).

---

## 1. Database Migrations (Additive Only)

RASH Complete 1.0 adds two additive-only migrations (zero destructive schema or data operations):
- `apps/tests/migrations/0040_rash_complete_release_schema.py` (adds `source_origin`, `scoring_policy`, rubric approval metadata to `RashExamPackage`; private `evidence_file` and `exceptional_decision` to `RashExternalEssayScore`; bookmark/resolved/note fields to `ReviewCard`; creates `RashImportRecord`)
- `apps/essays/migrations/0026_essay_multi_reviewer_annotations.py` (adds `criterion_feedback`, `annotations`, `exceptional_decision`, `exceptional_reason` to `TeacherReview`; creates `EssayReviewerAssessment`)

Always test forward migrations on a staging snapshot before production:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py showmigrations tests essays results notifications
python manage.py migrate --noinput
```

No new mandatory environment variables are required to boot the application. `RASH_MOCK_CERTIFICATES_ENABLED` defaults to `False`.

---

## 2. Nginx Private-Media Hardening (Required Before Enabling Certificates or Essay Evidence)

Both `certificates/private/` and `essays/private/` are registered in `apps/core/private_files.py` (`PRIVATE_MEDIA_PREFIXES`) and blocked from direct public `/media/` serving across all four Nginx deployment templates:
- `nginx.conf`
- `deploy/nginx/nginx.conf`
- `deploy/nginx/nginx-http.conf`
- `deploy/nginx/nginx-ssl.conf`

Verify every Nginx template locally or in CI before reload:

```bash
for cfg in nginx.conf deploy/nginx/nginx.conf deploy/nginx/nginx-http.conf deploy/nginx/nginx-ssl.conf; do
  bash deploy/scripts/verify_private_media_nginx.sh "$cfg"
done
```

Confirm in staging that direct requests to `/media/certificates/private/...` and `/media/essays/private/evidence/...` return `404`, while authenticated API downloads return `200` via internal `X-Accel-Redirect` with `Cache-Control: private, no-store`.

---

## 3. Authorized Content Import & Publication

Use either the web UI (`/teacher/rash-builder` → **Universal Import**) or the private CLI importer for owner-supplied Premium packages. See [`docs/RASH_IMPORT_GUIDE.md`](RASH_IMPORT_GUIDE.md) for the complete `rash-manifest-1.0` schema and workflow:

```bash
python manage.py import_rash_practice /private/manifest.json /private/source.pdf --full-draft
python manage.py import_rash_practice /private/manifest.json /private/source.pdf --full-draft --apply --course COURSE_ID --owner USER_ID
python manage.py publish_rash_practice LIBRARY_ID --manifest-sha256 SHA256 --actor ADMIN_ID --reason "Editorial and rights review reference"
```

Safe legacy Uzbek exam conversion (preserves original test and historical attempts):

```bash
python manage.py convert_legacy_uzbek_to_rash TEST_ID --mode practice
python manage.py convert_legacy_uzbek_to_rash TEST_ID --mode practice --apply
```

---

## 4. Calibration & Authorized Recalculation

Calibration can be managed through the **Admin RASH Control Center** (`/panel/rash` → **Calibration**) or via CLI:

```bash
python manage.py export_rash_calibration_responses PRACTICE_PACKAGE_ID /private/cohort.json --key-file /private/cohort.key
python manage.py import_rash_calibration FULL_PACKAGE_ID /private/calibration.json
python manage.py import_rash_calibration FULL_PACKAGE_ID /private/calibration.json --apply
python manage.py import_rash_calibration FULL_PACKAGE_ID /private/calibration.json --apply --approve --actor ADMIN_ID --reason "Approval evidence reference"
```

Before applying a new calibration to existing results, run **Impact Preview** (`GET /api/v1/panel/rash/calibrations/<id>/impact/`) and **Dry-Run Recalculation** (`POST /api/v1/panel/rash/packages/<id>/recalculate/` with `dry_run: true`) in `/panel/rash`. Synthetic calibration profiles (`synthetic=True`) must never be approved in production.

---

## 5. GRANDEC Mock Certificates

- Keep `RASH_MOCK_CERTIFICATES_ENABLED=false` until content rights, real-cohort calibration, official rubric policy, and Nginx private-media checks are signed off.
- Once enabled, review one generated GRANDEC mock certificate PDF via the authenticated download endpoint and verify its public QR page (`/verify/<number>`).
- Revoke any compromised certificate with an immutable audit record via `/panel/rash` → **Mock Certificates** or:

```bash
python manage.py revoke_rash_certificate CERT_NUMBER --actor ADMIN_ID --reason "Documented revocation reference"
```

---

## 6. Telegram Bot & Mini App

- Retain existing Telegram webhook, verified account linking, and outbox worker configuration.
- Teachers can queue configurable aggregate classroom summaries (with optional top missed topics and pending review counts; never exposing individual student scores) from `/teacher/rash` or via:

```bash
python manage.py queue_rash_group_summary ASSIGNMENT_ID --teacher TEACHER_ID
```

- Automated tests never send live Telegram API calls; verify one live private card, one aggregate group card, and one Mini App session in staging before production rollout.
