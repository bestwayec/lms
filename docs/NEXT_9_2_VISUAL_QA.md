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
