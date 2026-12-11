# Deployment notes

The MVP is built and tested for **local development on Apple Silicon**. This page lists what changes for a server deployment. A containerised Linux + NVIDIA setup (`docker-compose.gpu.yml`) has **not** been written yet; it is a listed post-MVP item in CHECKLIST.md.

## Processes

| Process | Command | Scale | Notes |
|---|---|---|---|
| API | `uvicorn app.main:app --workers N` | horizontally | stateless; needs Postgres, Redis, the inference server (for `/speech` and `/voices`) and an LLM key |
| Worker | `arq app.workers.settings.WorkerSettings` | horizontally | memory extraction and turn analysis; LLM + embeddings |
| Inference | `python -m inference.server` | one per GPU | `STT_ENGINE=faster_whisper` on CUDA; keep it on a private network and set `INFERENCE_API_KEY` |
| Voice agent | `python -m voice_agent.agent start` | horizontally | light (VAD + HTTP); capacity is `AGENT_MAX_JOBS` sessions per worker; registers with LiveKit |
| LiveKit server | `livekit-server --config …` or LiveKit Cloud | | needs public UDP/TCP for WebRTC; set `node_ip`/`use_external_ip` correctly |
| Web | `next build && next start` | horizontally | set `BACKEND_URL` to the API's internal URL |

## Configuration checklist

- `APP_ENV=production`, `COOKIE_SECURE=true` (HTTPS only), and `FRONTEND_ORIGIN` set to the public origin.
- Fresh secrets for `APP_SECRET_KEY`, `LIVEKIT_API_SECRET` and `INFERENCE_API_KEY` (`openssl rand -hex 32`).
- `LIVEKIT_PUBLIC_URL=wss://…`, the URL browsers use. `LIVEKIT_URL` is what the API and agent use internally.
- Uploads: `UPLOAD_DIR` on persistent storage. (The `Storage` interface allows an S3 implementation; none is included yet.)
- Run `alembic upgrade head` on deploy.
- `LOG_CONTENT=false` (the default) keeps conversation text out of logs.
- Terminate TLS in front of Next.js and LiveKit.

## Linux (Ubuntu / Debian)

```bash
scripts/setup-ubuntu.sh        # apt: Postgres 17 + pgvector (apt.postgresql.org), redis, ffmpeg, portaudio; livekit-server; uv
make env                       # on Linux this writes STT_ENGINE=faster_whisper + the faster-whisper model
make install                   # uv sync --extra voice --extra inference-cuda --extra dev, then pnpm install
make infra-native && make migrate && make dev
```

Checked on 2026-12-11 in a clean Ubuntu 24.04 (arm64) container. The steps above worked: setup script, `make env`, `make install` (backend), `make infra-native` up, re-run, down and status (with both PGDG Postgres 17 and Ubuntu's own `postgresql-16` + `postgresql-16-pgvector`), `make migrate`, 88 unit tests, 30 integration tests, the 10 voice tests on CPU, and the voice agent registering with LiveKit. **Not checked there:** an NVIDIA GPU, the frontend (no Node in the container), and the e2e latency tests. On CPU those would fail their timing limits: STT took about 15 s per sentence on 2 vCPUs.

`STT_DEVICE=auto` uses CUDA when CTranslate2 sees a GPU, otherwise CPU int8. CUDA needs cuBLAS and cuDNN 9 for CUDA 12 (see the faster-whisper README).

VieNeu runs on CPU (ONNX) on any platform, and bge-m3 uses CUDA when available (`EMBEDDING_DEVICE`).
