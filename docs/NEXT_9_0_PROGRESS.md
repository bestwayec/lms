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
