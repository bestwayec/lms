# GRANDEC NEXT 9.0 feature matrix

The status describes the requested phase as a whole. Existing evidence from PR #153 is recorded in the [unified UX report](GRANDEC_UNIFIED_UX_REPORT.md).

| Phase | Status | Existing implementation and remaining coverage |
|---|---|---|
| 0. Baseline | VERIFIED | Remote, clean worktree, current main, merge ancestry and feature branch verified. See progress for check results. |
| 1. Entitlements | PARTIAL | Shared starts, subject-scoped snapshots, purchase metadata, assignment access, and a PostgreSQL quota race are covered. The complete role and purchase matrix remains open. |
| 2. Classroom | PARTIAL | Existing group, invitation and attendance workflows are retained. Scoped lessons and homework are linked and usable. Teacher lesson authoring, protected uploads and all requested tabs remain open. |
| 3. Smart Builder | PARTIAL | Multi-answer import, inline correction and 10-, 40-, and 100-question parsing were verified. Broader subject templates, bank tools and active-attempt content snapshots remain open. |
| 4. Exam engine | PARTIAL | Expired resume grades the same attempt. Existing timed exam routes were retained. All-format continuity and complete concurrent-session acceptance remain open. |
| 5. Mini App | PARTIAL | Real Results tab, test links, revision-checked autosave and a 390 px real-API test. Native clients, full menu coverage and all five subject flows remain open. |
| 6. Bot | PARTIAL | Verified account linking and PR #153 attempts are retained. Pagination and supported-format handoffs were verified. Full role menus and localization remain open. |
| 7. Payments | PARTIAL | Configured quotes, subject scope and approval regression tests passed. Full billing administration, provider sandbox journeys and refund acceptance remain open. |
| 8. Teacher workspace | PARTIAL | Scoped classroom, current assignments, grading and today's result metrics are implemented. Broader workspace redesign and all grading/exports acceptance remain open. |
| 9. Admin workspace | PARTIAL | Audience filter and course scope checks are implemented. Broader admin workflows and audit coverage remain open. |
| 10. Analytics | PARTIAL | Scoped results and advisory focus events are implemented. The full student, teacher and admin analytics set remains open. |
| 11. Learning path | PARTIAL | Private targeted revision uses released results. Persistent learning paths, personal goals and broader progression remain open. |
| 12. Design | PARTIAL | Humo and GRANDEC tokens are retained. Exam mode text is localized. The full redesign and accessibility matrix remain open. |
| 13. Reliability | PARTIAL | Prior lab figures and security regressions are documented. Comparable new performance measurements and verification remain. |
| 14. Integration | PARTIAL | CI and existing regression suites are available. Requested end-to-end scenarios and viewport evidence remain. |
| 15. Handoff | PARTIAL | Plan, matrix and progress ledger created. Final reports, visual artifacts and complete draft PR remain. |
| Physical devices and real payment acceptance | BLOCKED | Reserved for the repository owner. |

## Production feedback scope

| Phase | Status | Coverage |
|---|---|---|
| A. Platform control | PARTIAL | Controlled deletion of eligible tests, write-time permission checks, revocation and subscription history. Account deletion/anonymization, broader ownership transfer and result mutation are open. |
| B. UI corrections | PARTIAL | Join, sidebar, group details, user administration, branch/teacher dialogs, finance, test deletion, feedback and OMR. Older styling and some workflow depth remain. |
| C. Original 9.0 and 9.1 | PARTIAL | Eight original implementation commits preserved. Original outstanding work remains in the matrix above. |
| D. Browser QA | VERIFIED FOR SAMPLED ROUTES | Chromium with real APIs, eight widths and two themes. Evidence includes synthetic baseline and current images. Native and device coverage remains manual. |
| E. Validation | SEE RUN LOG | Results and any red gates are tracked in [test results](NEXT_9_0_TEST_RESULTS.md). |
| F. Handoff | SEE DRAFT | See [the feedback report](NEXT_9_0_PRODUCTION_FEEDBACK.md) for issue mapping and limitations. |
