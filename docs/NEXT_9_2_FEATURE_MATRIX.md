# GRANDEC NEXT 9.2 feature matrix

Statuses: **VERIFIED** (implemented and covered by an automated test or a recorded browser check on this branch), **IMPLEMENTED** (in code, not separately verified here), **PARTIAL** (part of the scope exists), **MISSING**, **BLOCKED** (needs the owner, a device, a provider or an official document).

Scope: PR #156 (`feat/grandec-next-9-2-premium-redesign`). Sol's redesign ends at `290c8d5`; the Opus continuation starts at `cb22745`. Codex's original environment was not accessible, so any uncommitted Codex work could not be recovered. Everything below was checked against the code on the branch, not against earlier reports.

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
| Uploaded file clean-up after deletion | PARTIAL | Rows are removed; files on disk are left in place because duplicated tests may share paths |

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
| Written (essay) block in the Builder | MISSING | Uzbek task 45 is reported by the profile check and assigned through Essay Studio |
| Browser automation of drag-and-drop, keyboard ordering, bulk edit | PARTIAL | Existing real-Django Smart Builder editing and recovery journeys pass; no new drag-and-drop automation |
| Publication-to-assignment navigation | VERIFIED | Existing real-Django journey passes |

## Phases 5–8

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| Essay catalogue, assignments, timer, autosave, history, criteria, teacher review when AI fails | VERIFIED | Existing essay suites (provider failure, queue recovery, cache) pass |
| Essay criterion progress and teacher-verified label in the Uzbek center | VERIFIED | `test_uzbek_center.py` |
| Official essay rubric compatibility | BLOCKED | Official criteria not verified |
| OMR review (clear / multiple / blank / unread), no guessing, online-pipeline grading | VERIFIED | Existing `test_omr_*` suites |
| Printable papers and answer sheets | IMPLEMENTED | Existing seed and PDF tooling; not re-verified |
| Telegram Mini App design, role menus, entitlement sharing, attempt continuation | VERIFIED | Sol's work and existing suites pass |
| Bot message bodies in Russian and English | PARTIAL | Menus are localized; many message bodies remain Uzbek |
| Uzbek subject center in the Mini App | PARTIAL | The web route works inside the Mini App browser; no dedicated Mini App tile |
| Subject-specific analytics from released results | VERIFIED | Learning Path and Uzbek center |
| Physical Android and iOS Telegram | BLOCKED | Owner device testing |

## Phases 9–11

| Requirement | Status | Evidence / remaining work |
|---|---|---|
| New screens follow Design System 3.0 in both themes | VERIFIED | Screenshots in `docs/ux-evidence/next9-2-opus` |
| Full application visual sweep at 8 widths | PARTIAL | Sol's 272-combination sweep stands; new screens checked at 390 and 1366 |
| LCP below 2.5 s | PARTIAL | Not re-measured in this continuation |
| Private listening playback limits | VERIFIED | Stream refused after the allowance or the attempt; `tests/test_listening_audio_access.py` |
| PostgreSQL suite, CI and Security on the final commit | See [test results](NEXT_9_2_TEST_RESULTS.md) | |
