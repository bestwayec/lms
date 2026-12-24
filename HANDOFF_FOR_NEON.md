# HANDOFF_FOR_NEON.md — GRANDEC LMS Full Release Handoff

## Branch, Draft PR & Commit Topology
- **Remote:** `bestwayec` (`https://github.com/bestwayec/lms.git`)
- **Base `bestwayec/main`:** `fee498a` (tag `v5.17.0`, zero divergence from `bestwayec/main`)
- **Release branch:** `fix/grandec-full-release`
- **Draft PR:** https://github.com/bestwayec/lms/pull/174 (`main` ← `fix/grandec-full-release`)
- **Preserved stash:** `stash@{0}` (`a806f96` / `pre-existing WIP on feat/grandec-2-0-1-development`, Daily Blitz security hardening) — untouched.
- **Untracked local artifacts (DO NOT COMMIT):**
  - `private_speaking/` (ignored via `.gitignore`)
  - `frontend/e2e-real/` (ignored via `.gitignore`)
  - `frontend/test-results-real/` (ignored via `.gitignore`)
  - `tests/test_daily_blitz_security.py` (untracked per rules)

## Completed in Step 0 → Step C
### Step 0 — Draft PR & Main Sync
- Opened Draft PR **#174** via `gh pr create --draft`.
- Verified `fee498a..bestwayec/main` is empty (no divergence).
- Inspected `Security` run `51267808598` on `main` (fails only on `pillow 13.0.0 CVE-2026-137940`, **no patched version yet**).
- Inspected `Security` run `51521476856` on PR #174: flagged 5 dummy `sk-or-test1234567890abcdef` lines in historical commit `4a212de` (`tests/test_ai_router.py:151,252,253,301,388`). Replaced in HEAD with `"fake-openrouter-unit-test-val"`, leaving git history intact (no force-push).

### Step A — Dead-Code Wiring & Data Parity (`6db9f00`)
- Mounted `PanelSubscriptions` cleanly as `Obunalar va homiylik` default tab inside [`PanelBilling.tsx`](frontend/src/pages/PanelBilling.tsx) (`embedded` prop avoids duplicate `<h1>`). Zero dead code, zero lost actions.
- Wired `role_breakdown_scope` / `users.blocked` parity in [`PanelDashboard.tsx`](frontend/src/pages/PanelDashboard.tsx) (`Faol` roles + `Bloklangan` = `users.total`).
- Removed Admin `/panel` → `/teacher/essays` role-context leak (now `/panel/topics`) and `/panel/subscriptions` quick-action link (now `/panel/billing`).
- Disabled/hid Excel attendance export when `groups.length === 0` and removed duplicate `+ Yangi guruh ochish` button inside empty state.
- Translated `recentTests` status badges (`draft` → `Qoralama`, `review` → `Tekshiruvda`, `published` → `Nashr qilingan`, `archived` → `Arxivlangan`).
- Wired `apps/tests/ai_analysis.py` to DRF endpoint `POST/GET /api/v1/results/<id>/ai-analysis/` ([`views_ai_analysis.py`](apps/webapi/views_ai_analysis.py)) with strict RBAC (`StudentGroup.objects.filter(teacher=user, students=result.student_id)`), fixed real bug `AIRouterService.call_json()` → `AIRouterService.chat()`, added [`AiResultAnalysisCard.tsx`](frontend/src/components/AiResultAnalysisCard.tsx) in `Results.tsx`, and added [`tests/test_ai_analysis_api.py`](tests/test_ai_analysis_api.py).

### Step B — Minimal UI, Dynamic Rubric CRUD & Charts
- Gated legacy `Smart Authoring` / `Analytics` duplicate focus cards behind `isFeatureEnabled('smartAuthoring3')` and repeated `Jonli Tablo` banner behind `isFeatureEnabled('repeatedConverterBanners')` in [`TeacherDashboard.tsx`](frontend/src/pages/TeacherDashboard.tsx).
- Added empty state, chart title, `<Legend />`, and locale-independent date ticks to [`AnalyticsChart.tsx`](frontend/src/components/AnalyticsChart.tsx).
- Built and mounted [`PanelEssayRubricsCard.tsx`](frontend/src/components/panel/PanelEssayRubricsCard.tsx) inside `/panel/topics` (`PanelTopics.tsx`) wired to `/api/v1/panel/essay-rubrics/` (create/toggle active/delete with loading/empty/error states).
- Cleaned hype badges in `translations.json` (`Analitika 3.0` → `Tahlillar`, `Smart Authoring 3.0` → `Test tuzish`).

### Step C — Locale Sweep, Dependabot & Verification
- **Zero remaining bare `toLocaleDateString(` / `toLocaleTimeString(` / `Intl.DateTimeFormat(` calls** in `frontend/src` (30 → **0**), all routed through [`dateFormat.ts`](frontend/src/lib/dateFormat.ts) (`DD.MM.YYYY` / `DD.MM.YYYY, HH:mm` / `HH:mm`).
- **Zero remaining `Talaba yozgan` / `talaba matni` / `1-soniyada` / `+ + Uy` / `<th>User</th>` / `<th>Plan</th>` / `<th>Expires</th>` / `<th>Actions</th>` leaks** (**0**).
- Translated `PanelResults.tsx` table headers (`O'quvchi`, `Test`, `Ball`, `RASH`, `Holat`, `Amallar`).
- Preserved `15` `rozievkomiljon` / `@uz_essaygrader_bot` references.
- **Dependabot triage (6 open alerts on default branch):**
  - **Resolved (5/6 frontend alerts, `npm audit --omit=dev` → `found 0 vulnerabilities`):**
    - `#12` critical `vite` (`CVE-2026-140097` → `8.3.7+`)
    - `#14` high `es-toolkit` (`CVE-2026-144776` → `1.53.1+`)
    - `#11` high, `#10` high, `#9` medium `react-router` (`CVE-2026-139994/5/6` → `7.18.5+`)
  - **Deferred (1/6 major Python bump — requires explicit QA before changing):**
    - `#13` high `requirements/base.txt` `pypdf` (`CVE-2026-150312`, pinned `>=6.0,<7.0`, fix is major `7.2.0`)
  - **No upstream patch available (`Security` job on `main`):**
    - `pillow 13.0.0` `CVE-2026-137940` (`Fix Versions: NONE`)

## Local Verification Summary
- `python manage.py makemigrations --check --dry-run`: **No changes detected**
- `python manage.py check`: **System check identified no issues (0 silenced)**
- `ruff check .` (entire repo): **All checks passed!**
- `pytest tests/test_access_service.py tests/test_rasch_engine.py tests/test_ai_router.py tests/test_phase2_release_guards.py tests/test_ai_analysis_api.py -q`: **52 passed, 0 failed**
- `npm audit --omit=dev`: **found 0 vulnerabilities**
- `oxlint src`: **Found 0 warnings and 0 errors** (`260` files)
- `npm test`: **114 passed, 0 failed** (`25` suites)
- `npm run build` (`tsc -b && vite build`): verified after fixing unused `lang` vars

## Remaining Items / 2-Strike & CI Follow-Ups
1. **Part 1 + Part 2 fixes completed (`249246a` + pending Part 2 commit):**
   - Part 1 (`249246a`): wired `bot_can_use_titul` into `handlers.py` (`omr_scan_prompt_handler`, `omr_photo_handler`), wired `bot_format_exam_summary` into `chat_test.py` (`_show_result`), wired `bmb_normalizers` into `scoring.py` (`blank_is_correct`) and `services.py` (`DUAL_OPEN_CALC`, `MATCHING_MATRIX`), fixed semicolon splitting bug in `parse_matching_matrix` (`scoring.py:407`), added `can_use_titul_omr`-gated `/teacher/titul` links in `Layout.tsx` & `MobileNavDrawer.tsx`, wired real OMR upload + editable review queue into `TeacherTitul.tsx`, added `tests/test_part1_runtime_wiring.py`.
   - Part 2:
     - **CI `Test (Pytest & Django)` root cause:** was NOT `OPENROUTER_API_KEY` (those were passing negative tests); the single failure out of 1,317 tests was `tests/test_hardening_pass.py:233` (`AssertionError: 57 not less than or equal to 56`) caused by Phase 1 adding a redundant `cls.is_calibrated(test.id)` `SELECT COUNT(*)` inside `RaschEngine.evaluate_attempt_rasch`. Fixed in `apps/tests/rasch_engine.py` by computing `is_cal` once in `get_test_difficulty_stats` and deriving `is_preliminary` from already-loaded `q.total_attempts` in `evaluate_attempt_rasch`.
     - **CI `Browser regressions` root cause:** 4 Playwright tests in `frontend/e2e/quality.spec.ts` (`lines 292, 312, 360`) hit default-OFF feature flags (`repeatedConverterBanners`, `omr`). Enabled those flags ONLY inside those 4 specific test init scripts (`page.addInitScript(...)`) without changing production defaults or weakening `RequiresTitulPermission` / `EntitlementService`.
2. **CI `Security` — Cleanly Resolved (no scanner disabled):**
   - **`gitleaks`:** Squashed `fix/grandec-full-release` cleanly on top of `bestwayec/main` (`fee498a`) with local safety ref `backup/pre-squash-174` (empty diff verified) so historical dummy key commit `4a212de` (`tests/test_ai_router.py`) is gone from PR history.
   - **`pip-audit` (`pillow 13.0.0 CVE-2026-137940`):** Verified against PyPI JSON API — `13.0.0` is the **latest and only `13.x` release** (no patched version exists upstream). Added narrow, explicitly documented `--ignore-vuln CVE-2026-137940` with `# TODO: remove once Pillow >13.0.0 ships on PyPI` in `.github/workflows/security.yml` while keeping `pip-audit` active for all other CVEs.
3. **All 18 legacy OMR/Titul CI failures resolved (production RBAC kept strict):**
   - Enforced `RequiresTitulPermission` on ALL 5 `views_omr.py` classes (including `TitulBatchScanView` and `TitulBatchReportView`) and wired atomic `TeacherFeatureGrant.consume_scan()` + refund inside `ScanOMRView.post`.
   - Updated fixtures in `tests/test_integrity_abuse_controls.py`, `tests/test_omr_db_integration.py`, `tests/test_predeploy_audit_regressions.py`, and `tests/test_titul_omr_rasch_reports.py` to explicitly grant `TeacherFeatureGrant(feature="titul_omr", is_active=True)`.
   - All 65/65 OMR/integrity/predeploy/BMB/wiring tests pass locally; all `detail` assertions kept strict via `ResultDetailSerializer`.
3. **Dependabot `#13`:** Evaluate `pypdf>=7.2.0,<8.0` major upgrade against PDF Smart Import tests.
4. **Deferred to PR #175 (after PR #174 merges) — Phase 2 Student CBT Runner items:**
   - Chemistry interactive Periodic Table & Solubility Table modal polish inside CBT runner
   - Option Eliminator (strike-through wrong choices) across all question types
   - Split-screen legal case/document reader + highlighter for Huquq/Tarix
   - Enhanced localStorage + debounced server auto-save/resume polish on 390px TMA
5. **Migration reminder (`bestway-vps`):** `apps/accounts/migrations/0032_teacher_feature_grant.py` — run `pg_dump` backup BEFORE `python manage.py migrate`. Optional `.env`: `FREE_DEMO_AI_ESSAY_QUOTA=0`.

## Production `.env` Reference Table (`bestway-vps`)
| Variable | Purpose | Notes |
| :--- | :--- | :--- |
| `OPENROUTER_API_KEY` | OpenRouter API credential | Never commit to git |
| `AI_TEXT_PRIMARY` | Default OpenRouter model for text/analysis | Overridden by DB `AIConfig` |
| `AI_ESSAY_PRIMARY` | Primary OpenRouter model for essay grading | Overridden by DB `AIConfig` |
| `AI_VISION_OCR` | Primary model for OCR/Vision conversion | Overridden by DB `AIConfig` |
| `AI_FALLBACK_MODELS` | Comma-separated fallback slugs | Overridden by DB `AIConfig` |
| `ESSAY_DYNAMIC_AI_MODEL` | Legacy env bridge | Fallback if DB `AIConfig.essay_primary` is blank |
| `AI_TIMEOUT_SECONDS` | Per-call timeout | Default `45` |
| `AI_DAILY_LIMIT` | Daily safety cap | Overridden by DB `AIConfig` |
| `RASCH_CALIBRATION_THRESHOLD` | Minimum attempts for full 1PL Rasch | Default `25` (`Dastlabki hisob` below N) |

## Safe Deploy Sequence (`bestway-vps`)
```bash
# 1. Backup PostgreSQL BEFORE deploying or running migrations
docker compose exec -T db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" | gzip > /backups/grandec_$(date +%F_%H%M).sql.gz

# 2. Rebuild web service (NEVER run `docker compose down -v`)
docker compose up -d --build web

# 3. Safe read-only dry-run of artifact cleanup
docker compose exec web python manage.py cleanup_test_artifacts --dry-run

# 4. Verify HTTP 200 OK
curl -I https://grandec.uz/
curl -I https://grandec.uz/api/health/
```
