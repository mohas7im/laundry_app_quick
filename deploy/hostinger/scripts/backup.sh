#!/bin/bash
# Nightly database backup (cron 02:30): dump the live database, keep 14 days on the server,
# copy every dump to Cloudflare R2 (rclone remote "r2", bucket comfort-backups) — off the server.
# Telegram message on failure (TG_TOKEN / TG_CHAT in /etc/comfort-backup.env, chmod 600).
set -euo pipefail
source /etc/comfort-backup.env
DIR=/srv/comfort/backups
mkdir -p "$DIR"
F="$DIR/laundry-$(date +%F-%H%M).dump"

fail() {
  curl -s "https://api.telegram.org/bot${TG_TOKEN}/sendMessage" -d chat_id="${TG_CHAT}" \
    -d text="Comfort backup FAILED on $(hostname) at $(date '+%F %H:%M'): $1" >/dev/null || true
  exit 1
}
trap 'fail "line $LINENO"' ERR

docker compose -p comfort-live exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$F"
chmod 600 "$F"
[ -s "$F" ] || fail "empty dump"
rclone copy "$F" r2:comfort-backups/live/
find "$DIR" -name '*.dump' -mtime +14 -delete
echo "ok $F"
