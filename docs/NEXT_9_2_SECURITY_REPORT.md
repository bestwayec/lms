# GRANDEC NEXT 9.2 security report

Scope: the Opus continuation of PR #156 (from `cb22745`) plus a targeted review of Sol's authenticated listening change (`290c8d5`). Production was not accessed.

## Findings fixed

| Area | Finding | Fix | Evidence |
|---|---|---|---|
| Private listening audio | The 9.2 client downloads the whole recording before the first counted play. The stream endpoint already checked attempt ownership and that the part belongs to the attempt's test, but it also served finished attempts and attempts whose play allowance was used up. A reload or a direct request could re-obtain the audio after the limit. | `ListeningAudioStreamView` now serves audio only to an in-progress attempt with remaining allowance (practice mode stays unlimited). | `tests/test_listening_audio_access.py`: owner, other student, anonymous, part from another test, finished attempt, exhausted allowance, practice mode |

A recording already downloaded in a running attempt can still be replayed by a determined user from browser memory. That limit applies to any audio delivered to a browser; the server-side play counter and the refusal above are the enforceable controls.

## New surfaces reviewed

| Surface | Controls |
|---|---|
| Resource Center (`/api/v1/panel/resources/…`) | Platform admin only (`IsPanelAdmin`). Every mutation needs a 10–500 character reason. Deletion and bulk deletion also need the exact typed phrase and the current password, verified with the acting row locked; throttled at 5/min. The plan is recomputed inside the transaction with the target locked. Unknown resource keys and actions return 404. Editable fields are whitelisted per resource and validated by the model. |
| Retention | Financial models (payments, subscriptions, receipts, invoices, tuition) and audit trails are never deleted; academic history and other accounts block deletion. `AdministrativeAuditEvent` remains append-only. |
| Ownership transfer | Only active accounts with an eligible role; resources inside a center accept owners from that center or platform admins. Test transfer reuses the existing same-center service. |
| Profile check | Owner-scoped through `teacher_tests` (404 for other teachers). Profiles contain no answer keys. |
| Uzbek center and bookmarks | Data limited to the requesting student's released answers and graded results. A question can be bookmarked only when the student answered it in a released, non-voided attempt, so unreleased material is never exposed. |
| Results | The `exam_profile` field only adds labels and official thresholds; no grading change. |

## Not re-audited in this continuation

Telegram authentication, payment provider callbacks, JWT lifetime, cross-center access outside the new endpoints and migration safety (no migrations were added) were covered by PR #154/#155 and Sol's work and are unchanged. Deployment safeguards from PR #154 are untouched.

## Automated checks

Ruff passes on the whole repository. Bandit and dependency audit pass in the hosted Security workflow.

**Gitleaks currently fails (owner decision needed).** The workflow scans the full history (`fetch-depth: 0`). Commits `ea015e2` and `e4cc61b` added synthetic test passwords inline (`password="Fixture-password-1"` in `tests/test_exam_profiles.py` and `tests/test_listening_audio_access.py`), which the `generic-api-key` rule reports as four findings. They are fixture strings for disposable test users, not credentials. The current tree uses a `PASSWORD` constant like the other suites, but the history still contains the literals. Two options for the owner: squash the PR on merge after approving a fingerprint-level `.gitleaksignore` for those four findings, or rewrite the branch history. Neither was done here because both change review or security controls.
