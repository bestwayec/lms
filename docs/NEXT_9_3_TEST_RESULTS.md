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
| Real-Django Playwright | 32 of 35 existing cases passed on the first run. The three timeouts passed independently against the production bundle and real Django. The new converter-to-student journey, mobile Arena review and deletion, and viewport/locale sweep passed locally. |
| Telegram iframe | Three Chromium checks passed against Nginx HTTPS and real Django, including the official SDK, session restoration, replay rejection and protected framing. |
| Nginx | Syntax passed for both HTTPS variants with fixture TLS files. Private media verification passed for all four configs. |
| Container | The local image with Poppler and Tesseract passed fresh migration, SPA loading, audio codecs and private-media smoke checks. The managed build used its trusted CA as a build secret. |
| Security | GitHub Security and Gitleaks results are attached to the draft PR. |
| Migrations | No schema changes required. |

The hosted vision provider, actual Telegram Web clients, Windows Desktop and native Android/iOS require separate checks. The local Chromium iframe used a synthetic Web parent and a disposable signing key. Telegram's official JavaScript was used unmodified.
