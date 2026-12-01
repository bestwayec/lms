# GRANDEC NEXT 9.2 test results

Local runs on the Opus continuation (Python 3.13, Django 5.2, Node with the repository's lockfile). Disposable SQLite and PostgreSQL 16 databases with synthetic accounts only.

| Check | Result (head `537b29b` + docs) | First continuation | Previous (Sol) |
|---|---|---|---|
| Backend pytest, SQLite | 2,228 passed, 15 skipped, 282 subtests | 2,201 | 2,159 |
| Backend pytest, PostgreSQL 16 | 2,243 passed, 282 subtests | 2,216 | 2,174 |
| Django test runner | 1,318 run, OK, 3 skipped | 1,318 | 1,318 |
| `manage.py check`, `makemigrations --check` | No issues, no changes | — | — |
| Upgrade rehearsal (PostgreSQL 16) | v5.2.0 schema → head applies `courses.0019` and `notifications.0019`; both unapply and reapply cleanly | — | — |
| Ruff (repository) | Passed | Passed | Passed |
| Frontend type check, lint | Passed | Passed | Passed |
| Frontend unit tests | 42 passed | 42 | 41 |
| Production build | Passed | Passed | Passed |
| Standard Playwright | 28 passed | 28 | 28 |
| Real-Django Playwright | 34 passed | 32 | 26 |
| Gitleaks, working tree | No leaks found | — | — |

The first PostgreSQL run aborted when the local server lost access to its data directory inside the scratch folder (PostgreSQL log: `PANIC: could not open file "global/pg_control": Permission denied`). The cluster was recreated elsewhere and the full suite passed. This was an environment fault, not a test failure.

## New automated coverage

| File | Cases |
|---|---|
| `tests/test_resource_center.py` | 13: permissions, unknown resources, deletion with members kept, history retention and remedies, archive/restore, same-center transfer, financial retention, archived bulk deletion, bulk limits, question locking after attempts, topic create/edit/delete, subject in use, center detachment with payments kept |
| `tests/test_exam_profiles.py` | 5: sources and versions, API filter, Uzbek conformance including the written task, owner scoping, practice labels |
| `tests/test_uzbek_import_parser.py` | 16: dash keys, unknown key numbers, tabular keys, multiline stems, `1-savol.`, Cyrillic, six apostrophe forms, missing answers, 10/40/100 imports |
| `tests/test_uzbek_center.py` | 5: released-only areas, subject-specific catalogue, empty state, graded essay criteria, bookmark rules |
| `tests/test_listening_audio_access.py` | 3: allowance exhaustion, finished attempt, other student, foreign part, practice mode |
| `frontend/tests/studio-builder.test.ts` | Official chemistry layout and attestation template for every subject |
| `frontend/e2e/real/next92-admin-uzbek.spec.ts` | 6: Resource Center deletion (1366 light, 390 dark) and Uzbek center (390/1366 × light/dark) |
| `tests/test_telegram_classroom_sync.py` | 7: verified-only matching, one pending request per join, Telegram-origin removal, manual memberships kept, roster and scoping, teacher summary dedup and ru/en, localized student card |
| `tests/test_exam_analytics.py` | 6: completion states with voided excluded, option distribution and most missed, drill-down with key, CSV/XLSX/PDF, ownership, release gating of points |
| `tests/test_exam_finalization.py` | 9: disappearing student, idempotent expiry task, scheduled window, timer cap, late autosave, submit after expiry, expiry racing submit, resume, voided |
| `tests/test_studio_written_block.py` | 3: save/load round trip, word-limit validation, pending grading through the essay bridge |
| `tests/test_resource_center.py` | +2: audited Telegram unlink action, attempts retained with void remedy |
| `frontend/e2e/real/studio-interactions.spec.ts` | Keyboard and drag reordering, bulk points and duplication, Question Bank insertion, saved result read back |
| `frontend/e2e/real/next92-responsive.spec.ts` | 64 combinations: four continuation screens × 8 widths × 2 themes |

## Not run locally

- Container runtime and nginx private-media verification: run inside the hosted CI workflow (Docker build); no container or nginx files changed.
- Hosted Security fails only on the gitleaks full-history scan (seven findings of one synthetic fixture password in `9c23898`, `1c05103`, `478b497`). The approved-pending cleanup is in [the security resolution](NEXT_9_2_SECURITY_RESOLUTION.md). Hosted CI status for the final head is recorded in the PR checks.

## Final round (local, 2026-12-01)

| Check | Result | Previous round |
|---|---|---|
| Backend pytest, SQLite | 2,280 passed, 15 skipped, 282 subtests | 2,228 |
| Backend pytest, PostgreSQL 16 | 2,295 passed, 282 subtests | 2,243 |
| Django test runner | 1,318 run, OK, 3 skipped | 1,318 |
| `check`, `makemigrations --check` | No issues, no changes | — |
| Upgrade rehearsal v5.2.0 → head (PostgreSQL 16) | `courses.0019`, `courses.0020`, `notifications.0019` apply; unapply and reapply cleanly | 2 migrations |
| Ruff | Passed | Passed |
| Frontend type check, lint, unit | Passed; 42 unit tests | 42 |
| Production build | Passed | Passed |
| Standard Playwright | 28 passed | 28 |
| Real-Django Playwright | 35 passed (incl. 96-combination sweep and Mini App Ona tili) | 34 |
| Gitleaks | Working tree and branch history (`origin/main..HEAD`): no leaks | — |
| Hosted Security on rewritten head `48646ce` | Success | failed (history) |

New tests this round: `test_telegram_webhook_deploy.py` (19), `test_telegram_permission_check.py` (12), `test_bot_i18n.py` (10), `test_printable_exams.py` (5), `test_media_cleanup.py` (6), `e2e/real/tma-uzbek.spec.ts`.

Fixed during the round: `test_tma_test_start_timed_vs_untimed` depended on plan rows created by earlier tests and failed in isolation (also on the previous head); its FREE student now gets an explicit bonus test, assertions unchanged.

Container runtime verification (now also asserts the DejaVu font) and nginx private-media verification run in hosted CI; see the PR checks for the final head.
