# GRANDEC NEXT 9.0 implementation report

The branch `feat/grandec-next-9-0-unified-platform` extends baseline `f7da250` and includes PR #153. This is a reviewable implementation increment. The [feature matrix](NEXT_9_0_FEATURE_MATRIX.md) records the remaining product scope.

## Implemented

- Web, Mini App, chat and OMR attempt starts share entitlement decisions. Group work bypasses public quota. Subject-specific coverage is captured on subscription activation, with existing subscriptions retaining their previous access.
- Classroom members can open and complete their assigned lessons from a group-specific homework view. Individual assignments stay scoped to their intended recipient.
- Smart Builder preserves multiple correct answers, wrapped options and unnumbered prompts. It flags conflicting answers and duplicate question text and keeps the validation summary visible.
- A resumed expired attempt uses the existing grading pipeline and keeps its attempt ID. The Mini App autosaves to that same server attempt and rejects stale writes.
- Telegram chat keeps the PR #153 attempt engine, paginates tests and hands unsupported exams to the full runner.
- Manual transfer amounts come from the configured plan. Receipt approval retains the catalogue settings and records a single verified payment.
- Teacher metrics reflect authorized records. The admin test list has an audience filter and validates course scope. Focus changes remain advisory. Revision practice respects result release and uses private attempts.

## Migrations and rollback

`payments.0018` adds a subject list. Empty lists keep broad subject access. Subscription snapshots record the list at activation. A code rollback may leave the extra column in place. Reversing the schema migration removes plan configuration for this field.

`tests.0028` changes visibility on rows matching the legacy revision generator. It retains tests, attempts and results. Its reverse is deliberately a no-op so rollback keeps these records private. Review the matched row count in a staging copy before applying in production.

Restore the preceding verified app image for a code rollback. Retain the backward-compatible database columns and private audiences where possible. Take the existing database backup before proceeding with any schema reversal.

## Acceptance and evidence

Review the [test results](NEXT_9_0_TEST_RESULTS.md), [security report](NEXT_9_0_SECURITY_REPORT.md), [performance report](NEXT_9_0_PERFORMANCE_REPORT.md) and [manual QA checklist](NEXT_9_0_MANUAL_QA.md). Native Telegram devices, live payment credentials and any release decision belong to the repository owner.

## Production feedback update

The [production feedback report](NEXT_9_0_PRODUCTION_FEEDBACK.md) describes the continuation, captured browser evidence, and work still open. `accounts.0029` creates the operational audit table and `accounts.0030` adds a zero-default account session version. Preserve both on application rollback to keep audit events and revocation state available. Older server versions do not check the new revocation state. The production draft must be reviewed before any release decision.

## Opus continuation

The continuation started at PR #155 head `0a537c5`; the PR branch was fast-forwarded to it (mirrored on `claude/stoic-fermi-dzfyjy`). It adds the superadmin test management workflow, safe assessment versioning, account anonymization and teacher reassignment, live-socket revocation, classroom lesson authoring with private materials and a mobile menu fix. It fixes seven defects listed in the [progress ledger](NEXT_9_0_PROGRESS.md#opus-continuation), including a deploy-time sign-up outage caused by `accounts.0030`.

### Migrations

`accounts.0031_session_version_db_default_and_anonymization` sets a database default of 0 on `accounts_user.session_version` and adds nullable `accounts_user.anonymized_at`. Both are additive; no rows are changed. Apply it together with `0029` and `0030`. A code rollback can leave both in place.

### Deployment and upstream

PR #154 (deployment fix) remains open and independent; it was not merged or modified. Recommended order: review and merge PR #154 first, rebuild an immutable image, then merge PR #155 (after fast-forwarding it to this continuation), rebuild, deploy to staging with version-aware smoke checks and the private-media verifier, and only then promote the verified immutable tag. Confirm the deployed image tag before smoke checks, so the earlier `sha-b36076c` versus `sha-f7da250` mix-up cannot recur. Nothing was deployed from this session. `VERSION` and release tags were not changed.

### Status

This is a release candidate for owner review, not a complete delivery of every requested phase. The [feature matrix](NEXT_9_0_FEATURE_MATRIX.md) lists what is verified, partial or blocked.
