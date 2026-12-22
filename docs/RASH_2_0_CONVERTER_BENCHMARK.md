# RASH 2.0 converter benchmark

Identical fixture bytes were generated once and read by the baseline `6995325` and candidate `27197a5`. The 19 synthetic documents combine digital PDFs, scans, Uzbek Latin and Cyrillic, spreadsheets, separate keys, a formula, a diagram, multipart gap fields and a shared passage. Both runs used local Tesseract and Poppler. The added printed-number fixture includes a missing option to test letter preservation.

| Measure | Baseline | Candidate |
| --- | ---: | ---: |
| Expected / emitted rows | 468 / 468 | 468 / 468 |
| Recall and precision by unambiguous printed number | 467 / 468 | 468 / 468 |
| Exact question text after NFC and whitespace normalization | 464 / 468 | 465 / 468 |
| Exact ordered options | 467 / 468 | 468 / 468 |
| Exact supplied key outcomes | 467 / 468 | 468 / 468 |
| Passage association | 2 / 2 | 2 / 2 |
| Multipart fields with retained values | 2 / 2 | 2 / 2 |
| Literal checks including formula symbols | 7 / 7 | 7 / 7 |
| Automatic diagram association | 0 / 1 | 0 / 1 |
| Review corrections by the fixture oracle | 5 | 3 |
| Aggregate per-fixture wall time, one run | 3,251 ms | 1,999 ms |
| Peak Python process RSS | 143,780 KiB | 143,364 KiB |

The same getrusage measurement reported 143,780 and 143,364 KiB for the largest child process. That includes process-start inheritance effects and does not isolate Tesseract steady-state memory. Zero hosted provider calls or charges were incurred. Timings reflect one shared-host run and do not establish a speedup. Correction counts measure differences against the fixtures, and no teacher time was sampled.

The follow-up on the same 468-question corpus retained 468 unambiguous printed numbers, 465 exact stems, 468 exact option lists, 468 exact supplied keys and three review corrections. One pass took 2,398 ms with 143,700 KiB peak RSS. Automatic diagram association remained 0/1.

A separate synthetic capacity run used one local worker with no hosted calls. It recognized all 300 questions and keys across 60 digital pages in 0.143 s, and all eight questions and keys across eight scanned pages in 3.810 s. Python peak RSS was 151,368 KiB. Largest child peak RSS was 150,344 KiB. At that checkpoint the converter explicitly rejected 61 and 200 digital pages, nine and 100 scanned pages, 301 and 1,000 CSV questions, and an upload one byte over 15 MiB. Earlier checkpoint tests verified page retry and recovery; these capacity measurements used one worker.

The latest candidate supports 200 pages for digital PDFs within the existing text, question and upload bounds. Four concurrent isolated processes each extracted all 200 questions and keys on a digital fixture. The runs took 0.450–0.674 s per document and peaked at 101,024 KiB RSS per process. A separate job regression checkpoints all 200 pages, previews the last page and checks rejection above the ceiling. The scanned limit remains eight pages and the question limit remains 300.

The follow-up regression includes a stable two-column digital layout and a question whose choices begin on the next page. Richer layouts, flattened scan diagram isolation, production concurrency and teacher correction time remain open.

The V3 paired diagram trial used identical embedded-diagram and full-page scan fixtures. The embedded PDF moved from zero to two extracted image placements. Its single-question page received the correct suggestion and its two-question page required review. The flattened scan still had zero isolated diagrams. Both runs retained four questions and four supplied keys across the fixtures. Peak Python RSS was 125,268 KiB before and 125,448 KiB after. The embedded PDF took 59.35 ms before and 90.80 ms after. The single scanned PDF took 569.48 ms before and 372.51 ms after. These are individual local runs. The browser verified selecting the image, saving the review and carrying the attachment into Studio.

Local recognition is the verified mode in this run. The online adapters are still configurable. Image inputs and capability depend on the selected provider model. No hosted model enrollment or credentials were exercised. [OpenRouter multimodal documentation](https://openrouter.ai/docs/guides/overview/multimodal/overview) · [Gemini image understanding](https://ai.google.dev/gemini-api/docs/image-understanding) · [Groq vision](https://console.groq.com/docs/vision)

## Phase 2A — Universal Import 3.0 & Intelligent Converter Benchmark

Measured on the identical 19-document, 468-question synthetic corpus (`/tmp/rash_bench/corpus.json`) using local Poppler + Tesseract (`eng`, `rus`, `uzb`, `uzb_cyrl`) with zero hosted provider calls (`hosted_provider_calls = 0`), plus Phase 2A field-level verification checks:

| Measure (468-question shared corpus) | Phase 1 Baseline (`20920312`) | Phase 2A Unified Pipeline |
| --- | ---: | ---: |
| Expected / extracted questions | 468 / 468 | 468 / 468 |
| Unambiguous printed-number match | 468 / 468 (100.0%) | 468 / 468 (100.0%) |
| Exact question text (NFC + whitespace normalized) | 464 / 468 (99.15%) | 464 / 468 (99.15%) |
| Exact ordered options | 468 / 468 (100.0%) | 468 / 468 (100.0%) |
| Exact supplied answer keys | 468 / 468 (100.0%) | 468 / 468 (100.0%) |
| Passage association | 2 / 2 | 2 / 2 |
| Multipart fields preserved | 2 / 2 | 2 / 2 |
| Literal / formula symbol checks | 7 / 7 | 7 / 7 |
| Flattened-scan diagram auto-association (`biology-diagram.pdf`) | 0 / 1 | 0 / 1 |
| Questions flagged for review (`low-quality-scan.jpg`: 2, `multipart-open.txt`: 2) | 4 | 4 |
| Unexpected / duplicate rows | 0 | 0 |
| Aggregate per-fixture wall time (1 local run) | 4,538 ms | 4,753 ms |
| Worker peak RSS | 145,296 KiB | 142,340 KiB |
| Hosted Vision provider calls | 0 | 0 |

### Phase 2A Extended Field-Level Checks (`phase2_checks`)

| Check | Measured Result |
| --- | --- |
| DOCX Office Math (OMML `sSub`/`sSup`/`f`) + `w:vertAlign` formulas (`H₂SO₄`, `Fe³⁺`, `(x²+1)/(2)`) | `3/3` preserved |
| 2-column digital PDF with page footer (`Sahifa 1 / 2`) | `[1, 2, 3, 4]` ordered |
| Cyrillic Russian-order separate answer key (`1-Б, 2-Г`) | `["B", "D"]` |
| Conflicting separate answer key (`1-A`, `1-B`) cleared without guessing | `true` |
| `rash-manifest-1.0` JSON review (MCQ + multipart Q40–44) | `["mcq", "multipart"]` |
| Embedded PDF diagram candidate detection (`source.diagrams`) | `1` detected |
| Keyless exam hallucinated keys | `0` |
| Deterministic `quick` mode latency (20-question exam, 10 runs) | `1.87 ms` p50 / `2.90 ms` p95 (`<100 ms` target) |

**Honest limitations & unavailable live tests:**
- **Live hosted Vision providers (OpenRouter / Gemini / OpenAI / Groq):** NOT exercised against live hosted endpoints in this offline/sandboxed VM (`hosted_provider_calls = 0`). The `OpenRouterVisionProvider` adapter contract — explicit `max_tokens` bound, rejection of `finish_reason == "length"` silent truncation, markdown-fence stripping, anti-key-fabrication prompt, MIME spoofing rejection, and automatic fallback to local Tesseract in `auto` mode — is verified deterministically via mocked HTTP tests in [test_rash_2_0_phase2_import.py](../tests/test_rash_2_0_phase2_import.py).
- **Flattened-scan diagram isolation:** Still `0/1` on `biology-diagram.pdf` (flattened full-page raster scan); embedded PDF vector/bitmap diagram detection is `1/1` via `converter_diagrams.diagram_candidates`.
- **Noisy scan OCR accuracy:** `low-quality-scan.jpg` still produces 2/2 stem edits requiring teacher review, which is why persistent review drafts and mandatory `review_confirmed=True` gates block unreviewed OCR/AI publication.

To reproduce, use [benchmark_rash_2_0_converter.py](../tests/benchmark_rash_2_0_converter.py). Run it with `--generate /tmp/rash-corpus.json` on the candidate, then run the script with the same file and `PYTHONPATH=. DJANGO_SETTINGS_MODULE=config.settings.test` against the two checkouts. When running the candidate script by absolute path against the baseline, put the baseline checkout first on `PYTHONPATH`.
