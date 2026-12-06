#!/bin/bash
# Deploy a new version: ./deploy.sh test   (always first)   then   ./deploy.sh live   (shop closed, 1-6 am)
# Takes a database dump first, builds, restarts, checks health; on failure goes back to the previous images.
set -euo pipefail
TARGET=${1:?usage: deploy.sh live|test}
cd /srv/comfort/app/deploy/hostinger
P=comfort-$TARGET
ENVF=env/$TARGET.env
DC="docker compose -p $P --env-file $ENVF"

echo "== safety dump"
mkdir -p /srv/comfort/backups/pre-deploy
$DC exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > /srv/comfort/backups/pre-deploy/$P-$(date +%F-%H%M).dump

echo "== tag current images for rollback"
for s in api web; do docker image tag $P-$s:latest $P-$s:previous 2>/dev/null || true; done

echo "== update code and build"
git -C /srv/comfort/app pull --ff-only
$DC build
$DC up -d

echo "== health check"
for i in $(seq 1 30); do
  if $DC exec -T web wget -qO- http://api:8000/api/auth/csrf/ >/dev/null 2>&1; then echo "healthy"; exit 0; fi
  sleep 4
done

echo "!! not healthy: rolling back to previous images"
for s in api web; do docker image tag $P-$s:previous $P-$s:latest; done
$DC up -d --no-build
exit 1
