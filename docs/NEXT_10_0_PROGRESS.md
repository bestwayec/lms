# GRANDEC NEXT 10.0 progress

The implementation starts from main commit `3318352` (v5.4.0), which includes NEXT 9.3. Work is on `feat/grandec-next-10-0-full-control`. [Draft PR #158](https://github.com/bestwayec/lms/pull/158)

1. Added dependency-aware permanent removal of selected terminal assessment records and protected related learning and billing state.
2. Added global search and record audit history inside the Resource Center. Added versioned conversion jobs with multiple inputs, separate keys, review and Smart Builder handoff.
3. Fixed IELTS and Multilevel passage highlighting, added regression coverage, and recorded validation evidence and remaining release gaps.
4. Verified the converter with a live local Redis and Celery worker. Fixed the Nginx upload proxy and exercised authenticated conversion through local TLS.

See [feature coverage](NEXT_10_0_FEATURE_MATRIX.md), [test evidence](NEXT_10_0_TEST_RESULTS.md), and [release status](NEXT_10_0_FINAL_REPORT.md).
