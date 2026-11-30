# GRANDEC NEXT 9.0 performance report

PR #153's mobile laboratory medians were 3,692 ms for the student dashboard and 3,292 ms for the Mini App. The prior measurements used 412 × 823, 4× CPU slowdown, about 1.6 Mbps bandwidth and 150 ms latency, with gzip, disabled cache and three runs. [Prior measurements](GRANDEC_UNIFIED_UX_REPORT.md)

The Mini App catalogue query budget and immediate membership-cache invalidation pass the existing regression tests. The teacher overview reuses prefetched membership rows. The revision vault prefetches answer choices. These checks describe backend query behavior. They do not establish field Core Web Vitals or an improved LCP.

A comparable local main-versus-feature measurement is tracked in the implementation ledger. The under-2.5-second dashboard and Mini App target remains an acceptance requirement.
