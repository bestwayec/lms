# GRANDEC RASH 2.0 — Engineering Progress Log

- **Branch**: `feat/rash-2-0-production-excellence`
- **Baseline**: `v5.6.0` (`0c89baf2d06e337594d31a78575edf5e663379d3`)
- **Last Updated**: 2026-12-05

## Workstream Checkpoints

| Workstream | Status | Verification Summary |
| --- | --- | --- |
| **A. Universal Rasch Core, Subject Architecture & Calibration Governance 2.0** | `PARTIAL` | Existing 1PL and JMLE reference tests passed. The additional PCM reference and calibration cutover tests passed. Production scoring code supports explicitly configured and calibrated PCM across four subjects. Genuine authorized cohorts and official equivalents remain open. |
| **B. Superadmin Full Control 6.0 & Derived-State Reconciliation** | `PARTIAL` | Existing backend checks cover void, XP, homework, certificates, weekly reports, calibration, manual results, media cleanup and teacher resources. Real Chromium verified selected group, individual result and account removals. Complete per-resource lifecycle acceptance remains open. |
| **C. Universal Import 3.0 & Smart Builder 3.0** | `PARTIAL` | Owner-scoped review autosave, revision checks, retained drafts after OCR, option editing, question reordering and spreadsheet provenance. The targeted backend suite passed 26 tests. A real Django and Chromium journey passed from PDF import through teacher edit, refresh, Smart Builder draft, publication, classroom assignment and student submission. |
| **D. Exam Reliability 5.0 & Universal CBT 5.0** | `PARTIAL` | The shared CBT submit path waits for an in-flight answer save. Pending writes retain session identity and their revision after refresh. The Mini App retries queued answers on reconnect. Real Django Chromium verifies the delayed-save submission path. Native client and full Listening, Writing and Speaking device coverage remain open. |
| **E. Teacher Analytics 3.0, All-Subject Centers & Telegram 6.0** | `PARTIAL` | All five centers are discoverable on the web. Four Rasch centers work inside the Mini App and link to the dedicated English center. Legacy IELTS records are grouped by exam profile without rewriting historical subject fields. Focused backend run passed 47 tests. Real Django Chromium verified center switching and a subject-scoped Learning Path. Broader analytics acceptance, bot translation and native Telegram testing remain open. |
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

