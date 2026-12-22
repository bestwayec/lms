# RASH 2.0 scoring audit

- VERIFIED. Independent tests cover the logistic probability, 1PL ability reference, JMLE recovery, disconnected cohorts, fit, standard error, and longitudinal Rasch revisions.
- VERIFIED. The PCM reference compares normalized category probabilities against a direct reference at five ability values. It caught a log-weight clamp that made high categories artificially tie. The implementation now shifts log weights by their maximum before exponentiation. Production PCM result integration is PARTIAL.
- VERIFIED. The historical-English fixture exercises scoring classification through a legacy Uzbek value without rewriting the Test row. English revision practice stays on general English scoring.
- VERIFIED. Ordinary full-mock results use the calibration approved at start, including a calibration superseded while the attempt was running. Explicit regrading issues a new revision.
- VERIFIED. New Rasch starts snapshot policy version, thresholds and rounding. Historical attempts without a snapshot keep the existing policy fallback. The ordinary scoring path preserves finalized revisions.
- BLOCKED. Official equivalence requires separately verified examination policy, rubric authorization and representative provider-approved evidence.
