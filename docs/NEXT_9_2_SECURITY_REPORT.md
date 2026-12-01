# GRANDEC NEXT 9.2 security report

Scope: the Opus continuation of PR #156 (from `7aa24e2`) plus a targeted review of Sol's authenticated listening change (`290c8d5`). Production was not accessed.

## Findings fixed

| Area | Finding | Fix | Evidence |
|---|---|---|---|
| Private listening audio | The 9.2 client downloads the whole recording before the first counted play. The stream endpoint already checked attempt ownership and that the part belongs to the attempt's test, but it also served finished attempts and attempts whose play allowance was used up. A reload or a direct request could re-obtain the audio after the limit. | `ListeningAudioStreamView` now serves audio only to an in-progress attempt with remaining allowance (practice mode stays unlimited). | `tests/test_listening_audio_access.py`: owner, other student, anonymous, part from another test, finished attempt, exhausted allowance, practice mode |

| Result review | `earned_points` for `dual_open_calc` and `matching_matrix` questions was computed from the answer key even while the teacher withheld answers, so partial points revealed partial correctness. | Points are now `null` until answers are released. | `tests/test_exam_analytics.py::test_student_result_withholds_points_and_correctness_until_release` |
| Item analysis | Voided attempts counted in teacher analytics. | `real_attempts` excludes voided attempts. | `tests/test_exam_analytics.py` |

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

## Second continuation surfaces

| Surface | Controls |
|---|---|
| Telegram membership sync | Accounts are matched only through a verified Telegram link; usernames and display names are never used. Joining never grants membership by itself; leaving removes only memberships that came from a Telegram join request. Bots and unlinked chats are ignored. |
| Telegram roster | Resolved through `get_teacher_groups`, so only the owning teacher, center staff in scope and platform admins see it. |
| Teacher summaries and outbox cards | Delivered privately to the recipient; renders re-check ownership (summary only to the homework's teacher) and current state. |
| Exam analytics and exports | Tests resolved through `teacher_tests`, groups through `teacher_groups`; attempts must belong to the test. CSV/XLSX cells are formula-escaped. |
| Resource Center actions | Whitelisted per resource, platform admin only, reason required, row locked, audited (`resource.unlink_telegram`). |

## Not re-audited in this continuation

Telegram authentication, payment provider callbacks, JWT lifetime, cross-center access outside the new endpoints and migration safety (no migrations were added) were covered by PR #154/#155 and Sol's work and are unchanged. Deployment safeguards from PR #154 are untouched.

## Automated checks

Ruff passes on the whole repository. Bandit and dependency audit pass in the hosted Security workflow.

**Gitleaks history findings.** The workflow scans the full history (`fetch-depth: 0`). Commits `ea015e2`, `e4cc61b` and `f1e13d8` contain a synthetic password literal used only for `create_user()` in disposable test databases; the `generic-api-key` rule reports it seven times. The current tree no longer contains it (local `gitleaks detect --no-git`: 0 findings). The history cleanup procedure and its approval status are in [the security resolution](NEXT_9_2_SECURITY_RESOLUTION.md).
