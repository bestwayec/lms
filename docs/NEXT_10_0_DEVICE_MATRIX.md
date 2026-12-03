# NEXT 10.0 device matrix

| Environment | Evidence | Remaining validation |
| --- | --- | --- |
| Linux desktop | Chromium against real Django and synthetic data. Before/after capture at 1366 CSS pixels in light mode. | Additional browsers and native Telegram Desktop. |
| Mobile and tablet layout | Chromium viewport emulation. Captures use 390 CSS pixels in dark mode. Existing regression journeys cover smaller mobile and tablet widths. | Physical Android, iOS and tablet browser testing. |
| Windows and macOS | Desktop responsive evidence from Linux-hosted Chromium. | Physical hardware, browser combinations and media capture/playback verification. |
| Telegram | Browser Mini App and bridge regressions, plus three local TLS checks with the official Telegram Web App SDK and synthetic parent origins. | Live Telegram Web account, Telegram Desktop and native Mini App clients. |
| Assessment families and subjects | Local HTTP and browser regressions exercise existing authoring, assignment, answer saving and grading flows. | Full IELTS, Multilevel, National Certificate and Attestation acceptance for each applicable subject and device. |
