# NEXT 10.0 test evidence

All writes used disposable databases and synthetic documents.

| Check | Evidence |
| --- | --- |
| Pytest on SQLite | 2,302 passed, 15 skipped in the final full run. PostgreSQL-only race tests skip on SQLite. |
| Pytest on PostgreSQL | 2,315 passed in the stage-wide run, including concurrency regressions. The focused final Resource Center and converter run passed 25 tests. |
| Focused Django APIs | 40 passed across the Resource Center, job creation/recovery, NEXT 9.3 document compatibility and translation parity. |
| Django test runner | 1,319 run, 3 skipped. |
| Frontend | 42 unit tests passed. TypeScript and Vite production build completed. |
| Standard Playwright | All 28 Chromium browser regressions passed. |
| Real Django Playwright | The full run completed with 37 passed, 3 skipped and 1 connection failure during server reload. The failed converter journey passed in isolation. The added mobile exam-result deletion journey also passed against real Django. |
| Celery and Redis | A local worker processed two source checkpoints and applied the separate answer key. |
| Migrations | Both additive conversion migrations applied to SQLite. Migration drift check passed. |
| Security | Local Gitleaks and high-severity Bandit checks passed. The installed dependency audit found no known unignored vulnerabilities. Nginx private-media checks passed for both repository configurations. Large converter requests reached the upstream while an unrelated upload remained capped. An authenticated job passed through the TLS configuration to Django. |

## Visual evidence

The screenshots show real Chromium sessions with synthetic data. The baseline uses v5.4.0. Visual review found a selected-tab contrast issue in dark mode, an internal exam-profile value shown as text, and a breadcrumb that said Teacher dashboard. The candidate screenshots include the fixes. No horizontal overflow was detected at the captured widths.

| View | Desktop before and after | Mobile before and after |
| --- | --- | --- |
| Resource Center | [Before](ux-evidence/next10/before-control-1366.jpg) · [After](ux-evidence/next10/after-control-1366.jpg) | [Before](ux-evidence/next10/before-control-390.jpg) · [After](ux-evidence/next10/after-control-390.jpg) |
| Converter | [Before](ux-evidence/next10/before-converter-1366.jpg) · [After](ux-evidence/next10/after-converter-1366.jpg) | [Before](ux-evidence/next10/before-converter-390.jpg) · [After](ux-evidence/next10/after-converter-390.jpg) |
| Original PDF beside extract | [Candidate review](ux-evidence/next10/after-converter-source-review.jpg) | — |

The [device matrix](NEXT_10_0_DEVICE_MATRIX.md) gives the scope of the browser evidence. The [converter benchmark](NEXT_10_0_CONVERTER_BENCHMARK.md) records the separate quality run. [Draft PR #158](https://github.com/bestwayec/lms/pull/158)
