# NEXT 10.0 test evidence

All writes used disposable databases and synthetic documents.

| Check | Evidence |
| --- | --- |
| Pytest on SQLite | 2,303 passed, 15 skipped in the final full run. PostgreSQL-only race tests skip on SQLite. |
| Pytest on PostgreSQL | 2,315 passed in the stage-wide run, including concurrency regressions. The focused final Resource Center and converter run passed 25 tests. |
| Focused Django APIs | 40 passed across the Resource Center, job creation/recovery, NEXT 9.3 document compatibility and translation parity. An additional focused run passed 49 converter and OCR tests, including hosted cooldown and local fallback. |
| Django test runner | 1,319 run, 3 skipped. |
| Frontend | 42 unit tests passed. TypeScript and Vite production build completed. |
| Linux container | The application image built and passed the runtime smoke test including PyAV audio decoding. The local build used the cloud environment’s TLS trust bundle for dependency downloads. |
| Standard Playwright | All 29 Chromium browser regressions passed, including selection across two passages with the same phrase. |
| Real Django Playwright | 39 real Django cases passed against a fresh database and stable server. All three Telegram framing cases skipped by the default configuration passed separately against local TLS with the official Web App SDK and a synthetic signing fixture. |
| Celery and Redis | A local worker processed two source checkpoints and applied the separate answer key. |
| Migrations | Both additive conversion migrations applied to SQLite. Migration drift check passed. |
| Security | Local Gitleaks and high-severity Bandit checks passed. The installed dependency audit found no known unignored vulnerabilities. Nginx private-media checks passed for both repository configurations. Large converter requests reached the upstream while an unrelated upload remained capped. An authenticated job passed through the TLS configuration to Django. |

## Visual evidence

The screenshots show real Chromium sessions with synthetic data. The baseline uses v5.4.0. Visual review found a selected-tab contrast issue in dark mode, an internal exam-profile value shown as text, and a breadcrumb that said Teacher dashboard. The candidate screenshots include the fixes. No horizontal overflow was detected at the captured widths.

| View | Desktop before and after | Mobile before and after |
| --- | --- | --- |
| Resource Center | [Before](ux-evidence/next10/before-control-1366.jpg) · [After](ux-evidence/next10/after-control-1366.jpg) | [Before](ux-evidence/next10/before-control-390.jpg) · [After](ux-evidence/next10/after-control-390.jpg) |
| Converter | [Before](ux-evidence/next10/before-converter-1366.jpg) · [After](ux-evidence/next10/after-converter-1366.jpg) | [Before](ux-evidence/next10/before-converter-390.jpg) · [After](ux-evidence/next10/after-converter-390.jpg) |
| Exam result deletion review | — | [Candidate review](ux-evidence/next10/after-result-deletion-review-390.jpg) |
| Original PDF beside extract | [Candidate review](ux-evidence/next10/after-converter-source-review.jpg) | — |

The [device matrix](NEXT_10_0_DEVICE_MATRIX.md) gives the scope of the browser evidence. The [converter benchmark](NEXT_10_0_CONVERTER_BENCHMARK.md) records the separate quality run. [Draft PR #158](https://github.com/bestwayec/lms/pull/158)
