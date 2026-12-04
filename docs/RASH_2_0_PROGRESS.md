# GRANDEC RASH 2.0 — Engineering Progress Log

- **Branch**: `feat/rash-2-0-production-excellence`
- **Baseline**: `v5.6.0` (`0c89baf2d06e337594d31a78575edf5e663379d3`)
- **Last Updated**: 2026-12-04

## Workstream Checkpoints

| Workstream | Status | Verification Summary |
| --- | --- | --- |
| **A. Universal Rasch Core, Subject Architecture & Calibration Governance 2.0** | `VERIFIED` | `ruff check` (all checks passed), SQLite & PostgreSQL 16 migrations (`tests.0041`, `results.0013`, `weekly_reports.0004`) applied clean, `makemigrations --check --dry-run` clean, 9 regression test files (`157 passed, 1 skipped` — PostgreSQL row-lock skip under SQLite). |
| **B. Superadmin Full Control 6.0 & Derived-State Reconciliation** | `IN_PROGRESS` | — |
| **C. Universal Import 3.0 & Smart Builder 3.0** | `PENDING` | — |
| **D. Exam Reliability 5.0 & Universal CBT 5.0** | `PENDING` | — |
| **E. Teacher Analytics 3.0, All-Subject Centers & Telegram 6.0** | `PENDING` | — |
| **F. Independent Math, Security, Concurrency Benchmark & Premium Ops** | `PENDING` | — |
| **G. Full Acceptance, 11-Viewport Visual QA, 17 Docs & Draft PR** | `PENDING` | — |

## Checkpoint A Scope
- Added [rasch_core.py](apps/tests/rasch_core.py) (`estimate_1pl_ability`, `estimate_1pl_jmle`, `estimate_pcm_ability`, `person_fit_and_se`, `compute_item_diagnostics`, 5-tier `SCORING_TIERS`).
- Added [rash_subjects.py](apps/tests/rash_subjects.py) covering Uzbek, Chemistry, Biology, and Law profiles, `requires_written_essay`, and domain-specific short-answer normalizers/evaluators.
- Hardened [rasch_engine.py](apps/tests/rasch_engine.py), [rash_architecture.py](apps/tests/rash_architecture.py), [services.py](apps/tests/services.py), and [views_teacher_inspector.py](apps/tests/views_teacher_inspector.py) to isolate English (`is_english_assessment`) from Rasch, score pre-attempt frozen difficulties, eliminate synthetic `>=30` official promotion, and stop writing IELTS/CEFR bands onto non-English attempts.
- Upgraded [rash_calibration.py](apps/tests/rash_calibration.py), [rash_results.py](apps/tests/rash_results.py), [views_rash_admin.py](apps/tests/views_rash_admin.py), [rash_builder.py](apps/tests/rash_builder.py), and [export_rash_calibration_responses.py](apps/tests/management/commands/export_rash_calibration_responses.py) for multi-subject calibrations, cohort exclusion stats (`build_eligible_cohort`), approve/reject/supersede governance, non-essay Rasch scaling (`requires_essay=False`), `theta`/`person_se` persistence, and `POST /api/v1/panel/rash/packages/register/`.
- Generalized [subject_center.py](apps/tests/subject_center.py) and [views_learning.py](apps/tests/views_learning.py) with `GET /api/v1/subjects/<subject>/center/` across `uzbek`, `chemistry`, `biology`, and `law`.
- Added schema migrations (`tests.0041` with `_backfill_rash_fields`, `results.0013`, `weekly_reports.0004`).
