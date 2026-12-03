# RASH Complete 1.0

This branch starts from GRANDEC v5.4.0 (`3318352`). The first implementation reuses GRANDEC Test, ExamSection, ReadingPassage, Question, Choice, Homework and EssayTopic. A RASH package records source and manifest fingerprints, editorial status and distribution rights. Import is explicitly offline and creates a draft.

The five supplied PDFs are available. No source manuscripts or answer keys are tracked in this repository. See the [source audit](RASH_SOURCE_AUDIT.md) for publication blockers and the [test report](RASH_TEST_RESULTS.md) for evidence.

The second implementation adds scoped online essay routing, external submission and review, calibration-pending result guards and a responsive fragment-navigation fixture. Release dependencies and verification are tracked in the [handoff report](RASH_FINAL_REPORT.md).

The release-closure implementation imported all four private candidates, added issue-level editorial decisions and draft revisions, and connected the 24-point rubric, calibration, mock certificates, scoped reporting and Telegram workflows. The remaining editorial and rollout requirements are in the [handoff](RASH_FINAL_REPORT.md).
