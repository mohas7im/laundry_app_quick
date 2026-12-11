#!/bin/bash
# Nightly backup of the live database (cron, 19:30 UTC = 23:30 Dubai).
# The dump is written to a temporary file that is private from the first byte, checked, and only then given
# its final name: a failed or half-written dump never looks like a backup (the test site restores the newest one).
set -euo pipefail
umask 077
R=/srv/crown-ai/data/hashim-pilot
out=$R/backups/laundry-$(date +%F-%H%M).dump
tmp=$out.part
trap 'rm -f "$tmp"' EXIT
docker exec hq-db pg_dump -U hq -d laundry -Fc > "$tmp"
docker exec -i hq-db pg_restore --list < "$tmp" > /dev/null   # a readable archive?
mv "$tmp" "$out"
# older than 30 days: moved out of the backup folder (not deleted here)
find $R/backups -name '*.dump' -mtime +30 -exec mv {} /tmp/ \;
