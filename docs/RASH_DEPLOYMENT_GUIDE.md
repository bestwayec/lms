# RASH deployment guide

This branch is for owner review. The additive Django migrations cover the package, release timestamp and external essay review. Apply them first in an isolated staging database and verify the migration graph before combining this work with another branch that adds migrations in the same app. The implementation adds no environment variables.

Check manifests against their private source before any write. For each library ID, use a private reviewed manifest and the matching PDF.

    python manage.py import_rash_practice /private/manifest.json /private/source.pdf
    python manage.py import_rash_practice /private/manifest.json /private/source.pdf --apply --course COURSE_ID --owner USER_ID
    python manage.py publish_rash_practice LIBRARY_ID --manifest-sha256 SHA256 --actor ADMIN_ID --reason "Editorial and rights review reference"

Pass `--full-draft` during import to create a full mock, or `--provisional-full` at release to explicitly allow a reviewed full mock with raw scores. One library ID currently identifies one active imported package, so choose its mode at import. Retain manuscript files, approvals and keys in private storage.

This branch adds no Telegram webhook or certificate configuration. Production release depends on content and rights verification, approval of the assessment policy, and the remaining checks in the handoff report.
