# GRANDEC NEXT 9.3 test results

The release gates run locally from this branch and through the GitHub checks on [draft PR #157](https://github.com/bestwayec/lms/pull/157). Verification status is recorded below.

| Gate | Evidence |
| --- | --- |
| SQLite pytest | Full coverage run passed with 2,288 tests and 75.16% coverage before the two additional real-OCR cases. |
| Django test runner | 1,318 tests, 4 skips on the regression run. |
| PostgreSQL | Full suite and latest status are tracked by the PostgreSQL job on the draft PR. The local focused account/converter run passed all 16 cases. |
| Document converter | Nine focused tests passed, including PDF, DOCX, 120 questions over 15 pages, a 60-page boundary and real Tesseract recognition for an image and scanned PDF. |
| Frontend unit tests | 42 passed. |
| TypeScript, Ruff, frontend lint and production build | Passed locally. |
| Standard Playwright | 26 passed. |
| Real-Django Playwright | An initial Vite run timed out in three existing journeys. The capture and retest use the production build served locally with fixture Django. |
| Telegram iframe | Three Chromium checks passed against Nginx HTTPS and real Django, including the official SDK, session restoration, replay rejection and protected framing. |
| Nginx | Syntax passed for both HTTPS variants with fixture TLS files. Private media verification passed for all four configs. |
| Container | Fresh migration and runtime smoke passed on the Poppler-enabled image. The Tesseract image rebuild and language check are recorded by CI and the container verification run. |
| Security | GitHub Security and Gitleaks results are attached to the draft PR. |
| Migrations | No schema changes required. |

The hosted vision provider, actual Telegram Web clients, Windows Desktop and native Android/iOS require separate checks. The local Chromium iframe used a synthetic Web parent and a disposable signing key. Telegram's official JavaScript was used unmodified.
