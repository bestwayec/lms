# RASH scoring policy

Raw objective scores preserve independently graded `a`/`b` fields (49 objective response fields across 44 numbered questions). Short answers normalize Unicode, Uzbek apostrophe variants, case, and whitespace; spelling, affixes, and punctuation remain significant. Approved answer alternatives (`|`-delimited) are evaluated deterministically.

## Official Policy Verification Gate

The owner supplied the UZBMB methodology and its source references. Direct automated retrieval from `uzbmb.uz` returned HTTP 503 during cloud engineering runs, so this release implements a **configurable, versioned GRANDEC mock policy** (`DEFAULT_SCORING_POLICY`, `rash-policy-1.0`) and awaits independent owner verification of official rubric descriptors, rounding rules, scale bounds, and national linking before production activation:

- [UZBMB scoring reference](https://uzbmb.uz/upload/file/pdf/mtt/Baholash_mezoni.pdf)
- [UZBMB essay rubric reference](https://uzbmb.uz/upload/file/pdf/milliytest/ona_tili_yozma_2025_yangi.pdf)

## Objective Rasch Estimation (`grandec-rash-t-mock-v1`)

- Estimates learner ability $\theta$ from approved item logits using a bounded 1PL response model with continuity correction for extreme scores (0% and 100%).
- Transforms ability to the reference scale using the approved calibration profile's `mean` and `standard_deviation`:
  $$T = 50 + 10 \times \frac{\theta - \mu}{\sigma}$$
- Suspends final calibrated reporting (`invalid_scale`) if the standardized objective score falls outside the configured bounds (default `0`–`100`).
- Every `RashResultRevision` permanently binds the package revision, calibration version, dataset digest, and scoring policy version used to produce it.

## Essay Assessment & Multi-Reviewer Conversion (`grandec-rash-24-v1`)

- Requires 12 half-point criterion scores from `0.0` through `2.0` (total `0.0`–`24.0`).
- Supports both online essays (Essay Review Studio 2.0 with inline annotations, per-criterion feedback, exceptional grading decisions, and multiple independent `EssayReviewerAssessment` records) and teacher-verified external scores (with optional private supporting evidence).
- Conversion formula:
  - Verified raw score `0` converts to `0`.
  - Verified raw scores `0.5` through `24.0` convert to $27 + 2 \times \text{raw}$ (range `28`–`75`).
- **Multiple reviewers**: Each reviewer's raw score is converted independently first, and the converted essay scores are averaged (never averaging raw scores prior to non-linear zero handling).
- Missing, rejected, or unverified student-entered essay claims keep the result in a pending state (`essay_pending` / `awaiting_score_verification`). A student can never finalize a verified result using an unapproved self-entered score.

## Combined Score & Configurable Certificate Bands

- Combined score averages the calibrated objective T-score and verified converted essay score using the package's versioned `scoring_policy` (stored on `RashExamPackage.scoring_policy` with safe defaults in `apps/tests/rash_policy.py`).
- Default requested certificate bands (configurable per versioned policy):
  - **A+**: `70` and above
  - **A**: `65` to below `70`
  - **B+**: `60` to below `65`
  - **B**: `55` to below `60`
  - **C+**: `50` to below `55`
  - **C**: `46` to below `50`
  - **Below 46**: No qualifying level (`""`)
- Half-up two-decimal display rounding is applied consistently per policy after exact threshold evaluation.

## Practice Mode vs Calibrated Mock Separation

- Missing production calibration **never blocks** Practice mode.
- Uncalibrated practice attempts report raw accuracy (`correct / total`), individual question feedback, and topic statistics clearly tagged as `raw_practice` — never disguised as calibrated Rasch scores or certificate levels.

## Calibration Governance & Recalculation

- Calibration approval requires an active platform superuser, an audited reason (>=10 chars), a source reference, an editorially valid package, real deduplicated observations, and non-zero response variation.
- Synthetic-tagged calibration profiles (`synthetic=True`) are strictly excluded from live production scoring and cannot be approved for live reporting.
- Administrators can run **Result Impact Preview** (`GET /api/v1/panel/rash/calibrations/<id>/impact/`) and **Authorized Recalculation** (`POST /api/v1/panel/rash/packages/<id>/recalculate/`, supporting both `dry_run: true` and audited `dry_run: false`) to review band distribution shifts before updating historical results and issuing superseded `RashResultRevision` records.
- GRANDEC internal mock calibration is explicitly labeled as internal mock calibration (`official_national_equivalence: false`) and is never presented as an official UZBMB government certificate.
