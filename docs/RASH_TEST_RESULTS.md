# RASH verification

Automated checks use synthetic manuscripts and users. They exercise input validation, publication protection, paid and assigned access, raw grading, calibration boundaries, and the external review lifecycle. A browser fixture exercises the rendered exam with a unique passage marker and a repeated one at six viewport widths.

The supplied assessments are not runtime fixtures. Editorial verification, certification, private notification delivery and complete native Mini App coverage remain open.

## Local browser and build checks

The Chromium browser regression suite passed 29 tests. After increasing the fragment control's touch target, the targeted browser scenario passed again. Mobile tests open the question pane, activate the fragment link, and confirm focus returns to the exact passage marker. Desktop tests use the split-pane layout. The scenario checks that repeated markers stay unlinked, the short-answer input is labeled 40a, and the viewport does not overflow horizontally.

| Width | Browser screenshot |
| --- | --- |
| 360 | [Phone](rash-qa/rash-passage-360.png) |
| 390 | [Phone](rash-qa/rash-passage-390.png) |
| 768 | [Tablet](rash-qa/rash-passage-768.png) |
| 1024 | [Compact desktop](rash-qa/rash-passage-1024.png) |
| 1366 | [Desktop](rash-qa/rash-passage-1366.png) |
| 1920 | [Wide desktop](rash-qa/rash-passage-1920.png) |

Frontend lint, unit tests and production build passed. Django system checks and migration drift checks passed. The branch secret scan found no leaks, and Bandit reported no high-severity findings.

The baseline branch-wide SQLite run returned 2,303 passing tests, 15 PostgreSQL-only skips and 282 passing subtests. A focused fresh PostgreSQL database returned 27 passes for RASH and classroom access. The online draft and retry fixture confirms a single private submission, a scoped reviewer and blocked external claims after online submission.

## Release-closure checks

The actual attachments were imported twice in a disposable editorial database. It held four independent packages, 176 numbered objective questions, 196 response fields and four essay topics, with zero publication approvals or published records. Synthetic fixture tests cover approval, teacher score revision, certificate generation and supersession, student-only download, class entitlement, and verified Telegram recipient routing.

The [Mini App essay capture](rash-qa/rash-mini-app-390.png) uses the native Mini App route in Chromium with a synthetic essay and simulated Telegram API responses. It verifies server-draft restoration and private result navigation after reload. The six web widths above remain part of the browser regression suite.
