# GRANDEC RASH 1.1 — Production Deployment & Rollback Guide

**Migration Impact:** **Zero database schema migrations** (`python3 manage.py makemigrations --check --dry-run` → `No changes detected`). Safe for zero-downtime rolling deployment.

---

## 1. Pre-Deployment Checklist

1. **Confirm Environment Flags:**
   - `RASH_MOCK_CERTIFICATES_ENABLED=False` (default safe setting until owner approves official rubric & real cohort calibration).
   - Ensure `DejaVuSans.ttf` / `DejaVuSans-Bold.ttf` (`fonts-dejavu-core`) are installed on the application host for Unicode Uzbek/Cyrillic PDF exports (`exam_analytics.py` and `certificates.py`).
   - Optional OCR backend for scanned PDFs in Universal Import 2.1: configure `ai_converter` OCR provider credentials if scanned-PDF extraction is desired; when unavailable, Universal Import cleanly reports `ocr_status: "ocr_unavailable"` with guidance instead of crashing.
2. **Verify Nginx Private Media Config:**
   - Run `bash deploy/scripts/verify_private_media_nginx.sh` in staging/production CI before reload to verify `/media/essays/private/...` and `/media/certificates/private/...` return HTTP 404 directly and proxy endpoints preserve `Cache-Control: private, no-store`.
3. **Verify Static Checks & Builds:**
   - Backend: `python3 manage.py check --deploy` and `python3 manage.py makemigrations --check --dry-run`.
   - Frontend: `npm --prefix frontend run build` and deploy fresh `frontend/dist/` assets.

---

## 2. Deployment Steps

1. Pull release commit onto application servers and install dependencies (no new Python or npm packages required).
2. Run `python3 manage.py collectstatic --noinput`.
3. Restart Gunicorn / ASGI web workers and Celery workers (required for updated `rash_results.py`, `rash_cards.py`, and `certificates.py`).
4. Verify health endpoints:
   - `GET /api/v1/panel/rash/readiness/` (Admin)
   - `GET /api/v1/panel/rash/telegram-outbox/` (Admin)
   - `GET /api/v1/tests/rash/teacher-workspace/` (Teacher)
   - `GET /api/v1/subjects/uzbek/center/` (Student)

---

## 3. Historical Data Backfill Note (`F-15`)

- Any pre-existing Full RASH Mock attempts whose essays were already reviewed before RASH 1.1 may still have `TestAttempt.status = "pending_grading"` and `Result.grading_status = "pending_grading"`.
- Calling `update_rash_result(attempt.pk)` (or running a one-time management dry-run/sync over finalized RASH attempts) idempotently transitions those attempts to `COMPLETED` / `"graded"` without creating duplicate `RashResultRevision` rows, immediately unlocking Mistake Notebook 2.0 and Analytics completion percentages for those students.

---

## 4. Safe Rollback Procedure

Because RASH 1.1 introduces **0 schema migrations** and preserves backwards-compatible API shapes:
1. Re-deploy previous release commit (`d90b2fa` or prior production tag) and previous `frontend/dist/` build.
2. Restart web and Celery workers.
3. No database downgrade or data loss occurs.
