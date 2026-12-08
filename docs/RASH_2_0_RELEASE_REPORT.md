# GRANDEC RASH 2.0 — Phase 5 Full Production Audit & Release Gate Report

- **Repository:** `bestwayec/lms`
- **Source Branch:** `feat/rash-2-0-production-excellence` -> **Target Branch:** `main` (PR-ready; no auto-merge performed)
- **Verified Base HEAD Audited:** `e3485c07de0c6dcf9f2bb9c13f6ecddf28e0302a`
- **Audit Date:** `2026-12-08`
- **Audit Environment:** Ubuntu 24.04 Linux, Python 3.12 (`.venv`), Node 22, Chromium Playwright (`v1254`), `DejaVuSans.ttf`, Tesseract OCR (`eng`, `rus`, `uzb`, `uzb_cyrl`), Poppler (`pdftoppm`/`pdfinfo`)
- **Release Gate Decision:** **PASSED — READY FOR OWNER PR REVIEW & STAGING/VPS ROLLOUT**
- **DB Migrations Added in Phase 5:** **0** (`makemigrations --check --dry-run` -> `No changes detected`)
- **`_stitch_ref/` Cleanup Status:** Removed cleanly via `git rm -rf _stitch_ref/`; `0` runtime/source references remaining across `apps/`, `frontend/src/`, `config/`.

---

## 1. Executive Release Summary

RASH 2.0 Production Excellence (Phases 1, 2A–2C, 3A–3B, 4A–4K, and Phase 5 Release Gate) delivers:
- **Universal Rasch Psychometrics 2.0 & Honest 5-State Scoring:** 1PL & Partial Credit Model (`rasch_1pl`, `rasch_pcm_1pl`) core with finite extreme-score handling, PROX/JMLE convergence, `SE`/`Infit`/`Outfit` diagnostics, frozen immutable `APPROVED` calibration snapshots, mandatory `impact_digest` preview (`409` on missing/stale preview), and explicit 5-state classification (`RAW`, `EXPERIMENTAL_DYNAMIC_WEIGHTED`, `UNCALIBRATED_RASCH`, `CALIBRATED_GRANDEC_MOCK`, `OFFICIAL_EQUIVALENT`) with `official_national_equivalence=False` and `RASH_MOCK_CERTIFICATES_ENABLED=False` by default.
- **Strict All-5-Subject Architecture & English Non-Rasch Isolation:** Uzbek, Chemistry, Biology, and Law support subject-aware normalizers (`H₂SO₄`, `Fe³⁺`, `2,5 -> 2.5`, legal citations, Uzbek apostrophes) and RASH governance without forcing Uzbek essays onto non-Uzbek subjects. English (`ielts`, `ielts_academic`, `ielts_general`, `multilevel`, `cefr`, `is_english=true`) is strictly isolated from Rasch scoring, calibration, RASH Builder, `/panel/rash`, Telegram Rasch cards, Gradebook/Analytics, CSV/XLSX/PDF exports, and TMA result cards.
- **Universal Import 3.0, Smart Builder 3.0 & CBT 5.0 Exam Reliability:** Deterministic `<100ms` Fast Paster, OMML DOCX / 2-column PDF / Tesseract OCR / Vision converter with mandatory `review_confirmed` handoff, 3-step RASH Builder, server-authoritative timer/deadline enforcement (`408 ATTEMPT_EXPIRED` / `DEADLINE_EXCEEDED`), 25s heartbeat, explicit ACK offline batch sync, Web ↔ TMA `409 SESSION_TAKEN_OVER` continuation, and zero-duplicate atomic finalization.
- **Superadmin Full Control 6.0 & Multi-Tenant RBAC:** Explicit allowlist CRUD + eligible permanent delete across all business resource groups with signed `review_token` (`max_age=900s`), `default`/`detach`/`reassign`/superuser-only `cascade` dependency modes, atomic bulk-delete rollback, `IN_PROGRESS` active-exam blocking, and non-negotiable protection for last active superadmin, financial tables, immutable audit logs, auth secrets, and shared active files.
- **Teacher Analytics 3.0, Safe Exports & Telegram 6.0 / TMA 2.0:** Bounded-query Student × Question matrix across all 5 subjects, cross-subject Mistake Notebook & Leitner revision, Unicode PDF/XLSX/CSV formula-injection-safe exports, HMAC-SHA256 + single-use replay-protected TMA auth, default Telegram group privacy guard (`403 group_privacy_blocked`), and 1:1 idempotent outbox reminders.

---

## 2. Phase 5 Deep Code & Runtime Audit Checklist (6 Verified Defects Found & Fixed)

Every invariant was verified directly against live source code, full pytest execution across all 202 test files, and real Chromium Playwright execution — not prior progress logs. Six genuine defects were caught and fixed cleanly with zero DB migrations:

| # | Audit Pillar | File(s) Fixed | Verified Defect Discovered | Resolution & Verification |
| --- | --- | --- | --- | --- |
| 1 | **Export Safety (Formula Injection)** | `apps/webapi/views_classroom.py`, `tests/test_spreadsheet_injection.py` | Local `_csv_safe()` only checked `text[0] in ("=", "+", "-", "@", "\t", "\r")`, failing to neutralize leading-whitespace payloads (e.g. `"  =HYPERLINK(...)"`, `"\u00a0+1+1"`) and leading `\n`. | Delegated `_csv_safe` to canonical `apps.core.spreadsheet.safe_cell()`; added `test_classroom_csv_neutralises_leading_whitespace_formulas` regression test (PASS). |
| 2 | **Strict English Non-Rasch Isolation** | `frontend/src/lib/resultPresentation.ts`, `frontend/tests/phase4a-result-presentation.test.ts` | `ENGLISH_EXAM_TYPES` omitted actual backend `Test.ExamType` values `ielts_academic` and `ielts_general` (plus `cefr`/`multilevel`/`english_*`), risking Rasch UI display on legacy payloads lacking `is_english: true`. | Aligned `ENGLISH_EXAM_TYPES` and `detectEnglishResult()` with backend `is_english_assessment()`; added regression unit tests for historical `subject="uzbek"` + `ielts_academic`/`ielts_general`/`cefr`/`multilevel` (PASS). |
| 3 | **Honest 5-State Scoring & Non-Official Guard** | `frontend/src/lib/resultPresentation.ts`, `frontend/tests/phase4a-result-presentation.test.ts` | `normalizeScoringState()` returned `OFFICIAL_EQUIVALENT` even when `official_national_equivalence` was `false`/omitted, and `resolveScoringPresentation()` used a `?? true` fallback for `isOfficialEquivalent`. | Enforced explicit `hasExplicitOfficialEquivalence(input)` (`=== true` required; otherwise downgraded to `CALIBRATED_GRANDEC_MOCK` and `isOfficialEquivalent=false`), matching backend `resolve_scoring_state()`; added regression unit tests (PASS). |
| 4 | **TMA 2.0 Deep-Link Routing** | `frontend/src/pages/Tma.tsx` | Initial `tab` state checked `destination === 'results' || destination === 'profile'` inside the `'tests'` branch before reaching the `'results'`/`'profile'` branch, swallowing `/tma?tab=results` and `/tma?tab=profile` deep links into `'tests'`. | Removed shadowed conditions from the `'tests'` branch so `?tab=results` and `?tab=profile` open their intended tabs directly. |
| 5 | **Grading SQL Query Ceiling & Notification Idempotency** | `apps/notifications/services/telegram_service.py` | Full-repo pytest exposed `test_hardening_pass.py::GradingTests::test_single_multiple_text_correct` failing at `59 > 56` SQL queries due to `TelegramService._claim_log_entry()` emitting a nested `SAVEPOINT`, pre-`SELECT`, and `RELEASE SAVEPOINT` (+3 queries) on every first-send notification inside `SubmitAttemptService.execute()`. | Replaced the happy-path pre-SELECT + nested savepoint with a single atomic `INSERT INTO ... ON CONFLICT DO NOTHING RETURNING id` (PostgreSQL & SQLite compatible, zero savepoint overhead, full retry/dedup safety on conflict path). Restored `<= 56` queries (`51/51` PASS across `test_hardening_pass.py` + Phase 2C reliability + combined Phase 3B/Stage 5 Telegram). |
| 6 | **Playwright Runtime Console Error (`navigator.vibrate`)** | `frontend/src/lib/haptics.ts` | Live Chromium Playwright QA caught 2 console `error` messages on passing Result Detail pages (`Blocked call to navigator.vibrate because user hasn't tapped on the frame`). | Added `canVibrate()` checking `navigator.userActivation?.hasBeenActive !== false` before invoking `navigator.vibrate()`. Re-run confirmed `0` console errors across all 52 Playwright checks. |

### Verified Audit Invariants (Confirmed Clean)
- **English Isolation:** Verified across `exam_profiles.py`, `rash_architecture.py`, `rasch_engine.py`, `rash_calibration.py`, `rash_results.py`, `exam_analytics.py`, `results/serializers.py`, `notifications/rash_cards.py`, `telegram_service.py`, `resultPresentation.ts`, `analyticsPresentation.ts`, `cbtReliability.ts`, `RashBuilderPage.tsx`, `PanelRashAdmin.tsx`, `TeacherGradebook.tsx`, and TMA `ResultsTab`/`RashResult`.
- **Rasch Math & Calibration Governance:** Verified finite `logistic`, `estimate_1pl_ability`, `estimate_1pl_jmle`, `estimate_pcm_ability`, `person_fit_and_se`, `pcm_person_fit_and_se`, `RashCalibration.save()` snapshot immutability, `detect_partial_credit_items()`, `build_eligible_cohort()`, and mandatory `409 impact_preview_required` / `stale_impact_preview` in `panel_rash_recalculate_view`.
- **Superadmin 6.0, RBAC & Secret Scan:** Verified `is_platform_admin` / `is_superuser` / `select_for_update()` / `check_password()`, signed `review_token` (`max_age=900s`), `FINANCIAL`/`AUDIT`/`last_superadmin`/`active_attempts` blocks, shared active file protection in `media_cleanup.py`, zero unreleased answer-key leaks in Studio Preview & TMA, and `git diff origin/main...HEAD` secret scan (`NO_SENSITIVE_FILENAMES`, `NO_HARDCODED_SECRETS`).
- **Telegram Security & Privacy:** Verified `group_public_privacy_allows_individual_data()` default `False` (`403 group_privacy_blocked`), k-anonymity (`completed >= 3`), HMAC-SHA256 `initData` + atomic single-use replay rejection (`cache.add`), private-only 1:1 homework reminders (`send_homework_pending_reminders`), and Unicode PDF `DejaVuSans.ttf` rendering on Linux.

---

## 3. Exact Observed Verification Matrix

### A. Django, Migrations & Python Lint (Post-Cleanup)
| Check | Command | Observed Result |
| --- | --- | --- |
| Django system check | `.venv/bin/python manage.py check` | `System check identified no issues (0 silenced).` |
| Migration drift check | `.venv/bin/python manage.py makemigrations --check --dry-run` | `No changes detected` |
| Python lint | `.venv/bin/ruff check .` | `All checks passed!` |
| `_stitch_ref/` reference scan | `rg -n "_stitch_ref" apps/ frontend/src/ config/` | `0` matches |

### B. Full Backend Pytest Execution (ALL 202 Test Files — 0 Failed, 0 Deselected)
| Batch | Scope | Files | Passed | Failed | Skipped (PG-only) | Deselected | Subtests |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Batch 1A** | `test_rash_2_0_phase1_{core,subjects,calibration}.py`, `test_rash_2_0_phase2_{import,builder}.py`, `test_spreadsheet_injection.py` (incl. real Tesseract OCR & leading-whitespace CSV injection) | 6 | 69 | 0 | 0 | 0 | 0 |
| **Batch 1B + Combined Re-verify** | `test_rash_2_0_phase2_reliability.py`, `test_rash_2_0_phase3_superadmin.py`, `test_rash_2_0_superadmin.py`, `test_rash_2_0_phase3_analytics_telegram.py` (incl. full Linux `DejaVuSans.ttf` Unicode PDF export), `test_rash_2_0_phase4d_assignment_tma.py`, `test_stage5_telegram_group_and_exam_platform.py` (+ combined `test_hardening_pass.py` + reliability + Phase 3B + Stage 5 = `51 passed, 0 failed`) | 6 | 67 | 0 | 0 | 0 | 0 |
| **Batch 2** | Core & legacy regression suites (`exam_analytics`, `resource_center`, `superadmin_account_lifecycle`, `teacher_studio`, `attempt_administration`, `learning_path`, `stage4_unified_homework`, `stage4_test_builder_3`, `spa_contract`, `audit_fixes`, `tma_tests_access_policy_7`) | 11 | 147 | 0 | 0 | 0 | 20 |
| **Batch 3** | Remaining repository suites (`test_admin_panel.py` .. `test_essay_assignment_completion.py`) | 45 | 580 | 0 | 2 | 0 | 204 |
| **Batch 4** | Remaining repository suites (`test_essay_async_grading.py` .. `test_next8_phase12_teacher_workspace.py`, incl. fixed `test_hardening_pass.py`) | 45 | 638 | 0 | 5 | 0 | 18 |
| **Batch 5** | Remaining repository suites (`test_next8_phase13_14_tg_ai.py` .. `test_seo_sitemap.py`) | 45 | 404 | 0 | 1 | 0 | 31 |
| **Batch 6** | Remaining repository suites (`test_session_status_plan.py` .. `test_zero_scores_and_enterprise.py`) | 44 | 568 | 0 | 7 | 0 | 10 |
| **TOTAL (All Repo Suites)** | **100% of `tests/test_*.py`** | **202** | **2,473** | **0** | **15** | **0** | **283** |

*(All 15 skipped tests are explicitly guarded PostgreSQL row-lock/advisory-lock concurrency tests that require `config.settings.postgres_test`.)*

### C. Frontend Verification (Post-Cleanup)
| Check | Command | Observed Result |
| --- | --- | --- |
| Unit tests | `npm --prefix frontend test` (`node --test tests/*.test.ts`) | **91 passed, 0 failed** across 23 suites |
| Static lint | `npm --prefix frontend run lint` (`oxlint src`) | **0 warnings, 0 errors** across 246 files |
| Typecheck & production bundle | `npm --prefix frontend run build` (`tsc -b && vite build`) | **0 errors**, 3,182 modules transformed, built in `4.35s` with clean lazy route chunks |

### D. Playwright Full-Stack E2E & Visual QA (Live Django API + Built `frontend/dist`)
- **Total Checks:** **52 passed, 0 failed**
- **Global Hard Assertions Across Every Route & Viewport:** `0` uncaught `pageerror`, `0` `console.error`, `0` HTTP `500` responses, `0px` horizontal overflow (`scrollWidth <= innerWidth + 1`).
- **Covered Surfaces & Viewports:**
  - **Public Landing (`/`)** at `1440x900` & `390x844`: Dark/Light toggle (`light -> dark`), `UZ`/`RU`/`EN` switch, `0` raw i18n keys.
  - **Student Workspace** at `1440x900` & `390x844`: Auth -> Dashboard -> 5-Subject Catalog (`all`, `uzbek`, `chemistry`, `biology`, `law`, `english`) -> RASH Result Detail (honest non-official card) -> English IELTS Result Detail (`7.5` / `C1`, zero Rasch leak) -> Mistake Notebook & Leitner Revision (`/learning?subject=all`).
  - **Universal CBT 5.0 Exam Player (`/take/<id>`)** at `1440x900` & `390x844`: Split passage + mobile controls, live answer selection with verified `save-answer` HTTP `200` ACK, and submit confirmation modal.
  - **Teacher Workspace** at `1440x900` & `390x844`: `TeacherStudio` tab count parity (`Barchasi (7) = E'lon qilingan (5) + Qoralama (1) + Arxivlangan (1)`), non-truncated search (`420px`), archived test `Tiklash` button, `EssayTeacherQueue` honest ungraded card (no `0/20`, real title), `RashBuilderPage` 3-step stepper + English exclusion + Step 2 Fast Paster, `Groups`, and `TeacherGradebook` (`0px` overflow at `390x844`).
  - **Superadmin `/panel`** at `1366x768` & `390x844`: `PanelDashboard`, `PanelUsers`, `PanelResources`, `PanelTests`, `PanelRashAdmin`, plus both destructive modals (`Seanslarni bekor qilish` and `Doimiy o‘chirishni tekshirish`) verified at `1366x768` (`minInputHeight=44px`, `submitDisabled=true`, `submitBottom=656/703 <= 768`) and `390x844` (`minInputHeight=44px`, `submitDisabled=true`, `submitBottom=738/769 <= 844`).
  - **Telegram Mini App (`/tma`)** at `390x844`: Real HMAC-SHA256 `initData` authentication, Home + Assigned section, `TestsTab` 5-subject filter, and `ResultsTab` separation with `0px` overflow.

---

## 4. Honest Production Acceptance Notes & Contabo VPS (`grandec.uz`) Deployment Checklist

### Honest Scope Boundaries (Not Exercised in Offline VM)
1. **Official UZBMB National Certificate Equivalence (`W2-07` / `W4-07`):** Intentionally remains `official_national_equivalence=False` and `RASH_MOCK_CERTIFICATES_ENABLED=False` pending real non-synthetic representative calibration cohorts and explicit owner/regulator sign-off.
2. **PostgreSQL Row-Lock Concurrency & Live Native Telegram Client:** 15 PostgreSQL-only concurrency tests were skipped on SQLite (verify on staging PostgreSQL with `config.settings.postgres_test`); Telegram Bot API webhook/delivery and TMA flows were verified via mocked HTTP + local Chromium WebApp injection and require a live native iOS/Android Telegram client smoke check on `grandec.uz` after deploy.
3. **Hosted Vision OCR Provider:** `OpenRouterVisionProvider` contracts and `auto`-mode fallback to local Tesseract were verified via mocked HTTP + real Tesseract; live external OpenRouter API credentials must be verified in production `.env`.

### Contabo VPS (`grandec.uz`) Rollout Checklist (After Owner PR Approval & Merge)
1. **Backup First:** Take a verified `pg_dump` snapshot of PostgreSQL and back up `MEDIA_ROOT` before pulling.
2. **Pull & Dependencies:** Pull merged `main`, install Python requirements into `.venv` (`pip install -r requirements/production.txt`), verify `DejaVuSans.ttf`, `tesseract-ocr` (`eng`, `rus`, `uzb`, `uzb_cyrl`), and `poppler-utils` are installed on the VPS.
3. **Database Migrations:** Run `python manage.py showmigrations` and `python manage.py migrate --noinput` (applies RASH 2.0 migrations `tests.0041`–`0043`, `results.0013`, `weekly_reports.0004`; verify `makemigrations --check --dry-run` reports `No changes detected`).
4. **Frontend Build & Static Assets:** Build `cd frontend && npm ci && npm run build`, sync `frontend/dist/` to the Nginx SPA root (`spa/`), and run `python manage.py collectstatic --noinput`.
5. **Service Reload:** Restart Daphne/Gunicorn, Celery worker + Celery beat, and reload Nginx (`nginx -t && systemctl reload nginx`).
6. **Live Smoke Tests (`grandec.uz`):**
   - Verify `/healthz/` returns `200`, Landing loads cleanly in Dark/Light & `UZ`/`RU`/`EN`, and `/assets/*` serve with HTTP `200`.
   - Confirm Telegram webhook registration (`drop_pending_updates=False`), test `/start` and `/tma` inside native Telegram iOS/Android, verify English IELTS/CEFR results show zero Rasch labels, and confirm public Telegram group summary dispatch blocks individual student scores (`403 group_privacy_blocked`).
   - Confirm `RASH_MOCK_CERTIFICATES_ENABLED=False` and `official_national_equivalence=False` remain set unless explicitly authorized by the platform owner.
