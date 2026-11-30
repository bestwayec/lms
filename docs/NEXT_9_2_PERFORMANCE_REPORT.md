# GRANDEC NEXT 9.2 performance

The pilot changes the landing route. Student Dashboard and Telegram Mini App remain comparison controls pending design approval. The earlier reported LCP baselines were 3.436 s for Dashboard and 2.876 s for Mini App. They came from a previous run and are recorded as historical context.

The hero uses responsive WebP files of approximately 18, 40 and 60 KiB. The two product previews total approximately 27 KiB and load lazily. Images reserve their layout space. The editorial font is a system serif. The pilot adds no JavaScript library, remote font, new API requests or application route.

The local comparison uses `ccfc82c` and the pilot production bundles, the same disposable backend, Chromium at 412 × 823, gzip, disabled cache, 4× CPU slowdown, about 1.6 Mbps downstream, and 150 ms latency. Cloud contention and browser instability make the measurements directional. Field LCP and the under-2.5-second product target remain open.
