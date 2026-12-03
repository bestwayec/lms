# GRANDEC RASH 1.1 — Owner Handoff & Continuation Plan

All RASH 1.1 engineering infrastructure, security hardening, scoring/JMLE engine, UI workflows, and automated test suites are complete and verified. The remaining actions below are strictly **owner-controlled content, policy, and operational decisions** intentionally excluded from this engineering release.

---

## 1. Owner-Controlled Operations Required Before Public Mock Certification

1. **Import Authorized Premium Examination Content (Premium 1, 2, 5, 6, etc.):**
   - Use **Smart RASH Builder 2.1 → Universal Import 2.1** (PDF / scanned PDF with OCR / DOCX / JSON / TXT + optional separate answer-key file) or the private manifest CLI.
   - Always run **Preview + Validation Inspector** first to verify all 44 numbered questions (49 objective response fields), 3 shared passages, numbered `[N]` fragments, `A–F` matching blocks, `40–44` `a`/`b` subparts, and essay prompt before committing and publishing.
2. **Approve Official Essay Rubric Descriptor Policy:**
   - Open **Admin Panel → RASH Governance (`PanelRashAdmin`) → Official Rubric Approval**.
   - Review and explicitly approve the authorized Uzbek essay rubric version with an audit reason.
3. **Run Real-Cohort 1PL JMLE Calibration & Dry-Run Impact Preview:**
   - Once real student cohorts complete a published Full RASH Mock, open **Admin Panel → RASH Governance → Calibration**.
   - Click **Estimate 1PL JMLE from Cohort** (or upload an externally calibrated JSON file matching the validated `difficulties` + `manifest_sha256` schema).
   - Inspect item diagnostics (`SE`, `Infit`, `Outfit`, `connected: true` bipartite graph status) and run **Dry-Run Impact Preview** before approving the non-synthetic calibration.
4. **Enable Mock Certificates (Optional Owner Flag):**
   - Set `RASH_MOCK_CERTIFICATES_ENABLED=True` only after Steps 1–3 are complete.
   - Note that mock certificates intentionally retain the mandatory non-government mock disclaimer (`official_national_equivalence: false`) unless an official partnership policy is separately enacted.

---

## 2. Recommended Follow-Up Engineering Backlog (Post-1.1)

1. **Fix `F-14` (P2 — Pre-existing Global App Shell Topbar at 768px):**
   - In `frontend/src/components/Layout.tsx`, adjust the responsive breakpoint of the topbar subject switcher pills (e.g., collapse to a compact dropdown below `lg` / `1024px` instead of `md` / `768px`) so the topbar never overlaps the sidebar toggle or exam-goal selector at exact `768px` tablet width across all 5 subjects.
2. **Real-Database Backfill for Historical Pre-1.1 Reviewed Full Mocks (`F-15`):**
   - On production deploy, run a one-time idempotent sync calling `update_rash_result(attempt.pk)` on any historical `PENDING_GRADING` RASH attempts that already have a verified teacher essay review so those students immediately see their mistakes in Mistake Notebook 2.0.
3. **Production OCR Provider Tuning:**
   - If scanned-PDF imports are used frequently by teachers, configure and load-test the OCR provider behind `apps/tests/ai_converter.py::_scan_pdf` and monitor extraction latency.
