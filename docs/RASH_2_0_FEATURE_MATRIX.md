# RASH 2.0 feature matrix

| Requirement | Status | Evidence or open work |
| --- | --- | --- |
| 1PL, JMLE, fit, extreme scores and disconnected cohorts | VERIFIED | The independent reference, recovery and cohort tests in `test_rash_1_1_audit.py` exercise the math. |
| PCM estimator and production scoring | PARTIAL | An explicit draft PCM profile and approved matching thresholds now produce calibrated mock results for supported items. Four subject regressions cover partial credit, omitted items, ability and result reproduction. OMR ingestion, physical workflows and authorized live cohorts remain open. |
| Historical English isolation | VERIFIED | The dedicated learning regression covers an IELTS test stored with Uzbek as its subject. The review deck and retry use English and the saved source test retains its original value. |
| Calibration approval, rejection, supersession and explicit regrading | VERIFIED | The Superadmin and scoring lifecycle suites exercise these paths with synthetic records. See the calibration report for limits. |
| Complete owner lifecycle matrix | PARTIAL | Selected backend and real browser tests cover the existing audited lifecycle. End-to-end create, edit and permanent removal for every resource is still open. |
| Durable conversion checkpoints and ownership | VERIFIED | Targeted tests cover page retries, restart recovery, cancellation, duplicate job requests, protected source access and reprocessing. |
| Universal import formats | PARTIAL | PDF, DOCX, TXT, CSV, XLSX, image and pasted input use the existing pipeline. The standalone Schema 1.0 JSON import remains in Studio. Unified JSON review, complex layouts and automatic diagram association remain open. |
| Professional converter review and Studio handoff | PARTIAL | Server autosave, revision conflicts, source previews, option edits, reordering, undo and redo, printed number preservation and PDF-to-Studio handoff have coverage. Direct merge/split, selected-question reprocessing and richer media reconciliation remain open. |
| New converter capacity targets | BLOCKED | The required resource tests for 200 digital pages, 100 scanned pages and 1,000 questions are outstanding. The current limits still apply. |
| Smart Builder 3.0 | PARTIAL | Screened Chemistry, Biology and Law Studio drafts now have a reviewed publication path with no Uzbek essay requirement. General authoring, handoff and assignment are covered. Durable draft history and all variant workflows still require acceptance. |
| Universal CBT and exam reliability | PARTIAL | Chromium verified the same attempt from classroom assignment through delayed-save submission. Full device readiness, cross-browser media, speech interruption and every exam family remain open. |
| Subject centers | VERIFIED | Five discoverable web centers, subject-scoped learning and a Mini App switcher were exercised. The Mini App opens the independent English center on the web. |
| Teacher analytics, report exports and Telegram | PARTIAL | Reports retain gap and matching answers, use attempt-specific calibration and reject active or voided individual review. Existing report and Mini App paths have further regression coverage. Expanded English skill analytics, all bot replies and native client acceptance remain open. |
| Premium content | PARTIAL | Four private practice drafts pass source-fingerprint and structure dry runs. Item review, confirmed missing keys, distribution approval and publication remain open. |
| Converter benchmark | VERIFIED | Identical synthetic files tested with local OCR. The benchmark found a narrow improvement and recorded the failed diagram metric. |
| Performance, cross-browser, and integrated release acceptance | PARTIAL | See recorded test evidence. The full concurrent workload and all-subject end-to-end matrix remain open. |
| Official equivalence or production calibration | BLOCKED | Independent policy evidence, authorized rubrics and genuine calibrated cohorts are required. |
