# GRANDEC NEXT 9.0 performance report

PR #153's mobile laboratory medians were 3,692 ms for the student dashboard and 3,292 ms for the Mini App. The prior measurements used 412 × 823, 4× CPU slowdown, about 1.6 Mbps bandwidth and 150 ms latency, with gzip, disabled cache and three runs. [Prior measurements](GRANDEC_UNIFIED_UX_REPORT.md)

The Mini App catalogue query budget and immediate membership-cache invalidation pass the existing regression tests. The teacher overview reuses prefetched membership rows. The revision vault prefetches answer choices. These checks describe backend query behavior. They do not establish field Core Web Vitals or an improved LCP.

A comparable local main-versus-feature measurement is tracked in the implementation ledger. The under-2.5-second dashboard and Mini App target remains an acceptance requirement.

## Opus continuation measurement

LCP was **not** re-measured in this continuation; the under-2.5-second target remains open and no improvement is claimed.

Measured instead: production bundles built with the same Node 22 toolchain and dependencies for `origin/main` (`f7da250`) and this branch.

| Build | JS/CSS files | Total | Total gzip | Assets referenced by `index.html` (gzip) |
|---|---|---|---|---|
| main `f7da250` | 134 | 3,163 KiB | 898 KiB | 272.8 KiB |
| branch | 137 | 3,231 KiB | 919 KiB | 277.4 KiB |

The initial payload grew by 4.6 KiB gzip (+1.7%), mostly new UZ/RU/EN translation strings in the main bundle. New dialogs are part of already lazy-loaded panel routes. Backend changes add no per-request queries to student pages; the management review and anonymization preview run a bounded set of count queries per request.

## LCP measurement (second continuation)

Same profile as PR #153: 412×823 mobile, 4× CPU slowdown, ~1.6 Mbps down / 150 ms latency, cache disabled, gzip, median of three runs. Both builds were served by the same local static server against the same local Django and synthetic data (onboarding-completed student). Telegram and Google hosts are blocked in this sandbox, so their requests fail immediately in both runs.

| Route | main `f7da250` | branch before optimisation | branch after `92dcda1` |
|---|---|---|---|
| `/dashboard` LCP | 3,756 ms (3,668–3,780) | 3,644 ms* | **3,436 ms** (3,400–3,544) |
| `/tma` LCP | 3,148 ms (2,912–3,300) | 3,256 ms* | **2,876 ms** (2,796–2,916) |
| `/dashboard` requests | 32 | 35* | 31 |

\*Measured before the disposable database was migrated, when the dashboard API failed in both builds; shown for completeness only.

Changes: the entry route's lazy chunk now downloads in parallel with `/api/auth/me` instead of after it, and the duplicated `/gamification/streak` request is shared. The dashboard CLS (0.032 in both builds) is unchanged. Both routes remain above 2.5 s. Next candidates: the synchronous `telegram-web-app.js` and Google Fonts stylesheet in `index.html` (render-blocking on every page; not measurable here), and the 72 KB gzip `api` chunk that bundles the Uzbek dictionary.
