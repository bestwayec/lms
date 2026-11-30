# GRANDEC NEXT 9.0 owner acceptance

Use a staging copy with test accounts and configured sandbox payments.

- [ ] In Android and iOS Telegram, authenticate from a fresh Mini App session. Try an invalid or expired signed payload and confirm protected content remains unavailable.
- [ ] Open a bot classroom invite, assigned test and a full-exam handoff. Check return navigation, the keyboard, color scheme and safe-area layout.
- [ ] Begin an exam on web, resume on Telegram and confirm the attempt ID and answer history. Test connection loss, an outdated tab and a timer expiry.
- [ ] Import 10, 40 and 100 prepared questions, correct a missing or conflicting key, then publish. Test that an active attempt remains intact while a teacher revises the exam.
- [ ] Confirm that classmates, unrelated teachers and out-of-scope administrators cannot open private groups, drafts, files, individual assignments or results.
- [ ] Test subject-specific Stars purchases with controlled fixtures, including amount mismatch, forwarded invoice, duplicate confirmation, refund and entitlement revocation.
- [ ] Verify bank-transfer instructions display the assigned administrator's configuration. Reject a changed quote and confirm a receipt grants nothing before review.
- [ ] Check the full role and viewport matrix in both themes, with keyboard focus, touch targets and screen-reader navigation.
- [ ] Review remaining product items and publication prerequisites in the feature matrix. Confirm the migration match count and backup before any production rollout.

## Opus continuation checks

- [ ] As a superadmin, open *Manage dependencies* on a test with assignments and results. Transfer ownership to a teacher in the same center; confirm the previous author loses access and results remain.
- [ ] Remove unused assignments with the wrong password (rejected), then correctly; confirm assignments with student work remain.
- [ ] Start an attempt as a student, then try to edit a question and the time limit as an admin. Both are rejected; create a new version and edit the copy.
- [ ] Reassign a departing teacher's resources, then anonymize the account. Confirm classrooms, results and payments remain and the person can no longer sign in on web, Mini App or bot.
- [ ] Block a student who has the Arena open; the socket closes immediately.
- [ ] Publish a lesson with a PDF to a classroom. Open it as a member on a phone (download works), as a non-member (not found), and via the direct `/media/lessons/...` URL on staging (404 from nginx).
- [ ] On a phone, open the row menu on the test and user lists; every action is reachable above the bottom navigation.
- [ ] Before production `migrate`, confirm `accounts.0031` is included so the old containers keep accepting sign-ups during the rollout.
- [ ] Void a synthetic attempt and confirm it disappears from results and rankings, the student can retake, and the original appears in the attempt history.
- [ ] Correct a wrong key on an answered test; confirm affected students' scores change and they receive one notification each.
- [ ] Edit a plan price on staging and confirm existing subscribers keep their terms while new checkouts use the new price.
- [ ] In Telegram set the account language to Russian/English and check menu labels and every button's action.
- [ ] Review the learning path for a student with mixed released and unreleased results; unreleased answers must not appear.
