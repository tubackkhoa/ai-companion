# Checklist

Status as of 2026-12-11: **MVP complete, paused for review.** ✅ = built and covered by automated tests. ☑️ = built and smoke-tested manually or by build checks, with no dedicated automated test. ⬜ = not done.

## Before first real use

- ✅ Live DeepSeek tests (`make test-live`): 13 passed on 2026-12-11 against the real API (streaming, tools, JSON extraction, vision, sample conversations, cross-session recall). They caught that openai>=3 rejects `httpx.Timeout`; fixed in `openai_compat.py` with a regression unit test.

## Foundation

- ✅ Monorepo, uv backend, `.env.example` with every variable documented, `make env` secret generation
- ✅ Docker infrastructure (Postgres 17 + pgvector on 5433, Redis, LiveKit)
- ✅ Native infrastructure without Docker (`make infra-native`), **on Ubuntu**: tested in a clean Ubuntu 24.04 container, covering `scripts/setup-ubuntu.sh`, up/down/status/re-run with Postgres 17 (PGDG) and 16 (Ubuntu archive), migrate, unit, integration and voice tests, and agent registration. See docs/deployment.md.
- ☑️ Native infrastructure **on macOS**: the status check works, but `up` was **not run** because `postgresql@18`, `pgvector` and `livekit` are not installed via Homebrew here.
- ✅ Remote access:
  - `0.0.0.0` binds; `make start` production profile.
  - LiveKit advertises the server's IP (`--node-ip`), checked in the livekit-server logs on macOS Docker and Linux native. E2E voice re-passed on macOS after the change.
  - The browser LiveKit URL follows the request host (unit-tested).
  - Voice panel explains the HTTPS/localhost mic requirement.
  - Memory measured per process (docs/deployment.md).
- ⬜ Not tested: a real droplet with a remote browser, and the HTTPS reverse-proxy recipe.
- ⬜ Linux with an NVIDIA GPU (faster-whisper on CUDA) is untested; on CPU, STT is too slow for live voice (about 15 s per sentence on 2 vCPUs).
- ☑️ `make dev` (honcho) starts the inference server, API, worker, voice agent and web together (verified once)
- ✅ Config, structured logging with content redaction, async DB, Alembic migration for all 12 tables
- ✅ Auth: argon2, JWT access token plus rotating single-use refresh token, httpOnly cookies or Bearer
- ✅ User isolation on every resource; account deletion removes rows, files and Redis keys; data export
- ✅ Rate limiting (Redis fixed window, fails open)

## Providers

- ✅ `OpenAICompatibleLLM` (DeepSeek): streaming, tools, JSON mode with retry, thinking disabled, image parts
- ✅ `OpenAICompatibleVision` → structured `ImageContext`
- ✅ Embeddings: local bge-m3 via the inference server; OpenAI-compatible; hash (tests)
- ✅ All model IDs come from env; providers are swappable

## Companion and text chat

- ✅ Vietnamese, English and mixed language detection (including unaccented Vietnamese); reply-language policy
- ✅ Personality config, prompt builder (natural Vietnamese pronouns, honesty rules, voice vs text style)
- ✅ SSE streaming chat, conversation CRUD, tool loop (`search_memory`, `remember`, `get_current_datetime`)
- ✅ Bilingual fallback message when the LLM fails
- ✅ Lexical emotion signal plus LLM turn analysis (topic, intent, emotion, title) in the worker

## Images

- ✅ Upload validation (magic bytes, Pillow, size and pixel limits), EXIF strip, WebP re-encode, downscale
- ✅ Vision analysis in the background; current turn attaches the image; later turns use stored context only

## Memory

- ✅ Working memory in Redis (rebuilt from the DB if missing)
- ✅ Extraction (debounced: N turns, idle, session end); confidence filter; merge ≥0.88; LLM adjudication 0.75–0.88; supersede on contradiction
- ✅ Profile updates (explicit or ≥0.8 confidence; never overrides user-set fields)
- ✅ Retrieval ranking (similarity, recency with upcoming-event boost, importance, confidence); time-boxed
- ✅ Cross-session recall (integration test)
- ✅ Memory API: list, search, create, edit, delete, delete-all with confirmation, memory on/off

## Voice

- ✅ Inference server: mlx-whisper STT (single pass, vi/en, hallucination filter, silence gate), VieNeu streaming TTS, bge-m3
- ✅ LiveKit plugins (`LocalSTT`, `LocalTTS`), `CompanionLLM` adapter, token endpoint with server-side dispatch metadata
- ✅ Bilingual end-of-turn detector; mid-sentence pauses don't end the turn (e2e)
- ✅ Barge-in stops the agent in about 1.05 s; interrupted replies are stored with what was actually spoken (e2e)
- ✅ Backchannels ("ừ", "đúng rồi", "yeah") during agent speech are ignored and the agent resumes (e2e)
- ✅ English turns get English replies (e2e)
- ✅ Agent worker load is based on session count, so it no longer refuses jobs when the local inference server is busy
- ☑️ Console mode (`make console`) is wired up and its help output works; not run with a real mic here

## Frontend

- ✅ Typed API client with single-flight token refresh, SSE parser (vitest, 13 tests). `lib/` and `services/` have no DOM dependencies (reusable from React Native).
- ☑️ Pages:
  - auth;
  - chat with conversation sidebar (mobile drawer), streaming replies, stop button;
  - image attach, paste and drag-drop with previews;
  - recalled-memory chips; interrupted and voice badges; read-aloud;
  - `?debug=1` latency overlay.

  Production build, typecheck and lint pass. Smoke-tested through the Next proxy with HTTP calls: auth cookies, SSE, images, LiveKit token, speech. **Not tested in a real browser.**
- ☑️ Voice panel (LiveKit React):
  - agent state, visualizer, live captions, recalled memories;
  - mic toggle, reconnect banner, mic-permission errors, "agent not running" hint;
  - the thread refreshes after each voice turn.

  **Not tested in a real browser.**
- ☑️ Settings: personality and "about you", voice (voice list, preview, speed, reply mode, recognition language, interruption sensitivity, pause patience), memory inspector, privacy (export, delete account)

## Docs

- ✅ README (setup with and without Docker, console mode, tests, measured latencies), docs/architecture, voice-pipeline, memory, model-capabilities, deployment

## Remaining (post-MVP)

- ⬜ Record real DeepSeek TTFT in the README
- ⬜ Browser E2E (Playwright), including the microphone flow with a fake media stream
- ⬜ Entity/relationship graph extraction (tables exist, no logic)
- ⬜ Rolling conversation summaries; retention purge job (`retention_days`); expired-memory cleanup
- ⬜ Proactive follow-ups (upcoming events, unresolved questions)
- ⬜ Lower STT latency: streaming Vietnamese ASR, then enable preemptive generation
- ⬜ Evaluate a learned Vietnamese turn-detection model against the lexical scorer
- ⬜ Optional separate English TTS voice (for example Kokoro); consented voice cloning
- ⬜ S3/MinIO storage; Prometheus/OpenTelemetry metrics
- ⬜ `docker-compose.gpu.yml` and Dockerfiles for Linux + NVIDIA; deployment hardening
