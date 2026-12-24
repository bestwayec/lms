# E2E Release Checklist — GRANDEC LMS (`grandec.uz`)

> **Branch:** `fix/grandec-full-release` (stacked on `fee498a` / `v5.17.0` + Phases 1–4)
> **Rule:** NO fake `DONE` marks — every unchecked item must be verified on live staging/prod or GitHub Actions CI before release.

## 1. Admin Test Lifecycle & 5-Subject Rasch Engine
- [ ] Admin creates and publishes a test in each subject (`Ona tili`, `Ingliz tili`, `Kimyo`, `Biologiya`, `Huquq`) with `question_count > 0` and complete answer keys.
- [ ] Guard check: publishing a test with `0` questions or missing answer keys is blocked by `TestAccessService.can_publish()`.
- [ ] Admin/Teacher opening a `draft`/`review`/`archived` test sees the preview banner (`TestAccessService.can_view()` returns uppercase `DRAFT`/`REVIEW`/`ARCHIVED` codes).
- [ ] Student opening a `draft`/`archived` test does NOT see it in `/tests` and cannot start it.
- [ ] Student completes a mock test on Desktop (`1366x768`) and Telegram Mini App (`390px`).
- [ ] Below `RASCH_CALIBRATION_THRESHOLD=25` completed attempts, result payload shows `"Dastlabki hisob"`; at/above `N >= 25`, 1PL Rasch calibration runs.
- [ ] AI Exam Result Analysis returns 2 strengths, 2–3 weak topics, level explanation, and a 3-day study plan with zero PII sent to OpenRouter.

## 2. Dynamic AI Essay Rubric Grading (OpenRouter)
- [ ] Admin creates/edits a rubric via `/api/v1/panel/essay-rubrics/` (verified `401/403` for students, `200` for admin).
- [ ] Student submits an essay -> OpenRouter model (configured in DB `AIConfig`, overriding `.env` / `ESSAY_DYNAMIC_AI_MODEL`) grades via rubric JSON.
- [ ] On simulated OpenRouter timeout/error, `grade_essay_with_rubric_safe()` returns `status="grading_failed_retryable"` and `total_score=None` (NEVER `0.0`).
- [ ] Teacher edits/approves AI-graded essay in `/teacher/essays`.
- [ ] `AICallLog` contains zero student PII (`name`, `username`, `email`, `phone`, `telegram_id`).

## 3. Billing, Manual UZS Receipts & Security
- [ ] `/panel/subscriptions` cleanly redirects to canonical `/panel/billing`.
- [ ] Expired subscriptions hide `Bekor qilish` and show `Uzaytirish / Qayta faollashtirish`.
- [ ] `apps/payments/stars.py` remains permanently fail-closed (no active Telegram Stars/crypto checkout).
- [ ] UZS manual receipt upload -> Telegram admin approval -> Voucher redemption verified end-to-end.
- [ ] Private-media routes (`files/payment-receipts/`, `files/subscription-receipts/`) enforce strict RBAC and Nginx `X-Accel-Redirect`.

## 4. Database Hygiene & Deployment Safety
- [ ] Run `pg_dump` backup on `bestway-vps` BEFORE running any maintenance command or migration.
- [ ] Run `python manage.py cleanup_test_artifacts --dry-run` and inspect output (verified read-only).
- [ ] Only after confirming backup, run `python manage.py cleanup_test_artifacts --apply --confirm-backup` if archiving test junk.
- [ ] Verify `FooterCredit` (`https://www.instagram.com/rozievkomiljon/`) and `@uz_essaygrader_bot` links work in production UI.
- [ ] Verify HTTP 200 OK on `https://grandec.uz/` and `/api/health/`.

## 5. GitHub Actions CI & Security Gate
- [ ] `Lint (Backend & Frontend)` — PASS
- [ ] `Test (Pytest & Django)` — verify on GitHub Actions PR
- [ ] `Test (PostgreSQL)` — verify on GitHub Actions PR
- [ ] `Security` (`gitleaks`, `pip-audit`, `bandit`) — verify on GitHub Actions PR
- [ ] `Build` & `Nginx Private-Media Verification` — verify on GitHub Actions PR
