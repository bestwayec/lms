# NEXT 10.0 test evidence

All writes used disposable databases and synthetic documents.

| Check | Evidence |
| --- | --- |
| Pytest with SQLite | 2,300 passed, 15 skipped in the branch-wide run. PostgreSQL-only race tests skip on SQLite. |
| Focused Django APIs | 39 passed covering Resource Center, conversion jobs, NEXT 9.3 document compatibility and translation parity. |
| Django test runner | 1,319 run, 3 skipped. |
| Frontend | 42 unit tests passed and the TypeScript/Vite production build completed. |
| Standard Playwright | 28 Chromium cases passed. |
| Database migrations | Both additive conversion migrations applied to a disposable SQLite database. See the draft PR checks for PostgreSQL and other CI results. |
| Security | Local Gitleaks history scan returned no leaks. Additional checks are recorded by the draft PR. |

Evidence and build checks are linked from [draft PR #158](https://github.com/bestwayec/lms/pull/158). The [device matrix](NEXT_10_0_DEVICE_MATRIX.md) gives the scope of the browser evidence. The [converter benchmark](NEXT_10_0_CONVERTER_BENCHMARK.md) records the separate quality run.
