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

## Device and provider acceptance (owner only)

- [ ] Telegram Mini App on Android and iOS: theme, safe areas, keyboard, BackButton, resume.
- [ ] OMR scanning with a phone camera.
- [ ] Payment provider flows.
- [ ] Confirm the 2026 attestation structure.
