#!/usr/bin/env bash
set -Eeuo pipefail

DATA_ROOT="${DATA_ROOT:-/mnt/models/docker}"
DAEMON_JSON="/etc/docker/daemon.json"

if [ ! -d /mnt/models ]; then
  echo "/mnt/models does not exist; mount the large model disk first." >&2
  exit 1
fi

mkdir -p "$DATA_ROOT" /etc/docker

if [ -s "$DAEMON_JSON" ] && ! grep -q '"data-root"' "$DAEMON_JSON"; then
  cp "$DAEMON_JSON" "$DAEMON_JSON.bak-ultravox"
  echo "$DAEMON_JSON already contains custom Docker config. Add \"data-root\": \"$DATA_ROOT\" manually." >&2
  exit 1
fi

systemctl stop docker.socket docker

if [ -d /var/lib/docker ] && [ -z "$(ls -A "$DATA_ROOT" 2>/dev/null)" ]; then
  rsync -aHAX --numeric-ids /var/lib/docker/ "$DATA_ROOT"/
fi

cp "$DAEMON_JSON" "$DAEMON_JSON.bak-ultravox" 2>/dev/null || true
cat > "$DAEMON_JSON" <<EOF
{
  "data-root": "$DATA_ROOT"
}
EOF

systemctl start docker

printf '\n=== docker root ===\n'
docker info --format '{{.DockerRootDir}}'
printf '\n=== disk ===\n'
df -h / "$DATA_ROOT" /mnt/models /mnt/extradisk
printf '\n=== docker usage ===\n'
docker system df
