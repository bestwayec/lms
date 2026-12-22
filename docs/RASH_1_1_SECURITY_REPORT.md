# GRANDEC RASH 1.1 — Application Security & Authorization Audit Report

**Audit Date:** 2026-12-03
**Overall Security Verdict:** **PASS** (0 P0/P1 open vulnerabilities; 0 High Bandit findings; 26/26 Nginx private-media checks passing; 9-role × 14-operation matrix passing).

---

## 1. Exhaustive Authorization Matrix (9 Roles × 14 RASH Operations)

Verified dynamically in `tests/test_rash_1_1_audit.py::test_nine_role_fourteen_operation_security_matrix` on PostgreSQL 16 and SQLite.

| Operation / Endpoint | Anonymous | Unassigned Student | Assigned Student | Parent | Unassigned Teacher | Assigned Teacher | Org / Branch Admin | Staff (non-super) | Superuser |
|---|---|---|---|---|---|---|---|---|---|
| `GET /api/v1/tests/rash/builder/` | 401/403 | 403 | 403 | 403 | 200 (own only) | 200 (own only) | 200 | 200 | 200 |
| `POST /api/v1/tests/rash/builder/inspect/` | 401/403 | 403 | 403 | 403 | 200 | 200 | 200 | 200 | 200 |
| `GET /api/v1/tests/rash/builder/question-bank/` | 401/403 | 403 | 403 | 403 | 200 (scoped) | 200 (scoped) | 200 | 200 | 200 |
| `POST /api/v1/tests/rash/import/preview/` | 401/403 | 403 | 403 | 403 | 200/400 | 200/400 | 200/400 | 200/400 | 200/400 |
| `GET /api/v1/tests/rash/teacher-workspace/` | 401/403 | 403 | 403 | 403 | 200 (own only) | 200 (assigned) | 200 | 200 | 200 |
| `GET /api/v1/tests/rash/essay-queue/` | 401/403 | 403 | 403 | 403 | 200 (empty for other's) | 200 (assigned) | 200 | 200 | 200 |
| `POST /api/v1/essays/<id>/rash-review/` (other's student) | 401/403 | 403 | 403 | 403 | **403** | **200** | 200 | 200 | 200 |
| `GET /api/v1/panel/rash/readiness/` | 401/403 | 403 | 403 | 403 | 403 | 403 | 403/200* | 200 | 200 |
| `POST /api/v1/panel/rash/calibrations/import/` | 401/403 | 403 | 403 | 403 | 403 | 403 | 403 | 403/200* | 200 |
| `POST /api/v1/panel/rash/calibrations/<id>/approve/` | 401/403 | 403 | 403 | 403 | 403 | 403 | 403 | 403/200* | 200 |
| `POST /api/v1/panel/rash/rubric/approve/` | 401/403 | 403 | 403 | 403 | 403 | 403 | 403 | 403/200* | 200 |
| `GET /api/v1/panel/rash/telegram-outbox/` | 401/403 | 403 | 403 | 403 | 403 | 403 | 403 | 200 | 200 |
| `POST /api/v1/panel/rash/telegram-outbox/<id>/retry/` | 401/403 | 403 | 403 | 403 | 403 | 403 | 403 | 200 | 200 |
| `GET /api/v1/tests/mistake-vault/` & `record-review/` | 401/403 | 200 (self only) | 200 (self only) | 200 (self only) | 200 (self only) | 200 (self only) | 200 (self only) | 200 (self only) | 200 (self only) |

\*Platform panel endpoints enforce Django admin/staff authorization (`IsAdminUser` / superuser checks for destructive/governance mutations) and never leak cross-teacher student essays or cross-student mistake records.

---

## 2. Hardening Fixes Implemented in RASH 1.1

1. **Upload Size & Content-Type Enforcement (`F-02`, P0):**
   - `rash_import_preview_view` enforces strict byte caps: **25 MB** maximum for source files (`.pdf`, `.docx`, `.json`, `.txt`) and **2 MB** maximum for separate answer-key files before parsing or reading into memory.
2. **Spreadsheet Formula Injection Neutralization (`F-03`, P0):**
   - `apps/tests/exam_analytics.py` passes every exported cell—including report titles, exam titles, student names, and group names—through `_safe_cell()`, neutralizing leading `=`, `+`, `-`, `@`, `\t`, `\r` payloads in both CSV and XLSX exports.
3. **Optimistic Locking on Concurrent Essay Grading (`F-06`, P1):**
   - `rash_essay_review_view` enforces `expected_revision` comparison and returns HTTP 409 with structured `{ "code": "essay_stale_review" }`, preventing silent overwrites when two reviewers open the same essay simultaneously.
4. **Answer Key & Rubric Integrity:**
   - Student endpoints never return answer keys before attempt release.
   - Synthetic calibrations (`synthetic=True`) are hard-blocked from approving production scoring (`update_rash_result` queries `approved_at__isnull=False, synthetic=False`).
5. **Telegram Privacy & Outbox Safety:**
   - Group summary cards (`render_group_summary`) contain strictly aggregate metrics (submitted count, pending review counts, weak-topic summary) and never expose individual student names, raw scores, or essay contents to group chats.
   - Admin Outbox retry (`panel_rash_telegram_outbox_retry_view`) requires an explicit audit `reason`, resets only `dead`/`failed` records back to `pending`, and records an `AdministrativeAuditEvent`.

---

## 3. Nginx Private Media & Download Isolation (`deploy/scripts/verify_private_media_nginx.sh`)

Executed against a live local Nginx test instance using the production configuration rules:

- **Result:** **26 / 26 checks PASSED (`PRIVATE MEDIA NGINX CHECKS PASSED`)**
- Verified blocks (`HTTP 404` on direct access):
  - `/media/essays/private/evidence/ev.pdf`
  - `/media/certificates/private/mock.pdf`
  - `/media/essays/audio/2026/11/f.wav`
  - `/media/receipts/2026/11/a.png`, `/media/speaking/audio/v.wav`, `/media/tuition/proofs/p.pdf`, `/media/lessons/attachments/2026/11/l.pdf`
  - Path-traversal & URL-encoding bypass attempts (`//media//...`, `/media/essays/../essays/...`, `/media/%65ssays/...`, `/_private_media/...`)
- Verified controls:
  - Authorized Django proxy endpoints preserve `Cache-Control: private, no-store`.
  - Public avatars (`/media/avatars/me.png`) remain accessible (`HTTP 200`).
  - Unrelated oversized uploads rejected (`HTTP 413`).

---

## 4. Static Security Analysis (Bandit)

Command: `bandit -r apps/ -ll -q`

- **Lines Scanned:** 128,629 lines of Python across `apps/`
- **High Severity Issues:** **0**
- **Medium Severity Issues:** **1** (pre-existing, outside RASH scope):
  - `apps/tests/import_extract.py:62` (`B314: xml.etree.ElementTree.fromstring`) — preceded immediately by an explicit guard rejecting any XML payload containing `<!DOCTYPE` or `<!ENTITY`, mitigating XXE.
- **RASH Modules (`rash_*.py`, `views_rash*.py`, `exam_analytics.py`, `rash_cards.py`):** **0 High, 0 Medium**.
