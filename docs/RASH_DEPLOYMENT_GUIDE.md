# RASH deployment guide

This branch is for owner review. The additive Django migrations cover the package, release timestamp and external essay review. Apply them first in an isolated staging database and verify the migration graph before combining this work with another branch that adds migrations in the same app. The implementation adds no environment variables.

Check manifests against their private source before any write. For each library ID, use a private reviewed manifest and the matching PDF.

    python manage.py import_rash_practice /private/manifest.json /private/source.pdf
    python manage.py import_rash_practice /private/manifest.json /private/source.pdf --apply --course COURSE_ID --owner USER_ID
    python manage.py publish_rash_practice LIBRARY_ID --manifest-sha256 SHA256 --actor ADMIN_ID --reason "Editorial and rights review reference"

Pass `--full-draft` during import to create the full version. Use `--provisional-full` at release to select and explicitly allow the reviewed full mock with raw scores. Each library ID supports one practice draft and one full draft. Retain manuscript files, approvals and keys in private storage.

This branch adds no Telegram webhook or certificate configuration. Production release depends on content and rights verification, approval of the assessment policy, and the remaining checks in the handoff report.

### Reviewing a source revision

A private draft may retain empty answer fields with publication blocked. Verify each candidate against its source before setting editorial approval. Open **Django admin → Tests → Rash exam packages** as a platform superuser to inspect issues. Each decision is kept against the original manifest fingerprint. To apply approved corrections, create a new manifest with a new revision, then run the importer with `--apply --supersede-unreleased --course COURSE_ID --owner USER_ID`. The original draft and its recorded decisions remain available in the archive. The command rejects replacement of published or used packages.

### Calibration and mock certificates

The additional migrations add editorial history, calibration and result revisions, classroom distribution, mock certificates and Telegram outbox events. Test forward migrations on a private staging copy. Only set `classroom_rights_confirmed` in a reviewed manifest when its license includes classroom redistribution.

    python manage.py export_rash_calibration_responses PRACTICE_PACKAGE_ID /private/cohort.json --key-file /private/cohort.key
    python manage.py import_rash_calibration FULL_PACKAGE_ID /private/calibration.json
    python manage.py import_rash_calibration FULL_PACKAGE_ID /private/calibration.json --apply
    python manage.py import_rash_calibration FULL_PACKAGE_ID /private/calibration.json --apply --approve --actor ADMIN_ID --reason "Approval evidence reference"

The calibration JSON combines the exported `manifest_sha256`, `synthetic` flag and `observations` with a unique `version`, `reference`, `mean`, `standard_deviation`, and exactly 49 `difficulties` keyed by question label. Keep the cohort pseudonym key and observations private. Review the Django admin calibration record before approving. Existing results can be refreshed deliberately through the `apps.tests.rash_results.update_rash_result` service. Final revisions retain the calibration they used.

Leave `RASH_MOCK_CERTIFICATES_ENABLED=false` until approved. Apply the Nginx private-media rules before enabling issuance and check that /media/certificates/private/ returns 404. Review one mock certificate in staging through the authorized download API and its public verification link. Revocation retains the verification record.

    python manage.py revoke_rash_certificate GRA-NUMBER --actor ADMIN_ID --reason "Documented revocation reference"

Retain the existing Telegram webhook, verified account linking and outbox worker configuration. Teachers can queue a class aggregate in Studio after completion or the deadline. A verified bound chat and at least three completed learner results are required. The sender checks the original assignment and bound chat again before delivery.

    python manage.py queue_rash_group_summary ASSIGNMENT_ID --teacher TEACHER_ID
