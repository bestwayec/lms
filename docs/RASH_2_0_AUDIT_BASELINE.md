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

## 2. Phase 0 Traceability Matrix (Baseline Status & Phase 1 Remediation Plan)

Classification legend: `VERIFIED` | `PARTIAL` | `MISSING` | `DEFECT` | `EXTERNALLY BLOCKED`

### A. Universal Rasch Core 2.0 (Math & Scoring — Workstream 2)

| ID | Requirement | Baseline Status | Verified Evidence / Defect Detail | Phase 1 Target |
| --- | --- | --- | --- | --- |
| W2-01 | Stable 1PL logistic `P(X=1\|theta,b) = 1/(1+exp(b-theta))` & bounded ability estimation | `VERIFIED` | `rasch_core.py::logistic`, `rasch_1pl_prob`, `estimate_1pl_ability` use two-branch exp and bisection on `[-40, 40]` with `N*(r+0.5)/(N+1)` continuity adjustment. | Keep & add clean-room reference coverage across extreme logits |
| W2-02 | Finite extreme-score handling (`0%` and `100%`) & strict monotonicity | `VERIFIED` | `estimate_1pl_ability` and `estimate_pcm_ability` produce finite ordered logits across `0..N`. | Verify in `test_rash_2_0_phase1_core.py` |
| W2-03 | JMLE item-difficulty estimation, convergence, missing responses, SE/Infit/Outfit, connected graph | `PARTIAL` | `estimate_1pl_jmle` & `compute_item_diagnostics` work for complete boolean matrices, but treat `None` cells as incorrect (`0.0`) rather than missing, use tight `max_iter=40`, omit `max_delta` in diagnostics, and lack `pcm_person_fit_and_se`. | Fix `None` handling via observation mask, raise `max_iter=80`, expose `max_delta` & `pcm_person_fit_and_se` |
| W2-04 | Configurable scale transformations (`scale_mean`, `scale_sd`, bounds), rounding & reproducible scoring | `PARTIAL` | `rash_policy.py` supports `rounding` & `decimal_places`, but `rash_results.py:64` hardcodes `50 + 10*(theta-mean)/sd` without configurable scale policy parameters or shared `transform_ability_to_scale` helper. | Add `transform_ability_to_scale` in `rasch_core.py`, configurable scale fields in `rash_policy.py`, wire into `scale_mock_result` |
| W2-05 | Explicit 5-state scoring taxonomy (`RAW`, `EXPERIMENTAL_DYNAMIC_WEIGHTED`, `UNCALIBRATED_RASCH`, `CALIBRATED_GRANDEC_MOCK`, `OFFICIAL_EQUIVALENT`) | `DEFECT` | `rasch_core.py` defines 6 internal `SCORING_TIER_*` strings; `rash_results.py:149` mislabels managed RASH Practice packages as `experimental_dynamic_weighted_practice` instead of `raw_score`; `ResultListSerializer`/`ResultDetailSerializer` omit unified `scoring_state` & `official_national_equivalence`. | Add canonical 5-state constants + `resolve_scoring_state()`, fix practice tier to `SCORING_TIER_RAW`, expose in result APIs & `assessment_payload` |
| W2-06 | Legacy `RaschEngine` isolation, English guard & elimination of unsafe official-mode triggers | `DEFECT` | `evaluate_attempt_rasch` removed `>=30` official promotion (`VERIFIED`), **but** `update_test_question_stats` / `recalculate_test_rasch` / `RecalculateRaschView` do NOT exclude English tests, voided attempts/results, revision attempts, or managed RASH packages, and docstrings still mention "Continuous 1PL Rasch IRT" / "official BMB Grade". | Harden `RaschEngine` & `RecalculateRaschView` guards, fix docstrings, never emit `MODE_OFFICIAL` |
| W2-07 | Official national equivalence (`OFFICIAL_EQUIVALENT`, `official_national_equivalence=True`) | `EXTERNALLY BLOCKED` | Requires owner-verified UZBMB policy, official rubric approval, and real representative calibration cohorts. Default remains `False`. | Preserve `official_national_equivalence=False` |

### B. All-Subject Assessment Architecture & Strict English Exclusion (Workstream 3)

| ID | Requirement | Baseline Status | Verified Evidence / Defect Detail | Phase 1 Target |
| --- | --- | --- | --- | --- |
| W3-01 | Uzbek Language & Literature RASH Practice & Full Mock (44Q/49 fields + 24-pt essay) | `VERIFIED` | Preserved in `rash_architecture.py`, `rash_builder.py`, `rash_subjects.py`, `exam_profiles.py`. | Preserve untouched |
| W3-02 | Chemistry & Biology domain normalizers (formulas, arrows, ions, decimal commas, genetic crosses) | `DEFECT` | `rash_subjects.py:120` `(?<!\d)\s*\+\s*` fails when reactant ends in digit (`'2h2 +o2->2h2o'` vs `'2h2+o2->2h2o'`); `rash_subjects.py:133-134` splits `,` before normalizing `2,5` -> `2.5` (`'2, 5'`) and does not normalize `×` genetics cross. | Fix Chemistry `+`/ion spacing & Biology decimal-comma/cross order in `rash_subjects.py` |
| W3-03 | Subject-aware evaluation across `TEXT_MATCH`, `GAP_FILL`, `DUAL_OPEN_CALC` & result serializers | `DEFECT` | `services.py:1765` evaluates `if q_cfg.get("rash_revision"):` BEFORE checking Chemistry/Biology/Law, bypassing domain normalizers on revisioned items; `DUAL_OPEN_CALC` (`1626`) and `grade_gap_fill` (`scoring.py`) omit `check_subject_short_answer`; `ResultDetailSerializer:457` recomputes `dual_open_calc` without `objective_awards` / subject evaluator. | Check non-English subject evaluator first across `TEXT_MATCH`, `GAP_FILL`, `DUAL_OPEN_CALC`, and prefer `objective_awards` in `ResultDetailSerializer` |
| W3-04 | Law Rasch practice profiles, case studies, open responses & non-official labeling | `PARTIAL` | `ms_law` & `check_subject_short_answer("law")` exist, `LEGAL_CASE_STUDY` works; needs explicit `official_certificate_claimed=False` guard and coverage alongside shared legal scenario + open responses. | Add explicit spec metadata and end-to-end Law tests |
| W3-05 | Attestation independent configurability & practice-only registration | `PARTIAL` | `exam_profiles.py` defines `attestation_general`, `resolve_subject_rasch_profile` supports practice when requested, **but** `panel_rash_register_package_view:688` defaults `attestation` to `mode="full"` instead of `mode="practice"` + `attestation_general`. | Default Attestation registration to `practice` + `attestation_general` and reject `full` mode |
| W3-06 | Subject-accurate RASH PDF certificates & Telegram notifications (no Uzbek text leak) | `DEFECT` | `apps/results/services/pdf_service.py:293` hardcodes `"O‘ZBEK TILI VA ADABIYOTI · ICHKI SINOV BAHOLASH"` on all RASH certificates; `apps/notifications/services/telegram_service.py:413` hardcodes `"🎓 *Ona Tili & Adabiyot*"` for all subjects. | Add `subject_certificate_subtitle()` and `subject_telegram_header()`, pass `subject` from `certificates/services/rash.py` and `telegram_service.py` |
| W3-07 | Strict English exclusion (IELTS Academic/General, Multilevel/CEFR, Reading/Listening/Writing/Speaking) & historical `subject="uzbek"` English audit | `DEFECT` | `convert_legacy_uzbek_test_to_rash` (`rash_architecture.py:298`) & `profile_for_test` (`exam_profiles.py:225`) do not check `is_english_assessment()` first; `enforce_uzbek_attempt_mode` (`rash_architecture.py:224`) checks `test.subject == "uzbek"` before English; `resolve_uzbek_rash_mode` does not reject forced `rash_mode` on English; no read-only historical ambiguity audit helper exists. | Enforce `is_english_assessment()` precedence across all entry points and add `audit_historical_english_subject_ambiguities()` |

### C. Calibration Governance 2.0 (Workstream 4)

| ID | Requirement | Baseline Status | Verified Evidence / Defect Detail | Phase 1 Target |
| --- | --- | --- | --- | --- |
| W4-01 | Cohort exclusion (previews, voided attempts, voided/deleted results, retakes, revision, trial parts, ungraded items, flagged items) | `DEFECT` | `rash_calibration.py:214` checks nonexistent `Result.voided_at` instead of `grading_status == "voided"`; does not exclude `trial_part_id`, `pending_grading`, ungraded `StudentAnswer.is_correct is None`, partial-credit outcomes in 1PL mode, or `Question.needs_review=True` items; orders retakes without `started_at`. | Fix `Result.all_objects` status check, add all exclusions and stats counters, preserve `<= 12` query budget |
| W4-02 | Cross-subject isolation & anchor-item cross-form equating validation | `PARTIAL` / `MISSING` | `parse_calibration_parameters` does not check optional `data["subject"]` against `package.subject`; no `validate_cross_form_equating()` exists for anchor-item equating with drift diagnostics & evidence validation. | Reject cross-subject imports; implement `validate_cross_form_equating()` |
| W4-03 | Explicit separation of partial-credit / multipart items from dichotomous 1PL | `DEFECT` | `rash_calibration.py` & `panel_rash_estimate_calibration_view` permit running/importing dichotomous `rasch_1pl` on packages with `DUAL_OPEN_CALC` / `MATCHING_MATRIX` / `partial_credit=True`, silently collapsing partial credit into binary correctness. | Add `detect_partial_credit_items()`, block binary 1PL calibration when partial-credit items exist |
| W4-04 | Frozen approved calibration snapshot immutability & historical reproducibility | `PARTIAL` | `update_rash_result` looks up calibration by `attempt.started_at` and never mutates difficulty parameters on submit (`VERIFIED`), **but** `RashCalibration.save()` has no DB-level immutability guard against mutating an already-approved calibration's parameters. | Guard `RashCalibration.save()` against mutating approved snapshot parameters |
| W4-05 | Regrading governance: mandatory impact preview, authorization, provenance, changed-result log, cert/analytics reconciliation & notifications | `PARTIAL` | `panel_rash_recalculate_view` allows `dry_run=False` without enforcing prior impact preview or checking `impact_digest`; `recalculate_package_results` omits `calibration.model_type` match, omits per-result `changed_results` audit diff, omits `RashCertificateHistory` archival for superseded certs, and omits `notifications_enqueued` / `impact_digest`. | Enforce mandatory impact preview (`impact_preview_required` / `stale_impact_preview`), log `changed_results`, reconcile certs & analytics, enqueue notifications |
| W4-06 | Historical calibration version inspection & mock certificate restriction preservation | `PARTIAL` | Package calibration list exists, but dedicated `GET /api/v1/panel/rash/calibrations/<id>/` detail inspection + `result_revisions_count` is missing. | Add `panel_rash_calibration_detail_view` + URL route + `revisions_count` annotation |
| W4-07 | Independent owner operations (actual UZBMB calibration datasets, official rubric sign-off) | `EXTERNALLY BLOCKED` | Requires real non-synthetic cohorts and owner/regulator sign-off. | Keep `synthetic=False` enforcement & `RASH_MOCK_CERTIFICATES_ENABLED=False` |
