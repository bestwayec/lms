# GRANDEC NEXT 9.0 security review

- Groups require current membership for new work. Independent individual assignments do not extend to classmates. Historical submissions remain available to their owner.
- A paid plan supplies only the subject access granted at activation. It never overrides a private group-only audience. Quota checks and attempt creation serialize per student on PostgreSQL.
- Revision APIs require a released result before deriving a practice attempt or returning correct answers. Practice tests have a private audience. The data migration keeps legacy generated tests private without deleting history.
- Mini App writes use verified API authentication and compare expected answer revisions when supplied. A stale write cannot replace a newer saved answer. Supported format guards and object ownership also apply to chat callbacks.
- Payment upload produces a pending receipt. Configured quotes, amount validation and administrator approval control the manual workflow. The existing Stars checkout verifies the payment and order ownership. [Telegram Stars rules](https://core.telegram.org/bots/payments-stars)
- Focus visibility events are advisory. Attempts and grades are unaffected by these events. The stored log is bounded.
- High-severity Bandit scan and private-media nginx verification passed locally. No tracked environment or key file matched the workflow's secret-file pattern. See the test report for dependency-audit and CI status.

Private classroom attachments, the requested all-role matrix and production payment acceptance remain open.
