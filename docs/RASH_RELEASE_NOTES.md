# GRANDEC RASH Complete 1.0 — Release Notes (Engineering Release Candidate)

**Branch**: `feat/rash-complete-1-0` (PR #159)  
**Scope**: Complete engineering release candidate for GRANDEC RASH Uzbek Language & Literature. Real Premium examination PDFs, official UZBMB rubric verification, real-cohort Rasch calibration approval, mock certificate activation, and live Telegram credentials remain deliberately owner-controlled post-merge gates.

---

## Highlights

### 1. RASH-Only Uzbek Language & Literature Architecture
- Enforced RASH-compatible modes (`practice` without mandatory essay, `full` with 24-point essay assessment) across exam creation, Studio, AI Converter, Admin Panel, and attempt-start endpoints.
- Historical ordinary Uzbek test results remain readable and preserved.
- Added safe non-destructive legacy conversion service (`apps/tests/rash_architecture.py`), Studio endpoint (`convert-to-rash/`), and management command (`convert_legacy_uzbek_to_rash`).
- Zero regressions across English, Chemistry, Biology, Law, and Attestation subjects.

### 2. Smart RASH Builder 2.0 (`/teacher/rash-builder`)
- Full 44-question / 49-objective-field builder supporting MCQ, A–F matching, short-answer with approved alternatives (`|`), independent `a`/`b` subparts (`40a`/`40b`), shared passages (Informational, Literary, Ghazal), numbered `[N]` fragment linking, rich content, topic classification, configurable duration, and essay topics.
- Local autosave with draft recovery banner, Ctrl+Z / Ctrl+Shift+Z Undo/Redo, question duplication, reordering, passage association, JSON manifest export, strict pre-publish validation, and full Revision History.

### 3. Universal RASH Import Pipeline (`/api/v1/rash/imports/`)
- Supports structured JSON (`rash-manifest-1.0`), text PDFs, scanned PDF detection (`ocr_required`), DOCX, plain text, and separate answer key files.
- Includes source page preview, editable question mapping, duplicate detection, dry-run validation, transactional draft import, `RashImportRecord` audit history, and safe rollback for unused drafts.
- Committed original synthetic 44-question / 49-field manifest at `docs/examples/rash_synthetic_manifest.json`.

### 4. Examination Revision Control & Audited Key Correction
- Published RASH packages are immutable against silent in-place mutation; edits branch a new revision preserving prior attempts, historical answer keys, grading policies, and passage links.
- Audited answer-key corrections (`attempt_admin_service.py`) trigger `update_rash_result`, creating a new `RashResultRevision` and superseding prior mock certificates cleanly.

### 5. Classroom Entitlement & Advanced Teacher Workspace (`/teacher/rash`)
- Teachers can assign teacher-owned or explicitly classroom-licensed RASH exams to authorized groups; active group members access assigned exams without individual PRO while unassigned Premium exams stay PRO-protected.
- Unified Teacher RASH Workspace with live KPIs, Live Classroom Monitor supporting all **6 explicit states** (`not_started`, `in_progress`, `submitted`, `essay_pending`, `awaiting_score_verification`, `finalized`), pending online essay queue, pending external score claim queue, teacher-scoped Mock Certificates table, configurable aggregate Telegram group summaries, and enriched CSV/XLSX/PDF analytics exports.

### 6. Essay Review Studio 2.0
- **Online Essays (`/teacher/essays/<id>/review`)**: Versioned 24-point 12-criterion rubric (half-point steps), interactive inline annotations, per-criterion feedback, exceptional grading decisions (`off_topic`, `blank`, `plagiarism`, `illegible`, `admin_override`) with mandatory >=10-char audit justification, multi-reviewer `EssayReviewerAssessment` support (averaging independently converted reviewer scores), and immutable grade audit history.
- **External Essay Claims (`RashEssayReview`)**: Student claim submission, teacher approve/reject/override, half-point validation, optional **private** supporting evidence upload/download (`essays/private/evidence/` protected behind Nginx + Django `X-Accel-Redirect`), exceptional decisions, and immutable audit history.

### 7. RASH Scoring Engine & Calibration Administration (`/panel/rash`)
- Configurable, versioned scoring policy (`DEFAULT_SCORING_POLICY`: A+ >=70, A >=65, B+ >=60, B >=55, C+ >=50, C >=46, below 46 non-qualifying) with clear separation between raw practice accuracy and calibrated Rasch mock results.
- Full Calibration Administration UI & API: privacy-preserving cohort export, JSON calibration import, fixed-item diagnostics, **Result Impact Preview** (before/after band distribution), superuser approval workflow (blocking synthetic fixtures in production), and authorized dry-run/apply recalculation.

### 8. Student Mistake Notebook & Smart Revision (`/uzbek`)
- Automatically collects incorrect and unanswered objective responses (including independent `40a`/`40b` subparts) after authorized result release.
- Supports filtering by topic, exam, date, and status (`unresolved`, `bookmarked`, `resolved`), bookmarking, resolved tracking, personal notes, and 1-click **Retry Mistakes** practice mode that never modifies original exam results or certificates.
- Uzbek Center cleanly separates **Calibrated RASH Mock History** from **Raw Practice History**, displays recently resolved mistakes, and surfaces verified accuracy-based practice recommendations.

### 9. Admin Release Readiness Dashboard, Security & Performance
- Admin dashboard (`/panel/rash`) explicitly separates **Engineering Readiness** from **Content & Operational Readiness**.
- Hardened private media prefixes (`essays/private/`, `certificates/private/`) verified against real Nginx across all 4 deployment templates (`nginx.conf`, `deploy/nginx/nginx.conf`, `deploy/nginx/nginx-http.conf`, `deploy/nginx/nginx-ssl.conf`).
- Eliminated 5 reverse OneToOne N+1 queries on non-RASH tests and 3 redundant prefetch queries in `SubmitAttemptService._execute`, restoring `test_single_multiple_text_correct` well within its query ceiling on both SQLite and PostgreSQL.
