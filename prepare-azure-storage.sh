#!/usr/bin/env bash
set -Eeuo pipefail

MODEL_DIR="${MODEL_DIR:-/mnt/models/llama3}"
CACHE_ROOT="${CACHE_ROOT:-/mnt/extradisk}"
CACHE_DIR="${CACHE_DIR:-$CACHE_ROOT/hfcache}"

log() {
  printf '\n[%s] %s\n' "$(date +'%Y-%m-%d %H:%M:%S')" "$*"
}

run_root() {
  if [ "$(id -u)" -eq 0 ]; then
    "$@"
  else
    sudo "$@"
  fi
}

find_blank_disk() {
  while read -r disk; do
    [ -n "$disk" ] || continue

    if findmnt -S "$disk" >/dev/null 2>&1; then
      continue
    fi

    if [ -n "$(lsblk -nr "$disk" -o FSTYPE | tr -d '[:space:]')" ]; then
      continue
    fi

    if [ -n "$(lsblk -nr "$disk" -o NAME | tail -n +2)" ]; then
      continue
    fi

    printf '%s\n' "$disk"
    return 0
  done < <(lsblk -dnpo NAME,TYPE | awk '$2 == "disk" { print $1 }')

  return 1
}

log "Preparing model/cache directories"
run_root mkdir -p "$MODEL_DIR" "$CACHE_ROOT" "$CACHE_DIR"

if mountpoint -q "$CACHE_ROOT"; then
  log "$CACHE_ROOT is already mounted"
else
  if disk="$(find_blank_disk)"; then
    log "Formatting blank data disk $disk as ext4 for $CACHE_ROOT"
    run_root mkfs.ext4 -F "$disk"

    uuid="$(blkid -s UUID -o value "$disk")"
    if [ -z "$uuid" ]; then
      echo "Unable to read UUID for $disk after formatting." >&2
      exit 1
    fi

    if ! grep -q "UUID=$uuid" /etc/fstab; then
      printf 'UUID=%s %s ext4 defaults,nofail 0 2\n' "$uuid" "$CACHE_ROOT" | run_root tee -a /etc/fstab >/dev/null
    fi

    run_root mount "$CACHE_ROOT"
  else
    echo "No blank unmounted data disk found for $CACHE_ROOT." >&2
    echo "Attach a new data disk, or set CACHE_ROOT/CACHE_DIR to an existing mounted path with enough space." >&2
    exit 1
  fi
fi

run_root mkdir -p "$MODEL_DIR" "$CACHE_DIR"
run_root chmod 0775 "$MODEL_DIR" "$CACHE_DIR"

log "Storage layout"
df -h "$CACHE_ROOT" "$MODEL_DIR" || true
lsblk -f
