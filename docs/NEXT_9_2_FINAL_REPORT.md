# GRANDEC NEXT 9.2 final report

PR #156 remains a draft on `feat/grandec-next-9-2-premium-redesign`. Nothing was merged or deployed; production stays on v5.2.0 (`sha-ccfc82c`).

## What the continuation added

1. **Superadmin Resource Center** with a dependency-aware deletion workflow, archive/restore, edit/create, ownership transfer and bulk deletion across 18 resource types. Payments, audit trails, academic history and unrelated accounts are protected, and every blocked deletion explains why and what to do instead.
2. **Versioned exam profiles** from official UZBMB specifications for Uzbek, chemistry, biology, law and English, an independently configured attestation profile labelled as a practice approximation, Builder templates and a conformance check, and practice-estimate labels on results.
3. **Uzbek import fixes** for common Uzbek test layouts.
4. **Ona tili va adabiyot center** built from released results, graded essays, assignments and the visible catalogue, plus bookmarks into Smart Revision.
5. **Listening audio hardening** for Sol's authenticated playback.

Sol's redesign was reviewed through its recorded screenshots and the new screens' renders; no Sol component was rewritten. Three small defects found during review were fixed (untyped confirmation input in the existing deletion dialog, raw timestamps, generated model names).

## Limitations and owner decisions

- **Security workflow:** gitleaks reports four synthetic fixture passwords in commits `ea015e2` and `e4cc61b`. The tree is clean now, but history scanning still fails until the owner approves an ignore entry or a history rewrite.
- Attestation structure comes from a secondary source; confirm the 2026 cycle before treating it as official.
- Official per-task points and the Uzbek written-task criteria were not verified, so GRANDEC keeps its practice percentage bands and labels them as estimates.
- The Smart Builder cannot author a `written` question yet (Uzbek task 45).
- Bot message bodies are still mostly Uzbek; menus are localized.
- New screens were checked at 390 and 1366 px in both themes, not the full eight-width sweep. LCP was not re-measured.
- Codex's original environment was inaccessible; only committed work was recovered.
- Physical Telegram, camera, live payment and assistive-technology acceptance remain manual.

See the [feature matrix](NEXT_9_2_FEATURE_MATRIX.md), [exam specifications](NEXT_9_2_EXAM_SPECIFICATIONS.md), [security report](NEXT_9_2_SECURITY_REPORT.md), [test results](NEXT_9_2_TEST_RESULTS.md), [visual QA](NEXT_9_2_VISUAL_QA.md), [manual QA](NEXT_9_2_MANUAL_QA.md) and [release notes](NEXT_9_2_RELEASE_NOTES.md).
