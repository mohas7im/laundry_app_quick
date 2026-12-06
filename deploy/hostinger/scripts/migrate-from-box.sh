#!/bin/bash
# Cut-over night: move the live data from the AI box to the Hostinger server.
# Run on the AI box (itsm-ai). HOST = the server's SSH alias (user comfort, key login).
#   ./migrate-from-box.sh comfort-vps
# Before: all cash-up shifts closed, staff told to stop billing.
set -euo pipefail
HOST=${1:?usage: migrate-from-box.sh <ssh-host>}
R=/srv/crown-ai/data/hashim-pilot
F=/tmp/comfort-cutover-$(date +%F-%H%M).dump

echo "== 1. stop the box app (no more orders can go in here)"
docker stop hq-web hq-api

echo "== 2. final dump"
docker exec hq-db pg_dump -U hq -d laundry -Fc > "$F"
chmod 600 "$F"
docker exec hq-db psql -U hq -d laundry -Atc "select 'orders', count(*) from orders union all select 'customers', count(*) from customers" | tee /tmp/cutover-counts-box.txt

echo "== 3. copy to the server and restore into the live database"
scp "$F" "$HOST":/srv/comfort/backups/cutover.dump
ssh "$HOST" 'cd /srv/comfort/app/deploy/hostinger && D="docker compose -p comfort-live --env-file env/live.env" &&
  $D stop api &&
  $D exec -T db sh -c "pg_restore -U \$POSTGRES_USER -d \$POSTGRES_DB --clean --if-exists --no-owner" < /srv/comfort/backups/cutover.dump &&
  $D start api &&
  $D exec -T db sh -c "psql -U \$POSTGRES_USER -d \$POSTGRES_DB -Atc \"select '"'"'orders'"'"', count(*) from orders union all select '"'"'customers'"'"', count(*) from customers\""' | tee /tmp/cutover-counts-new.txt

echo "== 4. counts must match"
diff /tmp/cutover-counts-box.txt /tmp/cutover-counts-new.txt && echo "MATCH" || echo "!! COUNTS DIFFER - do not switch staff over"
echo "Box containers are stopped, not removed. Roll back: docker start hq-api hq-web"
