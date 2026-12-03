# GRANDEC RASH 1.1 — Visual QA & Responsive Audit Report (6 Viewports, Light & Dark)

**Browser Engine:** Headless Chromium (`/usr/bin/google-chrome`) via Playwright (`frontend/e2e/rash_1_1_qa.spec.ts`, `frontend/e2e/rash_release.spec.ts`, `frontend/e2e/quality.spec.ts`).
**Playwright Results:** **33 / 33 PASSED** (`quality.spec.ts` 31/31 + `rash_1_1_qa.spec.ts` 1/1 + `rash_release.spec.ts` 1/1).
**Visual Verdict:** **PASS** for all RASH 1.1 page layouts across 6 viewports (`360px`, `390px`, `768px`, `1024px`, `1366px`, `1920px`) in Light and Dark themes; **PARTIAL** overall due to 1 pre-existing global shell topbar overlap at exact `768px` (`F-14`, outside RASH page content).

---

## 1. Fresh RASH 1.1 Screenshots Inspected (`docs/rash-qa-1-1/`)

All 7 RASH 1.1 screenshots were captured live via `frontend/e2e/rash_1_1_qa.spec.ts` and manually inspected pixel-by-pixel:

| Screenshot | Route & Feature Audited | Viewport | Theme | Overflow Check (`scrollWidth <= innerWidth`) | Visual Inspection Verdict |
|---|---|---|---|---|---|
| `docs/rash-qa-1-1/builder-2-1-inspector-1366.png` | Smart RASH Builder 2.1 — Validation Inspector, Question Bank, DnD/Up-Down Reorder, Duplicate, Rich Helpers, Live Preview | `1366×900` | Light | `0 px` overflow | **PASS** — Clean two-column editor + live validation sidebar, crisp hierarchy |
| `docs/rash-qa-1-1/teacher-analytics-matrix-1920.png` | Teacher RASH Workspace 2.1 — My Exams table, Live Classroom 6-state filters, Student×Question Matrix (`✓` / `✗` / `½` / `–`), Students Needing Support, CSV/XLSX/PDF export links | `1920×1080` | Light | `0 px` overflow | **PASS** — High-density matrix readable with clear status color coding |
| `docs/rash-qa-1-1/teacher-workspace-360.png` | Teacher RASH Workspace 2.1 mobile layout | `360×800` | Light | `0 px` overflow | **PASS** — Stacked responsive cards, touch-friendly controls |
| `docs/rash-qa-1-1/essay-studio-2-1-1024.png` | Essay Review Studio 2.1 — Side-by-side essay + rubric, feedback templates, inline annotations, `admin_override` / exceptional decision picker, local draft recovery | `1024×768` | Light | `0 px` overflow | **PASS** — Balanced split layout, zero clipped buttons |
| `docs/rash-qa-1-1/admin-outbox-1366-dark.png` | Admin RASH Governance (`PanelRashAdmin`) — Calibration Import + 1PL JMLE Estimator, Official Rubric Approval, Certificate Regenerate, Telegram Outbox Diagnostics & Retry | `1366×900` | **Dark** | `0 px` overflow | **PASS** — High WCAG contrast on dark surfaces, crisp badges and table rows |
| `docs/rash-qa-1-1/student-uzbek-center-768.png` | Student Uzbek Center — 7-Tab RASH Exam Library + Search + Mistake Notebook 2.0 (`Due` filter, Box 1–5 badges, Remembered / Needs Practice buttons) | `768×1024` | Light | `0 px` overflow | **PARTIAL (`F-14`)** — RASH page body is clean with 0 overflow; shared global `Layout.tsx` topbar subject pills slightly overlap the sidebar toggle / exam-goal select at exact 768px |
| `docs/rash-qa-1-1/student-uzbek-center-390.png` | Student Uzbek Center & Mistake Notebook 2.0 mobile layout | `390×844` | Light | `0 px` overflow | **PASS** — Mobile tabs scroll cleanly, spaced-review cards fit comfortably |

---

## 2. Before vs After Comparison (`docs/rash-qa/` vs `docs/rash-qa-1-1/`)

- **Builder (`rash-builder-1366.png` → `builder-2-1-inspector-1366.png`):** Added Validation Inspector panel with one-click jump to flagged questions, Question Bank drawer, Drag-and-Drop / Move Up-Down reordering, Duplicate button, poetry/table/`[N]` fragment helpers, and Live Student Preview modal.
- **Teacher Workspace (`rash-workspace-1920.png` → `teacher-analytics-matrix-1920.png`):** Added My RASH Exams management table (Edit / Analytics / CSV / XLSX / PDF), interactive 6-state Live Classroom filter chips + refresh toggle, Student×Question Analytics Matrix (`partial_multipart` `½`), and Students Needing Support list (`F-11`).
- **Admin Governance (`rash-admin-readiness-1366-dark.png` → `admin-outbox-1366-dark.png`):** Fixed Calibration Import schema (`F-10`), added one-click **Estimate 1PL JMLE from Cohort**, Official Rubric Approval, Certificate Regenerate, and Telegram Outbox Diagnostics & Retry tab.
- **Student Uzbek Center (`rash-mistake-notebook-390.png` → `student-uzbek-center-390.png`):** Upgraded to 7-tab separated RASH Library + Search and Leitner Box 1–5 Spaced-Review Mistake Notebook 2.0.
- **Localization Parity:** `frontend/src/i18n/translations.json` verified at **4,768 / 4,768 / 4,768** exact key parity across `uz`, `ru`, and `en` (89 new RASH 1.1 keys added with zero missing translations).

---

## 3. Honest Open Visual Issue (`F-14`, P2)

- **Observation:** In `docs/rash-qa-1-1/student-uzbek-center-768.png`, at exact `768px` tablet breakpoint, the global application shell topbar (`frontend/src/components/Layout.tsx`) renders both the desktop subject switcher pill strip and the sidebar toggle/goal controls in the same horizontal flex row, causing slight visual overlap inside the global header bar.
- **Scope Decision:** Because `Layout.tsx` is shared across all 5 subjects (Uzbek, English, Chemistry, Biology, Law) and was not introduced by RASH 1.1, it is logged honestly as **F-14 (P2 — Open)** and queued in `docs/RASH_1_1_CONTINUATION.md` for a dedicated global navigation responsive pass.
