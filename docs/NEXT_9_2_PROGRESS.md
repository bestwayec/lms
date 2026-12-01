# GRANDEC NEXT 9.2 progress

Work continues in [draft PR #156](https://github.com/bestwayec/lms/pull/156) on `feat/grandec-next-9-2-premium-redesign`, based on v5.2.0. The owner approved the hybrid direction and application-wide rollout. Final owner review precedes merge or deployment.

| Phase | Delivered |
|---|---|
| 0. Audit | Thirteen baseline routes captured with real local Django, followed by expanded before/after captures during the continuation. |
| 1. Direction | Professional SaaS for management, Premium academic for public pages, Mobile-first for student and Telegram experiences. |
| 2. Design System 3.0 | Shared semantic tokens, a denser role shell, controls, tables, feedback and focus treatment. |
| 3. Landing | Paired exam and Mini App product captures, five subjects and real routes to classroom entry, exams, and subscription plans. |
| 4. Student | Tasks and resume at the top of the dashboard, compact homework summary, catalogue navigation, Learning Path and Smart Revision, and profile actions. |
| 5. Teacher | Task index, workspace switcher and classroom rail. Existing attendance, homework, test, results and finance workflows remain accessible. |
| 6. Administration | Payment and review queues, user filters, teacher directory and billing navigation. Existing scoped actions use the shared shell and controls. |
| 7. Smart Builder | Outline, edit and preview layout, mobile outline disclosure, and reliable handoff from publication to assignment. |
| 8. Exams | Common timer and navigation for all five subjects, independently scrollable IELTS and Multilevel panes, mobile passage switch, existing format-specific controls. |
| 9. Telegram Mini App | Classroom and catalogue tasks lead, native-style bottom navigation, safe areas and shared theme fallbacks. |
| 10. Performance | Responsive screenshots, system fonts, deferred optional dialogs, and Telegram SDK loading limited to Telegram launches. |
| 11. QA | See the visual and performance reports for tested layouts, regressions, measurements, and device limitations. |
| 12. Handoff | Branch is pushed and PR remains a draft for manual review. |

## Opus continuation (from `cb22745`)

Recovered PR #156 at the verified remote head `290c8d5` and continued on the same branch. Codex's original environment was not reachable, so only committed work was available. The expanded scope is tracked in the [feature matrix](NEXT_9_2_FEATURE_MATRIX.md).

| Commit | Delivered |
|---|---|
| `cb22745` | Superadmin Resource Center: platform-wide registry, dependency-aware deletion, archive/restore, edit/create, ownership transfer, bulk deletion of archived records |
| `ea015e2` | Versioned National Certificate and attestation profiles with official sources, Builder templates and conformance check, practice-estimate labels on results |
| `bb18258` | Uzbek import fixes: header-less and tabular keys, `1-savol.` numbering, multiline stems |
| `1ab4b37` | Ona tili va adabiyot subject center, taxonomy roll-up, bookmarks from released results |
| `e4cc61b` | Listening audio served only within the attempt and the play allowance |
| `86b3762` | Real-Django browser journeys for the new screens and UI polish |

### Second continuation

| Commit | Delivered |
|---|---|
| `18e6585`, `c33e286` | Clean tree for gitleaks; history-cleanup procedure awaiting owner approval |
| `e730c2e` | Telegram classroom 5.0: membership sync, roster, teacher summaries, localized outbox cards, webhook updates |
| `dee3d1d` | Exam analytics 3.0 (teacher report, drill-down, exports; student breakdown); release leak and voided-attempt fixes |
| `511daa3` | Scheduled-window deadline and server finalization tests |
| `4a2185a` | Written block in the Smart Builder; browser coverage of builder interactions |
| `9b45006` | Resource Center actions (Telegram unlink), attempts and observed chat members |
| `775e83e` | Eight-width sweep and the 768 px fix |

### Continuation instructions

1. After owner approval, run the history cleanup in `NEXT_9_2_SECURITY_RESOLUTION.md` and re-run Security.
2. Localize interactive bot command replies in `apps/notifications/bot/handlers.py` (outbox cards are done).
3. Confirm the 2026 attestation structure and the official Uzbek written-task criteria with the owner.
4. Reduce dashboard LCP (2.576 s) below 2.5 s.
