# RASH 2.0 architecture

The assessment starts from the canonical Test and TestAttempt records. Explicit IELTS and CEFR profiles take precedence over older subject values in scoring and subject views. Chemistry, Biology and Law share the Rasch core while retaining distinct answer normalization. Uzbek full packages alone use the existing 24-point written rubric path.

Conversion jobs belong to a teacher, keep a source/page checkpoint and store extracted output independently of editorial changes. The revisioned review API compares both the review revision and extraction generation. The autosave endpoint retains the draft across OCR reprocessing. The Studio create endpoint turns reviewed blocks into a canonical draft. Publication and assignment are separate existing actions.

The shared structured CBT preserves a scoped local queue and a server session token. Its submit action joins any active save and waits for acknowledgement. The server controls attempt expiry and finalization. Explicit takeover can rebase the student's pending queue on the new session revision.

Result revisions retain the calibration used for a score. The explicit owner regrading path remains previewable and audited. Ordinary full mock scoring looks up calibration by attempt start time. New Rasch attempts retain the scoring policy version, rounding and thresholds in their attempt state for finalization and regrading.
