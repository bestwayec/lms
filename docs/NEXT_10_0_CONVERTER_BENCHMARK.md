# NEXT 10.0 converter benchmark

Baseline is main `3318352` (v5.4.0). The candidate is this branch. Both use the same synthetic files and local Poppler/Tesseract. Run from the repository root with the project's Python environment. Run the same script from a detached baseline checkout for comparison.

```sh
DJANGO_SETTINGS_MODULE=config.settings.test CONVERTER_OCR_PROVIDER=tesseract   python -m tests.benchmark_converter_10 --output benchmark.json
```

The corpus generator is in [benchmark_converter_10.py](../tests/benchmark_converter_10.py). For each document, precision is matched question numbers divided by emitted rows, and recall is matched question numbers divided by expected rows. Key outcomes compare extracted answers to fixture keys, including a deliberately missing key that should stay blank. These are number and answer comparisons. Repeated labels, meaning, diagram recognition and typographic fidelity still require review. Literal checks cover selected Uzbek phrases, symbols and two formulas.

| Fixture | Expected | Baseline number/key matches | Candidate number/key matches | Wall ms, baseline / candidate |
| --- | ---: | ---: | ---: | ---: |
| digital-10.pdf | 10 | 10 / 10 | 10 / 10 | 85 / 210 |
| digital-40.pdf | 40 | 40 / 40 | 40 / 40 | 104 / 238 |
| digital-100.pdf | 100 | 100 / 100 | 100 / 100 | 53 / 106 |
| digital-240.pdf | 240 | 240 / 240 | 240 / 240 | 130 / 239 |
| uzbek-latin.docx | 20 | 20 / 20 | 20 / 20 | 3 / 4 |
| uzbek-latin.xlsx | 20 | 0 / 0 | 20 / 20 | 0 / 9 |
| uzbek-latin.csv | 20 | 0 / 0 | 20 / 20 | 0 / 2 |
| uzbek-cyrillic.txt | 1 | 0 / 0 | 1 / 1 | 0 / 0 |
| formulas.txt | 1 | 0 / 0 | 1 / 1 | 0 / 0 |
| missing-key.docx | 1 | 1 / 1 | 1 / 1 | 1 / 0 |
| separate-key.txt | 1 | 0 / 0 | 1 / 1 | 0 / 1 |
| printed-scan.png | 2 | 2 / 2 | 2 / 2 | 409 / 1511 |
| printed-scan.pdf | 2 | 2 / 2 | 2 / 2 | 895 / 755 |
| low-quality-scan.jpg | 2 | 2 / 2 | 2 / 2 | 364 / 1143 |
| biology-diagram.pdf | 1 | 1 / 1 | 1 / 1 | 532 / 604 |
| mixed-digital-scan.pdf | 2 | 2 / 2 | 2 / 2 | 444 / 1133 |

The baseline matched 420/463 question numbers (90.7% recall), and the candidate matched 463/463 (100.0%). Number precision among returned items was 100.0% in the baseline and 100.0% in the candidate. Key outcomes matched 420/463 and 463/463, respectively. Checked literals went from 2/7 to 7/7. The improvement came from broader supported inputs and the separate key path. The common subset produced the same outputs. These results do not establish a twofold accuracy improvement.

Peak parent-process RSS was 163,372 KiB and 163,676 KiB. RSS excludes OCR child processes and background-worker limits. Timing is wall time from a local single execution for each checkout, with varying host load. Scan and diagram rows measure text and keys only. Formula checks use selectable TXT. No teacher corrections were timed. No hosted provider was called, so external-provider cost was zero in this corpus.

The validated stress sample is 240 synthetic questions over 48 text-PDF pages. Existing enforced ceilings remain 60 PDF pages per file, 8 OCR pages per file, 300 questions per job and 15 MiB total. A converter job may have up to six question sources plus an optional separate key of 2 MiB or less within the total limit.

Hosted vision uses the existing configurable OCR adapter. Auto falls back to local Tesseract if hosted vision is unavailable or fails. Converter requests cap the hosted socket timeout at 35 seconds and the response at 2 MiB. Three consecutive hosted failures trigger a two-minute cooldown. An explicit Vision selection reports hosted availability during the cooldown. The separate text-grading model settings are outside this path.

The OpenRouter public catalogue on 2 December 2026 listed `google/gemini-2.5-flash-lite` with image input and listed token prices of USD 0.10 per million input and USD 0.40 per million output. It listed `openai/gpt-4.1-mini` with image input at USD 0.40 and USD 1.60 respectively. These are catalogue token rates. Image metering, chosen provider, input size and account access determine actual cost. The legacy Gemini 1.5 example was absent from the public list. Gemini and Groq publish separate model catalogues. Direct Gemini and Groq account-level model access and pricing were outside the local benchmark. [OpenRouter public model catalogue](https://openrouter.ai/api/v1/models) · [OpenRouter multimodal inputs](https://openrouter.ai/docs/features/multimodal/images) · [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) · [Groq supported models](https://console.groq.com/docs/models)
