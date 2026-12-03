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
