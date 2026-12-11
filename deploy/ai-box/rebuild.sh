#!/bin/bash
# Front-end rebuild that keeps older asset files, so tabs opened before an update keep working. Runs as root in the container.
set -e
R=/srv/crown-ai/data/hashim-pilot; C=$R/build/client
mkdir -p $R/build/assets-keep
docker run --rm -v $C:/c -v $R/build/assets-keep:/keep -w /c node:22-alpine sh -c \
  'cp -rn dist/assets/. /keep/ 2>/dev/null; npm run build >/tmp/b.log 2>&1 || { grep -i error /tmp/b.log | head; exit 1; }; cp -rn /keep/. dist/assets/'
echo "build ok"
