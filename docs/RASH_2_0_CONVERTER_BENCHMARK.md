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

The existing ceilings remain 60 digital PDF pages, 8 scanned pages, 300 questions and 15 MiB. Production concurrency, mixed multi-column accuracy, actual teacher correction time and diagram extraction have open acceptance work.

Local recognition is the verified mode in this run. The online adapters are still configurable. Image inputs and capability depend on the selected provider model. No hosted model enrollment or credentials were exercised. [OpenRouter multimodal documentation](https://openrouter.ai/docs/guides/overview/multimodal/overview) · [Gemini image understanding](https://ai.google.dev/gemini-api/docs/image-understanding) · [Groq vision](https://console.groq.com/docs/vision)

To reproduce, use [benchmark_rash_2_0_converter.py](../tests/benchmark_rash_2_0_converter.py). Run it with `--generate /tmp/rash-corpus.json` on the candidate, then run the script with the same file and `DJANGO_SETTINGS_MODULE=config.settings.test` against the two checkouts. When running the candidate script by absolute path against the baseline, put the baseline checkout first on `PYTHONPATH`.
