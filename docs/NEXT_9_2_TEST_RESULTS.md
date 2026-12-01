# GRANDEC NEXT 9.2 test results

Local runs on the Opus continuation (Python 3.13, Django 5.2, Node with the repository's lockfile). Disposable SQLite and PostgreSQL 16 databases with synthetic accounts only.

| Check | Result | Previous (Sol) |
|---|---|---|
| Backend pytest, SQLite | 2,201 passed, 15 skipped, 282 subtests | 2,159 passed |
| Backend pytest, PostgreSQL 16 | 2,216 passed, 282 subtests | 2,174 passed |
| Django test runner | 1,318 run, OK, 3 skipped | 1,318 |
| `manage.py check` | No issues | — |
| `makemigrations --check` | No changes (no migrations added) | — |
| Ruff (repository) | Passed | Passed |
| Frontend type check (`tsc -b`) | Passed | Passed |
| Frontend lint (oxlint) | Passed | Passed |
| Frontend unit tests | 42 passed | 41 |
| Production build | Passed | Passed |
| Standard Playwright | 28 passed | 28 |
| Real-Django Playwright | 32 passed (26 existing + 6 new) | 26 |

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

## Not run locally

- Upgrade rehearsal and container runtime verification: no migrations or container changes in the continuation; rely on CI and Sol's recorded runs.
- Nginx private-media verification: no nginx change.
- Hosted CI passed on `86b3762`. The hosted Security workflow fails on the gitleaks history scan because of four synthetic fixture passwords in earlier continuation commits; see the [security report](NEXT_9_2_SECURITY_REPORT.md#automated-checks) for the owner decision.
