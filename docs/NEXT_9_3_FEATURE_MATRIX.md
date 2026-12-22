# GRANDEC NEXT 9.3 feature matrix

| Brief scenario | Implementation and evidence |
| --- | --- |
| 1 Telegram Web embeds the authorized path | Real Nginx HTTPS, Chromium iframe, official Telegram SDK and real Django test using a synthetic parent at the allowed origin. |
| 2 Unauthorized framing | CSP and DENY checks for unrelated origins and staff routes in Chromium. |
| 3 SDK initialization | Official SDK emits readiness in the iframe fixture. Native safe area and keyboard still need a device check. |
| 4 Invalid or replayed initData | HMAC, skew and expiry, numeric identity, and one-time issuance covered by Django and iframe suites. |
| 5 Student and teacher destinations | Classroom, test and subject deep links, old fragments, and authenticated role destinations. Full staff tools open in the browser when framed. |
| 6 Import | Text PDF and DOCX enter Smart Builder directly. PNG and scanned PDF are recognized locally by Tesseract. The optional hosted vision provider awaits credentials. |
| 7 Converted questions reach Smart Builder | The import returns canonical blocks and a report. The converter creates a reviewable draft. |
| 8 Teacher review and publish | Smart Builder's editors, formula symbols for chemistry, validation, classroom assignment and QR sharing. |
| 9 Student attempt | Real-Django browser regression covers the converter draft through classroom assignment and exam taking. |
| 10 Delete unused account | Existing transactional deletion guarded by current password, explicit phrase and reason. Real browser fixture verifies the target is gone. |
| 11 Protected dependency report | Reproduced for an Arena bot with zero education counts and retained rooms and player history. |
| 12 Preserve unrelated records | Tests verify the unrelated student and Arena participant remain. |
| 13 Arena safeguard | System identity protected from deletion, anonymization, edits and admin generic delete. Operator can disable new bot duels. |
| 14 Teacher filters | Labeled grids, scope-aware actions, separate counters and teacher details. Visual and layout coverage. |
| 15 User filters | Always-visible search, compact filters and dialog-backed mobile actions. Visual and layout coverage. |

## Document limits

- Digital PDFs and DOCX up to 15 MiB, PDF up to 60 pages. Smart Builder accepts up to 300 questions and 60 blocks.
- JPEG, PNG and WebP up to 10 MiB, with Pillow image validation.
- Mixed and scanned PDFs rasterize up to eight scan pages per file. Printed scans use the local runtime by default when a hosted provider is unavailable. Set `CONVERTER_OCR_PROVIDER=openrouter_vision` with the existing multimodal model settings and credentials for hosted recognition, or `tesseract` for local processing. Text files do not use that service.
- The browser and API report unreadable input, limits, unavailable recognition and recognition failure. Answer keys absent from the source are left for review.
