# GRANDEC RASH 1.1 — Psychometric Scoring Engine, JMLE Calibration & Academic Grading Audit

**Audit Verdict:** **PASS** (Engineering & Mathematical Correctness); **BLOCKED (Owner Policy/Data)** for official national certificate equivalence (`official_national_equivalence: false` until owner approves official UZBMB policy & real cohort calibration).

---

## 1. Policy & Non-Equivalence Boundary

GRANDEC RASH 1.1 implements a transparent, deterministic **1-Parameter Logistic (1PL / Rasch)** scoring and calibration engine for Uzbek Language and Literature mock examinations:
- **Official Non-Equivalence Notice:** All scaled scores, band labels (`A+` through `C`), and mock certificates are explicitly flagged with `official_national_equivalence: false` and carry a mandatory non-government mock disclaimer on PDF certificates (`F-09`).
- **No Fabricated Official Parameters:** Zero UZBMB official item difficulties, private exam answer keys, or fabricated official rubric descriptors are bundled in code. Synthetic calibrations (`synthetic=True`) are strictly rejected for production scoring.

---

## 2. Independent Mathematical Verification of 1PL Rasch Ability Estimation

In `tests/test_rash_1_1_audit.py`, `apps/tests/rash_policy.py::estimate_ability()` was independently cross-checked against a clean-room Python 1PL Newton-Raphson reference solver across 49 objective items:

1. **Reference Solver Agreement & Strict Monotonicity (`test_independent_rasch_1pl_reference_agreement_and_monotonicity`):**
   - For interior raw scores (`r ∈ {1, 5, 12, 24, 35, 44, 48}` out of 49 items with heterogeneous item difficulties `b_i ∈ [-2.5, +2.5]`):
   - Maximum absolute error `|θ_prod - θ_ref| < 1e-4` (numerical convergence verified to `< 1e-6` internally).
   - Across every raw score from `0` to `49` (including boundary scores `0/49` and `49/49` handled with bounded finite estimation), `θ(0) < θ(1) < ... < θ(48) < θ(49)` is strictly monotonic with zero inversions or `NaN`/`Inf` outputs.
2. **All 14 Exact Grade Band Boundaries (`test_grade_band_exact_boundaries`):**
   - Parametrized across 14 exact boundary cases (`A+` ≥ 70, `A` ≥ 65, `B+` ≥ 60, `B` ≥ 55, `C+` ≥ 50, `C` ≥ 46, and sub-band `< 46`) at exact threshold and `threshold - 0.01`.
3. **Extreme Logit Numerical Stability & Configurable Rounding (`F-07`, `test_rasch_extreme_logits_and_rounding_policy_honored`):**
   - Tested with extreme difficulties `b_i = ±20.0` using numerically stable sigmoid `_logistic(x)` (`apps/tests/rash_calibration.py`): zero `OverflowError`, `ValueError`, or `NaN`.
   - `resolve_scoring_policy()` validates rounding modes against `ALLOWED_ROUNDING_MODES` (`ROUND_HALF_UP`, `ROUND_HALF_EVEN`), decimal places bounds, and strictly descending level thresholds.
   - `scale_mock_result()` honors the policy's configured rounding mode (verified with midpoint `.005` test cases distinguishing `ROUND_HALF_UP` vs `ROUND_HALF_EVEN`).

---

## 3. 1PL Rasch JMLE Calibration Estimator & Diagnostics (`apps/tests/rash_calibration.py`)

New in RASH 1.1:
- **Joint Maximum Likelihood Estimation (`estimate_rasch_calibration`):**
  - Accepts an anonymous cohort response matrix (`N` examinees × `K` objective items), removes extreme zero/perfect examinees/items for estimation stability, iterates Newton-Raphson updates for item difficulties `b_i` and person abilities `θ_n` with zero-mean centering `Σ b_i = 0`, and applies the `(K - 1) / K` JMLE bias correction factor.
  - Computes per-item **Standard Error (`SE`)**, **Infit Mean-Square**, **Outfit Mean-Square**, empirical `p`-value, and cohort ability mean/SD (`mean`, `standard_deviation`).
  - Returns a calibration payload ready for dry-run impact preview (`preview_calibration_impact`) and explicit administrator approval.
- **Parameter Recovery & Disconnected-Graph Verification (`test_jmle_1pl_estimator_recovers_item_difficulties_and_detects_disconnected_graph`):**
  - Simulated a **60-student × 49-item** response matrix from known ground-truth difficulties `b_true ∈ [-2.0, +2.0]` and abilities `θ_true ~ N(0, 1)`.
  - Verified Pearson correlation between estimated `b_hat` and `b_true` exceeds **`r > 0.80`**, with zero-centered mean (`|mean(b_hat)| < 1e-6`) and valid positive infit/outfit statistics.
  - Performs BFS over the student–item response bipartite graph (`_is_connected_bipartite`), flagging disconnected subsets explicitly (`connected: False`, recorded in `advisory_warnings`) without breaking minimal regression fixtures.

---

## 4. Uzbek Academic Short-Answer & Multipart Grading Audit (`F-13`)

Verified in `tests/test_rash_1_1_audit.py::test_academic_grading_unicode_apostrophes_affixes_and_partial_multipart`:
- **Unicode Normalization:** `NFC` and `NFD` decomposed strings normalize identically before comparison.
- **All 7 Uzbek Apostrophe Variants (`F-13` fixed):**
  - Standard apostrophe `'`, right single quote `’`, left single quote `‘`, grave accent `` ` ``, modifier letter turned comma `ʻ` (`\u02bb`), **prime `′` (`\u2032`)**, and **modifier letter prime `ʹ` (`\u02b9`)** all normalize cleanly so `oʻzbek`, `o'zbek`, `o′zbek`, `oʹzbek`, and `gʻoya` / `g′oya` match without false negatives.
- **Approved Alternative Answers & Affix Tolerance:** Exact alternative keys and configured suffix/case/whitespace normalizations work deterministically without AI hallucinations.
- **Independent 40–44 `a`/`b` Multipart Scoring & Analytics:**
  - Subparts `40a`/`40b` through `44a`/`44b` are scored independently as distinct objective Rasch items (yielding 49 objective items across 44 numbered questions).
  - Teacher Analytics 2.0 Student×Question Matrix reports `partial_multipart` (`½`) when a student answers one subpart correctly and misses the paired subpart, giving teachers exact diagnostic visibility.
