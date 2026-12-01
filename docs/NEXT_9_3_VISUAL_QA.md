# GRANDEC NEXT 9.3 visual QA

Screenshots are from the app running locally with synthetic Django data. The before UI comes from `7bb54c0`. The Mini App comparison uses the same classroom launch URL, so the baseline opens Home and the candidate opens Classroom.

| Surface | Desktop, 1366 px, light | Mobile, 390 px, dark |
| --- | --- | --- |
| Teacher management | [Before](ux-evidence/next9-3/before-teachers-1366.jpg) · [After](ux-evidence/next9-3/after-teachers-1366.jpg) | [Before](ux-evidence/next9-3/before-teachers-390.jpg) · [After](ux-evidence/next9-3/after-teachers-390.jpg) |
| User management | [Before](ux-evidence/next9-3/before-users-1366.jpg) · [After](ux-evidence/next9-3/after-users-1366.jpg) | [Before](ux-evidence/next9-3/before-users-390.jpg) · [After](ux-evidence/next9-3/after-users-390.jpg) |
| Converter | [Before](ux-evidence/next9-3/before-converter-1366.jpg) · [After](ux-evidence/next9-3/after-converter-1366.jpg) | [Before](ux-evidence/next9-3/before-converter-390.jpg) · [After](ux-evidence/next9-3/after-converter-390.jpg) |
| Classroom Mini App launch | [Before](ux-evidence/next9-3/before-mini-app-1366.jpg) · [After](ux-evidence/next9-3/after-mini-app-1366.jpg) | [Before](ux-evidence/next9-3/before-mini-app-390.jpg) · [After](ux-evidence/next9-3/after-mini-app-390.jpg) |
| Arena dependency review |  | [Before](ux-evidence/next9-3/before-arena-dependencies-390.jpg) · [After](ux-evidence/next9-3/after-arena-dependencies-390.jpg) |

The Playwright sweep checks document overflow and form-control intersections at 320, 360, 390, 430, 768, 1024, 1366 and 1920 px, in light and dark and Uzbek, Russian and English. The iframe coverage uses Chromium to verify the allowed and rejected origins. Device hardware, Telegram native chrome, local network resets, native keyboard geometry and real account linking require separate manual checks.
