#!/usr/bin/env bash
# Interprets the Telegram webhook status reported by the remote deployment.
# The application is already deployed and healthy when this runs; a failure
# here marks the workflow failed without touching the release or the database.
set -euo pipefail
status="${1:-unknown}"
case "$status" in
  configured)        echo "Telegram webhook configured." ;;
  already_correct)   echo "Telegram webhook already correct." ;;
  skipped_disabled)  echo "Telegram webhook skipped: Telegram integration is disabled (no bot token)." ;;
  skipped_polling)   echo "Telegram webhook skipped: polling mode is active (bot service receives updates directly)." ;;
  *)
    echo "::error title=Telegram webhook configuration failed::status '${status}'. The application release is live and healthy. Recover with the command in docs/NEXT_9_2_TELEGRAM_OPERATIONS.md (no rebuild needed)."
    exit 1 ;;
esac
