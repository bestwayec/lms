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

## Opus continuation — paired re-measurement (2026-12-01)

Both builds were produced in the same session and served the same way: the v5.2.0 production baseline (`ccfc82c`, built in a separate worktree) and the branch head, each with `vite preview` (no compression), proxied to the same local Django and the same synthetic onboarded student. Chromium 1243, 412 × 823, 4× CPU slowdown, 150 ms latency, ~1.6 Mbps down, cache disabled, Google Fonts and the Telegram SDK blocked. Median of three uncached navigations per route; the script is `measure.cjs` (kept in the session scratchpad, not committed).

| Route | LCP v5.2.0 → head | FCP v5.2.0 → head | Requests | Transfer |
|---|---:|---:|---:|---:|
| Landing | 2.548 → **2.336 s** | 2.548 → 2.236 s | 24 → 20 | 321 → 271 KiB |
| Dashboard | 3.620 → **2.576 s** | 2.728 → 2.576 s | 35 → 37 | 464 → 467 KiB |
| Mini App (`/tma` in Chromium) | 2.644 → **2.296 s** | 2.376 → 2.012 s | 20 → 13 | 318 → 252 KiB |

Landing and the browser Mini App meet the 2.5 s lab target under these conditions; the dashboard improved by about one second but remains 76 ms above it. These numbers are not comparable with the earlier tables, which used gzip and another session. Native Telegram and production field data remain unmeasured.

## Final round — dashboard (2026-12-01)

Same conditions as above (`vite preview`, local Django, synthetic onboarded student, 412 × 823, 4× CPU, 150 ms, ~1.6 Mbps), now **median of five** uncached runs, builds of the commit before and after the change served side by side.

| Dashboard | Before (`9716823`) | After (`735efa5`) |
|---|---:|---:|
| LCP (lab) | 2.548 s | 2.668 s |
| FCP | 2.528 s | 2.288 s |
| `/api/v1/dashboard/` response finished | 3.716 s | 2.877 s |
| `/api/auth/me/` finished | 2.526 s | 2.226 s |
| Requests / transfer | 37 / 467 KiB | 31 / 334 KiB |

Cause found: the session restore (`/api/auth/me/`) only started after ~25 chunks, and students downloaded the teacher dashboard and the charts vendor. The fix starts the restore from the entry chunk (consumed once, same token only) and lazy-loads `TeacherDashboard`. The **lab LCP number got worse while the page got faster**: before, the LCP element was the route placeholder "Yuklanmoqda…", painted before any dashboard content; after, LCP lands on real content. The 2.5 s target is therefore **not met** by an honest LCP reading. Remaining bottleneck: the dashboard API waits for the session restore and then issues five parallel calls; prefetching `/api/v1/dashboard/` alongside the session restore is the next step. Landing (2.284 s) and Mini App (2.304 s) remain below 2.5 s in the same run.
