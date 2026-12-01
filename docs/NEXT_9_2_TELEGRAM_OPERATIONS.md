# GRANDEC NEXT 9.2 — Telegram operations

## Modes

| `.env.prod` | Who receives updates | Deployment step result |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` empty | nobody (integration off) | `skipped_disabled` |
| `TELEGRAM_WEBHOOK_MODE=False` (default) | the `bot` service (`python manage.py run_bot`, long polling; already requests `chat_member` and `my_chat_member`) | `skipped_polling` — a webhook would stop polling, so none is set |
| `TELEGRAM_WEBHOOK_MODE=True` + `TELEGRAM_WEBHOOK_SECRET` | Django at `/api/notifications/telegram/webhook/` | `configured` or `already_correct` |

## Automatic configuration during deployment

`deploy/remote-deploy.sh` runs, after the web container is healthy and `migrate --check` passed:

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web timeout 120 python manage.py ensure_telegram_webhook --domain "$DEPLOY_DOMAIN"
```

`ensure_telegram_webhook` reads `getWebhookInfo`; if the URL and update types are right it changes nothing (`already_correct`). Otherwise it calls `setWebhook` with the existing update types plus `message`, `callback_query`, `inline_query`, `my_chat_member`, `chat_member`, the secret token and `drop_pending_updates=false`, then verifies with `getWebhookInfo`. Each request has a 10 s timeout; timeouts, 429 and 5xx are retried three times with backoff. Output is one line, `TELEGRAM_WEBHOOK_STATUS=<status> allowed_updates=… pending_updates=…`; the token and secret are never printed.

The Deploy workflow shows the status in the release summary and runs a separate **Telegram integration** step: `configured`, `already_correct`, `skipped_disabled` and `skipped_polling` pass; anything else fails that step while the application release stays live (no rollback, no database change). The step tolerates rollback images that predate this feature.

## Manual recovery (no rebuild)

On the VPS, in `/opt/lms`:

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web python manage.py ensure_telegram_webhook --domain grandec.uz
```

Exit code 0 = configured, already correct or intentionally skipped; 3 = failed (the line says why).

## Classroom connection check

Teachers open a classroom → Telegram tab → **Check connection**. The server calls `getMe`, `getChat` and `getChatMember` and reports: not linked, Telegram unavailable, invalid link, bot not added, bot removed, not an administrator, or connected, plus membership-sync status and the last successful check. Only administrator status is needed; no optional rights. The bot never changes its own status. Membership updates only arrive while the bot is an administrator; Telegram cannot list past members.

## Language

Menus, notification cards and the converted interactive replies follow the account language (`User.language`), then Telegram's language. 248 interactive reply sites in `apps/notifications/bot/` still contain Uzbek-only text; `tests/test_bot_i18n.py` prevents that number from growing.
