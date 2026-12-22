# Answer-key audit

The loader checks contiguous numbering, question-type structure, option counts and answer-label ranges. It requires 49 graded fields in each 44-question practice manifest, including independent a/b fields. It stores exact accepted aliases alongside the corresponding question. The import fails when a declared source fingerprint or page count differs.

Premium 1 requires human verification against the scan. Premium 2's repeated short-answer values require a confirmed number/subpart mapping. Premium 5 must be verified against the private answered document and reconciled against the clean copy. Premium 6's literary-fragment discrepancy requires an editorial decision before release.

Passing imports in automated tests are synthetic. No supplied answer key has been certified or published.

## Release-closure review

Premium 1, 2 and 6 now carry the owner-supplied draft key with per-question verification status. Premium 2 retains the proposed mapping pending confirmation. Premium 5 uses individually flagged objective highlight candidates where identifiable. Uncertain and unverified answers stay empty, so the draft cannot be promoted accidentally. No actual assessment was published.
