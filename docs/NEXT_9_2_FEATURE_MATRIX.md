# GRANDEC NEXT 9.2 feature matrix

Statuses: **VERIFIED** (implemented and covered by an automated test or a recorded browser check on this branch), **IMPLEMENTED** (in code, not separately verified here), **PARTIAL** (part of the scope exists), **MISSING**, **BLOCKED** (needs the owner, a device, a provider or an official document).

Scope: PR #156 (`feat/grandec-next-9-2-premium-redesign`). Sol's redesign ends at `290c8d5`; the Opus continuation starts at `7aa24e2`. Codex's original environment was not accessible, so any uncommitted Codex work could not be recovered. Everything below was checked against the code on the branch, not against earlier reports.

## Phase 0–1 — superadmin platform management

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| One place to manage groups, centers, branches, courses, subjects, topics, tests, questions, exam templates, assignments, essay assignments, lessons, essay and speaking topics, vocabulary packs, feedback, notifications and plans | VERIFIED | `/panel/resources`, `apps/panel/resource_center.py`; `tests/test_resource_center.py` (13 cases) |
| Users, students, teachers (edit, block, revoke, anonymize, reassign, delete unused) | VERIFIED | Existing PR #155 workflows in `/panel/users`, unchanged (`test_superadmin_account_lifecycle.py`) |
| Create / edit | VERIFIED (subjects, topics, simple fields) · IMPLEMENTED (others link to existing editors) | Whitelisted fields, model validation, audit event per change |
| Transfer ownership | VERIFIED | Same-center owner list, cross-center rejection, tests keep the existing `transfer_test_ownership` |
| Archive / restore | VERIFIED | Per-resource rule (`status` or `is_active`); plans also leave the public catalogue |
| Dependency-aware permanent deletion | VERIFIED | Django `Collector` review lists exact rows and counts by category: removed, detached, student history, financial, audit, accounts, protected, rules |
| Remedies instead of unexplained blockers | VERIFIED | Plan returns `retention` and `remedies` (archive, transfer, keep history, detach members) with localized explanations |
| Bulk deletion of archived tests and other resources | VERIFIED | `bulk-review` / `bulk-delete`, archived-only by default, max 100, per-item retention reasons |
| Reason, typed confirmation, current password, transaction, row lock, audit | VERIFIED | Password and confirmation rejected cases tested; `AdministrativeAuditEvent` `resource.*` |
| Financial, audit and academic history protected | VERIFIED | Payments, subscriptions, invoices, audit trails never deleted; attempts, results, submissions and attendance block deletion |
| Unrelated users never deleted | VERIFIED | Accounts in a review block deletion; membership rows are removed and accounts kept (API and browser test) |
| Last active superadmin, PR #155 attempt administration, regrading, voiding, anonymization | VERIFIED | Unchanged; existing suites pass |
| Browser regression for administrative deletion | VERIFIED | `e2e/real/next92-admin-uzbek.spec.ts` at 1366 light and 390 dark |
| Account anonymization from the Resource Center | PARTIAL | Available on `/panel/users`; the Resource Center does not list accounts |
| Uploaded file clean-up after deletion | VERIFIED | `cleanup_orphan_media` keeps shared and historical files; see the file cleanup guide |

## Phase 2 — Ona tili va adabiyot center

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Dedicated subject workspace | VERIFIED | `/uzbek`, `apps/tests/subject_center.py`, `tests/test_uzbek_center.py` (5); screenshots at 390/1366 both themes |
| National Certificate, attestation, topic and mock tracks | VERIFIED | Visible published Uzbek tests per assessment category, attempted flag |
| Essay studio, OMR, results, Smart Revision, Learning Path entry points | VERIFIED | Links to existing modules |
| Topic and subtopic taxonomy (grammar, spelling, punctuation, lexicology, phonetics, morphology, syntax, stylistics, literature, poetry analysis, text analysis, written expression) | VERIFIED | `TOPICS_BY_SUBJECT` extended with `grammatika`, `sheriy_tahlil`, `yozma_nutq`; `TOPIC_AREAS` roll-up |
| Admin topic management | IMPLEMENTED | `topics` resource (hierarchical `Category`) in the Resource Center. Question tagging still uses the code taxonomy |
| Weak-topic analysis, progress, history from released records only | VERIFIED | Hidden-result answers excluded in tests |
| Bookmarks | VERIFIED | `POST /api/v1/learning/bookmarks/` saves released questions into the revision deck; unreleased and foreign questions refused |
| Timed and untimed practice, explanations | IMPLEMENTED | Existing exam runner and review |

## Phase 3 — National Certificate and attestation engines

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Official specifications verified with sources and dates | VERIFIED | [Exam specifications](NEXT_9_2_EXAM_SPECIFICATIONS.md) |
| Versioned profiles for Uzbek, chemistry, biology, law, English | VERIFIED | `apps/tests/exam_profiles.py`, `tests/test_exam_profiles.py` |
| Independent National Certificate and attestation rules | VERIFIED | Separate tracks and profile objects |
| Attestation structure | BLOCKED | Only a secondary source found; labelled `practice_approximation` until the owner confirms the 2026 cycle |
| Practice scores distinguished from official results | VERIFIED | `exam_profile` on result API, results page notice, `bmb_grading.py` documented as practice bands |
| Builder profile conformance check | VERIFIED | `profile-check` endpoint and publish-step panel |
| Question types: single/multiple, matching, short, shared passages, formulas, diagrams, written | IMPLEMENTED | Existing engine (`MILLIY_SERTIFIKAT_ENGINE.md`) |
| Server timer, autosave, resume, versioning, key protection | VERIFIED | Unchanged; existing suites pass |
| Official per-task points and Uzbek essay criteria | BLOCKED | Not readable from the specification extract; not invented |

## Phase 4 — Smart Builder national edition

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Templates follow official layouts, attestation template for every subject | VERIFIED | `studioBuilder.ts`, unit tests |
| Latin and Cyrillic Uzbek, all apostrophe forms | VERIFIED | `tests/test_uzbek_import_parser.py` |
| Header-less `1-B` keys, tabular keys, `1-savol.` numbering, multiline stems | VERIFIED | Fixed in `studio_parser.py`; previously produced empty blocks or lost keys |
| 10, 40 and 100-question imports with separate key | VERIFIED | Parametrized parser test plus existing Codex import suites |
| Missing answers never invented | VERIFIED | Parser test |
| TXT, DOCX, XLSX, CSV, PDF, PPTX, JSON | VERIFIED | Existing suites and real-Django import journeys |
| Written (essay) block in the Builder | VERIFIED | `written` block with word limits and points, essay-bridge grading, pending until assessed; `tests/test_studio_written_block.py`. Rubric is a labelled GRANDEC practice configuration |
| Browser automation of Question Bank, drag-and-drop, keyboard ordering, bulk edit | VERIFIED | `e2e/real/studio-interactions.spec.ts` (real Django), including the saved result |
| Publication-to-assignment navigation | VERIFIED | Existing real-Django journey passes |

## Phases 5–8

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Essay catalogue, assignments, timer, autosave, history, criteria, teacher review when AI fails | VERIFIED | Existing essay suites (provider failure, queue recovery, cache) pass |
| Essay criterion progress and teacher-verified label in the Uzbek center | VERIFIED | `test_uzbek_center.py` |
| Official essay rubric compatibility | BLOCKED | Official criteria not verified |
| OMR review (clear / multiple / blank / unread), no guessing, online-pipeline grading | VERIFIED | Existing `test_omr_*` suites |
| Printable papers, answer sheets, separate teacher keys | VERIFIED | `apps/tests/print_service.py`, `tests/test_printable_exams.py`; rendered PDFs inspected (Latin ʻ, Cyrillic, subscripts). GRANDEC practice layouts |
| Telegram Mini App design, role menus, entitlement sharing, attempt continuation | VERIFIED | Sol's work and existing suites pass |
| Bot message bodies in Russian and English | PARTIAL | Menus and every private outbox card (results, homework, join requests, welcome, essay review, voiding, regrading, teacher summaries) follow the account language; interactive bot command replies in `handlers.py` remain mostly Uzbek |
| Uzbek subject center in the Mini App | VERIFIED | Home entry and panel (`tma/UzbekPanel.tsx`); real-Django browser test opens an assigned National Certificate test in the Mini App flow |
| Subject-specific analytics from released results | VERIFIED | Learning Path and Uzbek center |
| Physical Android and iOS Telegram | BLOCKED | Owner device testing |

## Phases 9–11

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| New screens follow Design System 3.0 in both themes | VERIFIED | Screenshots in `docs/ux-evidence/next9-2-opus` |
| Full application visual sweep at 8 widths | VERIFIED (continuation screens) | 64 combinations: Resource Center, Uzbek center, teacher report, classroom × 320–1920 px × both themes (`next92-responsive.spec.ts`); found and fixed a 768 px overflow. Sol's 272-combination sweep covers the earlier routes |
| LCP below 2.5 s | PARTIAL | Paired same-session medians: landing 2.336 s and Mini App 2.296 s meet the target; dashboard 2.576 s remains just above it ([performance report](NEXT_9_2_PERFORMANCE_REPORT.md)) |
| Private listening playback limits | VERIFIED | Stream refused after the allowance or the attempt; `tests/test_listening_audio_access.py` |
| PostgreSQL suite, CI and Security on the final commit | See [test results](NEXT_9_2_TEST_RESULTS.md) | |

## Telegram Classroom Integration 5.0

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Teacher links an authorized Telegram group, teacher ownership and Telegram administrator verified | VERIFIED | Existing `bind_telegram_group_by_code` (ownership, `get_chat_member` admin check, one chat per classroom, advisory lock) |
| Bot receives membership updates | VERIFIED | Polling (`run_bot`) requests `chat_member`; webhook mode is configured automatically at deploy. **Fixed:** the `chat_member` handler had been registered in an unused function and is now on the live application (`test_bot_application_registers_the_chat_member_handler`) | `setup_bot_webhook` and `run_all` now request `my_chat_member` and `chat_member`; previously only messages and callbacks. Requires the bot to be a group administrator |
| Student registration through the classroom deep link, secure linking of existing accounts, duplicate-account prevention | VERIFIED | Existing `/start join_<code>` and Telegram link challenge flows and suites |
| Membership verification, join/leave/removal synchronization | VERIFIED | `apps/courses/telegram_classroom.py`, `tests/test_telegram_classroom_sync.py`: verified links only, join creates one pending request, leave removes only Telegram-originated memberships and cancels pending requests |
| Never link by display name or username | VERIFIED | Unverified and unknown Telegram users stay unlinked (test) |
| Preserve manually granted memberships | VERIFIED | Manual memberships kept and flagged "left chat" (test) |
| Registered, linked and pending students known to GRANDEC | VERIFIED | Roster API `classroom/teacher/groups/<id>/telegram/` (owner/center scoped) and classroom Telegram tab |
| Historical group members | BLOCKED by design | The Bot API cannot list past members; the roster says so |
| Essay, test and homework assignment through Telegram | VERIFIED | Existing teacher Telegram assignment suites |
| Private student result notifications, retry-safe delivery | VERIFIED | Existing outbox (dedup key, leases, retries), private recipient checks |
| Authorized teacher summaries | VERIFIED | Private, deduplicated homework summary after the deadline (`TEACHER_SUMMARY`) |
| Uzbek, Russian and English messages | VERIFIED (cards, menus, help, joins, linking, permissions) · PARTIAL (248 other reply sites) | `card_i18n.py`, `bot/bot_i18n.py`, parity and functional tests; ratchet test |
| Physical Telegram clients | BLOCKED | Owner device testing |

## Advanced Exam Analytics 3.0

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Student: correct, incorrect, unanswered, partially correct | VERIFIED | `partial` status from earned points; `ResultBreakdown` component |
| Question-by-question content, permitted media, student answer, key after release, points, explanations | VERIFIED | Existing review plus release gating test; earned points now hidden until release (leak fixed) |
| Topic and section performance, teacher feedback, targeted Smart Revision | VERIFIED | Breakdown panel, `teacher_feedback` field, one-tap bookmarks of missed questions |
| Teacher: started / completed / expired / awaiting grading / not started | VERIFIED | `apps/tests/exam_analytics.py`, `tests/test_exam_analytics.py` |
| Averages, distribution, weak topics | VERIFIED | Existing item analysis (now excludes voided attempts) |
| Individual drill-down with every incorrect and unanswered question | VERIFIED | `report/students/<attempt>/` and dialog |
| Answer-option distribution, most-missed questions | VERIFIED | Report endpoint and panels |
| Individual and group PDF, XLSX, CSV | VERIFIED | Export endpoint (formula-safe cells) |
| Ownership, center isolation, answer release | VERIFIED | Owner-scoped tests, teacher-scoped groups, student 403/404 tests |

## Reliable exam finalization

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Timer expiry when the student disappears (browser, Telegram, network) | VERIFIED | One-minute `core.check_timeout_attempts`; `tests/test_exam_finalization.py` |
| Scheduled deadline | VERIFIED | New `TestAttempt.deadline` includes the test's `available_until` window |
| Resume, late autosave rejection, submit after expiry, expiry racing submit | VERIFIED | Same file; one result, at most one XP event |
| Pending subjective grading | VERIFIED | Written answers keep the attempt `pending_grading` (`test_studio_written_block.py`) |
| Voiding and regrading | VERIFIED | Voided attempts are not finalized again; PR #155 suites unchanged |
| Duplicate notification prevention | VERIFIED | Outbox dedup keys (existing suites) |

## Superadmin completion

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Accounts: edit, block, revoke, anonymize, reassign, delete unused | VERIFIED | `/panel/users` (PR #155) |
| Groups, tests, Telegram links | VERIFIED | Resource Center; audited "Unlink Telegram group" action |
| Attempts and results | VERIFIED | Listed in the Resource Center; retained as history with "void attempt" remedy; voiding and regrading in test administration |
| Classroom membership | IMPLEMENTED | Teacher and admin classroom tools; no separate Resource Center membership editor |
| Uploaded files | VERIFIED | Safe orphan cleanup (dry run default, explicit confirmation, audit) — `tests/test_media_cleanup.py` |

## Final completion round

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Security history cleanup | VERIFIED | `NEXT_9_2_SECURITY_RESOLUTION.md` outcome; hosted Security green on `48646ce` |
| Automatic Telegram webhook configuration | VERIFIED (mocked) · REQUIRES OWNER DEPLOYMENT | `ensure_telegram_webhook`, `remote-deploy.sh`, `deploy.yml`; 19 tests incl. retries, redaction, polling skip, gate script |
| Classroom permission checker | VERIFIED (mocked Bot API) · REQUIRES OWNER TELEGRAM ACCEPTANCE | `apps/courses/telegram_check.py`, `tests/test_telegram_permission_check.py` (12) |
| Bot localization | PARTIAL | Shared catalog, converted high-traffic flows; 248 Uzbek-only reply sites remain (ratchet) |
| Ona tili in the Mini App | VERIFIED | `e2e/real/tma-uzbek.spec.ts`, screenshots light/dark 390 |
| Printable exams and OMR parity | VERIFIED | Paper/sheet/key PDFs; OMR confirm grades like online. Physical camera: owner |
| Safe orphan file cleanup | VERIFIED | Service, command, read-only report; 6 tests |
| Dashboard performance | PARTIAL | Data ready 3.716 → 2.877 s, transfer −133 KiB; lab LCP 2.668 s (see performance report) |
| Visual QA at 8 widths × 2 themes | VERIFIED (continuation screens) | 96 combinations incl. Mini App home and Learning Path |
