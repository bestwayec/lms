# GRANDEC NEXT 9.2 exam specifications

Checked on 2026-12-01. The versioned profiles live in `apps/tests/exam_profiles.py` and are served at `GET /api/v1/exam-profiles/`. The Smart Builder checks a saved test against its profile at `GET /api/v1/teacher/studio/tests/<id>/profile-check/`.

GRANDEC never issues official results. Every National Certificate or Attestation result carries an `exam_profile` label in the result API, and the results page shows it as a practice estimate.

## National Certificate (official UZBMB specifications)

| Profile | Version | Tasks | Time | Blocks | Source |
|---|---|---:|---:|---|---|
| `ms_uzbek` | `UZBMB_MS_ONA_TILI_2025_12` | 45 | 180 min | Y-1 1–32 single choice · Y-2 33–35 matching · O-1 36–44 short answer · O-2 45 written literacy | [Ona tili va adabiyot tafsiloti (2025-12-12)](https://api-portal.gov.uz/uploads/165/2025/12/12/4c14ca4d-3a55-dea7-c097-e8b6d073f9b2_media_.pdf) |
| `ms_chemistry` | `UZBMB_MS_KIMYO_2025_04` | 43 | 180 min | Y-1 1–32 · Y-2 33–35 matching · O-1 36–40 short · O-2 41–43 extended | [Kimyo spetsifikatsiyasi (2025-04-28)](https://api-portal.gov.uz/uploads/165/2025/04/28/f4bf0451-d5d2-48e4-6b81-cc17f4f7a3f5_media_.pdf) |
| `ms_biology` | `UZBMB_MS_BIOLOGIYA_2025_04` | 43 | 180 min (100 + 80) | Same blocks as chemistry | [Biologiya spetsifikatsiyasi (2025-04-28)](https://api-portal.gov.uz/uploads/165/2025/04/28/74cc6d5e-d4e4-2af1-14f1-c0d5e8901485_media_.pdf) |
| `ms_law` | `UZBMB_MS_HUQUQ_2026_11` | 45 | 90 min | Y-1 1–32 · Y-2 33–35 situational closed · O 36–45 short answer | [Huquqshunoslik tafsiloti (2026-11-17)](https://api-portal.gov.uz/uploads/165/2026/11/17/3b10f62b-456a-3cd1-17c6-1b535340a062_media_.pdf) |
| `ms_english` | `UZBMB_MULTILEVEL_EN_2026_V2` | — | per skill | Four-skill Multilevel blueprint in `apps/tests/blueprints.py` | [UZBMB format](https://uzbmb.uz/page/test_sinovlari_formati) |

Index of all specifications: [gov.uz/oz/uzbmb/sections/view/49468](https://gov.uz/oz/uzbmb/sections/view/49468) (last updated 2026-11-17).

Uzbek content areas from the specification table: spelling 2, vocabulary 2, stylistics 2, grammar 6, punctuation 1, literary theory and history 5, reading literacy 15, matching within topics 3, linguistic and literary analysis 9, written literacy 1. The table totals 46 while the task-type table lists 45 tasks; GRANDEC follows the 45-task layout and records the discrepancy in the profile notes.

### Official levels

UZBMB computes results with the Rasch model and assigns levels on the scaled score: A+ above 70, A 65–69.9, B+ 60–64.9, B 55–59.9, C+ 50–54.9, C 46–49.9 ([UZBMB announcement](https://uzbmb.uz/post/view/milliy-sertifikat-imtihonlarida-test-natijalari-xalqaro-metodika-rash-modeli-asosida-hisoblanadi)).

GRANDEC cannot reproduce the official Rasch calibration. The existing `apps/tests/bmb_grading.py` percentage bands (86/75/68/60/53/46 %) remain unchanged so historical results and bot messages stay stable, and the module now documents them as practice estimates. The official points per task were not stated in the extracted specification text and are not invented.

## Attestation (practice approximation)

| Profile | Version | Tasks | Time | Scoring |
|---|---|---:|---:|---|
| `attestation_general` | `GRANDEC_ATTESTATION_PRACTICE_2026_V1` | 50 (35 subject + 5 professional standards + 10 pedagogical skill) | 90 min, 120 for mathematics, informatics, chemistry, biology and physics | 2 points per task: stage 1 = 80, stage 2 = 20, total 100 |

Source: [Ta'lim nazorati Telegram channel](https://t.me/s/uztdi?before=9084), a secondary source describing the 2024–2025 cycles. No primary 2026 specification was found, so the profile is labelled `practice_approximation`. The owner should confirm the current cycle on the official pedagog platform. National Certificate and Attestation profiles are independent objects.

## Smart Builder templates

`frontend/src/lib/studioBuilder.ts` now follows these layouts. The previous single `ms45` template (32 + 3 + 10 for every subject) did not match the chemistry, biology or Uzbek specifications.

| Template | Layout |
|---|---|
| `ms_uzbek44` | 32 choice + 3 matching + 9 short. Task 45 (written literacy) is assigned through Essay Studio because the Builder has no written block. |
| `ms43` (chemistry, biology) | 32 choice + 3 matching + 5 short + 3 extended (teacher-checked) |
| `ms_law45` | 32 choice + 3 situational + 10 short |
| `att50` (all subjects) | 35 + 5 + 10 choice |

## Printable formats

Exam papers, answer sheets and teacher keys (`apps/tests/print_service.py`) follow each test's own numbering and carry a content-derived version code. They are GRANDEC practice layouts: they do not reproduce official UZBMB booklets or scanner sheets, and OMR reading uses GRANDEC's own review-and-confirm flow.

## Known gaps

- The Builder now authors `written` questions; the Uzbek O-2 task is graded through Essay Studio with the GRANDEC 24-point practice rubric, not an official one.
- The science result breakdown in `apps/results/serializers.py` still labels the open block "36–45" from the legacy 45-task practice format.
- Official per-task points and essay criteria for the Uzbek written task were not readable from the specification extract.
