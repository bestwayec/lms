# RASH scoring policy

Raw objective scores preserve independently graded a/b fields. Short answers normalize Unicode, Uzbek apostrophe variants, case and whitespace. Spelling, affixes and punctuation remain significant.

The owner supplied the UZBMB methodology and its source references. Direct retrieval in Cloud returned HTTP 503, so this branch implements a versioned GRANDEC mock calculation and awaits independent confirmation of official rubric descriptors, rounding, limits and linking. [UZBMB scoring reference](https://uzbmb.uz/upload/file/pdf/mtt/Baholash_mezoni.pdf) · [UZBMB essay rubric reference](https://uzbmb.uz/upload/file/pdf/milliytest/ona_tili_yozma_2025_yangi.pdf)

`grandec-rash-t-mock-v1` estimates ability from approved item logits using a bounded 1PL response model and continuity correction for extreme scores. It uses the imported reference mean and standard deviation to compute T = 50 + 10 × (ability − mean) / standard deviation. Reporting suspends when the standardized objective score falls outside 0–100. The approved dataset hash, package revision and calibration version remain associated with result revisions.

`grandec-rash-24-v1` requires 12 half-point scores from 0 through 2. A verified raw essay score of 0 converts to 0. Scores from 0.5 through 24 convert to 27 + 2 × raw. The calculation accepts the average of individually converted expert scores. The workspace currently records one authorized reviewer per essay. A half-up two-place display is rounded after applying exact grade boundaries of 46/C, 50/C+, 55/B, 60/B+, 65/A and 70/A+. Missing, rejected or unverified essays have no standardized score.

Calibration approval requires an active superuser, a source reference, an audited reason, an editorially ready package, real observations and response variation. Fit measures use fixed item parameters and are diagnostic. They do not establish representative sampling or national-scale equivalence. Synthetic-tagged calibrations are excluded from live scoring. Issuance has a separate setting that defaults off.
