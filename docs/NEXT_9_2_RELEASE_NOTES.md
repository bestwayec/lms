# GRANDEC NEXT 9.2 release notes (draft, PR #156)

Not merged or deployed. Production remains v5.2.0 (`sha-ccfc82c`). The owner performs final visual, Telegram device, camera and payment acceptance.

## Highlights

- **Premium redesign (Sol):** Design System 3.0, new landing, student, teacher and admin workspaces, three-panel Smart Builder, mobile-first Telegram Mini App, split-pane IELTS and Multilevel exams, authenticated Listening playback.
- **Resource Center for superadmins:** manage groups, learning centers, branches, courses, subjects, topics, tests, questions, exam templates, assignments, lessons, essay and speaking topics, vocabulary packs, feedback, notifications and plans in one place. Every permanent deletion shows the exact dependent records, keeps payments, audit trails, student history and other accounts, offers archive, transfer and other remedies, and requires a reason, typed confirmation and the current password. Archived tests and other records can be deleted in bulk.
- **Ona tili va adabiyot center (`/uzbek`):** National Certificate, attestation, topic and mock tracks; accuracy by grammar, spelling, literature, reading and writing from released results; essay criterion progress with teacher-verified marks; exam history; saved questions in Smart Revision.
- **Exam profiles:** versioned official layouts for Uzbek (45 tasks, 180 min), chemistry and biology (43, 180), law (45, 90) and English Multilevel, with UZBMB sources. Attestation (50 tasks, 90/120 min) is labelled a practice approximation. Builder templates follow the profiles and the publish step shows any difference. Results state that GRANDEC scores are practice estimates and list the official Rasch levels.
- **Easier Uzbek imports:** answer keys written as `1-B 2-C` after the questions, key tables, `1-savol.` numbering and question stems with a quoted passage now import correctly. Missing answers are still never invented.

## Fixes

- Private Listening audio is served only while the attempt runs and plays remain.
- Builder templates no longer use one 45-task layout for every subject.
- Typed-confirmation inputs use the standard input style.

## Upgrade notes

- No database migrations in the continuation. New endpoints: `/api/v1/panel/resources/…`, `/api/v1/exam-profiles/`, `/api/v1/teacher/studio/tests/<id>/profile-check/`, `/api/v1/subjects/uzbek/center/`, `/api/v1/learning/bookmarks/`.
- Known limitations are listed in the [final report](NEXT_9_2_FINAL_REPORT.md).
