# GRANDEC NEXT 9.2 — Security workflow resolution (awaiting owner approval)

## Finding

The hosted Security workflow runs `gitleaks detect --source .` on a full-history checkout (`fetch-depth: 0`). On `f1e13d8` it reported seven `generic-api-key` findings. All seven are one synthetic string that the Opus continuation used as the password of throwaway users created by `create_user()` in disposable test databases:

| Commit | File |
|---|---|
| `ea015e2` | `tests/test_exam_profiles.py` (2) |
| `e4cc61b` | `tests/test_listening_audio_access.py` (2) |
| `f1e13d8` | `tests/test_exam_profiles.py`, `tests/test_listening_audio_access.py`, `docs/NEXT_9_2_SECURITY_REPORT.md` |

Verification: `git log --all -S` finds the string only in these three commits; every code use is a test fixture `create_user(..., password=…)` against the pytest database; no settings, environment file, deployment file or production account uses it. It is not a credential.

## Current tree

Commit `18e6585` switched both suites to `Fixture-password-1`, the fixture constant the repository already uses in eight other suites, and removed the quotation from the security report. `gitleaks detect --no-git` on the tree: **no leaks found**. Gitleaks, its configuration and the workflow are unchanged; no ignore file was added.

The history still contains the literal, so the full-history scan keeps failing until the branch history is cleaned.

## Proposed history cleanup (NOT executed — requires explicit owner approval)

Only the nine continuation commits after Sol's last commit `290c8d5` are rewritten. Everything up to and including `290c8d5` keeps its SHA.

```bash
# 0. Record the current head (recoverable reference, outside refs/heads and refs/tags,
#    so actions/checkout with fetch-depth 0 does not fetch it into the scan).
OLD=$(git rev-parse origin/feat/grandec-next-9-2-premium-redesign)
git push origin "$OLD:refs/backup/grandec-next-9-2-before-history-cleanup"

# 1. Rewrite in an isolated clone.
git clone --no-local --branch feat/grandec-next-9-2-premium-redesign <repo> clean && cd clean
LITERAL="Fixture-""pass-1"   # assembled so this document is not itself rewritten
printf '%s==>Fixture-password-1\n' "$LITERAL" > /tmp/replace.txt
git filter-repo --force --replace-text /tmp/replace.txt \
  --refs 290c8d5a78ca9940b2b40fcb0d96cbaa09f02aef..feat/grandec-next-9-2-premium-redesign

# 2. Verify before pushing.
test "$(git rev-parse HEAD^{tree})" = "$(git -C <repo> rev-parse $OLD^{tree})"   # identical final tree
git merge-base --is-ancestor 290c8d5a78ca9940b2b40fcb0d96cbaa09f02aef HEAD        # Sol's history untouched
gitleaks detect --source . --exit-code 1                                          # 0 findings

# 3. Replace the shared branch only if nobody pushed in between.
git push --force-with-lease=feat/grandec-next-9-2-premium-redesign:"$OLD" \
  origin HEAD:feat/grandec-next-9-2-premium-redesign

# 4. Re-run Security and CI on the new head.
```

Dry runs in an isolated clone (nothing pushed): on `18e6585` the rewritten final tree was identical, with nine commits on the same base and **no leaks found** in a full-history scan once only the rewritten branch and `main` are present (as in CI); `git range-diff` showed the fixture literal as the only change. The procedure is re-run on the head that is current when the owner approves; step 2 refuses to continue unless the final tree is byte-identical.

## Consequences the owner should accept

- All continuation commit SHAs change; links to them in PR comments go stale. The docs refer to old short SHAs and would be updated in a follow-up commit.
- Anyone with a local checkout of the branch must re-fetch and reset.
- GitHub keeps the old commits reachable by SHA for some time; the backup ref keeps them recoverable on purpose. If the owner prefers no remote copy, skip step 0 and keep a local bundle instead (`git bundle create next-9-2-before-cleanup.bundle $OLD`).
- If GitHub refuses the custom `refs/backup/` namespace, use the bundle.

## Alternatives the owner may prefer

- **Squash merge:** the PR's commits never reach `main`, but the PR's own Security check stays red until merge.
- **Fingerprint ignore:** a `.gitleaksignore` with the seven exact fingerprints. This was requested not to be used and is not proposed.
