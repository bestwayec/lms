# RASH 2.0 test results

The final-continuation targeted PostgreSQL run passed 99 tests after migration. It covered the fixed 56-query budget, four-subject PCM, old report compatibility, JSON review, PDF columns, OMR parts and Studio history. A focused SQLite converter and OMR run passed 31. The new 390 px real-Django Chromium journey passed with screenshots. The full local SQLite backend run, after the draft deletion fix, passed 2,372 tests with 15 skipped and 283 subtests passed. All three HTTPS Nginx Telegram tests passed. Chromium, Firefox and WebKit passed the focused delayed legacy autosave and mobile authoring workflows. Hosted results are tied to the exact revision linked from PR #161.

| Scope | Evidence |
| --- | --- |
| A/B takeover checkpoint | 51 focused Pytest cases passed. A separate scoring, release and finalization run passed 36. |
| Converter | 26 Pytest cases passed. The mobile real-Django Chromium fixture persisted an edit through reload and Studio, then assigned and completed the exam. |
| CBT save and submit | The real-Django Chromium test held the final save request open while the student confirmed submission. The assignment still graded 2/2. A subsequent legacy runner regression checks that the final answer is saved exactly once. |
| Learning, subject and admin regressions | 47 focused Pytest cases passed. The real-Django mobile Chromium subject switch and Learning Path test passed. |
| Full local SQLite | 2,359 passed, 15 skipped and 283 subtests passed before the final publication and PostgreSQL locking follow-up. |
| Django test runner | 1,319 ran with 3 skipped prior to the scoring follow-up. |
| Frontend | 42 unit tests passed at the converter checkpoint. Lint, TypeScript and production build succeeded at intermediate checkpoints. |
| Standard Chromium browser suite | 35 tests passed, including the existing topbar overlap checks, private listening and speaking playback contracts, and the browser Mini App. |
| Visual QA | 396 measured subject-center and Mini App cases. See [Visual QA](RASH_2_0_VISUAL_QA.md). |

A PostgreSQL run overlapped frontend edits and hit one translation parity failure after loading the previous locale dictionaries. The verification run on a fixed revision supersedes that mixed-file run. Hosted results are tied to their commit on draft [PR #161](https://github.com/bestwayec/lms/pull/161/checks).

## V3 continuation

| Scope | Evidence |
| --- | --- |
| Owner and teacher browser paths | Real Django and Chromium verified a center lifecycle, private diagram attachment, an independent Studio variant and targeted OCR review at mobile widths. The 360 px Uzbek DOCX journey graded the student 20/20, then the teacher opened the browser report and verified the points awarded to all 20 questions. |
| Attendance and reviewed subject mocks | 29 Resource Center Django tests passed. The 390 px owner browser created, rescheduled and removed an empty attendance register. Three 390 px journeys for Chemistry, Biology and Law verified import, approved mock publication, classroom start, submission, results, teacher answer review and Smart Revision. |
| Listening reload and retry | The standard browser regression checks that an exhausted schedule stops a second download. Two 390 px Chromium cases exercise the real media API and playback for IELTS Academic and Multilevel, with an interrupted initial download and an exhausted reading after reload. |
| Analytics and Telegram | 42 focused SQLite tests passed with one PostgreSQL-only concurrency test skipped. The cases include historical award handling, classroom authorization for review and export, CSV/XLSX/PDF and the monthly platform query-budget guard. |
| Upgrade | PostgreSQL 16 migration from v5.6.0 through `tests.0044` preserved the synthetic historical IELTS result and original answer IDs. The inherited authorized Chemistry calibration remained approved. The historical attempt retained an empty objective-award snapshot. |
| Backend checkpoint | Full local SQLite completed 2,380 tests with 15 skipped and 283 subtests passed during V3. See the draft PR checks for the exact pushed head. |
| Frontend checkpoint | Lint, TypeScript and the production build passed. All 42 frontend unit tests passed. |
| Isolated HTTP | All 6,370 requests succeeded and all 910 results matched the expected grade. [Performance report](RASH_2_0_PERFORMANCE_REPORT.md) |
