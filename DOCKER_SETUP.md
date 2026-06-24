# Docker Setup for Ultravox Services

This directory contains containerized services for the Ultravox inference system:
- **Python FastAPI backend** (`app.py`) — Speech-to-Speech inference engine
- **Node.js WebSocket proxy** (`ws-s2s-proxy.js`) — Real-time audio streaming via WebSockets

---

## 🚀 Quick Start

### Prerequisites
- Docker & Docker Compose installed
- NVIDIA GPU with NVIDIA Container Toolkit (for GPU support)
- ~20GB disk space (for model cache)

### Build and Run All Services

```bash
# Build both services
docker-compose build

# Start all services (runs in foreground, use -d for background)
docker-compose up

# View logs
docker-compose logs -f

# Stop services
docker-compose down
```

Services will be available at:
- **Ultravox API**: `http://localhost:80`
- **WebSocket Proxy**: `ws://localhost:4000`

---

## 📋 Individual Service Details

### Python FastAPI Service (`ultravox`)

**What it does:**
- Loads Ultravox model on GPU
- Exposes `/s2s` endpoint for speech-to-speech inference
- Serves `/health` health check endpoint
- Exposes `/metrics` Prometheus metrics

**Ports:**
- `80:80` (HTTP API)

**Environment Variables:**
```
ULTRAVOX_MODEL_ID=fixie-ai/ultravox-v0_5-llama-3_1-8b  # Model to use
HF_HOME=/models/huggingface                             # Model cache location
TRANSFORMERS_CACHE=/models/huggingface
```

**GPU Support:**
- Requires NVIDIA GPU and nvidia-docker
- Configure GPU allocation in `docker-compose.yml` under `deploy.resources`

**Volumes:**
- `hf-cache` — Hugging Face model cache (persistent across restarts)

---

### Node.js WebSocket Service (`ws-proxy`)

**What it does:**
- Accepts binary audio streams via WebSocket
- Buffers audio chunks
- Converts WebM/audio formats to 16kHz mono WAV using ffmpeg
- Forwards to Ultravox `/s2s` endpoint
- Streams response back to client

**Ports:**
- `4000:4000` (WebSocket)

**Environment Variables:**
```
S2S_URL=http://ultravox:80/s2s  # Ultravox service endpoint
PORT=4000                        # WebSocket server port
NODE_ENV=production              # Node environment
```

**Dependencies:**
- `ws` — WebSocket server
- `node-fetch` — HTTP client
- `ffmpeg` — Audio format conversion

**Service Dependencies:**
- Waits for `ultravox` service to be healthy before starting

---

## 🔨 Build Options

### Build Specific Service Only

```bash
# Build only Python service
docker build -t ultravox-inference:latest .

# Build only Node service
docker build -t ultravox-ws-proxy:latest -f Dockerfile.node .
```

### Build for Specific Architecture

```bash
# Build for ARM64 (e.g., Apple Silicon)
docker buildx build --platform linux/arm64 -t ultravox-inference:latest .

# Build multi-platform
docker buildx build --platform linux/amd64,linux/arm64 -t ultravox-inference:latest .
```

---

## 🧪 Testing Services

### Test Ultravox API

```bash
# Health check
curl http://localhost:80/health

# Inference (requires audio file)
curl -X POST "http://localhost:80/s2s" \
  -F "file=@audio.wav" \
  -F "system_prompt=You are helpful" \
  -F "max_new_tokens=128"
```

### Test WebSocket Proxy

```bash
# Connect to WebSocket (Node.js client example)
node -e "
const WebSocket = require('ws');
const ws = new WebSocket('ws://localhost:4000');
ws.on('open', () => console.log('Connected'));
ws.on('message', msg => console.log('Response:', msg));
ws.on('error', err => console.error('Error:', err));
"
```

---

## 📊 Logs and Monitoring

### View Service Logs

```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f ultravox
docker-compose logs -f ws-proxy

# Follow new entries only
docker-compose logs -f --tail=50
```

### Monitor Metrics

Prometheus metrics available at:
```
http://localhost:80/metrics
```

Metrics include:
- `gpu_memory_used_bytes` — GPU memory usage
- `gpu_utilization_percent` — GPU utilization %
- `inference_latency_seconds` — S2S inference time

---

## 🛑 Troubleshooting

### GPU Not Detected

```bash
# Check NVIDIA Container Toolkit
docker run --rm --gpus all nvidia/cuda:12.1.0-runtime-ubuntu22.04 nvidia-smi

# Verify docker-compose GPU config
docker-compose config | grep -A 10 devices
```

### Port Already in Use

```bash
# Find process using port
lsof -i :80
lsof -i :4000

# Kill process or change port in docker-compose.yml
```

### Out of Memory (OOM)

```bash
# Check available GPU memory
nvidia-smi

# Reduce batch size or model size:
# Edit docker-compose.yml and add environment variable:
# ULTRAVOX_MAX_BATCH_SIZE: 1
```

### WebSocket Connection Refused

```bash
# Check if ws-proxy is running
docker-compose ps

# Check ws-proxy logs
docker-compose logs ws-proxy

# Verify ultravox is healthy
docker-compose logs ultravox | grep health
```

### ffmpeg Not Found

The Node service includes ffmpeg in the container. If you see ffmpeg errors:

```bash
# Rebuild Node service
docker-compose build --no-cache ws-proxy

# Or manually ensure ffmpeg in image
docker exec ultravox-ws-proxy-1 which ffmpeg
```

---

## 🔐 Production Deployment

### Security Best Practices

1. **Don't expose ports directly** — Use reverse proxy (nginx, traefik)
2. **Use `.env` file** for secrets:
   ```bash
   # .env
   HF_TOKEN=hf_xxxxx
   API_KEY=secret_key
   ```

3. **Limit resources** in docker-compose:
   ```yaml
   deploy:
     resources:
       limits:
         cpus: '8'
         memory: 32G
   ```

4. **Use read-only filesystem** where possible
5. **Enable restart policies** (already set in docker-compose.yml)

### Example nginx Reverse Proxy

```nginx
upstream ultravox {
    server ultravox:80;
}

upstream ws-proxy {
    server ws-proxy:4000;
}

server {
    listen 443 ssl;
    server_name your-domain.com;

    # HTTP API
    location /s2s {
        proxy_pass http://ultravox;
    }

    location /health {
        proxy_pass http://ultravox;
    }

    # WebSocket proxy
    location /ws {
        proxy_pass http://ws-proxy;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
```

---

## 🧹 Cleanup

```bash
# Stop all services
docker-compose down

# Remove all images
docker-compose down --rmi all

# Remove volumes (careful: deletes model cache!)
docker-compose down -v

# Full cleanup (prune unused images/networks)
docker system prune -a
```

---

## 📝 File Reference

- **`Dockerfile`** — Python FastAPI service (GPU-enabled)
- **`Dockerfile.node`** — Node.js WebSocket proxy (Alpine-based, lightweight)
- **`docker-compose.yml`** — Orchestration config
- **`.dockerignore`** — Build context exclusions
- **`package.json`** — Node.js dependencies

---

## 💡 Tips

1. **Pre-pull models** to speed up first startup:
   ```bash
   docker-compose run ultravox python -c "from app import load_model; load_model()"
   ```

2. **Use BuildKit** for faster builds:
   ```bash
   DOCKER_BUILDKIT=1 docker-compose build
   ```

3. **Run one-off commands**:
   ```bash
   docker-compose exec ultravox curl http://localhost/health
   docker-compose exec ws-proxy node -v
   ```

4. **Export logs**:
   ```bash
   docker-compose logs > logs.txt
   ```

---

For more information, see individual service documentation:
- [Ultravox API](app.py)
- [WebSocket Proxy](ws-s2s-proxy.js)
- [Voice Assistant Demo](VOICE_ASSISTANT_README.md)
