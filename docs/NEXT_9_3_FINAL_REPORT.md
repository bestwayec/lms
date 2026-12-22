# GRANDEC NEXT 9.3 review handoff

Review branch `fix/grandec-next-9-3-ai-converter` in [draft PR #157](https://github.com/bestwayec/lms/pull/157). Production remains on v5.3.0.

- [Implementation progress](NEXT_9_3_PROGRESS.md)
- [Production observations and root causes](NEXT_9_3_ROOT_CAUSE_REPORT.md)
- [Acceptance and limitations](NEXT_9_3_FEATURE_MATRIX.md)
- [Test results](NEXT_9_3_TEST_RESULTS.md)
- [Before/after evidence](NEXT_9_3_VISUAL_QA.md)

For owner verification, inspect the bot menu configuration through BotFather and make sure it opens `https://grandec.uz/tma/`. Test from Telegram Web K and A, Windows Telegram Desktop, iOS and Android on a permitted staging URL. Capture a browser network trace with Telegram launch data and cookies excluded if the reported reset persists.

The production image includes Poppler and Tesseract with Uzbek Latin, Uzbek Cyrillic, Russian and English data. Local tests verified printed PNG and scanned PDF conversion. A configured multimodal provider is useful for handwriting and complex layout. Test the optional provider on staging with a representative photo and mixed PDF, then check numbering, formulas and answer keys in the draft.

If Arena fallback needs to be disabled, apply `ARENA_BOT_ENABLED=False` to the bot and web services on a separately authorized release. Keep the bot identity and historical rooms. The hotfix requires no data migration.
