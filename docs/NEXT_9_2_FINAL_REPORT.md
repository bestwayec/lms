# GRANDEC NEXT 9.2 final report

PR #156 remains a draft on `feat/grandec-next-9-2-premium-redesign`. Nothing was merged or deployed; production stays on v5.2.0 (`sha-ccfc82c`).

## What the continuation added

1. **Superadmin Resource Center** with a dependency-aware deletion workflow, archive/restore, edit/create, ownership transfer and bulk deletion across 18 resource types. Payments, audit trails, academic history and unrelated accounts are protected, and every blocked deletion explains why and what to do instead.
2. **Versioned exam profiles** from official UZBMB specifications for Uzbek, chemistry, biology, law and English, an independently configured attestation profile labelled as a practice approximation, Builder templates and a conformance check, and practice-estimate labels on results.
3. **Uzbek import fixes** for common Uzbek test layouts.
4. **Ona tili va adabiyot center** built from released results, graded essays, assignments and the visible catalogue, plus bookmarks into Smart Revision.
5. **Listening audio hardening** for Sol's authenticated playback.

The second continuation added Telegram Classroom 5.0, Exam Analytics 3.0, scheduled-window finalization with server-side tests, the Smart Builder written block, Resource Center Telegram and attempt management, an eight-width sweep, a paired performance re-measurement and a migration upgrade rehearsal. It also fixed a result-review leak of partial correctness before release.

Sol's redesign was reviewed through its recorded screenshots and the new screens' renders; no Sol component was rewritten. Three small defects found during review were fixed (untyped confirmation input in the existing deletion dialog, raw timestamps, generated model names).

## Final completion round

Security is resolved by the authorized, verified history cleanup (hosted Security green, Gitleaks unchanged). Deployments now configure the Telegram webhook automatically (only in webhook mode) and report its status separately from application health. Teachers can check a classroom's Telegram connection and permissions. Interactive bot replies share one translation catalog. Ona tili is reachable from the Mini App home. Teachers can print exam papers, answer sheets and separate keys. Orphan media can be cleaned up safely. The dashboard loads its data about 0.8 s sooner. A latent defect — classroom membership updates were never handled by the live bot — was found and fixed.

Exact final commit: see the PR head (recorded in the PR description).

## Limitations and owner decisions

- Attestation structure comes from a secondary source; confirm the 2026 cycle before treating it as official.
- Official per-task points and the Uzbek written-task criteria were not verified, so GRANDEC keeps its practice percentage bands and labels them as estimates.
- 248 interactive bot reply sites still carry Uzbek-only text (help, joins, linking, permissions, menus and notification cards are localized).
- Dashboard lab LCP is 2.668 s (data ready 2.877 s); landing and Mini App are below 2.5 s.
- Telegram cannot list historical group members; only linked and observed users appear.
- Codex's original environment was inaccessible; only committed work was recovered.
- Physical Telegram, camera, live payment and assistive-technology acceptance remain manual.

See the [feature matrix](NEXT_9_2_FEATURE_MATRIX.md), [exam specifications](NEXT_9_2_EXAM_SPECIFICATIONS.md), [security report](NEXT_9_2_SECURITY_REPORT.md), [test results](NEXT_9_2_TEST_RESULTS.md), [visual QA](NEXT_9_2_VISUAL_QA.md), [manual QA](NEXT_9_2_MANUAL_QA.md) and [release notes](NEXT_9_2_RELEASE_NOTES.md).
