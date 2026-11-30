# GRANDEC NEXT 9.0 test results

The [progress ledger](NEXT_9_0_PROGRESS.md) includes intermediate checks and the issues found during implementation.

| Check | Observed outcome |
|---|---|
| `ruff check .` | Passed |
| `manage.py check` and `makemigrations --check --dry-run` | Passed on the development and PostgreSQL profiles |
| Frontend `npm run lint`, `npm test`, `npm run build` | Lint and type check passed. 39 unit tests passed. Build passed. |
| Full SQLite pytest | 2,095 passed, 15 skipped. The skips require PostgreSQL. |
| Django test runner | 1,308 passed, 3 skipped out of 1,311 tests. |
| Studio imports and editor | 85 focused tests passed. Included separate keys, Uzbek Unicode, 10-, 40- and 100-question input, and multi-answer grading. |
| Standard Chromium Playwright | 23 passed during the earlier regression run |
| Real-Django Chromium Playwright | 25 passed before the final Mini App results and focus-policy changes. A dedicated 390 px Mini App test also passed with the current code, including a deep link into a web attempt and an autosaved answer visible from web. |
| Billing and Stars | 85 focused tests passed. Payment callbacks used test data. |
| PostgreSQL competing attempts | 13 focused tests passed, including the new quota race |
| Docker runtime verifier | Passed in a local image using the sandbox CA supplied through BuildKit secrets. PyAV WAV, OGG, WebM and Blob, SPA, private media and task checks passed. |
| Nginx private-media verifier | Passed against four repository configs inside a local nginx container. |
| Dependency audit | No known vulnerabilities in the resolved production requirements with the workflow's existing exclusions. Audited pinned resolutions because the host Python cannot create an ensurepip-based environment. |
| Responsive render checks | Eight widths and two themes for the sampled homework, Studio and Mini App routes. See the screenshot directory. |

Production payment providers and actual Telegram devices were outside the local test runs.

## Opus continuation run (final branch state)

Run on 2026-11-30 in this session's Linux container (Python 3.13, Node 22, PostgreSQL 16 local instance), against the final continuation commits. Earlier Codex figures above are prior evidence only.

| Check | Observed outcome |
|---|---|
| `ruff check .` | Passed |
| `manage.py check`, `makemigrations --check --dry-run` | Passed (development and PostgreSQL profiles) |
| Full SQLite pytest | **2,134 passed**, 15 skipped (PostgreSQL-only). Baseline at `0a537c5`: 2,110 passed |
| Full PostgreSQL pytest (`config.settings.postgres_test`) | **2,149 passed**, 0 skipped |
| Django test runner (`manage.py test tests`) | **1,311 tests OK**, 3 skipped |
| New continuation tests | 32: `test_assessment_versioning.py` (5), `test_superadmin_test_management.py` (7), `test_superadmin_account_lifecycle.py` (8), `test_classroom_lessons.py` (4), plus existing suites re-run |
| Frontend `npm run lint`, `tsc -b`, `npm test`, `npm run build` | Passed; 39 unit tests passed |
| Standard Playwright suite (Chromium) | **23 passed** |
| Real-Django Playwright suite (fresh `seed_e2e_journey` DB) | **26 passed** |
| New dialogs visual check | 12/12 renders (3 dialogs × 390/1366 px × light/dark): no document overflow, footer visible, no page errors |
| Migration upgrade rehearsal (PostgreSQL 16, synthetic rows) | Passed; previous-release insert verified after upgrade |
| Bandit (high severity, `apps config`) | No findings |
| pip-audit | Not rerun: no dependency files changed in the continuation |
| nginx private-media verifier | **Passed** on `deploy/nginx/nginx.conf`, `nginx-ssl.conf`, `nginx-http.conf` and root `nginx.conf` with a locally installed nginx, including the new lesson-attachment cases |
| Docker runtime verifier | Not run: no Docker daemon in this container. CI's build job runs it |
| gitleaks | Not run locally; no credential files were added |

Playwright's pinned headless shell is not installed in this container, so both suites ran with an uncommitted local config that points at the preinstalled Chromium (`/opt/pw-browsers/chromium`). The repository configs are unchanged.

## Second continuation run (final code)

| Check | Observed outcome |
|---|---|
| `ruff check .`, `manage.py check`, `makemigrations --check` | Passed |
| Full SQLite pytest | 2,150 passed, 15 skipped, 2 failed — both were translation-parity tests that caught a missing key (`studio_points`) in the new bulk toolbar. Fixed in the final commit; the parity file then passed 6/6 |
| Full PostgreSQL pytest | 2,165 passed, 2 failed — the same two parity tests, fixed as above |
| Django test runner | 1,311 run; the same 2 parity failures before the fix, then `tests.test_user_facing_messages` OK |
| New tests this round | `test_attempt_administration.py` (5), `test_studio_question_bank.py` (3), `test_billing_administration.py` (3), `test_bot_menu_i18n.py` (3), `test_learning_path.py` (4), `studio-builder.test.ts` (2) |
| Frontend lint, `tsc -b`, unit tests, build | Passed; 41 unit tests |
| Standard Playwright (Chromium) | 23 passed |
| Real-Django Playwright (fresh seed) | 26 passed |
| PostgreSQL 16 upgrade rehearsal (main → branch) | Passed; previous-release user and attempt inserts succeed after migration |
| Bandit high severity | No findings |
| Visual checks | 16 screenshots (4 pages × 390/1366 × light/dark), no overflow or page errors |

Known order-dependent pre-existing failure: running only the bot/telegram test files together fails `test_quiz_explain_callback_returns_explanation` on the committed baseline as well (AI quota state shared between files); the full suites pass it.
