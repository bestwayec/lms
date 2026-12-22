# GRANDEC NEXT 9.0 security review

- Groups require current membership for new work. Independent individual assignments do not extend to classmates. Historical submissions remain available to their owner.
- A paid plan supplies only the subject access granted at activation. It never overrides a private group-only audience. Quota checks and attempt creation serialize per student on PostgreSQL.
- Revision APIs require a released result before deriving a practice attempt or returning correct answers. Practice tests have a private audience. The data migration keeps legacy generated tests private without deleting history.
- Mini App writes use verified API authentication and compare expected answer revisions when supplied. A stale write cannot replace a newer saved answer. Supported format guards and object ownership also apply to chat callbacks.
- Payment upload produces a pending receipt. Configured quotes, amount validation and administrator approval control the manual workflow. The existing Stars checkout verifies the payment and order ownership. [Telegram Stars rules](https://core.telegram.org/bots/payments-stars)
- Focus visibility events are advisory. Attempts and grades are unaffected by these events. The stored log is bounded.
- High-severity Bandit scan and private-media nginx verification passed locally. No tracked environment or key file matched the workflow's secret-file pattern. See the test report for dependency-audit and CI status.

Private classroom attachments, the requested all-role matrix and production payment acceptance remain open.

## Opus continuation review

Scope: every new or changed endpoint in the continuation plus the PR #155 areas named in the handoff (superadmin privileges, deletion dependencies, session revocation, Telegram, private media, migrations).

| Area | Finding | Resolution |
|---|---|---|
| Academic history | Admin question editor could cascade-delete `StudentAnswer` rows by replacing questions/choices on answered tests | Content lock after real attempts; new versions via full duplication (`tests/test_assessment_versioning.py`) |
| Exam integrity | Live `time_limit_minutes`/scoring edits changed in-progress attempts | Locked while attempts are in progress |
| Session revocation | Revoked accounts kept open Arena sockets | Per-account channel group closes sockets after commit (code 4401) |
| Telegram | Bot commands (teacher member sync, vocabulary, English, profile) resolved blocked or unverified accounts | Require `is_active` and verified identity |
| Private media | Lesson attachments under public `/media/` | Private prefix, authorized download view (author, classroom staff, current recipients of an opened assignment), nginx deny rule in all configs, verifier cases |
| Superadmin actions | New irreversible actions | Platform-admin only; reason, typed confirmation and current password for removal/anonymization; per-user throttle; row locks; append-only audit events with IDs only (no PII copied into audit details) |
| Cross-center isolation | Ownership and teacher-resource transfers | Candidate lists and server checks restricted to the same learning center; regression tests for both |
| Superusers | Last-active protection | Non-superusers cannot modify superusers; self-modification rejected; explicit guard in the lock |
| Migrations | `accounts.0030` broke previous-release inserts | `accounts.0031` adds a DB default (metadata-only on PostgreSQL) |
| XSS / uploads | Lesson body and files | Body passes `sanitize_text_xss` and is rendered as plain text to students; uploads use the existing attachment validator; private responses are `no-store`, `nosniff`, sandboxed and non-inline for active types |

Known limits: a test row is not locked against a simultaneous attempt start, so an edit racing the very first start can still succeed (window of one request). `payments.0018` adds a JSON column without a DB default; previous-release code only inserts plans through Django admin. The updated nginx private-media verifier passed against all four repository nginx configs.

### Second continuation

- Attempt void/regrade, key correction, plan edits and refund recording are platform-admin only; irreversible ones need reason, typed confirmation and password, are throttled, lock rows and write append-only audit events with before/after values.
- Voided results are hidden by the default `Result` manager everywhere they are counted; `Result.all_objects` keeps them for audit. Regrading suppresses duplicate XP, certificates and notifications.
- The Question Bank returns keys only from the requesting teacher's own tests (admins: all); students get 403.
- Review cards and learning statistics use only released, non-preview, non-voided attempts; keys are shown only after answering a card the student already saw in a released result.
- Refund recording never moves money and refuses Telegram Stars payments.
