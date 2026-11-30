# GRANDEC NEXT 9.0 progress

## Phase 0

Fetched `origin/main` in `/workspace/lms`. The clean starting checkout and current main both pointed to `f7da2500c4799cd46bc836b49ec6bb06570d50b9`. Confirmed PR #153 merge ancestry with `git merge-base --is-ancestor` and created `feat/grandec-next-9-0-unified-platform` from main.

Reviewed the repository guide, CI, the unified UX report, the existing architecture and access code. The main sources of authority are Django's access policy and attempt services, the commercial entitlement service, group and homework models, and the existing React and Telegram clients.

## Phase 1

Moved web, legacy Mini App, chat and OMR start eligibility to the shared attempt path. Group assignments bypass the public quota check and are excluded from commercial quota counts. A supported, active attempt is returned before a new quota decision. Trial access can waive a commercial denial; private membership, publication and scheduling still apply. Starts serialize on the student row on PostgreSQL and the existing SQLite development transaction mode. The Mini App uses the common attempt start decision before checking renderer support.

The paid catalogue, detail and attempt service use the same subject decision. Django admin can set the coverage on existing plan rows. The API includes the access reason, allowed state, group access, quota, resume status and purchase options derived from published plan records.

Individual homework associated with a group is scoped to its recipient. Active group membership is required for new group access. Previously submitted work remains readable to its owner.

Files changed include the test access policy and visibility, web, bot and Mini App start handlers, homework recipient queries, payment plans and serialization, and their regression tests. For a live attempt the start path still requires the test to be active and any configured PIN. New attempts require current eligibility. The policy does not add commercial tiers or change prices.

### Validation log

- At the main baseline, Ruff, Django checks, migration drift check, frontend lint and production build passed. Frontend unit tests ran 39 tests and all passed.
- The first full SQLite process overlapped implementation edits. It reported 2,078 passes, 14 skips and an OMR quota-response failure. It is excluded as a clean baseline.
- Chromium Playwright regression suite passed all 23 cases. It ran the repository's standard suite, which excludes the separate real-backend config.
- Added `payments.0018_subscription_plan_test_subjects`, a reversible field addition. Empty plans keep all-subject access. Active subscriptions retain their activation snapshot. The migration applied on the local SQLite database, and Django checks and migration drift checks passed.
- Existing subscription prices and catalogue tiers are unchanged. A plan can specify a list of premium-test subject codes in Django admin. New subscriptions snapshot the list and catalogues filter by it. Expiry and revocation block new paid attempts. A student's supported active chat attempt stays resumable while the test remains active and published.
- The focused PostgreSQL run passed all 13 tests, including competing starts. The focused SQLite run passed 17 tests, with the PostgreSQL-only race skipped. The earlier full SQLite run exposed an extra Mini App entitlement query. The focused SQLite run verified the query-budget fix.
- The expanded Phase 1 SQLite slice passed 62 tests with 2 PostgreSQL-only skips. It included recipient isolation, TMA query budgets, the classroom access matrix and homework integrity.

## Phase 2

Classroom overview now lists published tests explicitly assigned to that classroom and respects the target of individual assignments. Students can open their own classroom's lesson and homework lists. Lesson text and links are read from existing Lesson and Homework records. The homework engine checks current membership, assignment state and opening time before returning lesson content. The completion action uses the existing submission endpoint. No new models were required.

Validated 70 scoped classroom, homework and tenant tests with one PostgreSQL-only skip. Frontend lint, type checking and production build passed. The teacher lesson-authoring UI, protected file attachments and the full classroom tab set remain open.

## Phase 3

The existing Studio parser, validation, editor and exam engine now preserve multiple correct options from paste and file input to the saved question and grading. Smart Paste supports unnumbered question prompts followed by choices and wrapped options. It reports conflicting answer cues and duplicate question text. Parse counts and warnings stay visible after the editor switches to the imported questions. It leaves absent or conflicting keys for teacher review.

The 85-test Studio and import run passed. It includes real 10-, 40- and 100-question UTF-8 imports, multiline options, Uzbek Unicode, a chemical formula, a separate answer key and a parse-to-publish-to-grade exercise. Frontend lint, type checking, production build and all 39 unit tests passed. Fixed the active-attempt detail check discovered in the first real browser run. The full subject template catalogue, question bank improvements, published version snapshots and the remaining editor controls are still open.

## Phases 4 and 5

Expired web, chat or Mini App starts finalize the existing timed attempt using the normal grading service and its saved answers. The Mini App opens the result for that attempt without returning an active question set. Its timer continues on the information screen and derives from elapsed wall-clock time.

The Mini App now sends changed answers to Django during the exam. It displays pending and saved states, supports retry and reload, and sends expected answer revisions to reject an overwrite after another channel saves a newer answer. Submission uses the saved server answers. Scoped local pending drafts are restored only against the same session and expected revision. The legacy runner still requires the web runner for unsupported question types.

The Phase 4 suite passed 32 tests with one PostgreSQL-only skip. The Phase 5 suite passed 29 with one PostgreSQL-only skip, including the stale Mini App write regression. Frontend lint and build passed. Updated older Studio Playwright selectors to target the document importer and exact template button. The assertions about parsing, publication, and grading were retained. The full real-backend browser rerun is in progress.

## Phase 6

Chat catalogue pages now have bounded forward/back navigation. An unsupported exam is handed off to the Mini App or the full exam runner, including when an old callback is pressed. Supported chat tests still use the same server attempt and grade once. The focused suite passed 23 tests and 10 subtests with one PostgreSQL-only skip. Wider bot menu and localization changes remain open.

## Phase 7

Bank-transfer quotes now use the active, public plan catalogue. Checkout rejects a supplied amount that differs from the current quote. Uploading a receipt leaves it pending. Reviewing a receipt preserves the configured plan and duration and retains existing approval idempotency. Unavailable card details are handled by checkout rather than replaced with a client-side card number. Existing plan prices are unchanged by the migration and by approval.

The 85-test billing and Stars suite passed. Frontend lint and build passed. Reviewed the official Telegram Stars documentation at https://core.telegram.org/bots/payments-stars. No real transaction was initiated. Provider credentials, live payment acceptance and refund acceptance remain owner-side.

## Phase 8

Teacher overview now returns database-calculated active classrooms, active students, current assignments, ungraded exams and today's result counts and average. The dashboard no longer substitutes recent results for a day with no submissions. Teacher and center-admin exam counts use their respective course and classroom scopes. The 26-test teacher workspace and tenant suite passed. Broader teacher tooling and grading acceptance remain open.

## Phases 9 to 12

- Admin exam lists filter by the effective test audience, including the legacy meaning of `STUDENTS_ONLY`. Creation and reassignment validate course scope and module ownership.
- Focus events are recorded for strict exams as advisory events. They do not change the attempt state or set a cheating flag. The stored event tail is bounded. Existing flags remain visible as historical flags.
- Revision reads are limited to the student's released results. Correct answers and explanations remain unavailable until release. New practice sets use supported questions from that result, stay private and reuse an active practice attempt on retry. Legacy generated revision tests matching the old generator's signature are made private by a data migration.
- The Mini App uses a real Results tab, retains the leaderboard, and routes valid bot test links into the authorized exam flow. Removed the legacy persistent caches that could show results or catalogues from a different login on a shared browser. Exam mode choices are localized to Uzbek, Russian and English.

The expanded cross-tenant, revision and exam-policy test slice passed 41 tests before the final additional scope assertions. The complete new SQLite and PostgreSQL runs provide the final coverage totals. The broad product requirements in the feature matrix remain open.

## Production feedback continuation

Recovered the eight existing implementation commits and uncommitted reports on the same branch. Confirmed origin/main at `f7da250` and PR #154 open. Completed controlled archived-test deletion with a transactional audit and retention checks, account privilege protection and revocation, a paginated users UI, and subscription and tuition retry protection. Added explicit workspace navigation, compact group overview and detail tabs, authoritative invite joining, shared branch and teacher dialogs, and feedback and OMR fixes.

The [production feedback report](NEXT_9_0_PRODUCTION_FEEDBACK.md) maps each request to the relevant files and validation. The original and additional scope are still tracked in the [feature matrix](NEXT_9_0_FEATURE_MATRIX.md). The first continuation PostgreSQL test run exposed a fixture that expected a one-test quota with an unlimited default. Its focused PostgreSQL rerun passed after setting that limit in the test.

For a cold browser rerun, create a disposable `E2E_DB_PATH`, migrate with `config.settings.e2e`, and run `seed_e2e_journey`. Run Django on 127.0.0.1:8000 and Vite on 127.0.0.1:5173. Set `E2E_PYTHON` to the project virtual environment's Python and use a different Playwright `--output` directory for each parallel configuration. The scripts assume a disposable test database and synthetic accounts.

## Opus continuation

### Handoff recovery

- Fetched GitHub refs on 2026-11-30. PR #155 (`feat/grandec-next-9-0-unified-platform`) was still draft at `0a537c5b3934bb8c0d171f7823ee1f4eae147856`, matching the documented handoff. No later commits existed. PR #154 was open (head `a62bd01`), not merged.
- Codex's original environment (`/workspace/lms`) is not reachable from this session. Any uncommitted Codex work there is not available and is not assumed.
- Work was done on `claude/stoic-fermi-dzfyjy`, created from the PR #155 head. After verifying that the PR branch was still at `0a537c5`, the PR branch was fast-forwarded (no force push) to the continuation head so PR #155 carries the work and its CI. Both branches point to the same commits.
- Baseline at `0a537c5`: Ruff, `manage.py check`, migration drift and the full SQLite suite (2,110 passed, 15 PostgreSQL-only skips) passed.

### Commits

| Commit | Scope |
|---|---|
| `aa0fdd8` | Lock answered assessment content; full-fidelity new versions |
| `8d0ec9e` | `accounts.0031`: DB default for `session_version`, nullable `anonymized_at` |
| `bf6fa64` | Superadmin test dependency review, ownership transfer, unused-assignment removal |
| `7bb53bc` | Account anonymization, teacher reassignment, live-socket revocation, bot active checks |
| `dbf6ce2` | Classroom lesson authoring and protected lesson materials |
| `d6983fd` | Teacher reassignment stays inside one learning center |
| `f986449` | Mobile bottom-sheet row menus; browser evidence |

### Findings fixed

1. **Data loss risk.** The admin question editor deleted and recreated questions, choices, gaps and matching rows on any test. `StudentAnswer` cascades from `Question`, so editing an answered test erased answers. Content is now locked once real attempts exist.
2. **Exam changes underneath students.** Attempt deadlines read `Test.time_limit_minutes` live. Timing and scoring changes are rejected while real attempts are in progress.
3. **Broken duplication.** `duplicate_test` referenced `MatchingPair.option` (no such field) and dropped accepted text answers, Studio config, exam parts, question groups and passage links.
4. **Deploy outage window.** `accounts.0030` left `session_version` NOT NULL without a DB default; previous-release containers failed every user insert after `migrate`. Reproduced on PostgreSQL 16, fixed by `accounts.0031`.
5. **Blocked accounts in the bot.** Several commands, including a teacher command that syncs classroom members, resolved accounts by chat ID without checking `is_active`.
6. **Public lesson files.** Lesson attachments were stored under the public `/media/` mapping.
7. **Unreachable mobile actions.** Long row menus ran under the fixed bottom navigation at 390 px.

### Migration rehearsal

Disposable PostgreSQL 16 database: migrated with `origin/main` code, seeded synthetic users, a published test, an attempt and a classroom, then migrated with this branch (`accounts.0029`–`0031`, `payments.0018`, `tests.0028`). All rows were preserved; `migrate --check` was clean; a user inserted with `main` code after the upgrade succeeded. Rolling back to `0030` reproduced the previous-release insert failure.

### Remaining work (prioritized)

1. P0: administrative attempt void/regrade workflow; bulk deletion of archived tests.
2. P1: consolidated admin billing page (plans, payment history, refunds); bot role menus and localization; audit-log viewer; lesson publication notifications.
3. P1: Question Bank, subject template catalogue, drag-and-drop ordering and bulk edit in Studio.
4. P1: persistent learning goals, spaced repetition and difficulty progression.
5. P2: LCP measurement against the PR #153 baseline; i18n of remaining hard-coded legacy copy (`PanelTests.tsx`).

### Second continuation (product completion)

| Commit | Scope |
|---|---|
| `f48e288` | Attempt review, void, regrade, answer-key correction (`tests.0029`, `notifications.0018`) |
| `edf2188` | Smart Builder: question bank, drag-and-drop/keyboard ordering, bulk edits, subject templates |
| `ca8693c` | Billing administration (`/panel/billing`) |
| `08af6c6` | Localized role menus and classroom/homework/ranking shortcuts in the bot |
| `9732a04` | Learning path: goals, weak topics, recommendations, Leitner review (`tests.0030`) |
| `92dcda1` | Entry-route chunk preload and shared streak request (measured LCP gains) |
| `11f14bd` | Classroom detail navy panels and unreadable text; screenshots |

Migration rehearsal on PostgreSQL 16 (main → branch, synthetic rows): all eight new migrations applied, rows kept, and the previous release could still insert users and attempts after the upgrade (`session_version` and `void_reason` have database defaults).

Remaining: bulk deletion of archived tests; full bot message localization; vocabulary/grammar practice inside the review deck; LCP below 2.5 s (render-blocking Telegram SDK and Google Fonts in `index.html` are the next candidates but could not be measured here because the sandbox blocks those hosts); literal colors in remaining legacy components; browser automation for the Studio editor interactions.
