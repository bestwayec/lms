# GRANDEC NEXT 9.0 implementation plan

Baseline is bestwayec/lms main at `f7da2500c4799cd46bc836b49ec6bb06570d50b9`, which contains PR #153 merge `206e0e0bba61e918a1fb467b2e5e3068c9bd066f`. Work on `feat/grandec-next-9-0-unified-platform`.

1. Reconcile discovery, access decisions and attempts across channels. Keep assignment access and commercial quotas on separate accounting paths. Verify lifecycle, role scope, migration compatibility and simultaneous starts.
2. Extend existing classroom, membership history, lesson and homework models through the existing student and teacher routes.
3. Extend Studio's parsers and validated draft workflows. Measure 10-, 40- and 100-question imports and exercise publication and grading.
4. Improve the shared exam runner, then integrate the Mini App and bot with the same saved attempts.
5. Extend the existing payment catalogue, verified payment state machine and refund workflow.
6. Extend the teacher and admin workspaces, analytics and learning paths using authorized database records.
7. Refine the existing GRANDEC design tokens and run visual, security, performance and integration checks before the draft PR.

Keep active attempts and historical results intact across migrations and edits. Run relevant tests before each phase commit. Record exact commands, outcomes and outstanding dependencies in [the progress ledger](NEXT_9_0_PROGRESS.md). The owner handles physical Telegram devices, real provider acceptance, merge and deployment.
