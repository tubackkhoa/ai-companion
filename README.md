# Mai: a bilingual (Vietnamese / English) AI companion

Mai is a companion you can chat with by text, by image, or by real-time voice. It:
- speaks Vietnamese, English, or a mix of both (code-switching);
- remembers what matters about you across conversations;
- lets you shape its personality.

| Layer | Tech |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind 4, shadcn-style UI, LiveKit React SDK |
| API | FastAPI, SQLAlchemy 2 (async), Alembic, Postgres 17 + pgvector, Redis, arq workers |
| Voice | LiveKit server + LiveKit Agents 1.9 (Python), Silero VAD, custom bilingual turn detector |
| Local models | Whisper large-v3-turbo (MLX on Apple Silicon / faster-whisper on CUDA), VieNeu-TTS v3 Turbo, BAAI/bge-m3 embeddings |
| LLM | DeepSeek `deepseek-flash` (text, tools, JSON, vision) behind replaceable provider interfaces |

See [docs/architecture.md](docs/architecture.md) for how the pieces fit together, and [CHECKLIST.md](CHECKLIST.md) for what is done and what remains.

---

## Quick start (macOS Apple Silicon or Ubuntu)

Prerequisites: Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 20.9+ with pnpm, and ffmpeg. You also need **either** Docker **or** the native packages for the infrastructure (see below). On Ubuntu, `scripts/setup-ubuntu.sh` installs all of this except Node.

```bash
make env          # creates .env with generated secrets (never overwrites)
# edit .env → set DEEPSEEK_API_KEY=sk-...
make install      # backend (uv) + frontend (pnpm) dependencies
make infra        # Postgres+pgvector, Redis, LiveKit server (Docker)
make migrate      # creates tables in the app and test databases
make dev          # inference server, API, worker, voice agent, web, all in one terminal
```

Then open http://localhost:3000, create an account and start talking. The first `make dev` downloads about 5 GB of models (Whisper, VieNeu, bge-m3) into the Hugging Face cache and `data/models/`. The inference server is ready when it logs `inference_ready`.

### Without Docker (native infrastructure)

```bash
# macOS
brew install postgresql@18 pgvector redis livekit
# Ubuntu 22.04 / 24.04 (Debian 12): Postgres 17 + pgvector from apt.postgresql.org, redis-server,
# livekit-server, ffmpeg, portaudio, uv — run as your normal user, it uses sudo itself
scripts/setup-ubuntu.sh

make env && make install  # install picks MLX on Apple Silicon, faster-whisper elsewhere
make infra-native         # starts Postgres (port 5433), Redis (6379), LiveKit (7880) from data/native/
make migrate && make dev
make infra-native-down    # stop
```

`scripts/native-infra.sh` runs its own Postgres cluster in `data/native/postgres` on port 5433, the same port Docker uses, so `.env` is identical in both modes and any Postgres you already run on 5432 is untouched. It uses the newest Postgres that has pgvector: Homebrew `postgresql@N` on macOS (Homebrew's `pgvector` bottle is built for `@18`/`@19` only), `/usr/lib/postgresql/N/bin` on Ubuntu/Debian, or `PG_BIN=/path/to/bin`. If something already listens on the Redis port (for example Ubuntu's `redis-server` service), the script reuses it. LiveKit runs with the API key and secret from `.env`. Run it as a normal user: Postgres refuses to initialise a cluster as root.

**Ubuntu without an NVIDIA GPU:** speech recognition runs on CPU. It is just as accurate (same test results) but slow: about 15 s per sentence with large-v3-turbo on a 2-core VM, which is too slow for live voice. Use an NVIDIA GPU (picked automatically), or set a smaller `STT_MODEL` such as `Systran/faster-whisper-small` (faster, less accurate in Vietnamese).

### On a remote server (droplet / VPS)

Use `make start` (production profile) and an 8 GB+ machine. See [docs/deployment.md](docs/deployment.md#remote-server-eg-a-digitalocean-droplet) for:
- the firewall ports;
- the LiveKit public IP (detected automatically);
- why the microphone needs HTTPS or an SSH tunnel;
- measured memory per process.

### Run processes individually

| Command | What it runs | Port |
|---|---|---|
| `make inference` | STT/TTS/embedding server (loads models once; Metal on Mac, CUDA or CPU on Linux) | 8100 |
| `make api` | FastAPI | 8000 |
| `make worker` | arq background jobs (memory extraction, turn analysis) | |
| `make agent` | LiveKit voice agent worker | |
| `make web` | Next.js (proxies `/api/*` to FastAPI) | 3000 |
| `make console` | Talk to the agent in the terminal with your mic/speakers. No LiveKit server or browser needed (needs `make inference`). | |

### Do I need a LiveKit server?

For browser voice chat, yes. WebRTC media between the browser and the agent goes through a LiveKit server (an SFU). The agent never talks to the browser directly. It is a single Go binary (`brew install livekit`, or the Docker service), or you can point `LIVEKIT_URL`/`LIVEKIT_PUBLIC_URL` at LiveKit Cloud. To try the voice pipeline with no server at all, use `make console`.

---

## Tests

| Command | Scope | Needs |
|---|---|---|
| `make test-unit` | 88 tests: language detection, turn detection, prompt building, ranking, image validation, provider adapters | nothing |
| `make test-integration` | 30 tests: auth, user isolation, SSE chat, tools, memory extraction/merge/supersede/recall, images | `make infra` |
| `make test-voice` | 10 tests: STT accuracy (CER) on vi / en / code-switched speech, TTS round-trip, streaming TTFB | `make inference` |
| `make test-e2e` | 5 tests: real LiveKit rooms against the real agent (latency, barge-in, backchannel, mid-sentence pause, English) | infra + inference |
| `make test-live` | 13 tests against the real DeepSeek API (streaming, tools, JSON extraction, vision, full sample conversations from `tests/fixtures/conversations/*.yaml`) | `DEEPSEEK_API_KEY`, infra, inference |
| `make test-web` | Frontend typecheck, ESLint and 13 vitest tests (SSE parser, API client) | nothing |

The voice and e2e tests use speech generated by macOS `say` (voices Linh and Samantha), so STT is never graded on its own TTS. The generated clips are committed under `backend/tests/fixtures/audio/`, so the tests also run on Linux; a new phrase needs a Mac to record it (otherwise the test is skipped). The e2e tests use a scripted LLM so they are deterministic and need no API key.

## Measured performance

Measured on an M1 Pro (32 GB) on 2026-12-11. These are numbers from the tests above, not estimates.

| Metric | Result |
|---|---|
| STT (Whisper large-v3-turbo, MLX), per utterance | 0.65–0.75 s warm |
| STT accuracy (CER) | Vietnamese 0–1.7 %, English 0 %, code-switched ("meeting với team để review cái project") 0 % |
| TTS first audio (VieNeu, streaming) | 150–260 ms; real-time factor about 0.28 |
| TTS round-trip CER (synthesise, then transcribe) | 0 % on 3 vi/en sentences |
| Voice: end of user speech → first agent audio (agent's own `e2e_latency`) | 1.31–1.44 s with a scripted LLM |
| Voice: same, measured at the remote participant (adds WebRTC and playout) | 1.7–2.0 s |
| Barge-in: user starts talking → agent audio stops | about 1.05 s (includes the 0.5 s minimum-interruption window, "medium" sensitivity) |
| Text chat: first SSE bytes through the Next.js proxy | 65 ms with a scripted LLM |

DeepSeek's own time-to-first-token adds to the voice and text numbers. It has not been measured yet; `make test-live` prints it. The STT time is the biggest fixed cost: Whisper always processes a padded 30 s window. See [docs/voice-pipeline.md](docs/voice-pipeline.md) for the latency budget and tuning knobs.

## Configuration

All configuration lives in the root `.env` (see `.env.example`, which documents every variable). Secrets exist only on the backend. The browser talks to Next.js only: `/api/*` is proxied to FastAPI, auth uses httpOnly cookies, and LiveKit tokens are minted server-side with microphone-only grants.

Switching models is a config change:
- **LLM**: any OpenAI-compatible endpoint (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_REASONING_STYLE`).
- **Vision**: independent of the LLM (`VISION_*`).
- **Embeddings**: `EMBEDDING_PROVIDER=inference|openai_compatible`. Changing the dimension needs a migration.
- **STT**: `STT_ENGINE=mlx_whisper|faster_whisper`.

## Repository layout

```
backend/
  app/            FastAPI app: api/, core/, models/, schemas/, repositories/, services/{providers,companion,memory,multimodal}, workers/
  inference/      local STT/TTS/embedding server (MLX or CUDA)
  voice_agent/    LiveKit Agents worker: STT/TTS plugins, bilingual turn detector, backchannel filter, LLM adapter
  migrations/     Alembic
  tests/          unit, integration, voice, e2e, live (+ fixtures)
frontend/         Next.js app: app/, components/, hooks/, services/api.ts, lib/ (DOM-free, reusable from React Native)
infrastructure/   postgres init, redis, livekit configs
scripts/          native-infra.sh, gen-env.sh
docs/             architecture, voice pipeline, memory, model capabilities, deployment
```

## Known limitations

- VieNeu-TTS speaks English with a Vietnamese accent (one voice for both languages was chosen for consistency). The TTS interface is pluggable if you want a separate English voice.
- LiveKit's built-in turn detectors don't support Vietnamese, so Mai uses a lexical bilingual end-of-turn scorer combined with VAD (see [docs/voice-pipeline.md](docs/voice-pipeline.md)).
- Voice in the browser (the LiveKit React panel) has been built and type-checked. It has not been exercised by an automated browser test; the Python e2e tests cover the same agent path.
