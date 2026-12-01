# GRANDEC NEXT 9.2 performance

The approved design uses existing product screenshots in the landing hero. Mobile WebP variants weigh approximately 5 and 7 KiB. Both preview frames reserve layout space and are also reused lower on the landing page. The interface uses a system sans stack with Georgia for public headings. The login page no longer initializes the particle effect.

The authenticated layout and optional sign-in dialog now load when needed. The dashboard preloads its layout alongside its route chunk. Regular web visits skip the Telegram SDK. Telegram launches still load it through a shared initialization promise.

## Before and after

The comparison used production bundles from `ccfc82c` and the approved continuation on the same disposable Django backend. Each value is the median of three uncached Chromium navigations at 412 × 823 with gzip, 4× CPU slowdown, about 1.6 Mbps downstream, and 150 ms latency. The Dashboard used the same onboarded synthetic student in both builds. The Mini App ran in Chromium. External fonts were blocked and the baseline Telegram SDK request was aborted under a fixed delay to keep external networks out of the comparison.

| Route | LCP before → after | FCP before → after | Requests before → after | Transfer before → after |
|---|---:|---:|---:|---:|
| Landing | 4.416 → 3.540 s | 4.416 → 3.432 s | 24 → 21 | 317 → 265 KiB |
| Dashboard | 5.840 → 5.204 s | 4.672 → 3.576 s | 35 → 34 | 455 → 448 KiB |
| Mini App | 4.352 → 3.212 s | 3.160 → 2.988 s | 26 → 16 | 318 → 248 KiB |

The landing transferred 52 KiB less and the browser Mini App transferred 70 KiB less in this run. LCP readings varied with cloud load. All three medians remain above the 2.5 s lab target. Production field data and native Telegram measurements remain open.

Earlier measurements from other lab sessions recorded 3.436 s for Dashboard and 2.876 s for Mini App. The initial 9.2 landing pilot measured 2.972 s against 2.980 s in its own paired run. Use the table above for the comparisons with consistent conditions in this continuation.

## Opus continuation

No new paired measurement was taken. The new pages (`PanelResources`, `UzbekCenter`) are lazy routes and add no code to the landing, dashboard or Mini App entry chunks; the production build succeeded without new shared dependencies. The 2.5 s LCP target remains open and should be re-measured with the paired method above.
