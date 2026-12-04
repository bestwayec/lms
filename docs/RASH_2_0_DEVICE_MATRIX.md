# RASH 2.0 device matrix

| Environment | Status | Evidence |
| --- | --- | --- |
| Linux desktop Chromium | VERIFIED | Chromium with real Django verified PDF-to-student flow, delayed-save submit and subject navigation. |
| Responsive Chromium | VERIFIED for subject surfaces | Widths 320, 360, 390, 767, 768, 769, 820, 1024, 1280, 1366 and 1920 were measured along with light/dark and Uzbek/Russian/English. |
| Telegram browser shell | PARTIAL | Real Django and the browser Mini App exercise subject switching. This validates the browser shell. |
| Mozilla Firefox and WebKit | BLOCKED | Playwright Firefox could not initialize a profile in the cloud runtime. The WebKit binary requires GTK, Graphene and other host libraries absent from the runtime. Full cross-browser runs and autoplay/recording behavior remain open. |
| Windows, macOS, Android, iOS and physical tablets | BLOCKED | Physical device checks require the actual target hardware. |
| Telegram Web K, Web A, Desktop and native Mini App | BLOCKED | Native host and account-level verification remain open. |

A browser viewport reports responsive layout only. Audio behavior requires an actual secure origin, the relevant browser and Telegram host where applicable.
