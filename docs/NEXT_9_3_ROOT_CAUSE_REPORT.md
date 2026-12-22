# GRANDEC NEXT 9.3 root cause report

## Telegram Mini App

Read-only production observations on 1 December 2026 (Tashkent):

| Resource | Observed response |
| --- | --- |
| HTTPS `/tma/`, `/tma`, `/tma/?tab=classroom` | HTTP/2 200 HTML, Cloudflare response marker, zero redirects for the canonical HTTPS entry. The observed HTML lacked CSP and X-Frame-Options. |
| HTTP `/tma/` | 301 to the same HTTPS path. |
| `/assets/index-B0TdtAs7.js` | HTTP/2 200 JavaScript. |
| `/tma/api/auth/`, `/api/auth/telegram/webapp/` (GET) | HTTP/2 405 JSON. Both layers emitted DENY. The edge CSP omitted the Telegram SDK origin and allowed broad Telegram frame ancestors. |
| `/api/auth/session/status/` | HTTP/2 200 JSON for the anonymous request. |
| `/dashboard`, `/login` | HTTP/2 200 SPA shell for direct navigation. |

TLS negotiated successfully through the managed Cloud proxy. The certificate seen by this environment was issued by that proxy. These requests did not reproduce the reported reset or identify the Windows network, Telegram client, bot menu, or Cloudflare rule responsible for it.

The main Nginx SPA location defined its own cache headers and therefore missed the server's inherited security headers. Some bot WebApp buttons also opened general website URLs and several legacy fragments were ignored by the Mini App. Authentication code and comments expected one-time signed launch issuance, while the shared backend accepted repeated signed submissions. Two frontend code paths could initiate auth and a global deep-link handler could navigate away from the Mini App.

The candidate returns dedicated frame and script policy for the exact Mini App document URLs. Telegram Web K and A share `https://web.telegram.org`. The SDK comes from `https://telegram.org`. Nginx and Django apply the scoped policy on the document paths. The same origin APIs and normal CSRF rules remain in use. The signed-auth endpoint runs HMAC and timestamp validation, with atomic replay protection in the configured shared cache. The production cache is Redis. Official behavior is described in [Telegram Mini Apps](https://core.telegram.org/bots/webapps#initializing-mini-apps).

## Arena Bot and account deletion

The group/test/assignment/student summary reports educational ownership and memberships. Arena uses `ArenaRoom.player1` and `player2` as cascade relations, `bot_user` and `winner` as nullable relations, and `ArenaPlayer.player` as a cascade relation. Deleting the identity could also remove rooms, opponent records, and answer logs. This explains the zero headline counts and blocked deletion observed by the owner. The actual production dependency counts were unavailable. The local fixture reproduced the reported condition.

The account review reports model-level counts and dispositions. Disposable identity metadata may be removed with an otherwise eligible account. Ownership needs reassignment. Finance, historical records and audit identities are retained under their existing policies. Anonymization removes personal information while preserving history. Anonymized rows move to their own status filter and cannot be restored.

The Arena identity is protected even when inactive. An operator can configure `ARENA_BOT_ENABLED=False` to stop new bot matches without affecting human matchmaking or historical matches. A replacement requires a dedicated service email via `ARENA_BOT_EMAIL` and manual configuration review. Retain the old `is_bot` record for history. Avoid using an existing person's email or changing historical rows. No production settings or data were changed.

## Management and converter

- Teacher branches had selectable controls with intrinsic widths inside unconstrained flex items. Teacher actions competed for space with counts and statuses. The candidate gives each field a constrained grid cell and moves detailed actions and group links into dedicated controls.
- User filters were seven equally weighted controls that could wrap only the registration date. The redesigned search has a wider column, labeled filters, and a mobile disclosure. Account actions use a keyboard-operable dialog on small screens.
- The legacy converter tried the obsolete extraction chain, truncated PDFs early, displayed timed progress, and showed a fictitious classroom. The new uploader reports real request state and provider readiness, uses the shared parser, validates before publish, and leaves the classroom decision to Smart Builder. The standalone Converter 3.0 brief referenced by the hotfix attachment was unavailable. Scope was derived from the attachment and existing repo behavior.
