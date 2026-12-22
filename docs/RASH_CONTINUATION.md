# GRANDEC RASH Complete 1.0 — Continuation & Owner Handoff Guide

This document summarizes what was completed on `feat/rash-complete-1-0` (PR #159) and the exact operational steps required to transition from the **Engineering Release Candidate** to live production.

---

## 1. Completed Engineering Scope

All software workstreams (§2–§19 of the RASH Complete 1.0 engineering specification) are implemented and verified with automated tests and browser QA:

- **Backend**:
  - `apps/tests/rash_architecture.py` + `convert_legacy_uzbek_to_rash.py`: RASH-only Uzbek mode enforcement, safe legacy conversion, revision branching.
  - `apps/tests/rash_universal_import.py`: Schema `rash-manifest-1.0`, JSON/PDF/scanned-PDF/DOCX/TXT + separate answer key parser, duplicate checks, dry-run, transactional draft import, safe rollback.
  - `apps/tests/rash_builder.py`: 44Q/49-field scaffold, draft save with published-revision protection, strict pre-publish validation.
  - `apps/tests/views_rash_admin.py`: Builder, Universal Import, Teacher Workspace, Certificate Center, Admin Release Readiness, Calibration Admin (export/import/impact/approve/recalculate), and Certificate revocation APIs.
  - `apps/tests/rash_policy.py` & `apps/tests/rash_results.py`: Configurable versioned scoring policy, multi-reviewer essay score averaging, calibration impact preview, and bulk authorized recalculation.
  - `apps/essays/services.py` & `apps/webapi/views_essays.py` & `apps/tests/views_rash.py`: Essay Review Studio 2.0 (inline annotations, criterion feedback, exceptional decisions, `EssayReviewerAssessment`, immutable grade history, private supporting evidence via `X-Accel-Redirect`).
  - `apps/tests/views_mistakes.py` & `apps/tests/subject_center.py`: Student Mistake Notebook (incorrect + unanswered including `40a`/`40b`, filters, bookmark/resolve, isolated Retry Mistakes mode) and Smart Revision dashboard separating calibrated vs raw practice history.
  - `apps/tests/exam_analytics.py`, `apps/courses/homework_service.py`, `apps/notifications/rash_cards.py`: RASH group summary metrics, CSV/XLSX/PDF exports, 6 explicit Live Classroom states, configurable aggregate Telegram group summaries.
  - Additive migrations: `apps/tests/migrations/0040_rash_complete_release_schema.py` and `apps/essays/migrations/0026_essay_multi_reviewer_annotations.py`.
- **Frontend**:
  - `frontend/src/lib/rash.ts`: Typed API client for all RASH 1.0 endpoints.
  - `frontend/src/pages/RashBuilderPage.tsx` (`/teacher/rash-builder`): Smart RASH Builder 2.0 + Universal Import + Revision History.
  - `frontend/src/pages/RashWorkspace.tsx` (`/teacher/rash`): Teacher RASH Workspace + 6-state Live Classroom + Essay Queues + Mock Certificates + Telegram summary controls.
  - `frontend/src/pages/PanelRashAdmin.tsx` (`/panel/rash`): Admin Release Readiness + Calibration Administration + Mock Certificate Governance + Import Audit.
  - Upgraded `EssayTeacherReview.tsx`, `RashEssayReview.tsx`, `UzbekCenter.tsx`, `TeacherStudio.tsx`, `Layout.tsx`, `App.tsx`, `routeTitle.ts`, and `translations.json` (`uz`/`ru`/`en` parity).

---

## 2. Exact Next Steps for Owner Production Activation

1. **Review & Merge PR #159** after verifying green GitHub Actions checks on the final commit SHA.
2. **Deploy to Staging First**:
   - Run `python manage.py migrate` on staging PostgreSQL.
   - Deploy updated Nginx configs (`deploy/nginx/nginx.conf` / `nginx-ssl.conf` / `nginx-http.conf`) and verify `/media/essays/private/` and `/media/certificates/private/` return `404`.
3. **Import Authorized Content**:
   - Follow [`docs/RASH_IMPORT_GUIDE.md`](RASH_IMPORT_GUIDE.md) to import real Premium examinations from private storage into draft state, review editorial issues, and publish.
4. **Verify Official Essay Rubric & Calibration**:
   - Confirm official UZBMB 24-point 12-criterion rubric descriptors and record approval on active packages.
   - Collect real deduplicated student cohort responses, run psychometric calibration, inspect **Result Impact Preview** in `/panel/rash`, and approve the GRANDEC internal mock calibration profile.
5. **Enable Mock Certificates & Verify Telegram**:
   - Keep `RASH_MOCK_CERTIFICATES_ENABLED=false` until staging certificate PDF + QR verification is signed off.
   - Test live Telegram bot delivery and Mini App on a real staging group and student device before production rollout.
