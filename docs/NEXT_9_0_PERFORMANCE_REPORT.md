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
