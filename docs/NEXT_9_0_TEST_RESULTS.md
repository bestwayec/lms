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
