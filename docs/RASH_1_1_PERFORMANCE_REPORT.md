# GRANDEC RASH 1.1 — PostgreSQL 16 Performance, Query Budget & Load Benchmark Report

**Database Engine:** PostgreSQL 16 (`lms_pg_ci`, `127.0.0.1:5432`)
**Overall Verdict:** **PASS** (Constant `O(1)` SQL query counts across 10 → 50 → 100 students; 0 errors across 1,120 concurrent write operations; sub-millisecond indexed `EXPLAIN (ANALYZE, BUFFERS)` query plans with 0 disk reads).

---

## 1. N+1 Query Eliminations (`F-08`, P1 — Fixed)

Before RASH 1.1, four high-traffic teacher and administrator endpoints executed `O(N)` per-student or per-result queries. All four were refactored into batched, constant-query lookups and guarded with `django_assert_max_num_queries` in `tests/test_rash_1_1_audit.py::test_regression_f08_query_ceilings`:

1. `panel_rash_export_cohort_view` (`apps/tests/views_rash_admin.py`)
2. `rash_certificates_list_view` (`apps/tests/views_rash_admin.py`)
3. `rash_teacher_workspace_view` (`apps/tests/views_rash_admin.py`)
4. `preview_calibration_impact` (`apps/tests/rash_results.py`)

---

## 2. Constant `O(1)` SQL Query Count Scaling (10 → 50 → 100 Students)

Measured directly against PostgreSQL 16 on a full 49-item synthetic RASH exam with live classroom assignments and completed attempts:

| Endpoint | 10 Students (SQL Queries) | 50 Students (SQL Queries) | 100 Students (SQL Queries) | Latency @ 100 Students | Scaling Complexity |
|---|---:|---:|---:|---:|---|
| `GET /api/v1/tests/rash/teacher-workspace/` | **8** | **8** | **8** | `69.68 ms` | **O(1)** |
| `GET /api/v1/school/teacher/homeworks/<id>/live/` | **15** | **15** | **15** | `43.83 ms` | **O(1)** |
| `GET /api/v1/teacher/studio/tests/<id>/report/` (incl. Student×Question Matrix) | **15** | **15** | **15** | `63.50 ms` | **O(1)** |

---

## 3. Concurrent Virtual Student Load Benchmark (10 / 50 / 100 Students)

Each virtual student executed a full 7-request write lifecycle against PostgreSQL 16 (`1 × start + 5 × save-answer autosaves + 1 × submit`). Total write operations executed: **1,120** (`70 + 350 + 700`).

> **Environment Note:** Benchmark ran in a single shared container while Playwright Chromium and pytest were also running concurrently on the same CPU, so wall latencies reflect shared-VM contention rather than dedicated production hardware. Zero deadlocks, serialization failures, or HTTP 5xx errors occurred at any tier.

| Concurrency Tier | Total Write Ops | Wall Time | Autosave p50 | Autosave p95 | Submit p50 | Submit p95 | Errors |
|---|---:|---:|---:|---:|---:|---:|---:|
| **10 virtual students** | 70 | `4.64 s` | `393.66 ms` | `1041.84 ms` | `1556.09 ms` | `2776.60 ms` | **0** |
| **50 virtual students** | 350 | `19.94 s` | `783.66 ms` | `2240.40 ms` | `1515.13 ms` | `3794.24 ms` | **0** |
| **100 virtual students** | 700 | `30.09 s` | `705.43 ms` | `1633.77 ms` | `1008.17 ms` | `2217.25 ms` | **0** |

---

## 4. PostgreSQL 16 `EXPLAIN (ANALYZE, BUFFERS)` Hot-Query Plans (100-Student Dataset)

| Hot Query | Rows Returned | Execution Time | Shared Buffer Hits | Disk Reads |
|---|---:|---:|---:|---:|
| `attempts_by_test_completed` | 100 | `0.205 ms` | 96 | **0** |
| `student_answers_batch_for_matrix` | 500 | `0.768 ms` | 415 | **0** |
| `questions_with_choices_by_test` | 49 | `0.057 ms` | 5 | **0** |
| `mistake_vault_student_attempts` | 3 | `0.100 ms` | 11 | **0** |

No schema migrations were required in RASH 1.1 (`python3 manage.py makemigrations --check --dry-run` → `No changes detected`).
