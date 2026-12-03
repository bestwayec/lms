# GRANDEC RASH Complete 1.0 — Universal Import Guide

This guide explains how authorized teachers and administrators import RASH Uzbek Language and Literature examinations into GRANDEC using the **Universal RASH Import Pipeline** (UI at `/teacher/rash-builder` → **Universal Import**, REST API under `/api/v1/rash/imports/`, or CLI `manage.py import_rash_practice`).

> **Scope & Rights Notice**: Do not import copyrighted examination papers without confirmed distribution rights. The identifiers `premium-1`, `premium-2`, `premium-5`, and `premium-6` are reserved for the owner's later authorized private manifest imports and cannot be overwritten through generic builder/import uploads.

---

## 1. Supported Source Formats

| Format | Extensions | Behavior |
| --- | --- | --- |
| **Structured JSON Manifest** | `.json` | Schema `rash-manifest-1.0`. Direct structured parsing with full passage, fragment, subpart (`40a`/`40b`), rich content, answer alternatives, and essay topic fidelity. |
| **Text PDF** | `.pdf` | Layout-aware text extraction (`pypdf`/`pdfplumber`), per-page preview, automatic numbered question & A–D / A–F option parsing. |
| **Scanned PDF** | `.pdf` (image-only) | Automatically detected (`ocr_required: true`), flagged with an editorial issue so the reviewer can run Uzbek OCR or supply a verified JSON manifest before publishing. Never silently published with empty text. |
| **Microsoft Word** | `.docx` | Safe OOXML extraction (refuses DTD/ENTITY XML payloads), extracts paragraphs and structured question blocks. |
| **Plain Text** | `.txt` or pasted text | Extracts numbered questions, options (`A)`–`F)`), subparts (`a)`/`b)`), and inline `Javob:` markers. |
| **Separate Answer Key** | `.txt`, `.csv`, `.json` | Optional second file uploaded alongside the question source; maps numbered keys (`1: A`, `40a: kalit1|kalit2`, `40b: kalit3`) directly onto extracted questions. |

---

## 2. Versioned JSON Manifest Format (`rash-manifest-1.0`)

A complete, original synthetic 44-question / 49-objective-field / 3-passage / essay example is committed at [`docs/examples/rash_synthetic_manifest.json`](examples/rash_synthetic_manifest.json).

Required top-level fields:
- `schema_version`: `"rash-manifest-1.0"`
- `identifier`: unique stable exam slug (e.g. `"uzbek-mock-spring-2026"`)
- `mode`: `"practice"` (no mandatory essay) or `"full"` (requires `essay_title` and `essay_prompt`)
- `revision`: revision label (e.g. `"v1"`, `"v2"`)
- `title`: human-readable exam title
- `time_limit_minutes`: integer duration in minutes (standard Full RASH Mock: `150`)
- `attribution`: author or source rights attribution
- `passages`: array of `{ identifier, title, kind ("informational"|"literary"|"ghazal"), text }` with numbered fragment markers `[1]`, `[2]`, …
- `questions`: array of 1–44 question objects:
  - `number`: `1..44`
  - `page`: source page number for review traceability
  - `text`: question prompt (optional `rich_content` for tables/formatted lines)
  - `topic`: Uzbek curriculum topic key (e.g. `fonetika`, `leksikologiya`, `sintaksis`, `adabiyot`)
  - `options`: array of 4 choices (MCQ) or 6 choices A–F (matching), or `[]` for short-answer items
  - `subparts`: optional `["a) ...", "b) ..."]` for independent multipart items (e.g., questions 40–44 → 49 objective fields total)
  - `answers`: list of accepted answer lists — one inner list per objective field (multiple entries inside an inner list represent approved answer alternatives, e.g. `[["tashbeh", "o'xshatish"]]`)
  - `passage` / `fragment`: optional shared passage identifier and `[N]` fragment number
  - `explanation`: optional verified student-facing explanation shown after authorized result review

---

## 3. End-to-End Import Workflow (UI & API)

1. **Preview (`POST /api/v1/rash/imports/preview/`)**:
   - Upload `file` (or `text`), optional `answer_key_file` (or `answer_key_text`), and `mode` (`practice` | `full`).
   - Returns:
     - `import_record_id` (audit log entry in `RashImportRecord`)
     - `pages_preview` (source page count, character counts, excerpts)
     - `ocr_required` (true for scanned PDFs)
     - `manifest` (editable draft JSON)
     - `validation` (`blocking_errors`, `editorial_issues`, `duplicates`, `summary` of questions/objective fields/missing keys)
2. **Edit & Resolve**:
   - Review extracted questions, subparts, passages, fragment markers, rich formatting, and answer keys directly in **Smart RASH Builder 2.0**.
   - Duplicate detection warns against both identical manifest SHA-256 digests and identical source file hashes.
3. **Dry-Run (`POST /api/v1/rash/imports/commit/` with `dry_run: true`)**:
   - Runs full pre-publication validation transactionally with zero database mutations.
4. **Transactional Draft Import (`POST /api/v1/rash/imports/commit/` with `dry_run: false`)**:
   - Atomically creates a **Draft** `Test` + `RashExamPackage` + `ReadingPassage`s + `Question`s + `EssayTopic` (for `full` mode) and links the `RashImportRecord`.
   - Never auto-publishes; publication requires explicit passing validation (`POST /api/v1/rash/builder/<test_id>/publish/` or CLI `publish_rash_practice`).
5. **Safe Rollback (`POST /api/v1/rash/imports/<record_id>/rollback/`)**:
   - Safely archives/deletes an **unreleased, unused** draft import and marks `RashImportRecord.status = "rolled_back"`.
   - Refuses rollback once an exam has student attempts or has been published.

---

## 4. Private CLI Workflow (Owner Premium Packages)

When the owner is ready to import real Premium PDFs and private reviewed manifests from encrypted storage:

```bash
# 1. Dry-run verification against private source PDF
python manage.py import_rash_practice /private/premium-1.json /private/premium-1.pdf --full-draft

# 2. Transactional draft import
python manage.py import_rash_practice /private/premium-1.json /private/premium-1.pdf \
  --full-draft --apply --course COURSE_ID --owner ADMIN_ID

# 3. Publish only after editorial review & rights confirmation
python manage.py publish_rash_practice premium-1 \
  --manifest-sha256 <SHA256> --actor ADMIN_ID --reason "Editorial and rights review complete"
```

---

## 5. Legacy Uzbek Examination Conversion

Existing non-RASH Uzbek tests are preserved untouched for historical results. To safely convert a legacy test into a new RASH draft without modifying historical attempts:

```bash
# Dry-run inspection
python manage.py convert_legacy_uzbek_to_rash <TEST_ID> --mode practice

# Create new RASH draft copy (preserves original test & all historical results)
python manage.py convert_legacy_uzbek_to_rash <TEST_ID> --mode practice --apply
```

Authorized teachers can also trigger dry-run and draft conversion via `POST /api/v1/teacher/studio/tests/<test_id>/convert-to-rash/`.
