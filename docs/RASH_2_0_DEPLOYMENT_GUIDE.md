# RASH 2.0 deployment and rollback

This branch is for draft review. Preserve a database and media backup before a staging rehearsal. Migrate a disposable copy of v5.6.0 and verify historical attempt counts, result revisions, certificates, retained records and task queues. The initial RASH 2.0 commits add `tests.0041`, `results.0013` and `weekly_reports.0004`. Migrations `tests.0042` and `tests.0043` add frozen PCM response categories, result step totals and the saved Studio revision table. Reverting those migrations removes the new snapshots and revision records. The subject backfill in `tests.0041` has a no-op reverse. Restoring the earlier field values requires the backup or a separately reviewed corrective migration.

Run fresh and upgrade rehearsals separately. Verify application and Celery worker compatibility, PostgreSQL migrations and private media on staging. The converter returns owner-scoped review data and uses existing stored source retention. Check package locks and approved calibration availability with synthetic exams before evaluating any live rollout.

The local SQLite upgrade applied all three migrations to a v5.6.0 fixture. The IELTS Test subject, Result identity and percentage, and StudentAnswer were unchanged. The fixture's legacy Chemistry package and its already-approved calibration acquired the correct subject and status. A separate PostgreSQL 16 rehearsal applied all five migrations from v5.6.0 and verified the same preserved IELTS identity, subject, score and answer as well as the Chemistry package and calibration backfill.

Production execution, merge and deployment require the owner review requested in the release brief.
