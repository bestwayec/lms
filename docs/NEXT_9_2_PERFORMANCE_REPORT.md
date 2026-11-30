# GRANDEC NEXT 9.2 performance

The pilot changes the landing route. Student Dashboard and Telegram Mini App remain comparison controls pending design approval. The earlier reported LCP baselines were 3.436 s for Dashboard and 2.876 s for Mini App. They came from a previous run and are recorded as historical context.

The hero uses responsive WebP files of approximately 18, 40 and 60 KiB. The two product previews total approximately 27 KiB and load lazily. Images reserve their layout space. The editorial font is a system serif. The pilot adds no JavaScript library, remote font, new API requests or application route.

## Before and after

The comparison used production bundles from `ccfc82c` and the landing pilot on the same disposable Django backend. Each value is the median of three uncached Chromium navigations at 412 × 823 with gzip, 4× CPU slowdown, approximately 1.6 Mbps downstream, and 150 ms latency. The Dashboard control used the same onboarded synthetic student in both builds. The Mini App ran in Chromium with the external Telegram SDK request aborted under both conditions.

| Route | Baseline LCP | Pilot LCP | Requests, baseline → pilot | Transfer, baseline → pilot |
|---|---:|---:|---:|---:|
| Landing | 2.980 s | 2.972 s | 27 → 30 | 319 → 365 KiB |
| Dashboard | 4.628 s | 4.380 s | 35 → 35 | 455 → 455 KiB |
| Mini App | 3.892 s | 4.296 s | 26 → 26 | 317 → 318 KiB |

The landing added 46 KiB in the sampled viewport. Its median moved by 8 ms within overlapping run ranges, so this run cannot establish a speed improvement. The pilot missed the 2.5 s lab target. Control variation and a separate run under heavier cloud load show why production field LCP and native Telegram performance still need measurement.
