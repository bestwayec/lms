# GRANDEC NEXT 9.2 manual QA (owner)

Use staging with synthetic accounts. Never run destructive checks against production records.

## Superadmin Resource Center (`/panel/resources`)

- [ ] Each resource type opens, searches and filters by state on desktop and phone.
- [ ] Archive and restore a test, a group and a plan; the plan leaves the public plans page.
- [ ] Transfer a group to another teacher of the same center; a teacher from another center is refused.
- [ ] Review deletion of a group that has a homework submission: deletion is refused, "Student history" is listed, remedies are shown.
- [ ] Delete an empty fixture group with members: members stay, the audit log has `resource.permanent_delete`.
- [ ] Bulk-delete archived fixture tests; tests with attempts are listed as retained.
- [ ] Wrong password and wrong confirmation phrase are refused; five attempts per minute are throttled.

## Exams and Builder

- [ ] Builder: apply "Milliy sertifikat, ona tili", save as National Certificate practice, publish step shows the profile panel and the missing task 45.
- [ ] Apply the attestation template for each subject.
- [ ] Paste an Uzbek test with a key such as `1-B 2-C` below the questions; answers are filled. Remove one key entry; that question stays unanswered and publish is blocked.
- [ ] Finish a National Certificate practice test: the result shows the practice-estimate note with the official levels.
- [ ] Multilevel Listening: a part plays once; after the play, reloading the page cannot load the audio again.

## Ona tili center (`/uzbek`)

- [ ] New student: every section shows an empty state, no invented numbers.
- [ ] After a released result: area bars match the result review; an unreleased test does not change them.
- [ ] Save a reviewed question, then find it in Smart Revision.
- [ ] Graded essay: criterion bars appear; a teacher-reviewed essay shows the teacher label.

## Telegram classrooms

- [ ] After deployment, run `setup_bot_webhook` and confirm the bot is an administrator of a test group.
- [ ] A linked student joins the group: a pending request appears for the teacher; leaving cancels it.
- [ ] Approve the request, then the student leaves the group: membership is removed. A manually added student who leaves stays a member and shows "left the chat".
- [ ] A Telegram user without a linked account never appears as a student.
- [ ] Teacher receives one summary after a homework deadline; switch the teacher's language to Russian and English and compare.

## Analytics and finalization

- [ ] Teacher report: statuses match reality; drill-down shows each mistake with the key; CSV, Excel and PDF open correctly.
- [ ] Student result before release shows no points or correctness; after release shows the breakdown and "Add to Smart Revision".
- [ ] Start a timed test, close the browser, wait past the limit: the result appears once with saved answers.
- [ ] Set a test window end during an attempt: the attempt ends at the window.
- [ ] Builder: author task 45 as a written block, take the test, confirm the result stays pending until the essay is graded.

## Final round

- [ ] Classroom Telegram tab → **Check connection** with the bot removed, as a member, and as an administrator: the state changes accordingly.
- [ ] Bot: switch the account language to Russian and English and run `/help`, a classroom join link and `/ulash` without a code.
- [ ] Mini App: Ona tili entry → open an assigned test (free for the classroom), Essay Studio, Smart Revision; BackButton returns home.
- [ ] Print paper, answer sheet and key for a National Certificate test; confirm the paper has no answers and all three show the same version code.
- [ ] Run `cleanup_orphan_media` (dry run) on staging and review the report before any deletion.
- [ ] After a deployment, the release report shows the Telegram webhook status.

## Device and provider acceptance (owner only)

- [ ] Telegram Mini App on Android and iOS: theme, safe areas, keyboard, BackButton, resume.
- [ ] OMR scanning with a phone camera.
- [ ] Payment provider flows.
- [ ] Confirm the 2026 attestation structure.
