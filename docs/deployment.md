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

## Remote server (e.g. a DigitalOcean droplet)

```bash
scripts/setup-ubuntu.sh && make env && make install    # then set DEEPSEEK_API_KEY in .env
make infra-native && make migrate
make start          # production profile: no auto-reload, prebuilt Next.js (`make dev` also works, uses more RAM)
```

**Listening addresses.** Next.js (3000), the API (8000) and LiveKit (7880) listen on `0.0.0.0`. The inference server stays on `127.0.0.1:8100`, because only the API and the voice agent call it; set `INFERENCE_HOST` if those run on another machine. Browsers only need port 3000: the frontend proxies `/api/*` to FastAPI.

**Firewall.** Open TCP 3000, TCP 7880 (LiveKit signalling), TCP 7881 (media fallback) and UDP 50000–50020 (media).

**LiveKit addresses.** These are handled automatically:
- `scripts/native-infra.sh` advertises the server's default-route IP for media. On a droplet that is the public IP. Behind NAT (AWS, GCP), set `LIVEKIT_NODE_IP=<public IP>` in `.env`.
- With Docker, set both `LIVEKIT_NODE_IP` and `LIVEKIT_BIND=0.0.0.0`.
- If `LIVEKIT_PUBLIC_URL` is left as `ws://localhost:7880`, the API returns `ws://<the host the browser used>:7880` instead. Set it explicitly once you have TLS, e.g. `wss://lk.example.com`.

**Microphone needs a secure page.** Browsers only give the mic to `https://` pages or `localhost`. Opening `http://<droplet-ip>:3000` gives working text chat, but voice shows an explanation instead of connecting. Two options:
- **SSH tunnel** (quickest for a demo): `ssh -L 3000:localhost:3000 -L 7880:localhost:7880 <user>@<droplet-ip>`, then open http://localhost:3000. Media still flows directly to the droplet over UDP 50000–50020.
- **HTTPS**: put Caddy or nginx in front with a domain. Route `/rtc*` to `localhost:7880` (LiveKit signalling) and everything else to `localhost:3000`, then set `LIVEKIT_PUBLIC_URL=wss://<domain>`. (Not tested here.)

**Memory.** See the measurements below. If `make dev` exits with `Error 137`, the kernel's OOM killer stopped a process; check with `sudo dmesg | grep -i -E "killed process|out of memory"`.

### Memory needed

Measured on 2026-12-11 on Linux (Ubuntu 24.04 container, CPU only, models loaded and used once). The Next.js figures come from macOS.

| Process | RSS |
|---|---|
| Inference server: STT + TTS + embeddings | **3.9 GB** (alone: faster-whisper large-v3-turbo int8 ~1.0 GB, VieNeu ~1.7 GB, bge-m3 ~1.8 GB) |
| Voice agent: main + forkserver + 1 pre-started job process | ~1.25 GB (+~0.55 GB per active call) |
| API (no reload) / arq worker | 114 MB / 82 MB |
| Postgres + Redis + LiveKit | ~80 MB |
| Next.js: `next start` / `next dev` | ~210 MB / ~760 MB |

That totals about **5.7 GB idle and 6.2 GB during a call with `make start`**, and roughly another 0.6 GB with `make dev`. **Use at least an 8 GB droplet**; a 4 GB one is OOM-killed (`Error 137`).

To trim memory:
- `AGENT_NUM_IDLE_PROCESSES=0` drops the agent to ~140 MB when idle. A job process (~1 GB) then starts only when a call begins, so the first call takes longer to connect.
- Use a smaller `STT_MODEL`.
- Use an API for embeddings (`EMBEDDING_PROVIDER=openai_compatible`; the model must return 1024-dim vectors).

CPU also matters: on 2 vCPUs, speech recognition took ~15 s per sentence. Live voice needs a GPU droplet, or many fast cores plus a smaller STT model.
