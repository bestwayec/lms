# GRANDEC NEXT 9.3 review handoff

Review branch `fix/grandec-next-9-3-ai-converter` in [draft PR #157](https://github.com/bestwayec/lms/pull/157). Production remains on v5.3.0.

- [Implementation progress](NEXT_9_3_PROGRESS.md)
- [Production observations and root causes](NEXT_9_3_ROOT_CAUSE_REPORT.md)
- [Acceptance and limitations](NEXT_9_3_FEATURE_MATRIX.md)
- [Test results](NEXT_9_3_TEST_RESULTS.md)
- [Before/after evidence](NEXT_9_3_VISUAL_QA.md)

For owner verification, inspect the bot menu configuration through BotFather and make sure it opens `https://grandec.uz/tma/`. Test from Telegram Web K and A, Windows Telegram Desktop, iOS and Android on a permitted staging URL. Capture a browser network trace with Telegram launch data and cookies excluded if the reported reset persists.

To operate scan recognition on staging, configure the vision provider and try a representative photo and a mixed PDF. Confirm the source's numbering, formulas and explicit keys in the draft. The local scan tests exercised Poppler and the converter while using a fixture transcript at the OCR boundary.

If Arena fallback needs to be disabled, apply `ARENA_BOT_ENABLED=False` to the bot and web services on a separately authorized release. Keep the bot identity and historical rooms. The hotfix requires no data migration.
