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

Timer-expiry contention, production-style CPU and queue telemetry, concurrent PCM scoring, hosted AI cost, teacher traffic and real Telegram delivery still need separate measurements. The converter capacity limits remain unchanged. [Converter benchmark](RASH_2_0_CONVERTER_BENCHMARK.md)
