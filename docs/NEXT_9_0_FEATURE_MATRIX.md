# GRANDEC NEXT 9.0 feature matrix

Statuses: **VERIFIED** (implemented and covered by an automated test or a recorded browser check in this branch), **IMPLEMENTED BUT NOT FULLY VERIFIED**, **PARTIAL** (some of the requested scope exists), **BLOCKED** (needs the owner, a device or a provider). Evidence for PR #153 is in the [unified UX report](GRANDEC_UNIFIED_UX_REPORT.md). The Opus continuation (from `0a537c5`) is recorded in the [progress ledger](NEXT_9_0_PROGRESS.md#opus-continuation).

## P0 — platform management and data integrity

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Superadmin test dependency review (owner, questions, active and finished attempts, results, used vs unused assignments, blockers) | VERIFIED | `tests/test_superadmin_test_management.py`; dialog rendered at 390/1366 px, both themes |
| Test ownership transfer (same center, history kept, Studio course follows owner) | VERIFIED | Same file, including cross-center rejection |
| Remove unused assignments / detach classroom link (reason, typed confirmation, password, audit) | VERIFIED | Work with submissions or attempts is kept; Collector guard |
| Archive / restore / unpublish / new version / permanent delete from one workflow | VERIFIED | Existing endpoints reused; permanent deletion still requires the separate re-authenticated review |
| Bulk archive and eligible bulk deletion | PARTIAL | Bulk archive/restore/unpublish and draft deletion exist (Codex). Bulk deletion of *archived* tests is not offered |
| Attempt and result administration (void/regrade) | PARTIAL | Read-only gradebook and result history. No administrative void/regrade workflow |
| Published assessment versioning under active attempts | VERIFIED | `tests/test_assessment_versioning.py`: question, key, section, passage edits blocked once real attempts exist; timing/scoring locked while attempts are in progress; full-fidelity new version |
| Faithful test duplication (answer keys, config, parts, groups, passages, matching) | VERIFIED | Previously lost `correct_text`, `config`, parts/groups and crashed on matching |
| Account edit, block/unblock, session revocation, Telegram unlink, classroom transfer, subscription grant/revoke/history | VERIFIED | Codex tests in `tests/test_production_management.py` |
| Live WebSocket sessions closed on revocation | VERIFIED | `tests/test_superadmin_account_lifecycle.py` (on-commit notification and consumer close) |
| Blocked accounts rejected by bot commands | VERIFIED | Teacher group-sync, vocabulary, English and profile commands now require an active verified account |
| Student/teacher anonymization with record retention | VERIFIED | Identity removed; attempts, results, submissions, payments and audit kept; re-authentication required |
| Teacher resource reassignment before removal | VERIFIED | Classrooms, courses, tests and pending reviews move together; cross-center rejected |
| Permanent account deletion of unused accounts | VERIFIED | Codex workflow, unchanged |
| Last active superadmin protection | VERIFIED | Non-superusers cannot touch superusers; self-blocking rejected; explicit guard in the mutation lock |
| Migration rolling-deploy safety (`accounts.0030`) | VERIFIED | Reproduced IntegrityError for previous-release inserts on PostgreSQL 16; fixed by `accounts.0031` |

## Smart Builder 3.0

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Raw text, CSV/TSV, XLSX, DOCX, text PDF, PPTX import; JSON package import | IMPLEMENTED BUT NOT FULLY VERIFIED | Extractors in `apps/tests/import_extract.py`; Codex verified text, separate keys and 10/40/100 imports (85 tests) |
| MCQ, multiple correct, True/False/Not Given, matching, gap fill, short answer | VERIFIED | Codex Studio suite and parse-to-grade exercise |
| Missing/conflicting keys flagged, never invented | VERIFIED | Codex parser tests |
| Undo/redo, local draft autosave, templates | IMPLEMENTED BUT NOT FULLY VERIFIED | Present in `TeacherStudioEditor.tsx`; not re-tested here |
| Question Bank, per-subject template catalogue, drag-and-drop ordering, bulk edit | PARTIAL | Not completed in this continuation |
| Images, audio, formulas | PARTIAL | Media upload and formula text exist; not re-verified |

## Classroom 3.0

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Groups, invitations, codes, membership history, attendance | VERIFIED | Codex and existing suites |
| Teacher lesson creation, editing, scheduling, publication to a classroom | VERIFIED | `tests/test_classroom_lessons.py`; Lessons tab editor rendered at 390/1366 px |
| Protected lesson materials | VERIFIED | `lessons/attachments/` is private; authorized view; nginx denies the direct path in all configs (verifier passed on all four) |
| Homework creation, student submission, teacher review | VERIFIED | Existing homework suites |
| Classroom tabs: overview, students, tests, lessons, assignments, attendance, analytics, reports, Telegram, settings, history | IMPLEMENTED BUT NOT FULLY VERIFIED | Tabs render (screenshot); a dedicated Materials and Results tab are not separate |
| Classroom notifications | PARTIAL | Existing Telegram notifications; lesson publication does not send a new notification |

## Entitlements, billing, exam engine, Telegram

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Shared quota, assignment bypass, subject scope, expiry/revocation, concurrent starts | VERIFIED | Codex suites incl. PostgreSQL race |
| Duplicate receipt approval / subscription grant idempotency | VERIFIED | Codex tests |
| Admin plan catalogue, payment history, refund lifecycle UI | PARTIAL | Django admin and existing surfaces; no consolidated admin billing page |
| Telegram Stars purchases | BLOCKED | Needs provider credentials and owner acceptance |
| Server timing, autosave revisions, expired-attempt finalization, Mini App continuation | VERIFIED | Codex suites |
| Answer keys hidden before release | VERIFIED | `tests/test_exam_no_key_leak.py`, `tests/test_cd_mock_import.py` (existing) |
| Bot role menus and localization overhaul | PARTIAL | Pagination and handoff done (Codex); menus unchanged |
| Physical Android/iOS Telegram behaviour | BLOCKED | Owner device testing |

## Workspaces, learning path, design, performance

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Teacher metrics and scoped admin lists | VERIFIED | Codex suites |
| Admin centers/branches/groups/tests/users/feedback | IMPLEMENTED BUT NOT FULLY VERIFIED | Codex browser matrix |
| Audit log viewer in the admin UI | PARTIAL | Events are stored append-only; no viewer page |
| Smart Revision from released results | VERIFIED | Codex suites |
| Persistent learning goals, spaced repetition, difficulty progression | PARTIAL | Not implemented |
| Mobile row menus reachable above bottom navigation | VERIFIED | Bottom-sheet dropdown below 640 px; screenshot |
| Full premium redesign of all priority routes | PARTIAL | Codex fixes plus new dialogs; legacy pages still carry hard-coded copy (e.g. `PanelTests.tsx` success messages) |
| LCP below 2.5 s | BLOCKED | Not re-measured; bundle delta measured instead (see performance report) |
