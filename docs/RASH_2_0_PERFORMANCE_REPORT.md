# RASH 2.0 performance report

The isolated PostgreSQL 16, Redis 7 and Celery workload used a synthetic five-question assessment. Each learner started an attempt, saved five answers and submitted. The database recorded the results and the number of attempts per question. Cohort sizes ranged from 10 to 500, with up to 16 worker threads. This is a local service-layer workload.

The first run hit 142 PostgreSQL deadlocks at the 250- and 500-learner tiers during question-statistics updates. The largest cohort completed 406 of 500 results. The fix serializes shared counter updates in question primary-key order with no-key row locks, and narrows answer saves to the attempt row. Every cohort completed after the fix. All five question counters reached 910, one per completed attempt across the cohorts.

| Learners | Successful operations before / after | Errors before / after | Fixed save p50/p95/p99 (ms) | Fixed submit p50/p95/p99 (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 70 / 70 | 0 / 0 | 196 / 270 / 400 | 1488 / 2106 / 2106 |
| 50 | 350 / 350 | 0 / 0 | 254 / 421 / 525 | 2017 / 6774 / 10168 |
| 100 | 700 / 700 | 0 / 0 | 282 / 524 / 751 | 2512 / 7843 / 10492 |
| 250 | 1702 / 1750 | 48 / 0 | 217 / 383 / 480 | 1490 / 6183 / 8189 |
| 500 | 3406 / 3500 | 94 / 0 | 168 / 340 / 510 | 1243 / 5255 / 6739 |

The repeat completed 6,370 operations for 910 learners and recorded 910 results. At the 500-learner tier, start latency was 596/1,200/1,371 ms at p50/p95/p99. That tier finished in 112.56 seconds. The fixed run's Python process peak RSS was 133,640 KiB. The worker completed a queued Quick conversion through Redis and Celery in 0.81 seconds. The baseline and repeat shared capacity with other tests. These figures do not measure simultaneous 500-client HTTP traffic or production capacity.

The workload is reproducible with [benchmark_rash_2_0_concurrency.py](../tests/benchmark_rash_2_0_concurrency.py). Use a localhost PostgreSQL database named `lms_pg_rash2_load`, a dedicated localhost Redis instance and a Celery worker subscribed to the default queue. Disable eager Celery and notification delivery then apply migrations. Run `python -m tests.benchmark_rash_2_0_concurrency` using those settings.

Timer-expiry contention, production-style CPU and queue telemetry, concurrent PCM scoring, hosted AI cost, teacher traffic and real Telegram delivery still need separate measurements. [Converter benchmark](RASH_2_0_CONVERTER_BENCHMARK.md)

## 24-thread continuation run

The same service-layer cohorts completed 6,370 operations across 910 synthetic learner lifecycles with zero errors and deadlocks. The isolated workload used up to 24 client threads and two Celery processes. Sampling during the larger cohorts observed up to 23 active database sessions, 21 concurrent lock waits, 28 database sessions and 95 queued tasks. The app process used 138.97 user CPU seconds and 16.01 system CPU seconds across 284.02 seconds of wall time. Its peak RSS was 140,012 KiB. The converter completed in 9.66 seconds while the worker was starting.

| Cohort | Save p50/p95/p99 (ms) | Submit including grading p50/p95/p99 (ms) |
| ---: | ---: | ---: |
| 10 | 199 / 398 / 482 | 1,241 / 2,135 / 2,135 |
| 50 | 296 / 647 / 729 | 2,884 / 8,645 / 10,341 |
| 100 | 268 / 509 / 618 | 1,892 / 16,610 / 18,459 |
| 250 | 234 / 480 / 610 | 1,810 / 16,375 / 26,331 |
| 500 | 262 / 467 / 695 | 2,418 / 15,605 / 23,729 |

The 500-learner cohort completed in 160.94 seconds. Other isolated verification ran on the same host. The sample captures database concurrency and service latency. Simultaneous HTTP traffic, separate grading time, and production capacity remain unverified.

## V3 loopback HTTP workload

The five cohorts used the ordinary Django API through Daphne with local PostgreSQL 16, Redis 7 and two Celery worker processes. Authenticated synthetic learners started a five-question Chemistry practice exam, saved each answer, and submitted. This run preceded the per-question award snapshot migration and exercised the same grading service. It completed 6,370 successful requests, returned 910 expected, perfect results, and recorded zero errors or PostgreSQL deadlocks.

| Learners | Peak in-flight HTTP requests | Wall seconds | Start p50/p95/p99 (ms) | Save p50/p95/p99 (ms) | Submit including grading p50/p95/p99 (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 10 | 2.69 | 709 / 731 / 731 | 278 / 308 / 317 | 445 / 591 / 591 |
| 50 | 24 | 13.39 | 1,160 / 1,686 / 1,739 | 641 / 816 / 918 | 1,186 / 3,655 / 3,868 |
| 100 | 24 | 28.18 | 1,179 / 1,445 / 1,693 | 742 / 1,030 / 1,174 | 1,484 / 3,570 / 4,603 |
| 250 | 24 | 70.00 | 1,169 / 1,467 / 1,578 | 775 / 1,021 / 1,164 | 1,482 / 2,069 / 4,024 |
| 500 | 24 | 136.41 | 1,125 / 1,473 / 1,707 | 768 / 969 / 1,079 | 1,445 / 1,976 / 3,209 |

Sampling observed up to 20 active SQL sessions, 19 concurrent lock waits, 27 total database sessions and 20 queued tasks. Daphne peaked at 187,676 KiB RSS and used approximately 255 CPU seconds over its lifetime through sampling. The benchmark client peaked at 105,872 KiB RSS and used 4.60 CPU seconds. Scope is a maximum of 24 in-flight requests on this isolated host. Separate grading latency, sustained production traffic, mixed workload and 500 simultaneously active users were outside this measurement.

To reproduce, apply migrations to a disposable loopback PostgreSQL database with a name beginning `lms_pg_rash3_load`. Run Daphne and the benchmark with the same settings using local Redis and Celery, eager mode disabled, and no outbox delivery. Run `python -m tests.benchmark_rash_2_0_http --port 8854`. [Benchmark driver](../tests/benchmark_rash_2_0_http.py)

A separate run after `tests.0044` measured elapsed time inside `_grade_attempt`, including its queries and lock waits. At 10 learners, grading p50/p95/p99 was 475/705/705 ms. At 50 learners with up to 24 in-flight requests, it was 1,116/6,355/7,352 ms. All 420 HTTP requests succeeded, all 60 grades matched and all 60 objective-award snapshots persisted. The host was also running regression tests. This sample measures grading within the service call at these two tiers.
