# GRANDEC RASH 2.0 — Engineering Progress Log

- **Branch**: `feat/rash-2-0-production-excellence`
- **Baseline**: `v5.6.0` (`0c89baf2d06e337594d31a78575edf5e663379d3`)
- **Last Updated**: 2026-12-06

## Workstream Checkpoints

| Workstream | Status | Verification Summary |
| --- | --- | --- |
| **A. Universal Rasch Core, Subject Architecture & Calibration Governance 2.0** | `PARTIAL` | Existing 1PL and JMLE reference tests passed. The additional PCM reference and calibration cutover tests passed. Production scoring code supports explicitly configured and calibrated PCM across four subjects. Genuine authorized cohorts and official equivalents remain open. |
| **B. Superadmin Full Control 6.0 & Derived-State Reconciliation** | `VERIFIED (BACKEND)` | **Phase 3A (`723fab4`, `584298f`) complete & verified**: full allowlisted CRUD + eligible permanent delete across users & business resources, mandatory impact preview + signed `review_token`, `reassign`/`detach`/`cascade` dependency modes, atomic bulk-delete rollback, idempotent `reconcile_academic_change`, and hard safeguards for last superadmin, financials, immutable audits, auth secrets, and active exams (`86 passed, 0 failed`). |
| **C. Universal Import 3.0 & Smart Builder 3.0** | `VERIFIED (BACKEND)` | **Phase 2A (Universal Import 3.0 & Intelligent Converter, `a2a1f0f`) + Phase 2B (Teacher Fast Paster Engine & Smart Builder 3.0, `994d0d5`) complete and verified**: `<100ms` deterministic Word/Telegram fast paster reusing Phase 2A canonical key/parser helpers, Chemistry auto-formatter, EXIF-stripped direct clipboard image upload, atomic shared passage range linker, all-5-subject templates & topics, reorder/duplicate/bulk-edit/undo-redo, Validation Inspector 1-click jump targets, zero-leak Live Student Preview, versioned publication, and seamless Converter review draft -> Studio handoff (`67 passed, 0 failed` Phase 2B exit gate). Phase 4 UI polish next. |
| **D. Exam Reliability 5.0 & Universal CBT 5.0** | `VERIFIED (BACKEND)` | **Phase 2C (Exam Reliability 5.0, `dede6e2`) complete — Phase 2 (2A + 2B + 2C) COMPLETE**: Server-authoritative timer expiry & scheduled deadline enforcement (`ATTEMPT_EXPIRED` / `DEADLINE_EXCEEDED` / `ATTEMPT_CLOSED`), heartbeat endpoint (`POST /api/tests/attempts/<id>/heartbeat/`), explicit server-confirmed ACK payloads & idempotent offline batch sync (`save-answer`, `save-batch`, TMA `answer`), atomic row-locked finalization with zero duplicate Attempts/Results/Certificates/XP/Notifications (`dedup_key` enforced on Telegram & Email), multi-device takeover & Web↔Telegram continuation, all-5-subject `pending_grading -> completed` / teacher review / admin regrade / result deletion consistency, and read-only-by-default `backfill_inconsistent_results` management command (`105 passed, 0 failed` combined Phase 2C exit gate). Native device / Phase 4 UI polish remain scheduled for later phases. |
| **E. Teacher Analytics 3.0, All-Subject Centers & Telegram 6.0** | `VERIFIED (BACKEND)` | **Phase 3B (`a7f7a8c`) complete — Phase 3 (3A + 3B) COMPLETE**: All-5-subject Student × Question matrix & drill-down with honest Phase 1 `scoring_state`, strict English non-Rasch isolation, bounded SQL queries (zero N+1), cross-subject Mistake Notebook & Leitner revision (`check_subject_short_answer`), Unicode PDF/XLSX/CSV exports with leading-whitespace formula-injection sanitization and stale-report auto-rebuilds, plus Telegram 6.0 (group linking/permissions/join-leave sync, exam/homework/essay deep links, all-subject TMA HMAC-SHA256 + replay protection, distinct Rasch vs English cards, `UZ`/`RU`/`EN` localized group summaries, outbox diagnostics/retry safety, webhook+polling compatibility, and default group privacy guard). Combined exit gate: **`61 passed, 0 failed`**. Note: Telegram Bot API delivery was verified via mocked/integration tests rather than live native Telegram client acceptance; Phase 4 UI polish next. |
| **F. Independent Math, Security, Concurrency Benchmark & Premium Ops** | `PARTIAL` | Reference tests cover PCM extremes and the approved-calibration and policy cutover. The paired converter benchmark covers 468 rows. Larger PostgreSQL cohorts exposed deadlocks in shared question statistics, prompting ordered no-key locks. All four Premium draft fingerprints and structures were checked in a disposable copy. |
| **G. Full Acceptance, 11-Viewport Visual QA, 17 Docs & Draft PR** | `PARTIAL` | The requested documents and draft PR are in place. The subject surfaces completed 396 layout checks. SQLite fresh and v5.6.0 upgrade rehearsals preserved the synthetic historical IELTS result. Hardware, full media and all-family integrated acceptance remain open. |

## Codex takeover

- Recovered pushed checkpoint `69953253217c1c9f8d8a0c364ab158acbaf9bb38`, two commits ahead of `0c89baf2d06e337594d31a78575edf5e663379d3`. The original developer's unpushed workspace was unavailable. Draft [PR #161](https://github.com/bestwayec/lms/pull/161) now tracks this branch.
- Independent checkpoint runs passed 51 focused scoring, authorization, administration, conversion and versioning tests, and 36 additional scoring-audit, release and exam-finalization tests. These runs verify the covered behavior only. The full owner operation matrix and hardware acceptance remain open.
- Review drafts are private to the conversion owner. Saving checks the previous revision and extraction generation. The editor retains source coordinates and asks the teacher before using newly extracted content. Spreadsheet headers preserve printed question numbers, and absent options retain their letter positions for key matching.
- The handoff includes Studio publication of reviewed Chemistry, Biology and Law drafts. The owner confirmation is tied to the saved content. Existing tests with student activity require a new draft version. Per-student reports also distinguish saved gap and matching answers from unanswered fields.

## Final continuation

- Resumed draft PR #161 from `3677faf36bbd834f810033efcfa142f7452569aa`. The worktree was clean. Restored workspace access by dropping temporary browser and build copies after the volume filled. Preserved the screenshots, converter measurements and PostgreSQL benchmark evidence.
- The protected grading regression reproduced 58 statements. SQL capture showed a redundant `SAVEPOINT` and `RELEASE SAVEPOINT`. The query count returned to 56 after removing the nested savepoint while preserving the outer grading transaction and ordered row locks.
- PCM profiles now freeze their model at attempt start, validate calibrated step thresholds against administered items and retain earned categories. Synthetic scoring tests cover native multipart answers, missing responses and PCM review in Uzbek, Chemistry, Biology and Law. Authorized external threshold calibration and official releases remain separate.

- Hosted PostgreSQL and canonical coverage each caught an analytics compatibility regression involving a zero-valued partial count. Non-PCM drill-down responses retain the established keys. PCM attempts include the partial count.
- Converter review covers a bounded Schema 1.0 subset, stable numbered two-column PDFs, stems continued across pages, adjacent merges, cursor-based splits, and optional reviewed image uploads. The current extraction caps remain unchanged.
- The legacy exam runner now waits for autosaves already in progress and sends only changes still awaiting acknowledgement before submission.
- Added Studio saved draft history with optimistic revision checks. Isolated Chromium exercised JSON → review split and merge → Smart Builder draft → reload → restore. The browser captured three screenshots at 390 px.

- Verified the v5.6.0 PostgreSQL migration rehearsal, three HTTPS Telegram iframe scenarios, the mobile authoring and delayed-save journeys on Firefox and WebKit, and a service workload with up to 24 threads. The feature matrix tracks remaining implementation and release gates.

## V3 continuation

- Recovered remote checkpoint `4e8842b2b77a26cc0fbf617dfd4816225e73e467` with green CI and Security. Extended the owner Resource Center to create centers, branches, courses, modules and lessons. The focused Django lifecycle verifies creation, edits, permanent removal and audit history.

- Verified 200-page digital PDF jobs using the existing text, question and byte limits. The regression checks page checkpoints, review provenance and the last-page preview. Four simultaneous trials independently extracted every question and supplied key.

- Added source-page coordinates and private previews for directly embedded PDF diagrams. Single-question pages can suggest a match. A real 390 px Chromium journey confirmed manual attachment and preserved it through Studio handoff. Flattened-scan diagram isolation remains open.

- Real mobile Chromium verified the owner center lifecycle. Active conversion jobs require password-confirmed cancellation before permanent deletion. The backend test proved a stale worker cannot resurrect a cancelled job.

- Browser-tested two further teacher workflows through Django. An OCR retry can update one question without discarding other reviewed edits. A reordered Studio variant preserves question keys and shared passages, and leaves the source unchanged.

- Teacher Telegram assignment flows now support Uzbek, Russian and English through confirmation. A failed Homework write rolls back the group assignment. Retrying a successful assignment uses its existing Homework record.

- Teacher Studio review now includes objective points captured at grading, all questions and recent authorized attempts for the same student and test. Individual exports carry awarded points and share group scoping with the review. The v5.6.0 PostgreSQL upgrade preserved the synthetic historical IELTS result, answer identifiers and inherited Chemistry calibration. Historical attempts carry an empty objective-award snapshot.

- The isolated real HTTP route completed all five cohorts through Daphne with PostgreSQL, Redis and Celery. A maximum of 24 requests overlapped. All 910 learners received the expected result and all 6,370 requests succeeded. [Performance report](RASH_2_0_PERFORMANCE_REPORT.md)

- The Resource Center now uses the canonical attendance service to create registers for active classrooms. The owner can rename or reschedule a draft and permanently remove eligible empty registers after review. The Django test verifies teacher denial, the duplicate-slot guard, audit events, and preservation of finalized attendance. The 390 px browser passed creation, revision and deletion.

- Chemistry, Biology and Law completed real mobile browser workflows from document import through subject-profile selection, classroom assessment, student result, teacher mistakes and Smart Revision. The synthetic assessments remain practice with calibration pending. [Subject matrix](RASH_2_0_SUBJECT_MATRIX.md)

- IELTS Academic and Multilevel Listening now read the server allowance before fetching audio. Both 390 px real-Django browser journeys retried one interrupted download, played the authorized audio, and reloaded with zero server-confirmed plays and no unnecessary media request.

## Checkpoint A Scope
- Added [rasch_core.py](apps/tests/rasch_core.py) (`estimate_1pl_ability`, `estimate_1pl_jmle`, `estimate_pcm_ability`, `person_fit_and_se`, `compute_item_diagnostics`, 5-tier `SCORING_TIERS`).
- Added [rash_subjects.py](apps/tests/rash_subjects.py) covering Uzbek, Chemistry, Biology, and Law profiles, `requires_written_essay`, and domain-specific short-answer normalizers/evaluators.
- Hardened [rasch_engine.py](apps/tests/rasch_engine.py), [rash_architecture.py](apps/tests/rash_architecture.py), [services.py](apps/tests/services.py), and [views_teacher_inspector.py](apps/tests/views_teacher_inspector.py) to isolate English (`is_english_assessment`) from Rasch, score pre-attempt frozen difficulties, eliminate synthetic `>=30` official promotion, and stop writing IELTS/CEFR bands onto non-English attempts.
- Upgraded [rash_calibration.py](apps/tests/rash_calibration.py), [rash_results.py](apps/tests/rash_results.py), [views_rash_admin.py](apps/tests/views_rash_admin.py), [rash_builder.py](apps/tests/rash_builder.py), and [export_rash_calibration_responses.py](apps/tests/management/commands/export_rash_calibration_responses.py) for multi-subject calibrations, cohort exclusion stats (`build_eligible_cohort`), approve/reject/supersede governance, non-essay Rasch scaling (`requires_essay=False`), `theta`/`person_se` persistence, and `POST /api/v1/panel/rash/packages/register/`.
- Generalized [subject_center.py](apps/tests/subject_center.py) and [views_learning.py](apps/tests/views_learning.py) with `GET /api/v1/subjects/<subject>/center/` across `uzbek`, `chemistry`, `biology`, and `law`.
- Added schema migrations (`tests.0041` with `_backfill_rash_fields`, `results.0013`, `weekly_reports.0004`).

## Checkpoint B Scope
- Added [reconciliation.py](apps/tests/reconciliation.py) (`reconcile_academic_change`) idempotently reconciling `Question` difficulty counters, reversing `EducationalXPEvent` / `Profile` XP on voided attempts, resetting/resyncing `HomeworkSubmission`, revoking `Certificate` + setting `Result.certificate_withheld=True`, flagging `WeeklyGroupReport`/`WeeklyStudentReport` `is_stale=True`, and invalidating leaderboard/gamification caches.
- Wired reconciliation across [attempt_admin_service.py](apps/tests/attempt_admin_service.py), [record_removal.py](apps/tests/record_removal.py), [rash_results.py](apps/tests/rash_results.py), and [resource_center.py](apps/panel/resource_center.py), and exposed `POST /api/v1/panel/analytics/reconcile/` ([views_panel.py](apps/webapi/views_panel.py)).
- Hardened certificate governance ([certificates/services/rash.py](apps/certificates/services/rash.py), [certificates/views.py](apps/certificates/views.py), [views_rash_admin.py](apps/tests/views_rash_admin.py)) with `reinstate_rash_certificate` (`POST /api/v1/panel/rash/certificates/<number>/reinstate/`) and public verify guards against revoked/withheld/voided attempts.
- Surfaced `ManualAssessmentResult` in `MyResultsView` ([results/views.py](apps/results/views.py)) and `retained_records()`, expanded `reassign_teacher_resources()` across `EssayTopic`, `Homework`, `EssayAssignment`, and `ConversionJob`, and added `retire_or_replace_service_account` (`POST /api/v1/panel/users/<id>/retire-service-account/`, [admin_accounts.py](apps/accounts/services/admin_accounts.py)).
- Hardened [weekly_reports/services.py](apps/weekly_reports/services.py) against preview/voided attempts and added `rebuild_stale_reports()` (`POST /api/v1/school/weekly-reports/rebuild-stale/`).
- Expanded [resource_center.py](apps/panel/resource_center.py) with 10 business `ResourceSpec`s (`outbox_messages`, `rash_packages`, `rash_calibrations`, `rash_revisions`, `rash_imports`, `conversion_jobs`, `weekly_group_reports`, `weekly_student_reports`, `arena_rooms`, `attendance_sessions`), `bulk_action` (`POST /api/v1/panel/resources/<resource>/bulk-action/`), `detach_members` reauth, and `POST /api/v1/panel/media-cleanup/`.
- Upgraded Superadmin 6.0 frontend across [PanelUsers.tsx](frontend/src/pages/PanelUsers.tsx), [PanelResources.tsx](frontend/src/pages/PanelResources.tsx), [PanelRashAdmin.tsx](frontend/src/pages/PanelRashAdmin.tsx), [rash.ts](frontend/src/lib/rash.ts), [api.ts](frontend/src/lib/api.ts), and [translations.json](frontend/src/i18n/translations.json).

---

## Phase 1 of 5 Completion — Audit, Universal Rasch 2.0, All Subjects & Calibration Governance (`2026-12-06`)

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Code HEAD SHA:** `1c6e811d70de26713695b44b6cf3011d8cb4915c` (`1c6e811`)
- **`origin/main` Baseline:** `f7a1ee5`
- **Starting Branch HEAD:** `116e5b40d18fbe42222f8c78ab691eb6096e8717` (`_stitch_ref/` exports verified completely untouched)
- **Default Official Flags:** `official_national_equivalence=False`, `RASH_MOCK_CERTIFICATES_ENABLED=False`
- **DB Migrations Added:** None (`makemigrations --check --dry-run` verified clean)

### Completed Phase 1 Workstreams

1. **Workstream 1 — Phase 0 Fast Baseline Audit (`6d77588`)**
   - Reviewed existing RASH 1.1 / Complete / NEXT 10.0 / RASH 2.0 documentation and source modules across `apps/tests/`, `apps/results/`, `apps/certificates/`, and `apps/notifications/`.
   - Authored traceability matrix in [RASH_2_0_AUDIT_BASELINE.md](docs/RASH_2_0_AUDIT_BASELINE.md) (`W2-01`–`W4-07`).

2. **Workstream 2 — Universal Rasch Core 2.0 (`6c83e07`)**
   - Fixed 1PL JMLE convergence (`max_iter=80`, missing `None` observation mask, iteratively-trimmed exact-marginal non-extreme core submatrix with bounded PROX extreme-item fallback so sufficient-statistic marginals stay balanced and converge cleanly below `tol`), added `pcm_person_fit_and_se`, `transform_ability_to_scale`, and canonical 5-state scoring classification (`RAW`, `EXPERIMENTAL_DYNAMIC_WEIGHTED`, `UNCALIBRATED_RASCH`, `CALIBRATED_GRANDEC_MOCK`, `OFFICIAL_EQUIVALENT`) in [rasch_core.py](apps/tests/rasch_core.py).
   - Added configurable `scale_mean`, `scale_sd`, `scale_min`, `scale_max` validation and serialization in [rash_policy.py](apps/tests/rash_policy.py).
   - Wired `transform_ability_to_scale`, `SCORING_TIER_RAW` for managed RASH Practice packages, and `scoring_state` into [rash_results.py](apps/tests/rash_results.py), [results/serializers.py](apps/results/serializers.py), and [results/views.py](apps/results/views.py) (with `rash_revisions` prefetched).
   - Isolated legacy `RaschEngine` in [rasch_engine.py](apps/tests/rasch_engine.py) & `RecalculateRaschView` in [tests/views.py](apps/tests/views.py) against English assessments (`400`), managed RASH packages (`409`), voided attempts/results, and revision runs, removing misleading official-BMB docstrings while preserving all existing PR #158–#160 contracts.
   - Added independent clean-room Python 1PL/PCM reference verification suite in [test_rash_2_0_phase1_core.py](tests/test_rash_2_0_phase1_core.py).

3. **Workstream 3 — All-Subject Assessment Architecture & Strict English Exclusion (`8ad875f`, `1c6e811`)**
   - Fixed Chemistry formula `+`, ionic charge (`Fe 3+`, `SO4 2-`), and Uzbek apostrophe normalization, Biology decimal-comma ordering (`2,5` -> `2.5`) & genetics cross `×` normalization, added explicit `official_certificate_claimed=False` spec flags, and added `subject_certificate_subtitle()` & `subject_telegram_header()` in [rash_subjects.py](apps/tests/rash_subjects.py).
   - Prioritized non-English subject short-answer normalization across revisioned `TEXT_MATCH`, `GAP_FILL`, `DUAL_OPEN_CALC` ([scoring.py](apps/tests/scoring.py), [services.py](apps/tests/services.py)), and `ResultDetailSerializer` (`objective_awards` first).
   - Eliminated hardcoded Uzbek headers/subtitles from RASH PDF certificates ([pdf_service.py](apps/results/services/pdf_service.py), [certificates/services/rash.py](apps/certificates/services/rash.py)) and Telegram results ([telegram_service.py](apps/notifications/services/telegram_service.py)).
   - Enforced `is_english_assessment()` precedence across IELTS Academic/General, Multilevel/CEFR, English skills, and historical mislabeled tests in [exam_profiles.py](apps/tests/exam_profiles.py) & [rash_architecture.py](apps/tests/rash_architecture.py), added read-only `audit_historical_english_subject_ambiguities()`, enforced Attestation practice-only package registration & multi-subject RASH teacher workspace filtering in [views_rash_admin.py](apps/tests/views_rash_admin.py), and verified in [test_rash_2_0_phase1_subjects.py](tests/test_rash_2_0_phase1_subjects.py).

4. **Workstream 4 — Calibration Governance 2.0 (`5c4a5e2`)**
   - Added DB-level `RashCalibration.save()` snapshot immutability on approved records in [tests/models.py](apps/tests/models.py).
   - Hardened `build_eligible_cohort()` using `Result.all_objects` (catching soft-deleted/voided results), `started_at`-ordered retake deduplication, flagged/unreleased item exclusion, trial-part/pending-grading/ungraded-item exclusions, cross-subject import rejection, `detect_partial_credit_items()` binary 1PL block, and added `validate_cross_form_equating()` in [rash_calibration.py](apps/tests/rash_calibration.py) while keeping `export-cohort` within `<= 12` SQL queries (`F-08`).
   - Added deterministic `impact_digest`, model validation, `changed_results` audit logs, `RashCertificateHistory` archival (`certificates_superseded`), and notification counts in [rash_results.py](apps/tests/rash_results.py); added historical inspection endpoint `GET /api/v1/panel/rash/calibrations/<id>/` and mandatory fresh impact preview gate (`409 impact_preview_required` / `stale_impact_preview`) in [views_rash_admin.py](apps/tests/views_rash_admin.py) & [webapi/urls.py](apps/webapi/urls.py); verified in [test_rash_2_0_phase1_calibration.py](tests/test_rash_2_0_phase1_calibration.py).

### Verified Phase 1 Exit Gate Commands & Results

- **28-File SQLite Pytest Run (verified at code HEAD `1c6e811`):**
  ```bash
  PYTHONUNBUFFERED=1 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase1_core.py \
    tests/test_rash_2_0_phase1_subjects.py \
    tests/test_rash_2_0_phase1_calibration.py \
    tests/test_rasch_engine.py \
    tests/test_rash_1_1_audit.py \
    tests/test_rash_complete.py \
    tests/test_rash_release_1_0.py \
    tests/test_rash_2_0_superadmin.py \
    tests/test_exam_profiles.py \
    tests/test_multi_subject_exam_mode.py \
    tests/test_stage5_telegram_group_and_exam_platform.py \
    tests/test_science_and_law_engine.py \
    tests/test_attestatsiya_test_2026.py \
    tests/test_cefr_mock_engine.py \
    tests/test_cefr_multilevel.py \
    tests/test_next8_phase1_english_center.py \
    tests/test_next8_phase9_10_mocks.py \
    tests/test_omr_db_integration.py \
    tests/test_omr_speaking_gamification.py \
    tests/test_assessment_versioning.py \
    tests/test_attempt_administration.py \
    tests/test_exam_analytics.py \
    tests/test_exam_finalization.py \
    tests/test_learning_path.py \
    tests/test_result_review.py \
    tests/test_teacher_studio.py \
    tests/test_official_rules_readiness.py \
    tests/test_milliy_exam_engine.py
  ```
  Result: **`335 passed, 148 warnings, 14 subtests passed in 140.10s (0:02:20)`** (0 failed).
- **Django Check:** `.venv/bin/python manage.py check` -> `System check identified no issues (0 silenced).`
- **Migration Check:** `.venv/bin/python manage.py makemigrations --check --dry-run` -> `No changes detected`
- **Lint Check:** `ruff check .` -> `All checks passed!`
- **`_stitch_ref/` Preservation Check:** `git diff 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty diff (untouched).

### Remaining Blockers (Externally Blocked)
- `W2-07` / `W4-07`: Official UZBMB / national equivalence (`official_national_equivalence=True`, `OFFICIAL_EQUIVALENT`, and `RASH_MOCK_CERTIFICATES_ENABLED=True`) remain intentionally gated pending real representative calibration datasets and owner/regulator sign-off.

### Readiness Handoff for Phase 2 (Import 3.0, Smart Builder 3.0, Exam Reliability 5.0)
- Universal 1PL/PCM math, 5 scoring states, subject-specific evaluators (`uzbek`, `chemistry`, `biology`, `law`, practice `attestation`), strict English guards (`is_english_assessment`), and Calibration Governance 2.0 APIs are verified and stable on `feat/rash-2-0-production-excellence`.
- Phase 2 can proceed immediately on Universal Import 3.0, Smart Builder 3.0, and CBT Exam Reliability 5.0 using these frozen scoring, subject, and calibration governance primitives without schema changes needed from Phase 1.

---

## Phase 2A Completion — Universal Import 3.0 & Intelligent Converter (`2026-12-06`)

- **Branch:** `feat/rash-2-0-production-excellence`
- **Previous Verified Phase 1 HEAD:** `209203121df1a5c4cb43683a57d2977e54119f42`
- **DB Migrations Added:** None (`makemigrations --check --dry-run` -> `No changes detected`)
- **`_stitch_ref/` Preservation:** Verified completely untouched vs `116e5b40d18fbe42222f8c78ab691eb6096e8717`

### Completed Workstream 1 (Phase 2A) Deliverables

1. **Canonical Unified Pipeline ([universal_import.py](apps/tests/universal_import.py))**
   - Consolidated processing-mode preflight validation (`quick`, `ocr`, `vision`, `auto`), subject-aware OCR language selection, unified separate answer-key parsing (`.txt`, `.pdf`, `.docx`, `.csv`, `.tsv`, `.xlsx`, `.json`; space-separated, comma/semicolon, decimals, multipart `40a`/`40b`, Cyrillic Russian-order detection, conflict isolation without guessing), cross-source duplicate/key reconciliation, per-page metadata serialization, and transactional review-confirmed Studio DRAFT handoff (`handoff_conversion_job_to_studio`).
   - Preserved all existing upload/page/question security limits (`15 MB` Converter, `25 MB` RASH, `2 MB` key, `200` digital PDF pages, `8` scanned pages, `300` questions, `6` sources).

2. **Extraction, OCR & Multimodal Vision Hardening ([import_extract.py](apps/tests/import_extract.py), [ocr.py](apps/essays/ocr.py), [ai_converter.py](apps/tests/ai_converter.py), [converter_json.py](apps/tests/converter_json.py), [rash_universal_import.py](apps/tests/rash_universal_import.py), [bulk_import.py](apps/tests/bulk_import.py), [studio_parser.py](apps/tests/studio_parser.py), [studio_service.py](apps/tests/studio_service.py))**
   - Added DOCX Office Math (`m:oMath` / `sSub` / `sSup` / `sSubSup` / `f`) + `w:vertAlign` subscript/superscript preservation and prose-alongside-table retention.
   - Hardened XLSX parsing with ZIP XML DTD/XXE pre-scan and actual expanded/cumulative byte caps against spoofed zip headers.
   - Improved 2-column digital PDF reflow to tolerate page footers (`Sahifa 1 / 2`) and added `scanned_pages_skipped` warning for mixed digital+scanned PDFs.
   - Added `rash-manifest-1.0` JSON conversion support (including `multipart` -> `DUAL_OPEN_CALC` Q40–44 blocks) and unified RASH preview `processing_mode` / Cyrillic / conflict handling.
   - Hardened `OpenRouterVisionProvider` with explicit `CONVERTER_VISION_MODEL` / `CONVERTER_VISION_MAX_TOKENS`, strict rejection of `finish_reason == "length"` silent truncation, markdown-fence stripping, anti-key-fabrication prompt, GIF/BMP/TIFF MIME spoofing rejection, and automatic `auto`-mode fallback to local Tesseract.
   - Hardened `BulkTestImportService` with `decode_text` (UTF-8/CP1251/Latin-1), empty C/D choice rejection, sequential `Choice.position`, and `validate_csv` unknown-column parity.

3. **Checkpoints, Per-Page Retry, Quota Refund & Persistent Review Gate ([converter_pdf.py](apps/tests/converter_pdf.py), [converter_batch.py](apps/tests/converter_batch.py), [tasks.py](apps/tests/tasks.py), [views_conversion_jobs.py](apps/tests/views_conversion_jobs.py), [views_converter.py](apps/tests/views_converter.py), [views_rash_admin.py](apps/tests/views_rash_admin.py), [webapi/urls.py](apps/webapi/urls.py))**
   - Persisted per-page `page_metadata`, `progress_percent`, `pages` status, blank-page isolation, and job-wide `MAX_SCANNED_PAGES` enforcement.
   - Enabled `reprocess_page` on both `COMPLETE` and `FAILED` jobs with optional `page_mode` override, refunded `"converter"` quota on refundable first-attempt failures (`retries == 0`), and fixed `recover_conversion_jobs()` `[:25]` starvation by advancing `updated_at`.
   - Added `POST /api/v1/tests/conversion-jobs/<job_id>/handoff/` and `review_confirmed=True` gates in `converter_handoff_view` and `save_converted_test` so unreviewed OCR/AI output can never auto-publish.

4. **Honest Benchmark Evidence ([RASH_2_0_CONVERTER_BENCHMARK.md](docs/RASH_2_0_CONVERTER_BENCHMARK.md))**
   - Shared 468-question local Tesseract+Poppler corpus: `468/468` matched, `464/468` exact stems (`99.15%`), `468/468` exact options, `468/468` exact supplied keys, `2/2` passages, `2/2` multipart fields, `7/7` literals, `0/1` flattened-scan diagram auto-association (honestly reported open), `4` review items, `142,340 KiB` peak RSS, `hosted_provider_calls = 0`.
   - Phase 2A extended checks: `3/3` DOCX OMML/sub-sup formulas, `[1, 2, 3, 4]` 2-col PDF with footer, Cyrillic `1-Б, 2-Г -> ["B", "D"]`, conflicting key cleared (`true`), `rash-manifest-1.0` `["mcq", "multipart"]`, `1` embedded PDF diagram candidate detected, `0` keyless hallucinated keys, `quick` mode 20q latency `1.87 ms` p50 / `2.90 ms` p95 (`<100 ms`).
   - Live hosted Vision endpoints were not exercised in this offline VM (adapter contracts verified via mocked HTTP tests).

### Verified Phase 2A Commands & Results

- **Pytest Batch 1 (converter/import core + new Phase 2A suite):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase2_import.py \
    tests/test_next10_conversion_jobs.py \
    tests/test_next93_document_converter.py \
    tests/test_smart_import_pro.py
  ```
  Result: **`76 passed, 7 warnings in 79.58s`** (0 failed).
- **Pytest Batch 2 (parser, OCR, RASH import, honest grading & Studio regressions):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_uzbek_import_parser.py \
    tests/test_ai_converter_retest.py \
    tests/test_essay_ocr_boundary.py \
    tests/test_rash_release_1_0.py \
    tests/test_integrity_honest_grading.py \
    tests/test_teacher_studio.py
  ```
  Result: **`115 passed, 43 warnings in 82.60s`** (0 failed).
- **Combined Phase 2A Verified Total:** **`191 passed, 0 failed`**.
- **Lint Check:** `.venv/bin/ruff check .` -> `All checks passed!`
- **Django & Migration Check:** `.venv/bin/python manage.py check` -> `0 issues`; `makemigrations --check --dry-run` -> `No changes detected`.

### Next Handoff
- **Phase 2B:** Completed below (`994d0d5b62634cd0e0744451a5065ab642d148b4`).
- **Phase 2C:** Exam Reliability 5.0 (separate chat).

---

## Phase 2B Completion — Teacher Fast Paster Engine & Smart Builder 3.0 (`2026-12-06`)

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Phase 2B Code Commit SHA:** `994d0d5b62634cd0e0744451a5065ab642d148b4` (`994d0d5`)
- **Previous Verified Phase 2A HEAD:** `a2a1f0f43cc374e67df163cc1cf7f53bcb5bddbc`
- **DB Migrations Added:** None (`makemigrations --check --dry-run` -> `No changes detected`)
- **`_stitch_ref/` Preservation:** Verified completely untouched vs `116e5b40d18fbe42222f8c78ab691eb6096e8717`

### Completed Phase 2B Deliverables

1. **Deterministic Teacher Fast Paster Engine (<100ms, 0 AI Calls)** — [fast_paster.py](apps/tests/fast_paster.py), [studio_parser.py](apps/tests/studio_parser.py), [views_studio.py](apps/tests/views_studio.py)
   - Reused Phase 2A canonical helpers (`parse_unified_answer_key`, `reconcile_source_blocks`, `parse_smart_paste`) without creating an incompatible parallel parser.
   - Extended `studio_parser.py` for messy Word & Telegram copy-paste: mixed numbering (`1.`, `2)`, `3-savol:`, `#4`, `№5`), mixed Latin/Cyrillic options (`A)` / `А)` / `a.` / `а)`), Uzbek apostrophe variants (`['’‘ʻʼ\`´′ʹ]`), inline key markers (`*A)`, `+B)`, `[to'g'ri]`/`[to‘g‘ri]`, `[correct]`, `(+)`, `✓`), Cyrillic TFNG (`ТЎҒРИ`/`НОТЎҒРИ`/`БЕРИЛМАГАН`), and explicit `text_truncated` warnings.
   - Added `POST /api/v1/teacher/studio/fast-paste/preview/` reconciling dedicated bulk answer keys (`1-A, 2-C`, `1.A 2.B`, tabular `1\tA`, Cyrillic Russian-order keys) while explicitly flagging `missing_questions`, `conflicting_questions`, `invalid_key_options`, and `unmatched_keys` without guessing.
   - Added `build_validation_diagnostics()` returning exact 1-click UI jump targets (`item_index`, `block_index`, `question_index`, `question_number`, `question_id`, `field`, `error_code`, `ready_count`, `issue_count`, `ready_to_publish`).

2. **Subject-Specific Teacher Helpers (All 5 Subjects)** — [chemistry_formatter.py](apps/tests/chemistry_formatter.py), [studio_service.py](apps/tests/studio_service.py), [views_studio.py](apps/tests/views_studio.py)
   - **Chemistry Auto-Formatter (`POST /api/v1/teacher/studio/format-chemistry/`):** IUPAC 118-element whitelisted converter (`H2SO4 -> H₂SO₄`, `Fe3+ -> Fe³⁺`, `SO4 2- / SO4^2- -> SO₄²⁻`, `Ca(OH)2 -> Ca(OH)₂`, `-> -> →`, `<=> -> ⇌`) preserving reaction `+` operators, CEFR levels (`A1`–`C2`), grades (`A+`, `B+`, `C+`), vitamins (`B12`), years (`2026`), decimals, question labels (`Q15`, `3-savol`), and HTML comments.
   - **Direct Clipboard Image Upload (`POST /api/v1/teacher/studio/clipboard-image/`):** Strict magic-byte validation (`ocr.validate_image_bytes`), 5 MB size cap, Pillow pixel verification & EXIF metadata stripping, teacher-scoped storage (`exams/images/clipboard/t<teacher_id>/...`), and ownership isolation on optional `test_id`.
   - **Atomic Shared Passage Linker (`POST /api/v1/teacher/studio/tests/<test_id>/link-passage/`):** Attaches ONE `ReadingPassage` row (deduplicated by `stimulus_ref`) to any question range (`from_question..to_question` or `question_numbers`) across Uzbek literary texts, IELTS Reading, or Law cases in a single atomic transaction with undo snapshot & `content_version` bump, rolling back cleanly on invalid ranges.

3. **Smart Builder 3.0 Authoring Contracts (All 5 Subjects)** — [studio_service.py](apps/tests/studio_service.py), [serializers.py](apps/tests/serializers.py), [views_studio.py](apps/tests/views_studio.py), [urls.py](apps/webapi/urls.py)
   - Added all-5-subject topic registries (`TOPICS_BY_SUBJECT`) and distinct subject templates (`GET /api/v1/teacher/studio/templates/`) for `uzbek`, `chemistry`, `biology`, `law`, and `english`.
   - Added atomic question authoring endpoints: `POST .../reorder-questions/`, `POST .../duplicate-question/`, `POST .../bulk-edit/` (points/topic/explanation/section/delete) with automatic `StudioDraftRevision` undo/redo snapshots and `Test.content_version` increments on edit and publish.
   - Preserved rich authoring payloads (`table`, per-question `image_path`/`image_url`, `option_images`, `audio_play_limit`, `transcript`, `multiple_answers`, `multipart` `DUAL_OPEN_CALC`, `stimulus_ref`) through save/load, Question Bank (`topic` filter + `multiple_answers`), Validation Inspector (`POST .../validate/`), and zero-leak Live Student Preview (`GET .../tests/<test_id>/preview/`).
   - Verified end-to-end Phase 2A Converter review draft (`POST /api/v1/tests/conversion-jobs/<id>/handoff/`) -> Smart Builder 3.0 editing (`link-passage/`, `bulk-edit/`) -> versioned publication.

### Verified Phase 2B Exit Gate Commands & Results

- **Pytest Batch 1 (new Phase 2B suite + Studio regression):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase2_builder.py \
    tests/test_teacher_studio.py
  ```
  Result: **`43 passed, 27 warnings in 75.73s`** (0 failed).
- **Pytest Batch 2 (Phase 2A import + Phase 1 all-subject regressions):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase2_import.py \
    tests/test_rash_2_0_phase1_subjects.py
  ```
  Result: **`24 passed, 4 warnings in 73.31s`** (0 failed).
- **Combined Phase 2B Verified Total:** **`67 passed, 0 failed`**.
- **Django, Migration, Lint & `_stitch_ref/` Checks:**
  - `.venv/bin/python manage.py check` -> `System check identified no issues (0 silenced).`
  - `.venv/bin/python manage.py makemigrations --check --dry-run` -> `No changes detected`
  - `.venv/bin/ruff check .` -> `All checks passed!`
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (untouched).

### Readiness Handoff for Phase 2C (Exam Reliability 5.0)
- Completed below (`dede6e2b30c180727c86e90c0c4093daf26eac5c`).

---

## Phase 2C & Phase 2 Final Completion — Exam Reliability 5.0 (`2026-12-06`) — **PHASE 2 (2A + 2B + 2C) COMPLETE**

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Phase 2C Code Commit SHA:** `dede6e2b30c180727c86e90c0c4093daf26eac5c` (`dede6e2`)
- **Previous Verified Phase 2B HEAD:** `365e40e64633ed5fc80adbdbcb1d5317ed0e1b74`
- **DB Migrations Added:** None (`makemigrations --check --dry-run` -> `No changes detected`)
- **`_stitch_ref/` Preservation:** Verified completely untouched vs `116e5b40d18fbe42222f8c78ab691eb6096e8717`

### Completed Phase 2C Deliverables (Exam Reliability 5.0)

1. **Full Attempt Lifecycle Hardening (All 5 Subjects: Uzbek, Chemistry, Biology, Law, English)** — [models.py](apps/tests/models.py), [services.py](apps/tests/services.py), [views.py](apps/tests/views.py), [urls.py](apps/tests/urls.py), [test_api.py](apps/telegram_app/test_api.py)
   - Added `TestAttempt.expiry_reason` and structured `ValueError`-compatible exceptions (`AttemptExpiredError` -> `ATTEMPT_EXPIRED` / `DEADLINE_EXCEEDED`, `AttemptClosedError` -> `ATTEMPT_CLOSED`, `SectionExpiredError` -> `SECTION_EXPIRED`) so late mutations/submissions after timer expiry or scheduled `available_until` deadlines are rejected with explicit HTTP status codes (`408` / `400`) and machine-readable codes while preserving all previously server-confirmed answers.
   - Fixed `SaveBatchAnswerView` rollback bug on expired attempts so timeout finalization commits cleanly instead of rolling back with the batch error.
   - Added explicit **server-confirmed acknowledgement payloads** (`SaveAnswerService.build_confirmation_payload`: `confirmed`, `acknowledged_at`, `server_time`, `revision`, `attempt_last_revision`, `confirmed_blank_keys`, `confirmed_matching_prompt_ids`, `confirmed_keys`, `remaining_seconds`, `deadline`) on `save-answer`, `save-batch`, and Telegram Mini App `answer`, plus idempotent offline queue batch replay and optional `ignore_stale=True` partial-sync mode.
   - Added server-authoritative **Heartbeat Endpoint** (`POST /api/tests/attempts/<attempt_id>/heartbeat/`, `AttemptHeartbeatService` / `AttemptHeartbeatView`) for clock sync, deadline expiry enforcement, and session lease validation (`409 SESSION_TAKEN_OVER`).
   - Enforced `session_token` lease checks on `SubmitAttemptService`, `SubmitAttemptView`, and `tma_test_submit_view`; hardened `TakeoverSessionService` (atomic `select_for_update`, zero-loss confirmation list, channel tracking, explicit `previous_token_invalidated=True`) and `tma_test_start_view` (`takeover=True`, `confirmed_question_ids`, `attempt_last_revision`, `deadline`) for seamless **Web ↔ Telegram** continuation without duplicate attempts.

2. **Transactional & Idempotent Finalization (Zero Duplicates)** — [services.py](apps/tests/services.py), [telegram_service.py](apps/notifications/services/telegram_service.py), [email_service.py](apps/notifications/services/email_service.py), [notifications/tasks.py](apps/notifications/tasks.py)
   - Hardened `SubmitAttemptService._timeout_attempt()` and `_finalize_pending_grading()` with `select_for_update(of=("self",))` and voided/cancelled attempt guards so manual submit + server timeout races never double-grade or duplicate Results.
   - Consolidated `award_attempt_completion_xp()` across `SubmitAttemptView`, `FinalizeAttemptView`, and `tma_test_submit_view` with pre-check short-circuiting so retries never create duplicate `EducationalXPEvent`s or burn daily XP cache caps.
   - Implemented atomic `dedup_key` claiming (`TelegramService._claim_log_entry` backed by `NotificationLog.uniq_notification_dedup_key`) across `TelegramService.send_test_result`, `send_certificate`, `_send_message`, `_send_document`, and `EmailService.send_test_result` / `_send_email`, plus voided/pending/preview guards in `process_test_result_task` so Celery worker retries never send duplicate notifications or generate duplicate certificates.

3. **All-Subject Grading Transitions & Safe Dry-Run Backfill Command** — [essays/services.py](apps/essays/services.py), [speaking/services.py](apps/speaking/services.py), [views_teacher_inspector.py](apps/tests/views_teacher_inspector.py), [attempt_admin_service.py](apps/tests/attempt_admin_service.py), [reconciliation.py](apps/tests/reconciliation.py), [record_removal.py](apps/tests/record_removal.py), [backfill_inconsistent_results.py](apps/results/management/commands/backfill_inconsistent_results.py)
   - Preserved the RASH 1.1 `pending_grading -> completed` fix on Uzbek essay review and generalized exam-bridged teacher essay review & re-review across ALL 5 subjects (`uzbek`, `chemistry`, `biology`, `law`, `english`) while strictly honoring `EssaySubmission.STATUS_TRANSITIONS`.
   - Upgraded `_try_finalize_linked_mock_attempts()` (removed arbitrary `[:50]` cap, added re-sync on completed attempts after teacher re-review + `reconcile_academic_change`), wrapped `TeacherUpdateAttemptScoreView` in atomic `select_for_update()` with voided/in-progress guards & reconciliation, fixed `_regrade_locked()` status alignment with `grading_status`, enforced certificate revocation on regrade/override failure in `reconcile_academic_change()`, and hardened `discard_derived_outcomes()` result voiding.
   - Added safe read-only-by-default Django management command `python manage.py backfill_inconsistent_results` (`--dry-run` default with 0 DB writes, `--format=json|text`, `--subject`, `--limit`, explicit `--apply` confirmation) detecting `stale_pending_grading`, `status_mismatch`, `orphaned_completed_attempts`, `score_mismatch`, and `invalid_active_certificates`.

### Verified Phase 2C & Phase 2 Combined Exit Gate Commands & Results

- **Pytest Batch 1 (new Phase 2C reliability suite + server finalization):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase2_reliability.py \
    tests/test_exam_finalization.py
  ```
  Result: **`27 passed, 12 warnings in 84.45s`** (0 failed).
- **Pytest Batch 2 (attempt admin, result review, Phase 2B Smart Builder 3.0):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_attempt_administration.py \
    tests/test_result_review.py \
    tests/test_rash_2_0_phase2_builder.py
  ```
  Result: **`40 passed, 25 warnings in 83.75s`** (0 failed).
- **Pytest Batch 3 (Phase 2A Universal Import 3.0 + Phase 1 core/subjects/calibration):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase2_import.py \
    tests/test_rash_2_0_phase1_core.py \
    tests/test_rash_2_0_phase1_subjects.py \
    tests/test_rash_2_0_phase1_calibration.py
  ```
  Result: **`38 passed, 8 warnings in 84.07s`** (0 failed).
- **Combined Phase 2C Exit Gate Total:** **`105 passed, 0 failed`**.
- **Django, Migration, Lint & `_stitch_ref/` Checks:**
  - `.venv/bin/python manage.py check` -> `System check identified no issues (0 silenced).`
  - `.venv/bin/python manage.py makemigrations --check --dry-run` -> `No changes detected`
  - `.venv/bin/ruff check .` -> `All checks passed!`
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (untouched).

### Readiness Handoff for Phase 3A (Superadmin 6.0)
- Completed below (`723fab4cac6072cb433381bc21362277f5cb103c`).

---

## Phase 3A Completion — Superadmin Full Control 6.0 (`2026-12-06`) — **PHASE 3A COMPLETE**

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Phase 3A Code Commit SHA:** `723fab4cac6072cb433381bc21362277f5cb103c` (`723fab4`)
- **Previous Verified Phase 2 HEAD:** `f7ca5bdba4a6168ccec49243306dd5433fdf03a8`
- **DB Migrations Added:** None (`makemigrations --check --dry-run` -> `No changes detected`)
- **`_stitch_ref/` Preservation:** Verified completely untouched vs `116e5b40d18fbe42222f8c78ab691eb6096e8717`

### Completed Phase 3A Deliverables (Superadmin Full Control 6.0)

1. **Full Business Resource Lifecycle Coverage (Explicit Allowlist Only)** — [resource_center.py](apps/panel/resource_center.py), [views_resources.py](apps/webapi/views_resources.py), [views_panel.py](apps/webapi/views_panel.py), [admin_accounts.py](apps/accounts/services/admin_accounts.py), [RASH_2_0_SUPERADMIN_MATRIX.md](docs/RASH_2_0_SUPERADMIN_MATRIX.md)
   - Added real, authorized Create (`POST /api/v1/panel/users/`), Read (`GET /api/v1/panel/users/<id>/` with audit trail and zero secret/password leakage), Update (`PATCH`), and eligible Permanent-Delete (`GET/POST /api/v1/panel/users/<id>/permanent-delete/`) across **Students, Teachers, and Administrators** (superuser-only for admin creation & unused inactive non-last-superuser admin deletion; strictly protects last active superadmin & `retained_audit_actor` admins).
   - Closed remaining gaps from `NEXT_10_0_SUPERADMIN_MATRIX.md` across all business resource groups: **Groups/Classrooms, Centers, Branches, Courses, Modules, Lessons, Subjects, Topics, Tests, Questions (guarded edit), Examination Scoring Profiles (`exam_templates` C/R/U/D\*), Attempts, Results, Manual Results, Student Answers (`student_answers`), Certificates, Essay Topics/Assignments/Submissions, Speaking Topics, Homework & Homework Submissions, Attendance Sessions & Attendance Records, Telegram Members & Group Notification Destinations (`telegram_destinations` with 64-bit signed supergroup `chat_id`), Vocabulary Packs & Grammar Categories/Exercises, Arena Rooms/Questions/Tournaments, Conversion Jobs, Calibration Records (`rash_calibrations`), Generated Weekly Reports, and Eligible Orphan Media Files**.
   - Never exposed arbitrary SQL, generic unrestricted CRUD, financial tables, audit tables, or authentication secrets/tokens.

2. **Mandatory Impact Preview, Reviewed Dependency Modes, Administrative Actions & Academic Reconciliation** — [resource_center.py](apps/panel/resource_center.py), [views_resources.py](apps/webapi/views_resources.py), [reconciliation.py](apps/tests/reconciliation.py), [media_cleanup.py](apps/core/media_cleanup.py)
   - Every destructive endpoint exposes exact dependency breakdown, `impact_summary`, `impact_digest`, and signed, timestamped `review_token` (`max_age=900s`) validated inside `transaction.atomic()` with `select_for_update()` (rejecting missing/stale/forged tokens with `409 review_changed`).
   - Added owner-selected dependency handling modes (`dependency_mode`): **`reassign`** (Centers, Branches with same-center enforcement, Courses, Modules, Topics with cycle guard, Grammar Categories), **`detach`** (Groups, Tests, Branches, Topics, Lessons), **`cascade`** (superuser-only for eligible non-financial/non-audit/non-identity links on assessments, stale/superseded reports, non-live tournaments, and essays), and atomic **`bulk-review` / `bulk-delete` / `bulk-action`** (full rollback on any stale token in batch).
   - Extended `reconcile_academic_change()` in `apps/tests/reconciliation.py` to idempotently reconcile **Question counters, XP & rankings (`grandec:platform_lb_ver`), Homework, Certificates, Smart Revision cards (`ReviewCard` prune/create), and Rash calibration eligibility** (live `build_eligible_cohort` check + `DRAFT` `RashCalibration` drift flagging without ever mutating frozen `APPROVED` snapshots).
   - Hardened `apps/core/media_cleanup.py` with `exams/images` clipboard root coverage, signed `review_token`/`impact_digest`, and live double-checking against all `FileField`s and `TEXT_REFERENCES` so shared files referenced by active resources are strictly preserved.

3. **Non-Negotiable Safety Guards & Governance** — Verified across all destructive routes:
   - Strictly protects **last active superadmin**, **financial records** (`PaymentHistory`, `UserSubscription`, `StudentTuition`, etc. — blocked even in `cascade` mode), **immutable audit logs** (`AdministrativeAuditEvent`, `AttendanceAuditLog` — model/queryset `.delete()`/`.update()` raise `ValueError`, preserved on `SET_NULL`), **auth secrets/tokens**, **shared active files**, **unrelated users**, and **active `IN_PROGRESS` exams** (blocked until explicitly terminated via superuser `terminate_attempt`).
   - Enforces live password re-authentication, fresh impact preview token, exact confirmation phrase, mandatory 10–500 char reason, atomic transactions, and immutable `AdministrativeAuditEvent` logging.

### Verified Phase 3A Exit Gate Commands & Results

- **Pytest Batch 1 (new Phase 3A suite + existing Superadmin suite):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase3_superadmin.py \
    tests/test_rash_2_0_superadmin.py
  ```
  Result: **`19 passed, 19 warnings in 86.67s`** (0 failed).
- **Pytest Batch 2 (attempt admin, Phase 2C reliability, Phase 1 calibration regressions):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_attempt_administration.py \
    tests/test_rash_2_0_phase2_reliability.py \
    tests/test_rash_2_0_phase1_calibration.py
  ```
  Result: **`28 passed, 20 warnings in 84.43s`** (0 failed).
- **Extra Regression Batch (Resource Center + Account Lifecycle suites):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_resource_center.py \
    tests/test_superadmin_account_lifecycle.py
  ```
  Result: **`39 passed, 37 warnings in 83.62s`** (0 failed).
- **Combined Phase 3A Verified Total:** **`86 passed, 0 failed`**.
- **Django, Migration, Lint & `_stitch_ref/` Checks:**
  - `.venv/bin/python manage.py check` -> `System check identified no issues (0 silenced).`
  - `.venv/bin/python manage.py makemigrations --check --dry-run` -> `No changes detected`
  - `.venv/bin/ruff check .` -> `All checks passed!`
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (untouched).

### Readiness Handoff for Phase 3B (Teacher Analytics 3.0 & Telegram 6.0)
- Completed below (`a7f7a8c34d183eb9343d8a0e7f1257178863c658`).

---

## Phase 3B & Phase 3 Final Completion — Teacher Analytics 3.0, Safe Exports & Telegram 6.0 (`2026-12-06`) — **PHASE 3 (3A + 3B) COMPLETE**

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Phase 3B Code Commit SHA:** `a7f7a8c34d183eb9343d8a0e7f1257178863c658` (`a7f7a8c`)
- **Previous Verified Phase 3A HEAD:** `584298fd77fa33ff4c8026748e4db9a9158a2535`
- **DB Migrations Added:** None (`makemigrations --check --dry-run` -> `No changes detected`)
- **`_stitch_ref/` Preservation:** Verified completely untouched vs `116e5b40d18fbe42222f8c78ab691eb6096e8717`

### Completed Phase 3B Deliverables

1. **Teacher Analytics 3.0, Cross-Subject Revision & Safe Exports** — [exam_analytics.py](apps/tests/exam_analytics.py), [studio_service.py](apps/tests/studio_service.py), [learning_service.py](apps/tests/learning_service.py), [views_learning.py](apps/tests/views_learning.py), [views_mistakes.py](apps/tests/views_mistakes.py), [reconciliation.py](apps/tests/reconciliation.py), [spreadsheet.py](apps/core/spreadsheet.py), [views_reports.py](apps/webapi/views_reports.py)
   - Generalized Student × Question matrix and per-student drill-down across **ALL 5 subjects** (`uzbek`, `chemistry`, `biology`, `law`, `english`) with honest Phase 1 `scoring_state` (`RAW`, `EXPERIMENTAL_DYNAMIC_WEIGHTED`, `UNCALIBRATED_RASCH`, `CALIBRATED_GRANDEC_MOCK`, `OFFICIAL_EQUIVALENT`), strict English non-Rasch isolation (`is_english=True`, `scoring_mode="english_skill"`, `scoring_state=None`, `rash_assessment=None`, independent `english_summary` & `english_skills`), question difficulty (`difficulty_p`, `difficulty_label`, calibrated `difficulty_logit`), `time_spent_seconds`/`average_time_seconds`, `pending_grading_queue`, `essay_criterion_averages`, and `historical_progress`.
   - Eliminated N+1 queries across `item_analysis`, `_assigned_students`, and `_rash_group_summary` (batched `StudentGroup.students.through` membership lookups and prefetched `RashResultRevision.select_related("calibration")` via `Prefetch(..., to_attr="ordered_rash_revisions")`, verified bounded SQL query count as cohort scales).
   - Completed cross-subject Mistake Notebook (`subject` & `subject_counts`) and Leitner spaced repetition (`ReviewCard`) across all 5 subjects with `?subject=all` cross-subject queue, resolved-card retirement, domain-specific short-answer evaluation (`check_subject_short_answer`: `H2SO4 == H₂SO₄`, `Fe3+ == Fe³⁺`, `2,5 == 2.5`, Uzbek apostrophes), and canonical `assessment_subject` alignment in `reconcile_academic_change`.
   - Hardened CSV/XLSX/PDF exports: `safe_cell` neutralizes leading `=`, `+`, `-`, `@`, `\t`, `\r`, `\n`, and leading-whitespace formula payloads (`"  =HYPERLINK(...)"`, `"\u00a0+1+1"`); PDF renders full Unicode (`Oʻzbekiston`, Cyrillic `Қўқон`, `H₂SO₄`, `Fe³⁺`, verified via `pypdf`); stale `WeeklyGroupReport` / `WeeklyStudentReport` rows marked by `reconcile_academic_change` automatically rebuild on `?auto_rebuild=1`, before delivery (`weekly_report_send_view`), and via `POST /api/v1/school/weekly-reports/rebuild-stale/`.

2. **Telegram 6.0 (Group Linking, All-Subject TMA APIs, Localization & Safe Delivery)** — [views.py](apps/telegram_app/views.py), [test_api.py](apps/telegram_app/test_api.py), [rash_cards.py](apps/notifications/rash_cards.py), [card_i18n.py](apps/notifications/card_i18n.py), [telegram_service.py](apps/notifications/services/telegram_service.py), [bot_i18n.py](apps/notifications/bot/bot_i18n.py), [handlers.py](apps/notifications/bot/handlers.py), [group_assistant.py](apps/notifications/bot/group_assistant.py), [views_rash.py](apps/tests/views_rash.py), [views_rash_admin.py](apps/tests/views_rash_admin.py)
   - Verified end-to-end group linking, bot administrator permission verification (`check_connection`), idempotent membership join/leave synchronization (`sync_chat_member`), and authorized localized deep links (`/start test_<id>`, `/start exam_<id>`, `/start hw_<id>`, `/start essay_<id>`).
   - Upgraded all-subject TMA endpoints (`/tma/api/auth/`, `/tma/api/tests/?subject=...`, `/tma/api/results/?subject=...`, `/tma/api/attempts/<id>/result/`) with strict HMAC-SHA256 `initData` validation + atomic single-use replay rejection, distinct Rasch vs English skill result cards (`result_card_type`, `scoring_state`, `rash_assessment` vs `english_skills`), voided attempt rejection, and zero N+1 queries.
   - Enforced strict English exclusion on `enqueue_rash_result`/`render_rash_card` and distinct English skill-based rendering in `TelegramService.send_test_result` (`UZ`/`RU`/`EN`, preserving `NotificationLog.dedup_key` idempotency).
   - Enforced **Default Group Privacy Guard** (`group_public_privacy_allows_individual_data()`, disabled by default): public/linked Telegram group summaries (`UZ`/`RU`/`EN` across RASH and English classrooms) strictly block `share_mode="individual"` / `include_individual_grades=True` / `include_mistakes=True` (`403 group_privacy_blocked`), enforce `completed >= 3` k-anonymity, and never expose private grades or individual question mistakes; `group_results_leaderboard_command` sends detailed rankings privately to the teacher only.
   - Expanded Telegram outbox diagnostics & retry (`?scope=all`, `outbox_enabled`, `counts_by_status`, `counts_by_event`) and verified both webhook configuration (`drop_pending_updates=False`, secret redaction) and polling compatibility (`skipped_polling`).
   - **Verification Scope Note:** Telegram Bot API delivery, webhook calls, and bot updates were verified via mocked/integration tests in this environment rather than live native Telegram client acceptance.

### Verified Phase 3B & Phase 3 Combined Exit Gate Commands & Results

- **Pytest Batch 1 (new Phase 3B suite + Teacher Analytics 3.0):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase3_analytics_telegram.py \
    tests/test_exam_analytics.py
  ```
  Result: **`13 passed, 12 warnings in 92.06s`** (0 failed).
- **Pytest Batch 2 (Telegram Group & Exam Platform + Learning Path / Leitner):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_stage5_telegram_group_and_exam_platform.py \
    tests/test_learning_path.py
  ```
  Result: **`15 passed, 5 warnings in 80.10s`** (0 failed).
- **Pytest Batch 3 (Phase 3A Superadmin + Phase 1 All-Subject + Phase 2C Reliability regressions):**
  ```bash
  PYTHONUNBUFFERED=1 timeout 120 .venv/bin/pytest -q \
    tests/test_rash_2_0_phase3_superadmin.py \
    tests/test_rash_2_0_phase1_subjects.py \
    tests/test_rash_2_0_phase2_reliability.py
  ```
  Result: **`33 passed, 21 warnings in 88.58s`** (0 failed).
- **Combined Phase 3B Exit Gate Total:** **`61 passed, 0 failed`** (combined Phase 3A + 3B verified backend total: **`147 passed, 0 failed`** across Phases 3A & 3B gates).
- **Django, Migration, Lint & `_stitch_ref/` Checks:**
  - `.venv/bin/python manage.py check` -> `System check identified no issues (0 silenced).`
  - `.venv/bin/python manage.py makemigrations --check --dry-run` -> `No changes detected`
  - `.venv/bin/ruff check .` -> `All checks passed!`
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (untouched).

### Readiness Handoff for Phase 4 (Stitch UI 2.0, Teacher Fast Paster UI & Universal CBT 5.0)
- **Phase 3 (3A Superadmin 6.0 + 3B Teacher Analytics 3.0, Safe Exports & Telegram 6.0)** is **COMPLETE**, zero-migration, and verified on `feat/rash-2-0-production-excellence`.
- `_stitch_ref/` design exports are 100% intact and ready for **Phase 4 (Stitch UI 2.0, Teacher Fast Paster UI & Universal CBT 5.0)** in dedicated chats.

---

## Phase 4A: Stitch UI 2.0 Design System, Landing, Student Workspace & 390px TMA

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Code Commit SHA:** `a736d2c8bef2d73d8ee11e3bc5428198b6728217` (`a736d2c`)
- **Status:** **COMPLETE** (zero migrations; `_stitch_ref/` completely untouched)

### Upgraded Screens & Components

1. **Unified Stitch UI 2.0 Design System & Localization** — [stitch-ui-2.css](frontend/src/styles/stitch-ui-2.css), [ui.css](frontend/src/styles/ui.css), [main.tsx](frontend/src/main.tsx), [ThemeContext.tsx](frontend/src/theme/ThemeContext.tsx), [theme-bootstrap.js](frontend/public/theme-bootstrap.js), [translations.json](frontend/src/i18n/translations.json)
   - Implemented **Academic Obsidian** (`#0B0D10`/`#13161C`/`#1C212B`) dark and **Academic Ivory** (`#F8F9FA`/`#FFFFFF`/`#F1F5F9`) light dual-theme tokens, tactile `.st-btn-3d` buttons, `.st-pill` badges, horizontal `.st-chip-row` subject pills, and WCAG-safe focus outlines across both `1440px` desktop and `390px` mobile viewports with zero horizontal overflow.
   - Completed symmetric `UZ` / `RU` / `EN` localization across all Phase 4A UI copy (zero raw keys or hardcoded text).

2. **Public Landing & Entry Navigation** — [Landing.tsx](frontend/src/pages/Landing.tsx), [landing.css](frontend/src/styles/landing.css)
   - Upgraded header, Hero section, interactive scoring playground widget (toggling between Rasch mock question sample and English IELTS/CEFR skill breakdown), 5-subject showcase cards (`uzbek`, `chemistry`, `biology`, `law`, `english`), honest Rasch vs English transparency comparison, exam tracks, live billing plans, FAQ, and Telegram Mini App entry links.

3. **Student Dashboard, 5-Subject Catalog, Honest 5-State Results & Cross-Subject Revision**
   - [Tests.tsx](frontend/src/pages/Tests.tsx): Added 5-subject filter pill bar (`all`, `uzbek`, `chemistry`, `biology`, `law`, `english`), synced URL `?subject=` state, added subject & format pills (`Rasch 2.0` vs `IELTS / CEFR`), and localized empty/practice banners.
   - [Dashboard.tsx](frontend/src/pages/Dashboard.tsx), [dashboard.css](frontend/src/styles/dashboard.css): Updated Bento cards and progress meters to Stitch 2.0 tokens, added the All-5-Subjects quick strip, and added direct quick links to Spaced Revision (`/learning?subject=all`) and Mistake Notebook (`/learning?subject=all#mistakes`).
   - [resultPresentation.ts](frontend/src/lib/resultPresentation.ts), [ScoringSummaryCard.tsx](frontend/src/components/ScoringSummaryCard.tsx), [Results.tsx](frontend/src/pages/Results.tsx), [TestAddictiveResults.tsx](frontend/src/components/TestAddictiveResults.tsx), [CefrResultSummary.tsx](frontend/src/pages/tests/CefrResultSummary.tsx), [serializers.py](apps/results/serializers.py), [views.py](apps/results/views.py), [testing.ts](frontend/src/lib/testing.ts):
     - Added non-breaking additive `is_english`, `english_skills`, and list-level `rash_assessment` fields to `ResultListSerializer` / `ResultDetailSerializer` with `select_related("attempt")` (zero N+1).
     - Non-English subjects render exact badges and honest non-official disclaimers for all 5 canonical `scoring_state` values (`RAW`, `EXPERIMENTAL_DYNAMIC_WEIGHTED`, `UNCALIBRATED_RASCH`, `CALIBRATED_GRANDEC_MOCK`, `OFFICIAL_EQUIVALENT`), displaying raw score, Rasch scaled score, ability `theta`, `person_se`, and pending written grading state.
     - English assessments (`is_english=true`) strictly isolate into **English Skill Cards** (`band_score`, `cefr_level`, `section_scores`) with zero Rasch scales, badges, or terminology (including removing Rasch wording from `CefrResultSummary` estimate notice).
   - [MistakeNotebookSection.tsx](frontend/src/components/MistakeNotebookSection.tsx), [LearningPath.tsx](frontend/src/pages/LearningPath.tsx), [UzbekCenter.tsx](frontend/src/pages/UzbekCenter.tsx), [rash.ts](frontend/src/lib/rash.ts): Unified cross-subject Mistake Notebook & Leitner Spaced Repetition (`all` + all 5 subjects, omitting `subject=all` on `mistake-vault/` while passing `?subject=all` on `learning/review/`, adding short-text input for non-MCQ revision cards).

4. **390px Telegram Mini App (TMA)** — [Tma.tsx](frontend/src/pages/Tma.tsx), [Tma.css](frontend/src/pages/tma/Tma.css), [api.ts](frontend/src/pages/tma/api.ts), [Home.tsx](frontend/src/pages/tma/Home.tsx), [TestsTab.tsx](frontend/src/pages/tma/TestsTab.tsx), [ResultsTab.tsx](frontend/src/pages/tma/ResultsTab.tsx), [RashResult.tsx](frontend/src/pages/tma/RashResult.tsx)
   - Added 5-subject filters wired to `/tma/api/tests/?subject=...` and `/tma/api/results/?subject=...`.
   - Wired native attempt breakdown view to `/tma/api/attempts/<id>/result/` and `/tma/results/:id` with shared `ScoringSummaryCard` (distinct Rasch 5-state vs English Skill Card rendering).
   - Added Mistake Notebook & Spaced Revision entry inside TMA Home (`RashApi.mistakeVault()` live counts + inline cross-subject notebook modal + Web Revision CTA), language/theme controls in TMA header, and `--tg-theme-*` + safe-area padding at `390px`.

### Verified Phase 4A Exit Gate Commands & Results

- **Frontend Unit Tests (`cd frontend && npm test`):**
  - `node --test tests/*.test.ts` -> **`46 passed, 0 failed`** across 5 suites (includes new [phase4a-result-presentation.test.ts](frontend/tests/phase4a-result-presentation.test.ts) verifying 5-state Rasch badges, non-official disclaimers, strict English card isolation, and UZ/RU/EN i18n parity in `ui-logic.test.ts`).
- **Frontend Lint (`cd frontend && npm run lint`):**
  - `oxlint src` -> **`Found 0 warnings and 0 errors. Finished in 5.1s on 235 files`**
- **Frontend Typecheck & Production Build (`cd frontend && npm run build`):**
  - `tsc -b && vite build` -> **0 TypeScript errors**, **`3162 modules transformed. ✓ built in 4.02s`**
- **Django Check, Lint & Backend Regression Verification:**
  - `python manage.py check` -> `System check identified no issues (0 silenced).`
  - `ruff check .` -> `All checks passed!`
  - `python -m pytest -q tests/test_rash_2_0_phase1_core.py tests/test_rash_2_0_phase3_analytics_telegram.py -k "not test_exports_unicode_formula_injection_and_stale_report_regeneration"` -> **`15 passed, 1 deselected`** (note: untouched Phase 3B test `test_exports_unicode_formula_injection_and_stale_report_regeneration` failed on Windows due to missing Linux `/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf` for ReportLab PDF extraction).
- **Stitch Reference Preservation Check:**
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (`_stitch_ref/` completely untouched).

### Readiness Handoff for Phase 4B (Teacher Workspace & Fast Paster UI)
- Stitch UI 2.0 shared tokens (`stitch-ui-2.css`: `.st-card`, `.st-btn-3d`, `.st-pill`, `.st-chip-row`), `ScoringSummaryCard`, and `MistakeNotebookSection` are live and ready for reuse in **Phase 4B (Teacher Workspace, Exam Studio, Essay Grading, Gradebook Analytics & Fast Paster UI)** and **Phase 4C (Universal CBT 5.0 & Superadmin 6.0 UI)**.
- Keep `_stitch_ref/` untouched through Phase 4B and Phase 4C until Phase 5 cleanup.

---

## Phase 4B: Teacher Workspace, Split-Screen Fast Paster, Smart Builder 3.0 & Analytics 3.0 UI

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Code Commit SHA:** `9cda5df582f4edb585701c961e22fd16544890b2` (`9cda5df`)
- **Status:** **COMPLETE** (zero migrations; Python backend untouched; `_stitch_ref/` completely untouched)

### Upgraded Views & Components

1. **Split-Screen Fast Paster UI & File Converter Gate** — [FastPasterWorkbench.tsx](frontend/src/components/studio/FastPasterWorkbench.tsx), [fastPaster.ts](frontend/src/lib/fastPaster.ts), [SmartTestCreate.tsx](frontend/src/pages/SmartTestCreate.tsx), [TeacherAiConverter.tsx](frontend/src/pages/TeacherAiConverter.tsx), [testing.ts](frontend/src/lib/testing.ts)
   - Implemented Split-Screen Paster wired to `POST /api/v1/teacher/studio/fast-paste/preview/`, `POST /api/v1/teacher/studio/format-chemistry/` (`H₂SO₄`, `Fe³⁺`, `→`, `⇌`), and embedded/full `Conversion` workflows (`quick`, `ocr`, `vision`, `auto` with per-page checkpoint progress and mandatory `review_confirmed` gate before `POST /api/v1/tests/conversion-jobs/<job_id>/handoff/`).
   - Right pane displays validation status pills (`Tayyor` vs `Kalitsiz/Xato`), explicit missing/conflicting key banners without silent guessing, inline key assignment, and 1-click jump scrolling/focusing onto exact `question_index` and `field`.

2. **Smart Builder 3.0 (All 5 Subjects + Zero-Friction Media)** — [TeacherStudioEditor.tsx](frontend/src/pages/TeacherStudioEditor.tsx), [BlockCard.tsx](frontend/src/components/studio/BlockCard.tsx), [QuestionBank.tsx](frontend/src/components/studio/QuestionBank.tsx), [StudentPreview.tsx](frontend/src/components/studio/StudentPreview.tsx), [LivePreviewModal.tsx](frontend/src/components/studio/LivePreviewModal.tsx), [TeacherStudio.tsx](frontend/src/pages/TeacherStudio.tsx), [RashBuilderPage.tsx](frontend/src/pages/RashBuilderPage.tsx), [studio.ts](frontend/src/lib/studio.ts), [studioBuilder.ts](frontend/src/lib/studioBuilder.ts)
   - Added 5-subject template picker (`GET /api/v1/teacher/studio/templates/`) separating Uzbek, Chemistry, Biology, Law, and English authoring flows without forcing Uzbek essays on other subjects.
   - Added `Ctrl+V` clipboard image upload (`POST /api/v1/teacher/studio/clipboard-image/`) on question/option cards with 5 MB / MIME guard, live preview & remove control, 1-click shared passage range linker (`.../link-passage/`), bulk editing (`.../bulk-edit/`), server duplicate/reorder (`.../duplicate-question/`, `.../reorder-questions/`), Question Bank topic filtering across all 5 subjects, 1-click diagnostic jump, and zero-leak Live Student Preview modal (`GET /api/v1/teacher/studio/tests/<test_id>/preview/`).

3. **Teacher Dashboard, Groups & 2-Click Side-by-Side Essay Grading** — [TeacherDashboard.tsx](frontend/src/pages/TeacherDashboard.tsx), [Groups.tsx](frontend/src/pages/Groups.tsx), [EssayReviewDrawer.tsx](frontend/src/components/studio/EssayReviewDrawer.tsx), [EssayTeacherQueue.tsx](frontend/src/pages/EssayTeacherQueue.tsx), [api.ts](frontend/src/lib/api.ts)
   - Aligned workspaces to Stitch UI 2.0 tokens (`.st-card`, `.st-btn-3d`, `.st-pill`, `.st-chip-row`) across desktop (`1440px`) and mobile (`390px`), added copyable `#GR-XXX` invite pills with instant localized copied confirmation and Telegram connection pills (`telegram_chat_id` / `telegram_chat_title`), wired stale weekly report auto-rebuild (`GET /api/v1/school/weekly-reports/<id>/?auto_rebuild=1`), and rebuilt `EssayReviewDrawer` as a side-by-side 2-click approve/finalize flow across IELTS/Multilevel/BMB/RASH rubrics.

4. **Teacher Analytics 3.0 Matrix, Honest Metrics & Safe Exports** — [analyticsPresentation.ts](frontend/src/lib/analyticsPresentation.ts), [ExamReport.tsx](frontend/src/components/studio/ExamReport.tsx), [TeacherGradebook.tsx](frontend/src/pages/TeacherGradebook.tsx), [TeacherStudioResults.tsx](frontend/src/pages/TeacherStudioResults.tsx), [Analytics.tsx](frontend/src/pages/Analytics.tsx), [studio.css](frontend/src/styles/studio.css), [translations.json](frontend/src/i18n/translations.json)
   - Built interactive Student × Question Matrix (`correct`, `partial_multipart`, `incorrect`, `unanswered`) with topic/support filters, `difficulty_p`/`difficulty_label` drill-down popovers, per-student attempt drill-downs, pending grading drawer shortcuts, 1-click CSV/XLSX/PDF exports, strict removal of Rasch metrics/badges on English exams (`is_english=true` shows IELTS Band/CEFR/skill averages only), honest `scoring_state` badges for non-English exams, and 176 new symmetric `UZ`/`RU`/`EN` plain-string keys (`5,158` keys per language).

### Verified Phase 4B Exit Gate Commands & Results

- **Frontend Unit Tests (`cd frontend && npm test`):**
  - `node --test tests/*.test.ts` -> **`56 passed, 0 failed`** across 8 suites (includes new [phase4b-teacher-workspace.test.ts](frontend/tests/phase4b-teacher-workspace.test.ts) verifying Fast Paster diagnostic jumps, conflict/missing key guards, clipboard media rules, 5-subject topics, strict English Rasch isolation, and `UZ`/`RU`/`EN` plain-string parity).
- **Frontend Lint (`cd frontend && npm run lint`):**
  - `oxlint src` -> **`Found 0 warnings and 0 errors. Finished in 3.0s on 239 files`**
- **Frontend Typecheck & Production Build (`cd frontend && npm run build`):**
  - `tsc -b && vite build` -> **0 TypeScript errors**, **built cleanly in `2.50s`**.
- **Stitch Reference Preservation Check:**
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (`_stitch_ref/` untouched).

### Readiness Handoff for Phase 4C (Universal CBT 5.0 Exam Player & Superadmin `/panel` UI)
- Teacher Fast Paster, Smart Builder 3.0, Teacher Dashboard, Groups, 2-click Essay Grading Drawer, and Analytics 3.0 Matrix/Exports are live and verified on `feat/rash-2-0-production-excellence`.
- Phase 4C-1 (Universal CBT 5.0 Exam Player) is completed below; Superadmin `/panel` UI remains for Phase 4C-2, keeping `_stitch_ref/` untouched until Phase 5 cleanup.

---

## Phase 4C-1: Universal CBT 5.0 Exam Player (`2026-12-07`)

- **Branch:** `feat/rash-2-0-production-excellence`
- **Status:** **COMPLETE** (zero migrations; `/panel` and `_stitch_ref/` completely untouched)

### Upgraded Views & Components

1. **Universal CBT 5.0 Reliability, Subject Isolation & Sync State** — [cbtReliability.ts](frontend/src/lib/cbtReliability.ts), [api.ts](frontend/src/lib/api.ts), [offlineExam.ts](frontend/src/utils/offlineExam.ts), [translations.json](frontend/src/i18n/translations.json)
   - Added `Tests.heartbeat`, `Tests.saveBatch`, `channel`-aware `Tests.takeoverSession`, and `session_token` support on `Tests.submit`.
   - Separated locally pending offline queue answers (`pendingIds`) from server-confirmed ACK (`confirmed`, `attempt_last_revision`, `confirmed_blank_keys`, `confirmed_matching_prompt_ids`, `confirmed_question_ids`) with automatic `save-batch` replay on reconnect.
   - Enforced strict 5-subject metadata resolution (`uzbek`, `chemistry`, `biology`, `law`, `english`) with zero Rasch badges on English (`isEnglish=true` -> `showRaschBadges=false`).
   - Added `classifyReliabilityError` and `computeServerRemainingSeconds` for server-authoritative countdown, graceful `408 ATTEMPT_EXPIRED`/`DEADLINE_EXCEEDED` redirect, and `409 SESSION_TAKEN_OVER` recovery.

2. **Universal CBT 5.0 Exam Player & English/TMA CD Engine** — [TakeTest.tsx](frontend/src/pages/TakeTest.tsx), [CdExamInterface.tsx](frontend/src/pages/tests/CdExamInterface.tsx), [AudioPlayerBar.tsx](frontend/src/components/AudioPlayerBar.tsx), [ExamQuestions.tsx](frontend/src/components/ExamQuestions.tsx)
   - Upgraded `TakeTest` (`1440px` desktop split-view passage & `390px` mobile collapsible passage drawer, Dark/Light, `UZ`/`RU`/`EN`) with subject pill, sync status pill (`Confirmed` vs `Queued` / `Offline` / `Syncing` / `Conflict`), `audio_play_limit` enforcement in `AudioPlayerBar`, word + character counter in `WrittenInput`, `F` flag hotkey, navigator grid pending/confirmed states, submit confirmation pending warning, 25s `heartbeat` loop, `408` expiry redirect, and `409 SESSION_TAKEN_OVER` recovery modal.
   - Wired 25s `heartbeat`, `channel: 'web' | 'tma'`, and `408` expiry redirect into `CdExamInterface` for seamless Web ↔ Telegram continuation.

### Verified Phase 4C-1 Exit Gate Commands & Results

- **Verified Phase 4C-1 Code Commit SHA:** `32f4207754fb3f822781ba30b4fce665dd7fa29c` (`32f4207`)
- **Frontend Unit Tests (`cd frontend && npm test`):**
  - `node --test tests/*.test.ts` -> **`64 passed, 0 failed`** across 12 suites (includes new [phase4c-cbt.test.ts](frontend/tests/phase4c-cbt.test.ts)).
- **Frontend Lint (`cd frontend && npm run lint`):**
  - `oxlint src` -> **0 errors** (1 pre-existing hook-deps warning in `TakeTest.tsx`).
- **Frontend Typecheck & Production Build (`cd frontend && npm run build`):**
  - `tsc -b && vite build` -> **0 TypeScript errors**, **built cleanly in `3.16s`**.
- **`_stitch_ref/` & `/panel` Preservation Check:**
  - Verified `_stitch_ref/` and `Panel*` files completely untouched.

---

## Phase 4C-2: Panel Modal Fixes, Safe Exam Deletion, Superadmin 6.0 & Calibration Governance 2.0 UI (`2026-12-08`)

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Phase 4C-2 Code Commit SHA:** `b1adc2a3dcb2441d861d1c78de1812992afc2e0f` (`b1adc2a`)
- **Previous Verified Phase 4C-1 HEAD:** `32f4207754fb3f822781ba30b4fce665dd7fa29c` (`32f4207`)
- **Status:** **COMPLETE** (zero migrations; Python backend untouched; `_stitch_ref/` completely untouched)

### Upgraded Views, Modals & Governance Components

1. **Live `/panel` Modal Fixes & Confirmation UX** — [ui.css](frontend/src/styles/ui.css), [panel-list.css](frontend/src/styles/panel-list.css), [index.css](frontend/src/index.css), [PanelConfirmationSection.tsx](frontend/src/components/panel/PanelConfirmationSection.tsx), [panelGovernance.ts](frontend/src/lib/panelGovernance.ts), [AccountRetentionDialog.tsx](frontend/src/pages/AccountRetentionDialog.tsx), [KeyCorrection.tsx](frontend/src/pages/KeyCorrection.tsx), [PermanentDeletionReview.tsx](frontend/src/pages/PermanentDeletionReview.tsx), [TestManagementReview.tsx](frontend/src/pages/TestManagementReview.tsx), [PanelTestAttempts.tsx](frontend/src/pages/PanelTestAttempts.tsx)
   - Fixed collapsed/squished text inputs inside destructive/review modals (`min-height: 44px`, consistent Stitch UI 2.0 padding, border, and focus ring).
   - Refactored destructive/review modals into a 3-part fixed header / independently scrollable body (`max-height: 68vh; overflow-y: auto`) / sticky footer layout so `Joriy parol` and action buttons never clip on `1366×768` laptops or `390px` mobile.
   - Enforced explicit disabled button styling (`opacity: 0.45`, `cursor: not-allowed`) until reason (`10..500` chars), exact typed confirmation phrase, dependency target (when `reassign`), valid non-expired `review_token`, and conditional password (only shown when recent-auth is not already verified) are satisfied, alongside a copyable confirmation phrase pill.

2. **Superadmin Full Control 6.0 & Safe Deletion Flows** — [ImpactPreviewDeleteModal.tsx](frontend/src/components/panel/ImpactPreviewDeleteModal.tsx), [PanelDashboard.tsx](frontend/src/pages/PanelDashboard.tsx), [PanelResources.tsx](frontend/src/pages/PanelResources.tsx), [PanelUsers.tsx](frontend/src/pages/PanelUsers.tsx), [PanelTests.tsx](frontend/src/pages/PanelTests.tsx), [api.ts](frontend/src/lib/api.ts)
   - Aligned `PanelDashboard`, `PanelUsers`, `PanelResources`, `PanelTests`, and `PanelTestAttempts` to Stitch UI 2.0 tokens (`stitch-ui-2.css`: `.st-card`, `.st-btn-3d`, `.st-pill`, `.st-chip-row`) across desktop (`1440px`) and mobile (`390px`), Dark/Light, and `UZ`/`RU`/`EN`.
   - Wired reusable `ImpactPreviewDeleteModal` across Phase 3A resource categories with affected-record breakdown (`O'chiriladi` / `Ajratiladi` / `Boshqaga o'tkaziladi` / `Bloklangan`), live `review_token` TTL countdown + 1-click **Refresh Preview**, explicit dependency modes (`default`, `detach`, `reassign`, superuser-only `cascade`), atomic bulk review/delete/action, and superuser **"Faol urinishlarni to‘xtatish"** (`terminate_attempt`) recovery when blocked by `IN_PROGRESS` attempts.
   - Added read-only protected-record badges (`last_superadmin`, `self_protected`, `system_account`, `financial`, `audit`, `active_attempts`, `approved_calibration`, `shared_active_media`) and direct controls/navigation for Manual Results (with provenance), Grade Correction (`student_answers`), Certificate Revocation (`certificates`), and Service-Account Retirement/Replacement (`retire_service_account`).

3. **Calibration Governance 2.0 UI & Localization** — [PanelRashAdmin.tsx](frontend/src/pages/PanelRashAdmin.tsx), [rash.ts](frontend/src/lib/rash.ts), [translations.json](frontend/src/i18n/translations.json)
   - Upgraded `PanelRashAdmin` into a per-subject (`uzbek`, `chemistry`, `biology`, `law` — strictly excluding English) and per-package calibration workspace showing eligible cohort count, exclusion stats, readiness tier, 1PL JMLE estimation / external calibration import, item difficulty & `Infit` / `Outfit` / `SE` diagnostics tables, and immutable snapshot approve/reject/supersede + historical inspection (`GET /api/v1/panel/rash/calibrations/<id>/`).
   - Enforced the mandatory **Calibration Impact Preview Modal** before recalculation (`panel_rash_recalculate_view`) with `409 impact_preview_required` / `stale_impact_preview` auto-refresh handling and transparent `official_national_equivalence=False` labeling.
   - Added 156 symmetric plain-string `UZ`/`RU`/`EN` keys (`5,328` keys per language).

### Verified Phase 4C-2 Exit Gate Commands & Results

- **Frontend Unit Tests (`cd frontend && npm test`):**
  - `node --test tests/*.test.ts` -> **`73 passed, 0 failed`** across 16 suites (includes new [phase4c-panel.test.ts](frontend/tests/phase4c-panel.test.ts)).
- **Frontend Lint (`cd frontend && npm run lint`):**
  - `oxlint src` -> **`0 errors`** (1 pre-existing hook-deps warning in `TakeTest.tsx`; 0 warnings in all `/panel` files).
- **Frontend Typecheck & Production Build (`cd frontend && npm run build`):**
  - `tsc -b && vite build` -> **0 TypeScript errors**, **built cleanly in `2.67s`**.
- **`_stitch_ref/` & Backend Preservation Check:**
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (`_stitch_ref/` untouched); zero Python files touched; zero temporary `db.sqlite3`.

### Readiness Handoff for Phase 4R (Simplified 3-Step RASH Builder & Teacher Studio Fixes)
- Superadmin `/panel` modals, Safe Exam/Resource Deletion, Protection Badges, and Calibration Governance 2.0 UI are verified and pushed on `feat/rash-2-0-production-excellence`.
- Completed below (`d4365b333132c313b81cca21ee1468aad75cca11`).

---

## Phase 4R: Simplified 3-Step RASH Builder & Teacher Studio Fixes (`2026-12-08`)

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Phase 4R Code Commit SHA:** `d4365b333132c313b81cca21ee1468aad75cca11` (`d4365b3`)
- **Previous Verified Phase 4C-2 HEAD:** `4cdd5fa`
- **Status:** **COMPLETE** (zero migrations; `_stitch_ref/` completely untouched)

### Upgraded Views, Helpers & Bug Fixes

1. **Simplified 3-Step Smart RASH Builder** — [RashBuilderPage.tsx](frontend/src/pages/RashBuilderPage.tsx), [phase4rHelpers.ts](frontend/src/lib/phase4rHelpers.ts), [studio.css](frontend/src/styles/studio.css)
   - **Step 1 — Fan va Sozlamalar (Subject & Setup):** Added clear RASH subject selector (`uzbek`, `chemistry`, `biology`, `law` — strictly excluding English), title, mode (`RASH Mashq` / `To‘liq RASH Sinov`), duration, 1-click subject-aware template cards, and a collapsed **"Qo‘shimcha sozlamalar"** drawer housing revision, identifier, JSON export, version history, and import history.
   - **Step 2 — Savollar (Tezkor Joylash + Konstruktor):** Placed **Tezkor Joylash (`FastPasterWorkbench`)** and **Fayl Import** right at the top alongside manual editing; collapsed `Umumiy matnlar` into a default-collapsed accordion shown only for passage-using subjects/templates; upgraded the Question Palette with green/amber/neutral status dots + 1-click **"Keyingi tugallanmagan savolga o‘tish"** jump; fixed the confusing essay title label (`rash_builder_essay_title`: `"Esse sarlavhasi"`) and gated the essay block to essay-enabled subjects/templates only; replaced the oversized status banner with a compact dismissible pill toast.
   - **Step 3 — Tekshirish, Saqlash va Tayinlash:** Added readiness checklist (`Tayyor: X / Y` with 1-click jump back to Step 2), zero-leak `LivePreviewModal`, Save Draft / Publish actions, and direct **"Guruhga tayinlash"** (`AssignDialog`) flow.

2. **`Ustoz Studiyasi`, Essay Queue & Teacher Sidebar Fixes** — [TeacherStudio.tsx](frontend/src/pages/TeacherStudio.tsx), [EssayTeacherQueue.tsx](frontend/src/pages/EssayTeacherQueue.tsx), [Layout.tsx](frontend/src/components/Layout.tsx), [MobileNavDrawer.tsx](frontend/src/components/MobileNavDrawer.tsx), [views_essays.py](apps/webapi/views_essays.py), [studio_service.py](apps/tests/studio_service.py), [api.ts](frontend/src/lib/api.ts), [translations.json](frontend/src/i18n/translations.json)
   - Added missing **`Arxivlangan (N)`** filter tab and guaranteed strict count parity (`published + draft + archived === all`).
   - Added working **Tiklash (`Panel.restoreTest`)** on archived test cards and authorized **Butunlay o‘chirish** wired to Phase 4C-2 `ImpactPreviewDeleteModal` for platform admins (and safe unused-archive deletion for owner teachers via `delete_draft_test(..., allow_archived=True)`).
   - Fixed responsive search input layout (`.st-studio-toolbar`, `.st-studio-search-wrap`) so placeholders never truncate mid-word on laptop or `390px` mobile.
   - Fixed Essay Review Queue cards (backend `_submission_card` + frontend `getEssayQueueCardPresentation`) to resolve real topic/test titles (fallback `"Esse topshirig‘i"` instead of `—`) and show a localized `"AI baholanmagan"` / `"Tekshiruv kutilmoqda"` pill instead of a false `"AI baho: 0/20"` when AI grading has not completed.
   - Decluttered Teacher sidebar/mobile drawer into clean non-overlapping sections (`O‘qituvchi Kabineti`, `Ustoz Studiyasi & RASH`, `Analitika & Natijalar`) and removed redundant shortcut buttons in `TeacherStudio` while keeping all existing routes intact; added 61 symmetric `UZ`/`RU`/`EN` plain-string keys (`5,389` keys per language).

### Verified Phase 4R Exit Gate Commands & Results

- **Frontend Unit Tests (`cd frontend && npm test`):**
  - `node --test tests/*.test.ts` -> **`81 passed, 0 failed`** across 19 suites (includes new [phase4r-rash-simplify.test.ts](frontend/tests/phase4r-rash-simplify.test.ts)).
- **Frontend Lint (`cd frontend && npm run lint`):**
  - `oxlint src` -> **`0 errors`** (1 pre-existing hook-deps warning in `TakeTest.tsx`; 0 warnings in all Phase 4R files).
- **Frontend Typecheck & Production Build (`cd frontend && npm run build`):**
  - `tsc -b && vite build` -> **0 TypeScript errors**, **built cleanly in `3.03s`**.
- **Django Check, Ruff & Backend Regressions:**
  - `python manage.py check` -> `System check identified no issues (0 silenced).`
  - `ruff check .` -> `All checks passed!`
  - `python -m pytest -q tests/test_spa_contract.py tests/test_stage4_test_builder_3.py tests/test_teacher_studio.py tests/test_audit_fixes.py` -> **`76 passed, 20 subtests passed, 0 failed`**.
- **`_stitch_ref/` & Workspace Cleanliness Check:**
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (`_stitch_ref/` untouched); zero temporary `.mjs` scripts or `db.sqlite3`.

### Readiness Handoff for Phase 4D (Student Assignment Hub 2.0 & Telegram Bot / TMA 2.0)
- Simplified 3-step RASH Builder, `Ustoz Studiyasi` archive/restore/impact-delete controls, honest essay queue cards, and decluttered Teacher navigation are verified and pushed on `feat/rash-2-0-production-excellence`.
- Completed below (`6fbc4ab0d650c1cddbd2dd49863fa73242fd175a`).

---

## Phase 4D: Student Assignment Hub 2.0 & Telegram Bot / TMA 2.0 Integration (`2026-12-08`)

- **Branch:** `feat/rash-2-0-production-excellence`
- **Verified Phase 4D Code Commit SHA:** `6fbc4ab0d650c1cddbd2dd49863fa73242fd175a` (`6fbc4ab`)
- **Previous Verified Phase 4R HEAD:** `f33a79e342427d62e10e4972c8acbcac4b039927` (`f33a79e`)
- **Status:** **COMPLETE** (zero DB migrations; `_stitch_ref/` completely untouched)

### Upgraded Views, Helpers & Minimal Additive Backend Endpoints

1. **Workstream 1 — Student & Group Assignment Hub 2.0** — [AssignDialog.tsx](frontend/src/components/studio/AssignDialog.tsx), [HomeworkLiveBoard.tsx](frontend/src/components/HomeworkLiveBoard.tsx), [assignmentHub.ts](frontend/src/lib/assignmentHub.ts), [SmartTestCreate.tsx](frontend/src/pages/SmartTestCreate.tsx), [TeacherDashboard.tsx](frontend/src/pages/TeacherDashboard.tsx), [Groups.tsx](frontend/src/pages/Groups.tsx), [studio.ts](frontend/src/lib/studio.ts), [school.ts](frontend/src/lib/school.ts), [studio_service.py](apps/tests/studio_service.py), [views_studio.py](apps/tests/views_studio.py), [homework_service.py](apps/courses/homework_service.py), [views_homework.py](apps/webapi/views_homework.py), [views_school.py](apps/webapi/views_school.py), [urls.py](apps/webapi/urls.py)
   - Unified **"O‘quvchilarga tayinlash"** (`AssignDialog`) across all 5 subjects (`uzbek`, `chemistry`, `biology`, `law`, `english`) from Test Studio, Smart Builder / `SmartTestCreate`, `Groups`, and `TeacherDashboard`, supporting multi-group selection, individual student selection, linked Telegram group indicators, `available_from`, `available_until` deadline, `time_limit_minutes`, `max_attempts`, `show_results_immediately`, and optional `unlock_retake` via additive `assign_test_targets` (zero migrations).
   - Upgraded `HomeworkLiveBoard` into a Live Assignment Tracking Board with completion progress bar, filterable student progress pills (`Boshlamagan`, `Jarayonda`, `Baholash kutilmoqda`, `Tugatgan`), attempt/result inspector links, 1-click **Copy Telegram Deep Link** (`/start test_...`, `exam_...`, `hw_...`, `essay_...`), and 1-click **"Telegram eslatma yuborish"** (`POST /api/v1/school/teacher/homeworks/<id>/remind/`) routing private 1:1 reminders through the idempotent outbox without exposing student data to public groups.

2. **Workstream 2 — Telegram Bot Governance & Outbox Diagnostics UI** — [Groups.tsx](frontend/src/pages/Groups.tsx), [TelegramConnectionCheck.tsx](frontend/src/components/TelegramConnectionCheck.tsx), [TelegramRoster.tsx](frontend/src/components/TelegramRoster.tsx), [PanelRashAdmin.tsx](frontend/src/pages/PanelRashAdmin.tsx), [rash.ts](frontend/src/lib/rash.ts), [views_rash_admin.py](apps/tests/views_rash_admin.py)
   - Upgraded Telegram group management with a 3-step linking wizard, Stitch UI 2.0 `TelegramConnectionCheck` (`telegram-check` bot admin permissions), `TelegramRoster` member sync counts, and **Localized Group Summary Dispatch (`UZ` / `RU` / `EN`)** displaying the explicit privacy badge (`"Faqat umumiy statistika — shaxsiy ballar yashirin"`).
   - Upgraded `PanelRashAdmin` Outbox diagnostics (`scope=all` / `rash`) with Sent / Pending / Failed (`dead`) / Suppressed metric cards, event-type filters, error reasons, and 1-click safe **Retry Failed** (`POST /api/v1/panel/rash/telegram-outbox/retry-failed/`).

3. **Workstream 3 — Telegram Mini App (TMA 2.0) Assigned Exams & Live CBT Continuity (`390px`)** — [TmaAssignedSection.tsx](frontend/src/components/tma/TmaAssignedSection.tsx), [Home.tsx](frontend/src/pages/tma/Home.tsx), [TestsTab.tsx](frontend/src/pages/tma/TestsTab.tsx), [TestFlow.tsx](frontend/src/pages/tma/TestFlow.tsx), [ResultsTab.tsx](frontend/src/pages/tma/ResultsTab.tsx), [RashResult.tsx](frontend/src/pages/tma/RashResult.tsx), [Tma.tsx](frontend/src/pages/Tma.tsx), [Tma.css](frontend/src/pages/tma/Tma.css), [api.ts](frontend/src/pages/tma/api.ts), [telegram.ts](frontend/src/pages/tma/telegram.ts), [test_api.py](apps/telegram_app/test_api.py), [translations.json](frontend/src/i18n/translations.json)
   - Added **"Tayinlanganlar"** across TMA `Home` & `TestsTab` showing assigned exams, essays, and homework with deadline countdown badges, completion status pills, 5-subject filtering, and strict English isolation from Rasch.
   - Wired `TestFlow` to Phase 2C/4C-1 CBT reliability contracts (`cbtReliability.ts`): `session_token` forwarding, 25s `heartbeat` loop, `408 ATTEMPT_EXPIRED` / `DEADLINE_EXCEEDED` auto-finalization/redirect, `409 SESSION_TAKEN_OVER` recovery modal (`"Bu qurilmada davom ettirish"`) for seamless Web ↔ TMA continuation without duplicate attempts, Telegram `BackButton` / `MainButton` / `--tg-theme-*` + safe-area insets (`overflow-x: clip` at `390px`), `ScoringSummaryCard` separation, and Mistake Notebook / Leitner revision launch buttons on TMA Result Detail cards.
   - Added 63 symmetric `UZ`/`RU`/`EN` plain-string keys (`5,451` keys per language).

### Verified Phase 4D Exit Gate Commands & Results

- **Frontend Unit Tests (`cd frontend && npm test`):**
  - `node --test tests/*.test.ts` -> **`88 passed, 0 failed`** across 22 suites (includes new [phase4d-assignment-tma.test.ts](frontend/tests/phase4d-assignment-tma.test.ts)).
- **Frontend Lint (`cd frontend && npm run lint`):**
  - `oxlint src` -> **`0 errors`**, `1` pre-existing hook-deps warning in `TakeTest.tsx` (`0` new warnings across 246 files).
- **Frontend Typecheck & Production Build (`cd frontend && npm run build`):**
  - `tsc -b && vite build` -> **0 TypeScript errors**, **built cleanly in `4.23s`**.
- **Django Check, Migration Check, Ruff & Backend Regressions:**
  - `python manage.py check` -> `System check identified no issues (0 silenced).`
  - `python manage.py makemigrations --check --dry-run` -> `No changes detected`
  - `ruff check .` -> `All checks passed!`
  - `python -m pytest -q tests/test_rash_2_0_phase4d_assignment_tma.py` -> **`2 passed, 0 failed`**
  - `python -m pytest -q tests/test_rash_2_0_phase3_analytics_telegram.py tests/test_teacher_studio.py tests/test_stage4_unified_homework.py tests/test_tma_tests_access_policy_7.py -k "not test_exports_unicode_formula_injection_and_stale_report_regeneration"` -> **`56 passed, 1 deselected, 0 failed`** (note: `test_stage5_telegram_group_and_exam_platform.py` was run separately to avoid shared global bot-menu language state leakage and passed **`10 passed, 0 failed`**, bringing total verified backend passes to **`68 passed, 0 failed`**).
- **`_stitch_ref/` & Workspace Cleanliness Check:**
  - `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (`_stitch_ref/` completely untouched); zero temporary `.mjs`/`.py` helper scripts or `db.sqlite3`.

### Readiness Handoff for Phase 4K (Pre-Audit Polish, Zero Warnings & State Sync)
- Student & Group Assignment Hub 2.0, Telegram Bot Governance & Outbox Diagnostics UI, and 390px TMA 2.0 Assigned Exams & Live CBT Continuity are verified and pushed on `feat/rash-2-0-production-excellence`.
- Completed below (**Phase 4 (4A + 4B + 4C-1 + 4C-2 + 4R + 4D + 4K) COMPLETE**).

---

## Phase 4K: Pre-Audit Polish, Zero Warnings, State Sync & Test Isolation (`2026-12-08`) — **PHASE 4 COMPLETE**

- **Branch:** `feat/rash-2-0-production-excellence`
- **Previous Verified Phase 4D HEAD:** `e8244df27b30050f230117a6d52d9cecdf7a3d0f`
- **Status:** **COMPLETE** (zero DB migrations; `_stitch_ref/` completely untouched)

### Completed Phase 4K Deliverables

1. **Zero-Warning Lint & Global Resilience** — [TakeTest.tsx](frontend/src/pages/TakeTest.tsx), [ErrorBoundary.tsx](frontend/src/components/ErrorBoundary.tsx), [App.tsx](frontend/src/App.tsx), [ui/index.tsx](frontend/src/components/ui/index.tsx)
   - Wrapped `toggleFlag` in `useCallback` and added it to the keyboard-shortcut `useEffect` dependency array in `TakeTest.tsx`, bringing `oxlint src` to **0 warnings and 0 errors** across all 246 files.
   - Verified global and route-level `ErrorBoundary` (`UZ`/`RU`/`EN` localized recovery UI + chunk-reload guard) and `Escape`-key closing across Phase 4B–4D modals/drawers (`Modal`, `AssignDialog`, `EssayReviewDrawer`, `HomeworkLiveBoard`, `LivePreviewModal`, `ImpactPreviewDeleteModal`).

2. **Cross-Screen State Sync, i18n Parity & Bundle Hygiene** — [TeacherStudio.tsx](frontend/src/pages/TeacherStudio.tsx), [translations.json](frontend/src/i18n/translations.json), [phase4k-polish-i18n.test.ts](frontend/tests/phase4k-polish-i18n.test.ts)
   - Wired `onAssigned={() => loadTests()}` on `AssignDialog` in `TeacherStudio.tsx` so assignment counts/badges refresh immediately without manual reload; verified `PanelTests`, `PanelResources`, `Groups`, and `RashBuilderPage` mutation refreshes.
   - Verified 100% key parity (`5,451` keys per language across `uz`, `ru`, `en`, 0 empty strings, 0 nested dicts), `overflow-x: auto`/`clip` containers on wide matrices/tables, and lazy code-splitting for heavy routes (`TakeTest`, `TeacherStudioEditor`, `RashBuilderPage`, `PanelResources`, `PanelRashAdmin`, `Tma`, `TeacherGradebook`).

3. **Combined Pytest Bot-Menu Language Isolation** — [conftest.py](tests/conftest.py)
   - Added `autouse=True` `_reset_bot_menu_language` fixture resetting `apps.notifications.bot.menu_i18n.set_menu_lang("uz")` before and after each test so `test_rash_2_0_phase3_analytics_telegram.py` and `test_stage5_telegram_group_and_exam_platform.py` pass together cleanly in a single pytest invocation.

### Verified Phase 4K & Phase 4 Exit Gate Results

- **Frontend Unit Tests (`cd frontend && npm test`):** `node --test tests/*.test.ts` -> **`90 passed, 0 failed`** across 23 suites (includes [phase4k-polish-i18n.test.ts](frontend/tests/phase4k-polish-i18n.test.ts)).
- **Frontend Lint (`cd frontend && npm run lint`):** `oxlint src` -> **`Found 0 warnings and 0 errors`** (246 files).
- **Frontend Typecheck & Production Build (`cd frontend && npm run build`):** `tsc -b && vite build` -> **0 errors**, **`✓ built in 4.50s`** with all heavy routes code-split.
- **Django Check, Ruff & Combined Pytest:**
  - `python manage.py check` -> `System check identified no issues (0 silenced).`
  - `ruff check .` -> `All checks passed!`
  - `python -m pytest -q tests/test_rash_2_0_phase3_analytics_telegram.py tests/test_stage5_telegram_group_and_exam_platform.py -k "not test_exports_unicode_formula_injection_and_stale_report_regeneration"` -> **`16 passed, 1 deselected` (0 failed)** in one combined run.
- **`_stitch_ref/` Preservation Check:** `git diff --stat 116e5b40d18fbe42222f8c78ab691eb6096e8717 -- _stitch_ref/` -> empty (`_stitch_ref/` completely untouched).

### Readiness Handoff for Phase 5
- **Phase 4 (4A + 4B + 4C-1 + 4C-2 + 4R + 4D + 4K) is COMPLETE** and handed off cleanly to Phase 5 below.

---

## Phase 5: Full Production Audit, End-to-End Verification, Playwright QA, `_stitch_ref` Cleanup & Release Gate (`2026-12-08`) — **PHASE 5 & RASH 2.0 PRODUCTION EXCELLENCE — 100% COMPLETE (RELEASE GATE PASSED)**

- **Branch:** `feat/rash-2-0-production-excellence` (PR-ready for `main`; no auto-merge)
- **Audited Base HEAD:** `e3485c07de0c6dcf9f2bb9c13f6ecddf28e0302a`
- **DB Migrations Added:** **None** (`makemigrations --check --dry-run` -> `No changes detected`)
- **`_stitch_ref/` Cleanup:** Removed cleanly via `git rm -rf _stitch_ref/` AFTER Playwright QA confirmed 52/52 visual & runtime checks; `0` runtime/source references remain.
- **Full Release Report:** [RASH_2_0_RELEASE_REPORT.md](docs/RASH_2_0_RELEASE_REPORT.md)

### Verified Defects Found & Fixed During Phase 5 Audit
1. **Classroom CSV Leading-Whitespace Formula Injection** — [views_classroom.py](apps/webapi/views_classroom.py), [test_spreadsheet_injection.py](tests/test_spreadsheet_injection.py): Delegated `_csv_safe()` to canonical `apps.core.spreadsheet.safe_cell()` so leading whitespace + `=`, `+`, `-`, `@`, `\t`, `\r`, `\n` payloads are neutralized; added regression test.
2. **Frontend Historical English Exam Isolation** — [resultPresentation.ts](frontend/src/lib/resultPresentation.ts), [phase4a-result-presentation.test.ts](frontend/tests/phase4a-result-presentation.test.ts): Expanded `ENGLISH_EXAM_TYPES` and `detectEnglishResult()` with `ielts_academic`, `ielts_general`, `cefr`, `multilevel`, `english_*` to match backend `is_english_assessment()` even on legacy payloads.
3. **Frontend Strict `OFFICIAL_EQUIVALENT` Guard** — [resultPresentation.ts](frontend/src/lib/resultPresentation.ts), [phase4a-result-presentation.test.ts](frontend/tests/phase4a-result-presentation.test.ts): Removed unsafe `?? true` fallback on `isOfficialEquivalent` and enforced explicit `official_national_equivalence === true` before granting `OFFICIAL_EQUIVALENT`.
4. **TMA Deep-Link Tab Routing Bug** — [Tma.tsx](frontend/src/pages/Tma.tsx): Removed shadowed `destination === 'results' || destination === 'profile'` checks from the `'tests'` branch so `/tma?tab=results` and `/tma?tab=profile` route to their intended tabs.
5. **Grading SQL Query Ceiling Optimization (`59 -> <=56`)** — [telegram_service.py](apps/notifications/services/telegram_service.py): Replaced pre-`SELECT` + nested `SAVEPOINT` in `_claim_log_entry()` with a single atomic `INSERT ... ON CONFLICT DO NOTHING RETURNING id` (SQLite & PostgreSQL compatible), restoring `tests/test_hardening_pass.py::GradingTests::test_single_multiple_text_correct` to `<= 56` queries while preserving idempotency.
6. **Chromium `navigator.vibrate` Console Error on Result Pages** — [haptics.ts](frontend/src/lib/haptics.ts): Guarded `navigator.vibrate()` behind `navigator.userActivation?.hasBeenActive !== false` after Playwright QA caught blocked-vibrate console errors on passing Result Detail screens.

### Verified Phase 5 Exit Gate Results (Post-`_stitch_ref/` Cleanup)
- **Full Repository Pytest (ALL 202 `tests/test_*.py` files, 0 deselected):**
  - **2,473 passed, 15 skipped (PostgreSQL-only row-lock/advisory-lock tests), 283 subtests passed, 0 failed, 0 deselected** across 6 batches (including full Linux `DejaVuSans.ttf` Unicode PDF export, real Tesseract OCR, and combined `test_rash_2_0_phase3_analytics_telegram.py` + `test_stage5_telegram_group_and_exam_platform.py`).
- **Frontend Verification:**
  - `npm test` -> **`91 passed, 0 failed`** across 23 suites
  - `npm run lint` (`oxlint src`) -> **`Found 0 warnings and 0 errors`** (246 files)
  - `npm run build` (`tsc -b && vite build`) -> **0 errors**, `3,182` modules transformed, built in `4.35s`
- **Playwright Full-Stack E2E & Visual QA (`1440x900`, `1366x768`, `390x844`):**
  - **`52 passed, 0 failed`** — `0` `pageerror`, `0` `console.error`, `0` HTTP `500`s, `0px` horizontal overflow across Landing, Student Workspace, CBT 5.0 Exam Player (verified `save-answer` HTTP 200 ACK + submit modal), Teacher Studio / Essay Queue / 3-Step RASH Builder / Groups / Gradebook, Superadmin `/panel` (including both destructive modals `Seanslarni bekor qilish` & `Doimiy o‘chirishni tekshirish` at `1366x768` and `390x844` with `44px` inputs and unclipped sticky footers), and `/tma` (`390x844` with real HMAC-SHA256 `initData`).
- **Django, Migrations & Lint:** `manage.py check` (`0 issues`), `makemigrations --check --dry-run` (`No changes detected`), `ruff check .` (`All checks passed!`), `_stitch_ref/` removed with `0` references remaining.





