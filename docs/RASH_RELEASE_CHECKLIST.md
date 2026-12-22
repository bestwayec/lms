# GRANDEC RASH Complete 1.0 — Release Checklist

This checklist strictly separates **Engineering Readiness** (completed and verified in PR #159) from **Owner-Dependent Operational & Content Activation Gates** (intentionally kept unapproved until the owner completes them post-merge).

---

## A. Engineering Readiness (COMPLETE — Verified in PR #159)

- [x] **RASH-only Uzbek enforcement**: All creation, Studio, AI Converter, Admin Panel, and attempt-start paths enforce RASH-compatible modes for Uzbek while preserving legacy results and non-RASH subjects.
- [x] **Additive-only Django migrations**: `tests.0040_rash_complete_release_schema` and `essays.0026_essay_multi_reviewer_annotations` apply cleanly with zero destructive operations and zero migration drift (`makemigrations --check`).
- [x] **Smart RASH Builder 2.0**: 44Q/49-field Practice & Full scaffold, passages/fragments, `a`/`b` subparts, autosave/draft recovery, Undo/Redo, pre-publish validation, revision control, JSON export.
- [x] **Universal RASH Import Pipeline**: JSON (`rash-manifest-1.0`), text PDF, scanned PDF detection, DOCX, TXT, separate answer keys, preview, duplicate detection, dry-run, transactional draft import, audit history, safe rollback, synthetic manifest fixture (`docs/examples/rash_synthetic_manifest.json`).
- [x] **Revision Control & Audited Key Correction**: Immutable published revisions; audited regrading produces new `RashResultRevision` and supersedes affected mock certificates.
- [x] **Classroom Entitlement**: Group-assigned RASH access without individual PRO; PRO protection preserved for unassigned Premium; multi-group, removed-member, deadline, expired-subscription, and cross-group isolation verified.
- [x] **Essay Review Studio 2.0**: Online 24-pt 12-criterion rubric with inline annotations, per-criterion feedback, exceptional decisions, multi-reviewer averaging, immutable grade history; external claim workflow with private evidence upload/download and audit trail.
- [x] **RASH Scoring & Calibration Engine**: Configurable versioned thresholds (A+ >=70 .. C >=46), extreme-score safeguards, raw vs calibrated separation, privacy-preserving cohort export, calibration import, impact preview, superuser approval gate (excluding synthetic fixtures), authorized recalculation.
- [x] **Student Mistake Notebook & Smart Revision**: Automatic incorrect/unanswered collection (`40a`/`40b`), filters, bookmark/resolve tracking, isolated Retry Mistakes mode, separated calibrated vs raw history, accuracy-based recommendations.
- [x] **Teacher Workspace & 6-State Live Classroom**: Unified `/teacher/rash` workspace, 6 live states (`not_started`, `in_progress`, `submitted`, `essay_pending`, `awaiting_score_verification`, `finalized`), enriched CSV/XLSX/PDF analytics exports, configurable aggregate Telegram summaries.
- [x] **Admin Readiness & Governance (`/panel/rash`)**: Separates engineering readiness from content/calibration/rubric/certificate/Telegram gates.
- [x] **Private Media & Security Hardening**: Nginx 404 + `X-Accel-Redirect` verified across all 4 Nginx configs for `essays/private/` and `certificates/private/`; XSS sanitization; Bandit 0 high findings; zero secret leaks.
- [x] **Responsive UI & E2E Visual QA**: Light & dark modes verified across 360px, 390px, 768px, 1024px, 1366px, and 1920px with zero horizontal overflow and zero uncaught page errors.

---

## B. Owner-Dependent Activation Gates (POST-MERGE — Intentionally Gated)

- [ ] **1. Rights & Editorial Content Import**: Import real Premium 1, 2, 5, 6 (and any additional official/licensed exams) from private storage using `import_rash_practice` or Universal Import, resolve all editorial issues, confirm distribution rights, and explicitly publish.
- [ ] **2. Official Essay Rubric Verification**: Independently verify the official UZBMB 2025 24-point 12-criterion rubric descriptors and exceptional-case rules (`uzbmb.uz`), update the versioned rubric configuration, and record `rubric_approved_by` / `rubric_approval_reference` on each active package.
- [ ] **3. Real-Cohort Calibration Approval**: Collect real student practice attempts (deduplicated, non-synthetic), export anonymized cohort JSON, perform psychometric Rasch item calibration & linking review, preview result impact in `/panel/rash`, and approve the GRANDEC internal mock calibration profile.
- [ ] **4. Scoring Policy & Rounding Sign-Off**: Verify rounding rules and grade thresholds (`46/50/55/60/65/70`) against applicable official methodology before activating production calibrated reporting.
- [ ] **5. Mock Certificate Issuance Flag**: Deploy updated Nginx private-media templates (`nginx.conf` / `deploy/nginx/*`), verify `/media/certificates/private/` and `/media/essays/private/` return `404` in staging, inspect one generated GRANDEC mock PDF + QR verify link, and only then flip `RASH_MOCK_CERTIFICATES_ENABLED=true` if authorized.
- [ ] **6. Live Telegram Verification**: Configure production bot token, webhook, and outbox worker; verify 1 private student notification card, 1 teacher aggregate group summary (confirming no student PII leaks), and 1 live Telegram Mini App session on iOS/Android.
- [ ] **7. Staging Migration & Smoke Test**: Apply `python manage.py migrate` on a staging backup snapshot first, verify zero migration conflicts, and sign off before merging PR #159 into `main` or deploying to production.
