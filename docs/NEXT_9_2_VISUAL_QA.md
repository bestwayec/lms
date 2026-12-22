# GRANDEC NEXT 9.2 visual QA

## Audit of v5.2.0

Captured genuine Chromium renders of the existing app at 390 and 1366 px. Local Django and synthetic accounts provided data. The default captures use English and light mode. Synthetic email text was masked on the users captures. These screenshots show sampled states and do not certify all interactions on any route.

| Surface | Finding | Evidence |
|---|---|---|
| Landing | The dark hero and illustrative test compete with the main action. The new page uses a clearer reading order and moves the real previews into their own section. | [Mobile](ux-evidence/next9-2/before-landing-390.jpg) · [Desktop](ux-evidence/next9-2/before-landing-1366.jpg) |
| Student dashboard | Today’s task, goals and related actions share a dense card system. Give assigned work and active attempts a more stable place in the reading order. | [Mobile](ux-evidence/next9-2/before-dashboard-390.jpg) · [Desktop](ux-evidence/next9-2/before-dashboard-1366.jpg) |
| Test discovery and detail | Subject switches, join-with-code, search and filters consume much of the phone’s first viewport. Test detail should put the main action, eligibility and continuation status closer together. | [Catalogue](ux-evidence/next9-2/before-catalogue-390.jpg) · [Detail](ux-evidence/next9-2/before-exam-detail-390.jpg) |
| Exam runner | The main action and question state are already present. Future designs should make timer, palette and save acknowledgement easier to scan without moving answer targets. | [Mobile](ux-evidence/next9-2/before-exam-runner-390.jpg) · [Desktop](ux-evidence/next9-2/before-exam-runner-1366.jpg) |
| Smart Builder | The existing wizard exposes real import and configuration. A compact step header and persistent edit/preview relationship would reduce vertical navigation. | [Mobile](ux-evidence/next9-2/before-builder-390.jpg) · [Desktop](ux-evidence/next9-2/before-builder-1366.jpg) |
| Classrooms | The detail tab row wraps into several lines at 390 px. Member actions compete with classroom actions. | [Mobile](ux-evidence/next9-2/before-classrooms-390.jpg) · [Desktop](ux-evidence/next9-2/before-classrooms-1366.jpg) |
| Teacher dashboard | Large color-coded cards compete for priority. The next design should foreground the next attendance session or review due. | [Mobile](ux-evidence/next9-2/before-teacher-390.jpg) · [Desktop](ux-evidence/next9-2/before-teacher-1366.jpg) |
| Admin and users | The users list already preserves filters and actions. The dashboard and lists use different card density and visual hierarchy. | [Admin](ux-evidence/next9-2/before-admin-1366.jpg) · [Users](ux-evidence/next9-2/before-users-390.jpg) |
| Billing | The existing tabs provide distinct billing scopes. The mobile hierarchy gives the tabs and controls similar visual priority to the data. | [Mobile](ux-evidence/next9-2/before-billing-390.jpg) · [Desktop](ux-evidence/next9-2/before-billing-1366.jpg) |
| Learning Path | Goal, next practice and topic progress need a consistent reading order and clearer empty states. | [Mobile](ux-evidence/next9-2/before-learning-390.jpg) · [Desktop](ux-evidence/next9-2/before-learning-1366.jpg) |
| Telegram Mini App | Several visually prominent cards appear before test discovery. The mobile direction should bring the next learning action and current assignments forward. | [Mobile](ux-evidence/next9-2/before-mini-app-390.jpg) · [Wide browser](ux-evidence/next9-2/before-mini-app-1366.jpg) |

## Landing acceptance

The real-API browser pass checked 320, 360, 390, 430, 768, 1024, 1366 and 1920 px in both themes and all three locales. The 48 combinations had zero document-level or header overflow and no clipped or undersized sampled controls. The test verified localized preview copy, all five subject entries, focus, reduced motion, the mobile menu, FAQ, the classroom join link, and subject selection. No page errors were observed in the scripted English interaction pass.

The 320 px regression also opens the language picker, checks that its option stays inside the viewport, and verifies a 44 CSS pixel option height.

Browser-computed contrast for eight text samples, including the heading, body copy, primary action, subject labels and product link, ranged from 6.20:1 to 14.43:1 in light mode and 9.89:1 to 15.48:1 in dark mode.

[Before](ux-evidence/next9-2/before-landing-1366.jpg) · [After, light](ux-evidence/next9-2/after-landing-light-1366.jpg) · [After, dark](ux-evidence/next9-2/after-landing-dark-1366.jpg) · [Mobile product previews](ux-evidence/next9-2/after-platform-light-390.jpg)

## Regression verification

| Suite | Outcome |
|---|---|
| Frontend unit | 41 passed. |
| Frontend browser | 25 passed, including new cases for 320 px keyboard navigation and localized preview headings. |
| Browser with local Django | 26 passed. Covered imports, Smart Builder editing and recovery, classroom access, exam persistence, and the browser Mini App resume flow. |
| Backend pytest on SQLite | 2,159 passed, 15 skipped, and 282 subtests passed. Skips include PostgreSQL locking cases. |
| Backend pytest on PostgreSQL 16 | 2,174 passed, and 282 subtests passed. |
| Django test runner | 1,318 run, 3 skipped. |
| Static and deployment checks | Frontend lint and production build, backend Ruff, Django system and migration checks, container runtime verification, and nginx private-media checks passed. |
| Security | Bandit high-severity scan and Gitleaks diff scan passed. |

Native Telegram themes, keyboard and safe-area behavior, assistive technology, live payments and all-format exam interactions remain outside this landing pilot's visual verification.

## Approved continuation

The continuation uses production React bundles, local Django APIs and disposable synthetic records. Each of 25 route or exam views has a before capture at 390 and 1366 px and an after capture at both widths in light and dark. Ten additional frames cover Smart Revision, a billing edit dialog, and the three other Multilevel skills. The evidence includes data-heavy teacher and admin views. Synthetic email addresses were masked in the shared screenshots.

| Surface | Before | After |
|---|---|---|
| Landing | [Desktop](ux-evidence/next9-2-continuation/before-landing-light-1366.jpg) | [Desktop](ux-evidence/next9-2-continuation/after-landing-light-1366.jpg) · [Phone dark](ux-evidence/next9-2-continuation/after-landing-dark-390.jpg) |
| Student dashboard | [Phone](ux-evidence/next9-2-continuation/before-dashboard-light-390.jpg) | [Phone](ux-evidence/next9-2-continuation/after-dashboard-light-390.jpg) |
| Catalogue and homework | [Catalogue](ux-evidence/next9-2-continuation/before-catalogue-light-390.jpg) · [Homework](ux-evidence/next9-2-continuation/before-homework-light-390.jpg) | [Catalogue](ux-evidence/next9-2-continuation/after-catalogue-light-390.jpg) · [Homework](ux-evidence/next9-2-continuation/after-homework-light-390.jpg) |
| Learning Path | [Phone](ux-evidence/next9-2-continuation/before-learning-light-390.jpg) | [Phone](ux-evidence/next9-2-continuation/after-learning-light-390.jpg) · [Revision session](ux-evidence/next9-2-continuation/state-revision-light-390.jpg) |
| Teacher and classrooms | [Teacher](ux-evidence/next9-2-continuation/before-teacher-light-1366.jpg) · [Classroom](ux-evidence/next9-2-continuation/before-classroom-light-390.jpg) | [Teacher](ux-evidence/next9-2-continuation/after-teacher-light-1366.jpg) · [Classroom](ux-evidence/next9-2-continuation/after-classroom-light-390.jpg) |
| Administration | [Dashboard](ux-evidence/next9-2-continuation/before-admin-light-1366.jpg) | [Dashboard](ux-evidence/next9-2-continuation/after-admin-light-1366.jpg) · [User management](ux-evidence/next9-2-continuation/after-users-light-390.jpg) · [Teacher directory](ux-evidence/next9-2-continuation/after-teachers-light-1366.jpg) |
| Billing and subscriptions | [Billing](ux-evidence/next9-2-continuation/before-billing-light-390.jpg) | [Billing](ux-evidence/next9-2-continuation/after-billing-light-390.jpg) · [Edit dialog](ux-evidence/next9-2-continuation/state-admin-billing-dialog-light-390.jpg) · [Subscription](ux-evidence/next9-2-continuation/after-subscription-light-390.jpg) |
| Smart Builder | [Desktop](ux-evidence/next9-2-continuation/before-builder-light-1366.jpg) | [Three panels](ux-evidence/next9-2-continuation/after-builder-light-1366.jpg) · [Phone dark](ux-evidence/next9-2-continuation/after-builder-dark-390.jpg) |
| English CBT | [IELTS](ux-evidence/next9-2-continuation/before-ielts-light-1366.jpg) · [Multilevel](ux-evidence/next9-2-continuation/before-multilevel-light-390.jpg) | [IELTS](ux-evidence/next9-2-continuation/after-ielts-light-1366.jpg) · [Multilevel reading](ux-evidence/next9-2-continuation/after-multilevel-light-390.jpg) · [Listening](ux-evidence/next9-2-continuation/state-multilevel-listening-light-390.jpg) · [Writing](ux-evidence/next9-2-continuation/state-multilevel-writing-light-390.jpg) · [Speaking](ux-evidence/next9-2-continuation/state-multilevel-speaking-light-390.jpg) |
| Other exam subjects | [Uzbek](ux-evidence/next9-2-continuation/before-uzbek-light-390.jpg) | [Uzbek](ux-evidence/next9-2-continuation/after-uzbek-light-390.jpg) · [Chemistry](ux-evidence/next9-2-continuation/after-chemistry-light-390.jpg) · [Biology](ux-evidence/next9-2-continuation/after-biology-light-390.jpg) · [Law](ux-evidence/next9-2-continuation/after-law-light-390.jpg) |
| Telegram Mini App | [Phone](ux-evidence/next9-2-continuation/before-mini-app-light-390.jpg) | [Phone](ux-evidence/next9-2-continuation/after-mini-app-light-390.jpg) · [Dark](ux-evidence/next9-2-continuation/after-mini-app-dark-390.jpg) |
| Account | [Login](ux-evidence/next9-2-continuation/before-login-light-390.jpg) | [Login](ux-evidence/next9-2-continuation/after-login-light-390.jpg) · [Register](ux-evidence/next9-2-continuation/after-register-dark-390.jpg) · [Profile](ux-evidence/next9-2-continuation/after-profile-light-390.jpg) |

Keyboard checks verified that the IELTS separator resizes the passage/questions panes and each pane has independent scroll. The learning fixture exercised a real revision answer and server acknowledgement. The billing dialog stayed within both viewports. A signed-in student played the synthetic Multilevel listening file over the private media endpoint at both widths. The 26 real-Django browser cases passed and cover attendance, classroom authorization, homework, six import formats and rejection paths, answer saving, reload, results and Mini App attempt resume.

The responsive sweep used 320, 360, 390, 430, 768, 1024, 1366 and 1920 CSS pixels across both themes. It found no document-level horizontal overflow in 272 combinations of 15 representative routes. The landing ran in Uzbek, Russian and English. Other routes used English. Internal scrolling in classrooms, tab rails and exam passages is intentional.

| Local verification | Result |
|---|---|
| Frontend unit | 41 passed. |
| Frontend browser | 28 passed, including public hero media, Telegram bridge initialization and authenticated listening playback. |
| Backend pytest on SQLite | 2,159 passed, 15 skipped, and 282 subtests passed. |
| Backend pytest on PostgreSQL 16 | 2,174 passed and 282 subtests passed. |
| Django runner | 1,318 tests run with 3 skipped. |
| Deployment verification | Frontend production build and container runtime checks passed. The nginx private-media suite passed against all four configurations. |
| Security and static checks | Ruff, frontend lint, Django system and migration checks, Gitleaks and the hosted security workflow passed. |

Native Telegram clients, live payments, hardware microphone capture and assistive technologies remain unverified. Listening and speaking use synthetic fixtures in this report. External media, payment-provider callbacks and production records were outside the local QA environment.

## Opus continuation

Real Django, production React code through Vite and disposable synthetic accounts (`seed_e2e_journey`). The journeys are automated in `frontend/e2e/real/next92-admin-uzbek.spec.ts`; set `NEXT92_EVIDENCE=1` to write the screenshots.

| Surface | Evidence |
|---|---|
| Resource Center list | [1366 light](ux-evidence/next9-2-opus/resource-center-light-1366.jpg) · [390 dark](ux-evidence/next9-2-opus/resource-center-dark-390.jpg) |
| Deletion review | [1366 light](ux-evidence/next9-2-opus/resource-center-review-light-1366.jpg) · [390 dark](ux-evidence/next9-2-opus/resource-center-review-dark-390.jpg) |
| Ona tili center | [390 light](ux-evidence/next9-2-opus/uzbek-center-light-390.jpg) · [390 dark](ux-evidence/next9-2-opus/uzbek-center-dark-390.jpg) · [1366 light](ux-evidence/next9-2-opus/uzbek-center-light-1366.jpg) · [1366 dark](ux-evidence/next9-2-opus/uzbek-center-dark-1366.jpg) |

Each journey asserts no document-level horizontal overflow and no page errors. The deletion journey completes the real deletion and checks that the member account and the audit event remain. The new screens were not swept at all eight widths; Sol's 272-combination sweep covers the routes that existed before this continuation.

## Final round

`e2e/real/next92-responsive.spec.ts` now covers six screens — Resource Center, Ona tili center, teacher test report (with print controls), classroom page, Mini App home (Ona tili entry) and Learning Path — at 320, 360, 390, 430, 768, 1024, 1366 and 1920 px in light and dark: 96 combinations, no document overflow, no page errors. New evidence: [Mini App Ona tili light](ux-evidence/next9-2-opus/tma-uzbek-light-390.jpg) · [dark](ux-evidence/next9-2-opus/tma-uzbek-dark-390.jpg). Printable PDFs were rendered to images and checked (Latin ʻ ‘, Cyrillic, H₂O, passage once, write-in rows spanning the sheet after a fix). The classroom Telegram permission checker and the Smart Builder written block were covered by component code review and API tests, not separate screenshots; Russian and English were checked through translation parity tests rather than per-locale captures.
