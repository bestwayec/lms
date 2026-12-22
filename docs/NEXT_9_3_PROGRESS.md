# GRANDEC NEXT 9.3 progress

Baseline: production v5.3.0, source commit `7bb54c0`. Branch: `fix/grandec-next-9-3-ai-converter`. Review: [draft PR #157](https://github.com/bestwayec/lms/pull/157).

1. Read the production documents, JavaScript asset and auth endpoint headers. Trace bot entry URLs, Nginx location matching, Django middleware and frontend boot.
2. Scope framing to the two Mini App document URLs. Normalize bot entry links, restore the local session, enforce signed launch freshness and one-time issuance, and support old fragment links.
3. Add dependency reporting and account resolution. Verify Arena history with synthetic records. Protect the service identity and provide an operator-controlled fallback toggle.
4. Rebuild teacher and user management layouts. Test the review, archive and mobile action paths.
5. Use the Smart Builder pipeline for real PDF, DOCX and OCR-derived questions. Review and publish in Smart Builder.
6. Run the tests and capture comparisons. See [test results](NEXT_9_3_TEST_RESULTS.md) and [visual QA](NEXT_9_3_VISUAL_QA.md).

Native Telegram clients, the owner's BotFather menu and Cloudflare account settings require owner access. See the [root cause report](NEXT_9_3_ROOT_CAUSE_REPORT.md) for what the HTTP and iframe checks establish.
