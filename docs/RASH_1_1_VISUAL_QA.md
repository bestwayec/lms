# GRANDEC RASH 1.1 — Visual QA & Responsive Audit Report (9 Viewports, Light & Dark)

**Browser Engine:** Headless Chromium (`/usr/bin/google-chrome`) via Playwright (`frontend/e2e/rash_1_1_qa.spec.ts`, `frontend/e2e/rash_release.spec.ts`, `frontend/e2e/quality.spec.ts`).
**Playwright Results:** **35 / 35 PASSED** (`quality.spec.ts` 31/31 + `rash_1_1_qa.spec.ts` 3/3 + `rash_release.spec.ts` 1/1).
**Visual Verdict:** **PASS** across all **9 tested widths** (`360px`, `390px`, `767px`, `768px`, `769px`, `820px`, `1024px`, `1366px`, `1920px`) in both **Light** and **Dark** themes across Student, Teacher, Administrator, and Telegram Mini App layouts — with `F-14` fully resolved and verified pixel-by-pixel.

---

## 1. Fresh RASH 1.1 & F-14 Screenshots Inspected (`docs/rash-qa-1-1/`)

Every screenshot below was captured live via `frontend/e2e/rash_1_1_qa.spec.ts` and manually inspected pixel-by-pixel:

| Screenshot | Route & Feature Audited | Viewport | Theme | Overflow / Overlap Check | Visual Inspection Verdict |
|---|---|---|---|---|---|
| `docs/rash-qa-1-1/builder-2-1-inspector-1366.png` | Smart RASH Builder 2.1 — Validation Inspector, Question Bank, DnD/Up-Down Reorder, Duplicate, Rich Helpers, Live Preview | `1366×900` | Light | `0 px` overflow / `0` overlaps | **PASS** — Clean two-column editor + live validation sidebar |
| `docs/rash-qa-1-1/teacher-analytics-matrix-1920.png` | Teacher RASH Workspace 2.1 — My Exams table, Live Classroom 6-state filters, Student×Question Matrix (`✓`/`✗`/`½`/`–`), Students Needing Support, CSV/XLSX/PDF export links | `1920×1080` | Light | `0 px` overflow / `0` overlaps | **PASS** — High-density matrix readable with clear status color coding |
| `docs/rash-qa-1-1/teacher-workspace-360.png` | Teacher RASH Workspace 2.1 mobile layout | `360×800` | Light | `0 px` overflow / `0` overlaps | **PASS** — Stacked responsive cards, touch-friendly controls |
| `docs/rash-qa-1-1/essay-studio-2-1-1024.png` | Essay Review Studio 2.1 — Side-by-side essay + rubric, feedback templates, inline annotations, `admin_override` / exceptional decision picker, local draft recovery | `1024×768` | Light | `0 px` overflow / `0` overlaps | **PASS** — Balanced split layout, zero clipped buttons |
| `docs/rash-qa-1-1/admin-outbox-1366-dark.png` | Admin RASH Governance (`PanelRashAdmin`) — Calibration Import + 1PL JMLE Estimator, Official Rubric Approval, Certificate Regenerate, Telegram Outbox Diagnostics & Retry | `1366×900` | **Dark** | `0 px` overflow / `0` overlaps | **PASS** — High WCAG contrast on dark surfaces |
| `docs/rash-qa-1-1/student-uzbek-center-768.png` | Student Uzbek Center + Fixed Global Topbar (`F-14` verified) | `768×900` | Light | `0 px` overflow / `0` overlaps | **PASS** — Clean single-row topbar (`[Collapse] Ona tili markazi ... [Theme] [GS]`) + dedicated `.gx-subject-rail` below |
| `docs/rash-qa-1-1/f14-student-768-dark.png` | Student Uzbek Center + Fixed Global Topbar (`F-14` verified) | `768×900` | **Dark** | `0 px` overflow / `0` overlaps | **PASS** — Crisp dark-mode contrast on topbar, rail, and `<select>` |
| `docs/rash-qa-1-1/f14-student-820.png` | Student Uzbek Center tablet layout (`F-14` verified) | `820×900` | Light | `0 px` overflow / `0` overlaps | **PASS** — All 5 subject pills visible + exam-goal selector cleanly below |
| `docs/rash-qa-1-1/f14-student-1024.png` | Student Uzbek Center wide tablet (`F-14` verified) | `1024×900` | Light | `0 px` overflow / `0` overlaps | **PASS** — All 5 subject pills visible unclipped (`520px` flex-basis) + exam-goal selector neatly below |
| `docs/rash-qa-1-1/f14-student-1366.png` | Student Uzbek Center desktop inline topbar (`F-14` verified) | `1366×900` | Light | `0 px` overflow / `0` overlaps | **PASS** — Single-row centered subject pills + compact exam-goal select aligned with sidebar toggle & user menu |
| `docs/rash-qa-1-1/f14-student-1366-dark.png` | Student Uzbek Center desktop inline topbar (`F-14` verified) | `1366×900` | **Dark** | `0 px` overflow / `0` overlaps | **PASS** — Clean dark-theme single-row topbar with zero clipping |
| `docs/rash-qa-1-1/f14-student-1920.png` | Student Uzbek Center Full HD desktop (`F-14` verified) | `1920×900` | Light | `0 px` overflow / `0` overlaps | **PASS** — Single-row centered pills + visible `"Imtihon maqsadi"` label + `<select>` with abundant whitespace |
| `docs/rash-qa-1-1/f14-teacher-768-dark.png` | Teacher RASH Workspace tablet topbar (`F-14` verified) | `768×900` | **Dark** | `0 px` overflow / `0` overlaps | **PASS** — Clean `[Collapse] Ustoz RASH Kabineti ... [Theme] [GT]` single-row topbar |
| `docs/rash-qa-1-1/f14-admin-768.png` | Admin RASH Governance tablet topbar (`F-14` verified) | `768×900` | Light | `0 px` overflow / `0` overlaps | **PASS** — Clean `[Collapse] RASH Reliz va Kalibratsiya ... [Theme] [GA]` single-row topbar |
| `docs/rash-qa-1-1/student-uzbek-center-390.png` | Student Uzbek Center & Mistake Notebook 2.0 mobile layout | `390×900` | Light | `0 px` overflow / `0` overlaps | **PASS** — Mobile tabs scroll cleanly, spaced-review cards fit comfortably |
| `docs/rash-qa-1-1/f14-tma-390-dark.png` | Telegram Mini App structured RASH runner (`F-14` regression guard) | `390×844` | **Dark** | `0 px` overflow / `0` overlaps | **PASS** — Standalone TMA shell unaffected, crisp dark essay runner |

---

## 2. F-14 Root Cause & Resolution Summary

- **Root Cause:** Three compounding layout defects caused topbar overlap at `768px` (and narrow tablets up to `1279px`):
  1. `Navbar.tsx` mounted `SubjectSwitcher` inline inside `.app-topbar` starting at `md` (`768px`), where the docked `236px` sidebar left only `532px` for `.main`.
  2. `SubjectSwitcher.tsx` wrapped its 5 wide pills (`~520px` intrinsic width) and tall `<select>` (`~44px`) in an unconstrained `<div>` stacked vertically inside a fixed `height: 4rem` `.topbar-inner`, causing both horizontal overlap over left/right topbar buttons and vertical overflow above/below the topbar border.
  3. Legacy unlayered `.hidden { display: none !important; }` in `frontend/src/index.css` overrode Tailwind `xl:` / `2xl:` display utilities.
- **Fix (`Layout.tsx`, `Navbar.tsx`, `SubjectSwitcher.tsx`, `workspace.css`):**
  - Introduced semantic breakpoint classes (`.gx-subject-rail`, `.gx-topbar-switcher`, `.gx-topbar-context`, `.gx-topbar-ws-badge`, `.subject-goal-label--pill`) in `workspace.css` immune to legacy `.hidden !important`.
  - Kept `.gx-subject-rail` below `<Navbar>` on all `< 1280px` viewports (`360/390/767/768/769/820/1024px`) while showing the shrinkable desktop context title in the topbar on `768–1279px`.
  - Mounted the single-row inline `SubjectSwitcher` inside `<Navbar>` at `>= 1280px` (`1366/1920px`) with `min-w-0 max-w-full`, compact `34px` `.subject-goal-select`, and auto-height `.app-topbar .topbar-inner`.
- **Automated Guard:** `frontend/e2e/rash_1_1_qa.spec.ts` asserts exact DOM bounding-box containment and pairwise non-overlap across all **9 widths** (`360, 390, 767, 768, 769, 820, 1024, 1366, 1920px`) in both **light** and **dark** themes for Student, Teacher, Admin, and TMA.
- **Localization Parity:** `frontend/src/i18n/translations.json` verified at **4,768 / 4,768 / 4,768** exact key parity across `uz`, `ru`, and `en`.
