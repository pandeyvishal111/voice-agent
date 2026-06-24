#!/usr/bin/env bash
set -Eeuo pipefail

REPO_URL="${REPO_URL:-https://dev.azure.com/azureai0051/utravoxai/_git/utravoxai}"
APP_DIR="${APP_DIR:-/home/azureuser/utravoxai}"
MODEL_DIR="${MODEL_DIR:-/mnt/models/llama3}"
CACHE_DIR="${CACHE_DIR:-/mnt/extradisk/hfcache}"
ULTRAVOX_MODEL_ID="${ULTRAVOX_MODEL_ID:-fixie-ai/ultravox-v0_5-llama-3_1-8b}"
PUBLIC_IP="${PUBLIC_IP:-20.46.170.186}"

log() {
  printf '\n[%s] %s\n' "$(date +'%Y-%m-%d %H:%M:%S')" "$*"
}

need_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1" >&2
    exit 1
  fi
}

compose() {
  docker_cmd compose -f docker-compose.yml -f docker-compose.vm.yml "$@"
}

docker_cmd() {
  if [ "${USE_SUDO_DOCKER:-0}" = "1" ]; then
    sudo docker "$@"
  else
    docker "$@"
  fi
}

log "Checking required commands"
need_cmd git
need_cmd docker
need_cmd curl

if docker info >/dev/null 2>&1; then
  USE_SUDO_DOCKER=0
elif command -v sudo >/dev/null 2>&1 && sudo -n docker info >/dev/null 2>&1; then
  USE_SUDO_DOCKER=1
else
  echo "Docker is not running or this user cannot access it." >&2
  echo "Try: sudo usermod -aG docker \$USER, then reconnect." >&2
  exit 1
fi

log "Checking NVIDIA runtime"
if ! docker_cmd run --rm --gpus all nvidia/cuda:12.1.0-runtime-ubuntu22.04 nvidia-smi >/tmp/ultravox-nvidia-smi.log 2>&1; then
  cat /tmp/ultravox-nvidia-smi.log >&2 || true
  echo "Docker GPU test failed. Install/repair NVIDIA Container Toolkit before deploying." >&2
  exit 1
fi

log "Checking mounted model and cache directories"
if [ ! -d "$MODEL_DIR" ]; then
  echo "Model directory not found: $MODEL_DIR" >&2
  exit 1
fi
mkdir -p "$CACHE_DIR"

log "Cloning or updating repo"
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" fetch --all --prune
  git -C "$APP_DIR" reset --hard "origin/$(git -C "$APP_DIR" branch --show-current)"
elif [ -d "$APP_DIR" ]; then
  echo "$APP_DIR exists but is not a git repo. Move it aside or set APP_DIR to another path." >&2
  exit 1
else
  git clone "$REPO_URL" "$APP_DIR"
fi

cd "$APP_DIR"

log "Writing VM .env"
if [ -z "${HF_TOKEN:-}" ] && [ ! -f .env ]; then
  echo "HF_TOKEN is not set and $APP_DIR/.env does not exist." >&2
  echo "Run: export HF_TOKEN='<your-hugging-face-token>'" >&2
  exit 1
fi

if [ -n "${HF_TOKEN:-}" ]; then
  umask 077
  {
    printf 'HF_TOKEN=%s\n' "$HF_TOKEN"
    printf 'ULTRAVOX_MODEL_ID=%s\n' "$ULTRAVOX_MODEL_ID"
  } > .env
fi

log "Ensuring local TLS certificate exists"
mkdir -p certs
if [ ! -s certs/cert.pem ] || [ ! -s certs/key.pem ]; then
  need_cmd openssl
  openssl req -x509 -newkey rsa:2048 -sha256 -days 365 -nodes \
    -keyout certs/key.pem \
    -out certs/cert.pem \
    -subj "/CN=$PUBLIC_IP" \
    -addext "subjectAltName=IP:$PUBLIC_IP,DNS:localhost"
fi

log "Stopping old standalone container if it exists"
docker_cmd rm -f ultravox-inference >/dev/null 2>&1 || true

log "Building and starting compose stack"
compose up -d --build

log "Current containers"
compose ps

log "Waiting for API health"
for attempt in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:8080/health" >/tmp/ultravox-health.json; then
    cat /tmp/ultravox-health.json
    break
  fi
  if [ "$attempt" -eq 60 ]; then
    echo "API health check failed after waiting." >&2
    compose logs --tail=200 ultravox >&2
    exit 1
  fi
  sleep 5
done

log "Checking browser demo"
curl -fsS "http://127.0.0.1:4000/voice-assistant.html" >/dev/null

log "Deployment complete"
cat <<EOF

Open these from your browser:
  HTTPS demo: https://$PUBLIC_IP/
  API health: http://$PUBLIC_IP:8080/health
  Direct demo service: http://$PUBLIC_IP:4000/voice-assistant.html

For microphone capture from a remote browser, use the HTTPS demo and accept the self-signed certificate warning,
or replace certs/cert.pem and certs/key.pem with a trusted certificate.
EOF
