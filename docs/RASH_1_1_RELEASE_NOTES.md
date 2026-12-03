# GRANDEC RASH 1.1 — Release Notes

**Branch:** `feat/rash-1-1-independent-audit` (based on `main` @ `d90b2fa`, PR #159)
**Database Migrations:** None (`0` schema changes — zero-downtime compatible)

---

## Security & Integrity Hardening
- **Retry & Voided Attempt Isolation (`F-01`):** Revision practice retries (`access_source="revision"`) and voided attempts no longer pollute Mistake Vault, `learning_service` mastery averages, or Uzbek Center history.
- **Upload Byte Limits (`F-02`):** Universal Import enforces strict 25 MB source and 2 MB answer-key caps prior to parsing.
- **Formula-Safe XLSX & Unicode PDF Exports (`F-03`, `F-09`):** All exported report cells (including titles) neutralize spreadsheet formulas (`=`, `+`, `-`, `@`), and analytics + certificate PDFs use `DejaVuSans` TrueType fonts for clean Uzbek (`oʻ`, `gʻ`) and Cyrillic rendering. Certificates include an explicit non-government mock disclaimer and safe student-name fallback.
- **Full RASH Mock Lifecycle Sync (`F-15`):** Completing teacher essay review now transitions `TestAttempt` (`PENDING_GRADING → COMPLETED`) and `Result` (`pending_grading → graded`), unlocking Mistake Notebook 2.0, `learning_service`, and Analytics percentages automatically.
- **Uzbek Short-Answer Normalization (`F-13`):** Added Unicode prime `′` (`\u2032`) and modifier letter prime `ʹ` (`\u02b9`) so all 7 Uzbek apostrophe variants match without false negatives.

## Psychometric Scoring & Calibration 1.1
- **Built-In 1PL Rasch JMLE Estimator:** Administrators can estimate item difficulties, standard errors, Infit/Outfit statistics, cohort ability mean/SD, and bipartite graph connectivity directly from anonymous cohort data (`POST /api/v1/panel/rash/calibrations/estimate/`).
- **Fixed Admin Calibration Import (`F-10`):** Aligned `PanelRashAdmin.tsx` with the backend calibration schema, added JSON file upload, cohort manifest SHA auto-fill, Official Rubric Approval, Certificate Regenerate, and Telegram Outbox Diagnostics & Retry.
- **Policy Validation & Rounding (`F-07`):** Enforced rounding mode and strictly descending grade-band validation; `scale_mock_result` now honors configured rounding modes (`ROUND_HALF_UP` / `ROUND_HALF_EVEN`).

## Teacher & Authoring Upgrades
- **Smart RASH Builder 2.1 (`F-04`):** Fixed multipart `a) a)` double-prefixing and draft identifier collisions; added Validation Inspector with one-click jump, Question Bank drawer, Drag-and-Drop + Move Up/Down reordering, Question Duplication, poetry/table/`[N]` fragment helpers, and Live Student Preview.
- **Universal Import 2.1:** Wired real OCR extraction via `ai_converter._scan_pdf` (`ocr_status` reporting + proofreading guard) and separate answer-key reconciliation diagnostics.
- **Teacher Workspace & Analytics 2.0 (`F-11`):** Added My RASH Exams management table (Edit / Analytics / CSV / XLSX / PDF via `?type=`), Live Classroom 6-state interactive filters + refresh toggle, Student×Question Matrix (supporting `partial_multipart` `½` for Q40–44 `a`/`b`), and Students Needing Support list.
- **Essay Review Studio 2.1 (`F-06`):** Enabled `admin_override`, preserved inline annotation `kind`, handled null `expected_revision`, structured `essay_stale_review` auto-reload, local draft autosave/recovery, and clickable feedback templates.

## Student Experience, Telegram & Performance
- **Uzbek Center & Mistake Notebook 2.0:** Separated 7-tab RASH Exam Library with search; Leitner Box 1–5 spaced-review scheduling (`1 / 3 / 7 / 14 / 30` days), `Due` filter, and `Remembered` / `Needs Practice` review actions.
- **Telegram Localization & Outbox Diagnostics:** Localized group summary cards across `uz` / `ru` / `en` covering all 4 pending review states, plus Admin Outbox inspection and audited retry.
- **Constant `O(1)` Database Scaling (`F-08`):** Eliminated N+1 queries across 4 hot endpoints; verified constant `8`/`15`/`15` queries across 10/50/100 students and 0 errors across 1,120 concurrent PostgreSQL 16 write operations.
- **Global Responsive Topbar & Subject Rail (`F-14`):** Fixed tablet topbar overlap across `768px–1279px` (`Layout.tsx`, `Navbar.tsx`, `SubjectSwitcher.tsx`, `workspace.css`) with dedicated semantic breakpoint classes, moving the subject + exam-goal rail cleanly below the topbar under `1280px` and rendering a single-row inline switcher at `>= 1280px` — verified with geometric zero-overlap assertions across 9 viewports (`360`–`1920px`) in light & dark themes.
- **100% Translation Parity & Zero Frontend Warnings (`F-12`):** `4,768 / 4,768 / 4,768` keys across `uz`/`ru`/`en`; `oxlint` reports 0 warnings and 0 errors across all 231 files.
