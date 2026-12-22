# GRANDEC RASH 2.0 — Phase 0 Baseline Audit & Traceability Matrix

- **Repository:** `bestwayec/lms`
- **Target Branch:** `feat/rash-2-0-production-excellence`
- **Verified `origin/main` Baseline:** `f7a1ee5` (`v5.7.0`)
- **Branch Starting HEAD:** `116e5b40d18fbe42222f8c78ab691eb6096e8717` (`_stitch_ref/` exports preserved untouched)
- **Audit Date:** 2026-12-05
- **Default Official Equivalence Flag:** `official_national_equivalence=False`, `RASH_MOCK_CERTIFICATES_ENABLED=False`

---

## 1. Documentation & Source Scope Inspected

### Existing Documentation Reviewed
- `docs/RASH_1_1_FINAL_REPORT.md`, `docs/RASH_1_1_SCORING_AUDIT.md`, `docs/RASH_1_1_CONTINUATION.md`, `docs/RASH_1_1_SECURITY_REPORT.md`, `docs/RASH_1_1_PERFORMANCE_REPORT.md`
- `docs/RASH_COMPLETE_ARCHITECTURE.md`, `docs/RASH_SCORING_POLICY.md`
- `docs/NEXT_10_0_FEATURE_MATRIX.md`, `docs/NEXT_10_0_SUPERADMIN_MATRIX.md`, `docs/NEXT_10_0_CONVERTER_BENCHMARK.md`, `docs/NEXT_10_0_DEVICE_MATRIX.md`
- `docs/RASH_2_0_ARCHITECTURE.md`, `docs/RASH_2_0_SCORING_AUDIT.md`, `docs/RASH_2_0_SUBJECT_MATRIX.md`, `docs/RASH_2_0_CALIBRATION_REPORT.md`, `docs/RASH_2_0_FEATURE_MATRIX.md`, `docs/RASH_2_0_PROGRESS.md`, `docs/RASH_2_0_TEST_RESULTS.md`

### Source Modules Audited
- Core math, policy, calibration, architecture & grading: `apps/tests/rasch_core.py`, `apps/tests/rasch_engine.py`, `apps/tests/rash_policy.py`, `apps/tests/rash_calibration.py`, `apps/tests/rash_architecture.py`, `apps/tests/rash_results.py`, `apps/tests/rash_subjects.py`, `apps/tests/scoring.py`, `apps/tests/exam_profiles.py`, `apps/tests/services.py`, `apps/tests/attempt_admin_service.py`, `apps/tests/reconciliation.py`, `apps/tests/models.py`
- Admin, builder, subject centers & OMR: `apps/tests/views_rash_admin.py`, `apps/tests/views_rash.py`, `apps/tests/views.py`, `apps/tests/views_learning.py`, `apps/tests/subject_center.py`, `apps/tests/studio_service.py`, `apps/tests/rash_builder.py`, `apps/tests/omr_service.py`, `apps/tests/views_omr.py`, `apps/tests/views_teacher_inspector.py`, `apps/tests/exam_analytics.py`
- Results, certificates & Telegram delivery: `apps/results/models.py`, `apps/results/views.py`, `apps/results/serializers.py`, `apps/results/tasks.py`, `apps/results/services/pdf_service.py`, `apps/results/pdf_generator.py`, `apps/certificates/services/rash.py`, `apps/certificates/services/generation.py`, `apps/certificates/views.py`, `apps/notifications/rash_cards.py`, `apps/notifications/services/telegram_service.py`

---

## 2. Phase 0 -> Post-Phase-1 Traceability Matrix

Classification legend: `VERIFIED` | `PARTIAL` | `MISSING` | `DEFECT` | `EXTERNALLY BLOCKED`

### A. Universal Rasch Core 2.0 (Math & Scoring — Workstream 2, commits `6c83e07`, `1c6e811`)

| ID | Requirement | Baseline Status | Post-Phase-1 Status | Verified Evidence / Implementation Detail |
| --- | --- | --- | --- | --- |
| W2-01 | Stable 1PL logistic `P(X=1\|theta,b) = 1/(1+exp(b-theta))` & bounded ability estimation | `VERIFIED` | `VERIFIED` | Two-branch `logistic` / `rasch_1pl_prob` and bisection `estimate_1pl_ability` in `apps/tests/rasch_core.py`, verified against independent Python reference (`1e-8` / `1e-12`) in `tests/test_rash_2_0_phase1_core.py`. |
| W2-02 | Finite extreme-score handling (`0%` and `100%`) & strict monotonicity | `VERIFIED` | `VERIFIED` | Continuity-adjusted bounded estimation across `0..N` and PCM categories, verified finite and strictly monotone in `tests/test_rash_2_0_phase1_core.py`. |
| W2-03 | JMLE item-difficulty estimation, convergence, missing responses, SE/Infit/Outfit, connected graph | `PARTIAL` | `VERIFIED` | `estimate_1pl_jmle` (`max_iter=80`) uses iteratively-trimmed exact-marginal core JMLE + missing (`None`) observation mask + bounded PROX extreme-item fallback; exposes `max_delta`, `active_persons`, `active_items`, `pcm_person_fit_and_se`, and missing-aware `compute_item_diagnostics` / `is_connected_bipartite`. |
| W2-04 | Configurable scale transformations (`scale_mean`, `scale_sd`, bounds), rounding & reproducible scoring | `PARTIAL` | `VERIFIED` | `transform_ability_to_scale` in `rasch_core.py`, validated `scale_mean`/`scale_sd`/`scale_min`/`scale_max` in `rash_policy.py`, wired into `scale_mock_result` & `scoring_policy_snapshot`. |
| W2-05 | Explicit 5-state scoring taxonomy (`RAW`, `EXPERIMENTAL_DYNAMIC_WEIGHTED`, `UNCALIBRATED_RASCH`, `CALIBRATED_GRANDEC_MOCK`, `OFFICIAL_EQUIVALENT`) | `DEFECT` | `VERIFIED` | Canonical `SCORING_STATES` + `resolve_scoring_state()` in `rasch_core.py`; managed RASH Practice fixed to `SCORING_TIER_RAW`; `scoring_state` & `official_national_equivalence` exposed on `assessment_payload`, `ResultListSerializer` (prefetched), and `ResultDetailSerializer`. |
| W2-06 | Legacy `RaschEngine` isolation, English guard & elimination of unsafe official-mode triggers | `DEFECT` | `VERIFIED` | `RaschEngine` docstrings clarified as legacy `EXPERIMENTAL_DYNAMIC_WEIGHTED`; `update_test_question_stats` / `recalculate_test_rasch` / `RecalculateRaschView` exclude English tests (`400`), managed RASH packages (`409`), voided attempts, voided results, and revision attempts; never emits `MODE_OFFICIAL`. |
| W2-07 | Official national equivalence (`OFFICIAL_EQUIVALENT`, `official_national_equivalence=True`) | `EXTERNALLY BLOCKED` | `EXTERNALLY BLOCKED` | Requires owner-verified UZBMB policy, official rubric approval, and real representative calibration cohorts. Default remains `official_national_equivalence=False`. |

### B. All-Subject Assessment Architecture & Strict English Exclusion (Workstream 3, commits `8ad875f`, `1c6e811`)

| ID | Requirement | Baseline Status | Post-Phase-1 Status | Verified Evidence / Implementation Detail |
| --- | --- | --- | --- | --- |
| W3-01 | Uzbek Language & Literature RASH Practice & Full Mock (44Q/49 fields + 24-pt essay) | `VERIFIED` | `VERIFIED` | Preserved intact across `rash_architecture.py`, `rash_builder.py`, `rash_subjects.py`, `exam_profiles.py`. |
| W3-02 | Chemistry & Biology domain normalizers (formulas, arrows, ions, decimal commas, genetic crosses, Uzbek apostrophes) | `DEFECT` | `VERIFIED` | Fixed Chemistry `+`, ion charges (`Fe 3+`, `SO4 2-`), and `APOSTROPHES` normalization + Biology decimal-comma ordering (`2,5` -> `2.5`) and genetics cross `×` normalization in `apps/tests/rash_subjects.py`. |
| W3-03 | Subject-aware evaluation across `TEXT_MATCH`, `GAP_FILL`, `DUAL_OPEN_CALC` & result serializers | `DEFECT` | `VERIFIED` | `services.py`, `scoring.py`, and `apps/results/serializers.py` prioritize non-English `check_subject_short_answer` (including revisioned items) and stored `attempt.objective_awards`. |
| W3-04 | Law Rasch practice profiles, case studies, open responses & non-official labeling | `PARTIAL` | `VERIFIED` | Explicit `official_certificate_claimed=False` on `SubjectRaschSpec`, legal citations (`15-modda` / `15 modda`), and `LEGAL_CASE_STUDY` + open-response flow verified. |
| W3-05 | Attestation independent configurability & practice-only registration | `PARTIAL` | `VERIFIED` | `panel_rash_register_package_view` defaults Attestation to `practice` + `attestation_general` and rejects `full` (`400 attestation_practice_only`). |
| W3-06 | Subject-accurate RASH PDF certificates & Telegram notifications (no Uzbek text leak) | `DEFECT` | `VERIFIED` | Added `subject_certificate_subtitle()` & `subject_telegram_header()`, wired into `pdf_service.py`, `certificates/services/rash.py`, and `telegram_service.py`; multi-subject workspace `?subject=` filter preserves `<= 18` query ceiling. |
| W3-07 | Strict English exclusion (IELTS Academic/General, Multilevel/CEFR, Reading/Listening/Writing/Speaking) & historical `subject="uzbek"` English audit | `DEFECT` | `VERIFIED` | `is_english_assessment()` precedence enforced in `exam_profiles.py`, `rash_architecture.py` (`resolve_uzbek_rash_mode`, `enforce_uzbek_attempt_mode`, `convert_legacy_uzbek_test_to_rash`); added read-only `audit_historical_english_subject_ambiguities()`. |

### C. Calibration Governance 2.0 (Workstream 4, commit `5c4a5e2`)

| ID | Requirement | Baseline Status | Post-Phase-1 Status | Verified Evidence / Implementation Detail |
| --- | --- | --- | --- | --- |
| W4-01 | Cohort exclusion (previews, voided attempts, voided/deleted results, retakes, revision, trial parts, ungraded items, flagged items) | `DEFECT` | `VERIFIED` | `rash_calibration.py::build_eligible_cohort` uses `Result.all_objects` status map, filters flagged `needs_review` items, orders retakes by `(student_id, started_at, completed_at, pk)`, excludes all invalid cohorts, and stays within `<= 12` SQL queries (`F-08`). |
| W4-02 | Cross-subject isolation & anchor-item cross-form equating validation | `PARTIAL` / `MISSING` | `VERIFIED` | `parse_calibration_parameters` rejects cross-subject imports; `validate_cross_form_equating()` enforces same-subject, same-model, approved non-synthetic source, `>= 3` anchors, evidence, and bounded drift. |
| W4-03 | Explicit separation of partial-credit / multipart items from dichotomous 1PL | `DEFECT` | `VERIFIED` | `detect_partial_credit_items()` blocks dichotomous `rasch_1pl` calibration import and JMLE estimation (`400 partial_credit_requires_pcm`) whenever `DUAL_OPEN_CALC` / `MATCHING_MATRIX` / multi-blank / multi-pair / `partial_credit` items exist. |
| W4-04 | Frozen approved calibration snapshot immutability & historical reproducibility | `PARTIAL` | `VERIFIED` | `RashCalibration.save()` raises `ValueError` if immutable parameters change after approval while permitting lifecycle status transitions; submissions never mutate calibration parameters. |
| W4-05 | Regrading governance: mandatory impact preview, authorization, provenance, changed-result log, cert/analytics reconciliation & notifications | `PARTIAL` | `VERIFIED` | `panel_rash_recalculate_view` requires fresh `rash.calibration_impact_previewed` audit event matching `impact_digest` (`409 impact_preview_required` / `stale_impact_preview`); `recalculate_package_results` validates `model_type`, records `changed_results`, supersedes old certs in `RashCertificateHistory`, counts notifications, reconciles analytics, and preserves `<= 12` queries on preview. |
| W4-06 | Historical calibration version inspection & mock certificate restriction preservation | `PARTIAL` | `VERIFIED` | Added `GET /api/v1/panel/rash/calibrations/<id>/` (`panel_rash_calibration_detail_view`), `result_revisions_count` annotation, and preserved `RASH_MOCK_CERTIFICATES_ENABLED=False`. |
| W4-07 | Independent owner operations (actual UZBMB calibration datasets, official rubric sign-off) | `EXTERNALLY BLOCKED` | `EXTERNALLY BLOCKED` | Requires real non-synthetic cohorts and owner/regulator sign-off. |

---

## 3. Phase 2 (2A + 2B + 2C) Completion Traceability Matrix — **COMPLETE (`2026-12-06`)**

| ID | Phase & Workstream | Status | Verified Code Commit(s) | Verified Evidence / Exit Gate |
| --- | --- | --- | --- | --- |
| P2A-01 | **Phase 2A — Universal Import 3.0 & Intelligent Converter** (unified DOCX/PDF/XLSX/CSV/JSON pipeline, OMML formulas, 2-col PDF reflow, Cyrillic/conflict key parsing, Vision hardening, checkpoints, per-page retry, quota refund, persistent review-confirmed Studio handoff) | `VERIFIED` | `a2a1f0f` | `191 passed, 0 failed` (`test_rash_2_0_phase2_import.py` + converter/OCR/Studio suites); 468-row benchmark `468/468` matched, `99.15%` exact stems; zero DB migrations. |
| P2B-01 | **Phase 2B — Teacher Fast Paster Engine & Smart Builder 3.0** (`<100ms` deterministic Word/Telegram fast paster, IUPAC Chemistry auto-formatter, EXIF-stripped clipboard image upload, atomic shared passage range linker, all-5-subject templates/topics, reorder/duplicate/bulk-edit/undo-redo, Validation Inspector 1-click targets, zero-leak Live Student Preview, `Test.content_version`) | `VERIFIED` | `994d0d5`, `365e40e` | `67 passed, 0 failed` (`test_rash_2_0_phase2_builder.py`, `test_teacher_studio.py`, `test_rash_2_0_phase2_import.py`, `test_rash_2_0_phase1_subjects.py`); zero DB migrations. |
| P2C-01 | **Phase 2C — Full Attempt Lifecycle Hardening (All 5 Subjects)** (server-authoritative timer expiry & scheduled `available_until` deadlines with explicit `ATTEMPT_EXPIRED`/`DEADLINE_EXCEEDED`/`ATTEMPT_CLOSED`, heartbeat endpoint `/api/tests/attempts/<id>/heartbeat/`, server-confirmed ACK payloads, idempotent offline queue batch sync, multi-device takeover & Web↔Telegram continuation) | `VERIFIED` | `dede6e2` | Verified across `uzbek`, `chemistry`, `biology`, `law`, `english` in `tests/test_rash_2_0_phase2_reliability.py` & `tests/test_exam_finalization.py` (Batch 1: `27 passed`). |
| P2C-02 | **Phase 2C — Transactional & Idempotent Finalization (Zero Duplicates)** (row-locked `_timeout_attempt`/`_finalize_pending_grading`, idempotent `award_attempt_completion_xp`, atomic `NotificationLog.dedup_key` claiming on Telegram & Email, voided/pending guards on `process_test_result_task`) | `VERIFIED` | `dede6e2` | Verified exact counts `1 Attempt / 1 Result / 1 Certificate / 1 EducationalXPEvent / 1 Telegram NotificationLog / 1 Email NotificationLog` across duplicate submits, timeout races & 3× Celery retries. |
| P2C-03 | **Phase 2C — All-Subject Grading Transitions & Safe Dry-Run Backfill** (RASH 1.1 Uzbek fix preserved + Chemistry/Biology/Law/English `pending_grading -> completed`, teacher essay review & re-review, atomic `TeacherUpdateAttemptScoreView`, aligned `_regrade_locked`, certificate revocation on regrade/override/deletion, `backfill_inconsistent_results` read-only default `--dry-run` with explicit `--apply`) | `VERIFIED` | `dede6e2` | Combined Phase 2C Exit Gate: **Batch 1 (`27 passed`) + Batch 2 (`40 passed`) + Batch 3 (`38 passed`) = `105 passed, 0 failed`**; `manage.py check` clean; `makemigrations --check --dry-run` clean; `ruff check .` clean; `_stitch_ref/` untouched. |

---

## 4. Phase 3A Completion Traceability Matrix — **Superadmin Full Control 6.0 COMPLETE (`2026-12-06`)**

| ID | Phase & Workstream | Status | Verified Code Commit | Verified Evidence / Exit Gate |
| --- | --- | --- | --- | --- |
| P3A-01 | **Full Business Resource CRUD & Eligible Permanent Delete** (`POST/GET/PATCH` & `permanent-delete` for Students/Teachers/Admins; Resource Center expansion covering Exam Profiles, Student Answers, Essays/Speaking, Homework/Submissions, Attendance Sessions/Records, Telegram Members/Destinations, Vocabulary/Grammar, Arena Rooms/Questions/Tournaments, Conversion Jobs, Calibrations, Weekly Reports, and Orphan Media; documented in `docs/RASH_2_0_SUPERADMIN_MATRIX.md`) | `VERIFIED` | `723fab4` | `test_rash_2_0_phase3_superadmin.py` + `test_rash_2_0_superadmin.py` (**Batch 1: `19 passed`**) & `test_resource_center.py` + `test_superadmin_account_lifecycle.py` (**Extra regression: `39 passed`**). |
| P3A-02 | **Mandatory Impact Preview, Reviewed Dependency Modes & Post-Mutation Reconciliation** (`impact_summary`, `impact_digest`, signed `review_token`, owner-selected `reassign` / `detach` / `cascade`, atomic `bulk-delete` rollback on stale token, manual result provenance, grade corrections, certificate revocation, service-account rotation, and idempotent `reconcile_academic_change` across XP, rankings, homework, certificates, `ReviewCard`s, and `RashCalibration` eligibility) | `VERIFIED` | `723fab4` | Batch 1 (`19 passed`) + Batch 2 (`test_attempt_administration.py`, `test_rash_2_0_phase2_reliability.py`, `test_rash_2_0_phase1_calibration.py`: **`28 passed`**) = **`86 passed, 0 failed`** combined. |
| P3A-03 | **Non-Negotiable Safeguards & Governance** (RBAC `403`, last active superadmin & `retained_audit_actor` protection, financial & immutable audit retention even in `cascade` mode, zero auth-secret/token exposure, shared active file preservation, active `IN_PROGRESS` exam blocking until explicit termination, live password re-auth, confirmation phrase, reason & immutable audit logging) | `VERIFIED` | `723fab4` | Verified end-to-end in `test_rash_2_0_phase3_superadmin.py`; `manage.py check` clean; `makemigrations --check --dry-run` clean (zero migrations); `ruff check .` clean; `_stitch_ref/` untouched. |

## 5. Phase 3B & Phase 3 Final Completion Traceability Matrix — **PHASE 3 (3A + 3B) COMPLETE (`2026-12-06`)**

| ID | Phase & Workstream | Status | Verified Code Commit | Verified Evidence / Exit Gate |
| --- | --- | --- | --- | --- |
| P3B-01 | **Teacher Analytics 3.0 — All-5-Subject Student × Question Matrix & Drill-Down** (Uzbek, Chemistry, Biology, Law, English; honest Phase 1 `scoring_state`, strict English non-Rasch isolation with independent `english_summary`/`english_skills`, difficulty metrics, time spent, pending grading queue, essay criterion averages, historical progress, teacher/student isolation, unreleased answer-key non-leakage, zero N+1 batched queries) | `VERIFIED` | `a7f7a8c` | `test_rash_2_0_phase3_analytics_telegram.py` + `test_exam_analytics.py` (**Batch 1: `13 passed, 0 failed`**); bounded SQL query count asserted under cohort scaling. |
| P3B-02 | **Cross-Subject Mistake Notebook & Leitner Spaced Repetition** (`MistakeVaultView` `subject`/`subject_counts`, `?subject=all` cross-subject `ReviewCard` queue, resolved-card retirement, `check_subject_short_answer` domain evaluation for Chemistry/Biology/Law/Uzbek, canonical `assessment_subject` alignment with Phase 3A `reconcile_academic_change`) | `VERIFIED` | `a7f7a8c` | Verified in `test_rash_2_0_phase3_analytics_telegram.py` + `test_learning_path.py` (**Batch 2: `15 passed, 0 failed`**). |
| P3B-03 | **Authorized Safe Exports (PDF, XLSX, CSV) & Stale-Report Auto-Rebuild** (full Unicode PDF/XLSX/CSV for Uzbek Latin `oʻ`, Cyrillic `Қўқон`, Chemistry `H₂SO₄`/`Fe³⁺`; formula-injection neutralization including leading-whitespace payloads in `safe_cell`; live `no-store` exports + automatic stale weekly report rebuild via `?auto_rebuild=1`, pre-send rebuild, and `/rebuild-stale/`) | `VERIFIED` | `a7f7a8c` | Verified via `pypdf`, `openpyxl`, and `csv` in `test_rash_2_0_phase3_analytics_telegram.py` (**Batch 1: `13 passed`**). |
| P3B-04 | **Telegram 6.0 (Group Linking, Permissions, Sync, Deep Links, All-Subject TMA, Localization, Outbox & Default Group Privacy Guard)** (`check_connection`, `sync_chat_member`, localized `test_`/`exam_`/`hw_`/`essay_` deep links, `/tma/api/` HMAC-SHA256 + replay rejection + distinct Rasch vs English cards + zero N+1, `UZ`/`RU`/`EN` aggregate group summaries with default privacy guard `403 group_privacy_blocked`, private-only group leaderboard DM, outbox `?scope=all` diagnostics + retry idempotency, webhook + polling compatibility) | `VERIFIED (MOCKED/INTEGRATION)` | `a7f7a8c` | Verified across Batch 1 (`13 passed`), Batch 2 (`15 passed`), and Batch 3 (`test_rash_2_0_phase3_superadmin.py`, `test_rash_2_0_phase1_subjects.py`, `test_rash_2_0_phase2_reliability.py`: **`33 passed`**) = **`61 passed, 0 failed`**; `manage.py check` clean; `makemigrations --check --dry-run` clean (zero migrations); `ruff check .` clean; `_stitch_ref/` untouched. Note: Telegram API delivery verified via mocked/integration tests rather than live native Telegram client acceptance. |

### Phase 4 Handoff
- **Phase 3 (3A Superadmin 6.0 + 3B Teacher Analytics 3.0, Safe Exports & Telegram 6.0) is COMPLETE.**
- `_stitch_ref/` design exports are untouched vs `116e5b40d18fbe42222f8c78ab691eb6096e8717`. Ready for **Phase 4 — Stitch UI 2.0, Teacher Fast Paster UI & Universal CBT 5.0** in dedicated chats.



