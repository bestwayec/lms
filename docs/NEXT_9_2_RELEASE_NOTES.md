# GRANDEC NEXT 9.2 release notes (draft, PR #156)

Not merged or deployed. Production remains v5.2.0 (`sha-ccfc82c`). The owner performs final visual, Telegram device, camera and payment acceptance.

## Highlights

- **Premium redesign (Sol):** Design System 3.0, new landing, student, teacher and admin workspaces, three-panel Smart Builder, mobile-first Telegram Mini App, split-pane IELTS and Multilevel exams, authenticated Listening playback.
- **Resource Center for superadmins:** manage groups, learning centers, branches, courses, subjects, topics, tests, questions, exam templates, assignments, lessons, essay and speaking topics, vocabulary packs, feedback, notifications and plans in one place. Every permanent deletion shows the exact dependent records, keeps payments, audit trails, student history and other accounts, offers archive, transfer and other remedies, and requires a reason, typed confirmation and the current password. Archived tests and other records can be deleted in bulk.
- **Ona tili va adabiyot center (`/uzbek`):** National Certificate, attestation, topic and mock tracks; accuracy by grammar, spelling, literature, reading and writing from released results; essay criterion progress with teacher-verified marks; exam history; saved questions in Smart Revision.
- **Exam profiles:** versioned official layouts for Uzbek (45 tasks, 180 min), chemistry and biology (43, 180), law (45, 90) and English Multilevel, with UZBMB sources. Attestation (50 tasks, 90/120 min) is labelled a practice approximation. Builder templates follow the profiles and the publish step shows any difference. Results state that GRANDEC scores are practice estimates and list the official Rasch levels.
- **Easier Uzbek imports:** answer keys written as `1-B 2-C` after the questions, key tables, `1-savol.` numbering and question stems with a quoted passage now import correctly. Missing answers are still never invented.

- **Telegram classrooms 5.0:** joins and leaves in a linked classroom chat are synchronized through verified account links only; a join creates a pending request for the teacher, leaving removes only memberships that came from Telegram, and manual memberships are kept. Teachers see who is in the chat, linked, left or pending, and receive a private summary after each homework deadline. Notification cards follow each user's language (Uzbek, Russian, English).
- **Exam analytics 3.0:** teachers see who started, finished, ran out of time or never started, answer-choice distributions, the most-missed questions and each student's mistakes with the correct answer, and can download group or individual CSV, Excel and PDF reports. Students get a breakdown by status, topic and section, teacher feedback and one-tap revision of missed questions.
- **Reliable finalization:** a test's scheduled window now ends in-progress attempts; the server finalizes abandoned attempts once, with saved answers.
- **Written task in the Smart Builder:** Ona tili task 45 can be authored directly; it is graded through Essay Studio and the result stays pending until assessed.

- **Final round:** automatic, idempotent Telegram webhook configuration in the deployment (skips polling mode, keeps pending updates, reports status separately from application health); classroom Telegram **Check connection**; shared bot reply translations for help, joins and group linking; Ona tili inside the Telegram Mini App; printable exam papers, answer sheets and separate teacher keys with Unicode fonts; safe orphan media cleanup (dry run by default); faster dashboard data.

## Fixes

- Private Listening audio is served only while the attempt runs and plays remain.
- Builder templates no longer use one 45-task layout for every subject.
- Typed-confirmation inputs use the standard input style.
- Partial points no longer reveal correctness before answers are released; voided attempts no longer count in teacher analytics.
- The Telegram webhook now subscribes to membership updates.
- The Resource Center no longer overflows at tablet widths.
- Classroom chat membership updates were never handled (handler registered in an unused function).
- The Mini App showed raw error codes such as `LIMIT_EXCEEDED`, and could fire two concurrent test starts.
- `setup_bot_webhook` dropped pending updates and could print the bot token in errors.

## Upgrade notes

- Migrations: `courses.0020_next92_telegram_check` adds two StudentGroup columns (database default for rolling deploys); `courses.0019_next92_telegram_classroom` creates `ClassroomTelegramMember` (new table only); `notifications.0019_next92_telegram_classroom` only adds an event choice. Both are reversible. The deployment configures the webhook automatically when webhook mode is enabled; polling mode (default) needs nothing. The runtime image now installs `fonts-dejavu-core`. New endpoints include `/api/v1/classroom/teacher/groups/<id>/telegram/`, `/api/v1/teacher/studio/tests/<id>/report/…` and `/api/v1/panel/resources/<key>/<id>/actions/<name>/`, plus the earlier `/api/v1/panel/resources/…`, `/api/v1/exam-profiles/`, `/api/v1/teacher/studio/tests/<id>/profile-check/`, `/api/v1/subjects/uzbek/center/`, `/api/v1/learning/bookmarks/`.
- Known limitations are listed in the [final report](NEXT_9_2_FINAL_REPORT.md).
