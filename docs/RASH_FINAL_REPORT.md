# RASH Complete 1.0 release handoff

Continued the existing draft pull request on `feat/rash-complete-1-0`. Four real source packages were imported into an isolated private database. The four inspections generated 176 numbered items, 196 objective response fields, 12 passages, and four essay topics. Repeating the import created no duplicate packages. Zero packages were published.

| Workstream | Implementation and evidence | Release remainder |
| --- | --- | --- |
| Premium content | Uzbek OCR and visual transcription for selected Premium 1 fields, layout-aware extraction for digital PDFs, private manifests and import verification | Proofread every question, complete Premium 5's unresolved keys, restore rich formatting and confirm rights |
| Editorial review | Superuser issue queue, approve or reject recorded proposals, retained draft revisions, and verified-manifest publication gate | Confirm Premium 2 subpart mapping, Premium 6 [2]/[3], and other issue records |
| Calibration | Private, deduplicated practice export; imported versioned item parameters, fixed-item diagnostics, reference scale and approval record | Real calibration cohort, independent item-fit and linking review, official scale limits and rounding |
| Online and external essays | Shared autosave runner; private online and external review; 12 half-point criteria; revision history | Official rubric descriptor and exceptional-case validation, criterion-specific annotations, and a multi-reviewer workflow |
| Final results | Raw counts, pending states, one revisioned scoring service, exact threshold evaluation, and isolated fixture verification | Real approved linked calibration; bulk recalibration of historical attempts remains manual/unimplemented |
| Classroom access | Distinct rights setting for teacher assignment, canonical classroom entitlement checks, and scoped Studio reporting with XLSX/PDF exports | Dedicated RASH authoring and legacy Uzbek conversion remain incomplete |
| Telegram | Mini App uses structured runner and private result screen. Transactional outbox supports private events and authorized aggregate classroom summaries | Live Telegram client and delivery QA; individually named group results remain disabled |
| Mock certificates | Private GRANDEC PDF, QR verification, idempotent issuance, score revision supersession and audited revocation | Production issuance disabled pending authorization, calibration and rubric verification |
| Visual QA | Six web viewport captures and synthetic Mini App essay screenshot | Actual exam manuscripts, physical keyboards and full device/connection matrix |
| Security and delivery | Grade override and answer-leak protections, migration checks, targeted authorization, Nginx private-media coverage, and draft PR | Complete audit of remaining legacy Uzbek paths and production rollout |

See the [deployment guide](RASH_DEPLOYMENT_GUIDE.md), [source audit](RASH_SOURCE_AUDIT.md), and [verification](RASH_TEST_RESULTS.md). The RASH-specific release remains unapproved. No merge or deployment was performed.
