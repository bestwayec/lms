#!/usr/bin/env bash
# ============================================================================
# LMS Platform — remote deploy procedure. Runs ON THE VPS.
# Executed as: ssh deploy@VPS 'bash -s' < deploy/remote-deploy.sh
# (see .github/workflows/deploy.yml — native OpenSSH, no third-party action).
# Secrets arrive via /tmp/lms_deploy.env (scp'd 600, sourced, shredded).
# ============================================================================
set -euo pipefail
set +x # never echo secrets, even on error traces
cd /opt/lms

IMS_IMAGE_TAG="${IMS_IMAGE_TAG:-latest}"
REGISTRY="${REGISTRY:-ghcr.io}"
IMAGE_NAME="${IMAGE_NAME:-rozievkomiljon/lms}"

# --- Config install: files above were scp'd DIRECTLY onto their final VPS
# paths (never via mv/install/new-file-rename). Reason: Docker bind mounts
# follow the file's INODE — replacing a mounted file orphans the container's
# view forever (stale nginx.conf = outage until container recreate). scp sink
# and `sed ... > file` / `chmod` all write in place (same inode). NEVER use
# mv/install/cp --remove-destination on bind-mounted paths. ---
# VPS-only files (.env.prod, deploy/secrets/*, logs, volumes) are untouched.
chmod 755 deploy/preflight.sh

# --- Secrets: source once, shred immediately after login ---
if [ -f /tmp/lms_deploy.env ]; then
  set -a
  # shellcheck disable=SC1091
  . /tmp/lms_deploy.env
  set +a
fi
rm -f /tmp/lms_deploy.env
# Target domain: production by default; the staging job passes its own.
DEPLOY_DOMAIN="${DEPLOY_DOMAIN:-grandec.uz}"

# --- OpenRouter key & model synchronization to .env.prod ---
if [ -n "${OPENROUTER_API_KEY:-}" ] && [ -f .env.prod ]; then
  if grep -q "^OPENROUTER_API_KEY=" .env.prod; then
    sed -i "s|^OPENROUTER_API_KEY=.*|OPENROUTER_API_KEY=${OPENROUTER_API_KEY}|" .env.prod
  else
    echo "OPENROUTER_API_KEY=${OPENROUTER_API_KEY}" >> .env.prod
  fi
  if grep -q "^OPENROUTER_AI_MODEL=" .env.prod; then
    sed -i "s|^OPENROUTER_AI_MODEL=.*|OPENROUTER_AI_MODEL=deepseek/deepseek-v4-flash-0731|" .env.prod
  else
    echo "OPENROUTER_AI_MODEL=deepseek/deepseek-v4-flash-0731" >> .env.prod
  fi
fi

# --- Official Payment Card synchronization to .env.prod ---
if [ -f .env.prod ]; then
  if grep -q "^PAYMENT_CARD_NUMBER=" .env.prod; then
    sed -i "s|^PAYMENT_CARD_NUMBER=.*|PAYMENT_CARD_NUMBER=4916 9903 6325 9166|" .env.prod
  else
    echo "PAYMENT_CARD_NUMBER=4916 9903 6325 9166" >> .env.prod
  fi
  if grep -q "^PAYMENT_CARD_HOLDER=" .env.prod; then
    sed -i "s|^PAYMENT_CARD_HOLDER=.*|PAYMENT_CARD_HOLDER=GRAND EDUCATION (KOMILJON RO'ZIYEV)|" .env.prod
  else
    echo "PAYMENT_CARD_HOLDER=GRAND EDUCATION (KOMILJON RO'ZIYEV)" >> .env.prod
  fi
fi

# --- GHCR login: temp DOCKER_CONFIG only (nothing on disk) ---
export DOCKER_CONFIG="$(mktemp -d)"
cleanup() { docker logout "$REGISTRY" >/dev/null 2>&1 || true; rm -rf "$DOCKER_CONFIG"; }
trap cleanup EXIT
echo "$GHCR_READ_TOKEN" | docker login "$REGISTRY" -u "$GHCR_USER" --password-stdin

# --- Config sync: deploy ships versioned config (compose + preflight + nginx
# templates) via scp before ssh; VPS never drifts. Secrets (.env.prod,
# deploy/secrets/*) are NEVER synced — they live on the VPS only. ---
# --- Regenerate the live nginx.conf from template (same substitution as
# init-letsencrypt.sh) so template fixes actually reach the running nginx.
# `sed ... > file` truncates in place (same inode — see warning above). ---
sed -e "s/__DOMAIN__/${DEPLOY_DOMAIN}/g" deploy/nginx/nginx-ssl.conf > deploy/nginx/nginx.conf

PREDEPLOY_DIR="${PREDEPLOY_BACKUP_DIR:-/opt/backups/lms/pre-deploy}"
if ! mkdir -p "$PREDEPLOY_DIR/daily" "$PREDEPLOY_DIR/weekly" 2>/dev/null; then
  deploy_user="$(id -un)"
  deploy_group="$(id -gn)"
  if command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
    sudo -n install -d -m 0750 -o "$deploy_user" -g "$deploy_group" /opt/backups /opt/backups/lms
    sudo -n install -d -m 0700 -o "$deploy_user" -g "$deploy_group" "$PREDEPLOY_DIR" "$PREDEPLOY_DIR/daily" "$PREDEPLOY_DIR/weekly"
  else
    echo "ERROR: Cannot write to pre-deploy backup directory ($PREDEPLOY_DIR)." >&2
    echo "Ask a host administrator to run:" >&2
    echo "  sudo install -d -m 0750 -o ${deploy_user} -g ${deploy_group} /opt/backups" >&2
    echo "  sudo install -d -m 0700 -o ${deploy_user} -g ${deploy_group} /opt/backups/lms ${PREDEPLOY_DIR}" >&2
    exit 1
  fi
fi

./deploy/preflight.sh
# NOTE: every `docker compose` call ends with `< /dev/null`. This script arrives
# via `ssh ... 'bash -s'` (stdin = the script itself) and `up`/`exec` would
# otherwise SLURP the remaining script as their stdin — bash then sees EOF
# and exits 0, silently skipping everything below (heal/reload/tag/checks).
# This exact bug shipped green deploys that skipped half the procedure.
# --- Verified database backup BEFORE the new image starts. The web
# entrypoint runs `migrate` on start, so this is the rollback point for data.
# Fail closed: no verified backup, no deploy. ---
echo ">>> pre-deploy backup"
bash deploy/scripts/backup_db.sh "$PREDEPLOY_DIR" < /dev/null
echo ">>> pre-deploy backup OK: $(ls -1t "$PREDEPLOY_DIR"/daily/*.sql.gz 2>/dev/null | head -1)"
# Migrations about to run (read-only listing with the NEW image).
docker compose --env-file .env.prod -f docker-compose.prod.yml pull web celery-worker celery-beat bot < /dev/null
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm --no-deps -e SKIP_DB_STARTUP=1 web python manage.py showmigrations --plan < /dev/null | grep -F "[ ]" || echo ">>> no pending migrations"
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d < /dev/null
# The bot has no source bind-mount in production. Recreate it explicitly after
# pulling so a previously running container cannot keep the old handler code
# (or an old process) alive when the image tag is reused.
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --no-deps --force-recreate bot < /dev/null

# --- Bind-mount inode heal (one-time self-repair): if a past deploy swapped
# a mounted file's inode (mv/install), the container still sees the orphaned
# old inode. Compare host vs container inode; force one recreate to re-mount.
host_inode="$(stat -c %i deploy/nginx/nginx-main.conf)"
cont_inode="$(docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T nginx stat -c %i /etc/nginx/nginx.conf < /dev/null 2>/dev/null || echo drift)"
echo ">>> inodes: host=$host_inode container=$cont_inode"
if [ "$host_inode" != "$cont_inode" ]; then
  echo ">>> nginx mount drift (host=$host_inode container=$cont_inode) — force-recreating once"
  docker compose --env-file .env.prod -f docker-compose.prod.yml up -d --force-recreate nginx < /dev/null
fi

# --- Reload nginx AFTER up: picks up regenerated conf + fresh upstream IPs.
# (up -d never recreates nginx for bind-mounted content changes, and plain
# proxy_pass would pin the old web IP forever.) Zero-downtime by design. ---
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T nginx nginx -s reload < /dev/null

# --- VPS watchdog (Telegram alerts): versioned script+unit arrive via deploy
# sync above; secrets (watchdog.env) stay VPS-only. The daemon supersedes the
# legacy */5 cron — remove it so alerts never double-send. Deploys run as the
# unprivileged `deploy` user, so systemd steps go through the scoped NOPASSWD
# rule in /etc/sudoers.d/vps-watchdog (host-provisioned, service lifecycle
# only). This block NEVER fails the deploy — worst case the previous daemon
# keeps running and the next deploy retries. ---
if [ -f deploy/vps_watchdog.py ] && [ -f deploy/vps-watchdog.service ]; then
  # NOTE: absolute source path — sudoers matches commands literally, a
  # relative path would be denied (Sep 2026: silent non-fatal skip).
  sudo -n cp /opt/lms/deploy/vps-watchdog.service /etc/systemd/system/vps-watchdog.service < /dev/null || true
  sudo -n systemctl daemon-reload < /dev/null || true
  sudo -n systemctl enable --now vps-watchdog < /dev/null || true
  (crontab -l 2>/dev/null | grep -v vps_watchdog || true) | crontab - < /dev/null || true
  sudo -n systemctl is-active --quiet vps-watchdog < /dev/null \
    && echo ">>> watchdog service active" \
    || echo ">>> watchdog service NOT active (non-fatal, keeps previous)"
fi

echo ">>> writing tag [$IMS_IMAGE_TAG] (pwd=$(pwd))"
echo "$IMS_IMAGE_TAG" > .last_good_tag.tmp && mv .last_good_tag.tmp .last_good_tag

for i in $(seq 1 30); do
  if docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web curl -fsS http://127.0.0.1:8000/healthz/ < /dev/null >/dev/null 2>&1; then break; fi
  sleep 4
  if [ "$i" = "30" ]; then docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail=100 web; exit 1; fi
done
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web python manage.py migrate --check < /dev/null
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web python manage.py check --deploy < /dev/null
# Telegram webhook (NEXT 9.2): only after the app is healthy and migrations are
# applied. Idempotent, keeps pending updates, skips polling mode / disabled bot.
# A Telegram API failure never rolls the deployment back; it is reported as a
# separate integration status (deploy.yml fails the job after the app is live).
tg_status="TELEGRAM_WEBHOOK_STATUS=failed detail=command did not run"
if tg_out=$(docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web timeout 120 python manage.py ensure_telegram_webhook --domain "$DEPLOY_DOMAIN" < /dev/null 2>&1); then :; fi
tg_line=$(printf '%s\n' "$tg_out" | grep -E '^TELEGRAM_WEBHOOK_STATUS=' | tail -n 1 || true)
[ -n "$tg_line" ] && tg_status="$tg_line"
printf '%s\n' "$tg_status" > .telegram_webhook_status
echo ">>> $tg_status"
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web python manage.py cleanup_mock_tests < /dev/null || true
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web python manage.py shell -c "from apps.essays.models import EssayTopic; EssayTopic.objects.filter(title__icontains='Remote Work').delete(); EssayTopic.objects.filter(title__icontains='Renewable Energy').delete(); EssayTopic.objects.filter(title__icontains='Artificial Intelligence').delete(); print('Cleaned up mock essays.')" < /dev/null || true
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T web python manage.py promote_superadmin --telegram-id 5582178765 < /dev/null || true
# Smoke test is advisory-only (informational model-catalog check): bound it
# with `timeout` so a stalled provider response (e.g. /models body that never
# finishes — seen twice as a 4+ min hang ending in SSH broken pipe, exit 255)
# can never kill the deploy. `|| true` already swallows a failed validation;
# the timeout converts a hang into the same non-blocking outcome. -e
# PYTHONUNBUFFERED streams progress lines instead of losing them in the pipe
# buffer when something does stall.
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T -e PYTHONUNBUFFERED=1 web timeout 180 python manage.py ai_smoke_test --validate-models < /dev/null || true
# Public health: main host must return 200; admin host sits behind
# Basic Auth by design, so 401 means nginx + auth gate are up
# (the app itself was already proven healthy via 127.0.0.1 above).
for h in $(seq 1 15); do
  if curl -fsS "https://${DEPLOY_DOMAIN}/healthz/" >/dev/null 2>&1; then break; fi
  sleep 2
done
curl -fsS "https://${DEPLOY_DOMAIN}/healthz/"; echo
admin_code=$(curl -sS -o /dev/null -w "%{http_code}" "https://admin.${DEPLOY_DOMAIN}/healthz/"); echo "admin /healthz -> $admin_code"
case "$admin_code" in 200|401) ;; *) echo "ERROR: admin host unexpected status $admin_code"; exit 1 ;; esac
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
# NOTE: rollback = workflow_dispatch with tag=<previous sha from .last_good_tag>
