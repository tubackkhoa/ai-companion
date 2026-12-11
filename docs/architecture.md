# Architecture

```
Browser (Next.js, :3000) ──/api/* rewrite──▶ FastAPI (:8000) ──▶ Postgres+pgvector, Redis, data/uploads
   │                                           │  enqueue (arq)
   │ WebRTC audio + data                       └──▶ worker: memory extraction, turn analysis, session end
   ▼
LiveKit server (:7880) ◀──▶ voice agent (LiveKit Agents worker)
                              ├─ Silero VAD (in-process)
                              ├─ LocalSTT / LocalTTS ──HTTP──▶ inference server (:8100): Whisper, VieNeu, bge-m3
                              └─ CompanionLLM ──▶ CompanionService (same Python package as the API)
CompanionService ──▶ providers: TextLLM (DeepSeek), Vision (DeepSeek), Embeddings (bge-m3 via inference)
```

## One brain, two transports

All conversation logic lives in `CompanionService.stream_reply()` (`backend/app/services/companion/service.py`):
- language detection;
- memory retrieval;
- prompt building;
- generation with tools;
- persistence;
- background job scheduling.

Two transports call it:
- **Text chat**: `POST /api/conversations/{id}/messages` streams Server-Sent Events (`meta`, `delta`, `tool`, `done`, `error`).
- **Voice**: the LiveKit agent's `CompanionLLM` adapter (`voice_agent/pipeline/companion_llm.py`) calls the same function with `mode="voice"`. Replies then get a spoken style (1–3 short sentences, no markdown) and stream into TTS sentence by sentence.

Personality, memory and history are identical in both modes. Voice turns are stored in the same `messages` table with `modality="voice"`, so a conversation can switch between typing and talking.

## The reply path never blocks on background work

1. Load working memory (Redis `wm:{conversation_id}`, rebuilt from the DB if missing).
2. Persist the user message.
3. Retrieve memories (pgvector), bounded by a timeout. On timeout the reply goes ahead without memories.
4. Build the prompt and stream the LLM, with at most 2 tool rounds.
5. After the stream ends (or is cancelled by a barge-in or a client abort), a detached task:
   - persists the assistant message, flagged `interrupted` if cut off;
   - updates working memory;
   - enqueues `analyze_turn` (topic, intent, emotion, title) and debounced `extract_memories`.

## Providers (replaceable by configuration)

`backend/app/services/providers/base.py` defines three protocols:
- `TextLLMProvider`: streaming chat with tools, plus `complete_json`.
- `VisionProvider`: `analyze()` → structured `ImageContext`.
- `EmbeddingProvider`.

`OpenAICompatibleLLM` covers DeepSeek and any OpenAI-compatible API. The `reasoning_style` setting controls how "thinking" is switched off. Fakes (`FakeLLM`, `FakeVision`, `HashEmbeddings`) make tests deterministic. Model IDs come only from `.env`.

## Inference server

`backend/inference/server.py` loads models once and serves:
- `POST /stt`: raw PCM16 in, transcript out. Single-pass decode restricted to vi/en, a hallucination filter and a silence gate.
- `POST /tts/stream`: chunked PCM16, 48 kHz.
- `POST /tts`: WAV.
- `GET /voices`.
- `POST /embed`.

Every model runs in its own thread pool, so a long TTS job never delays STT. Requests need a shared bearer key (`INFERENCE_API_KEY`). It is a separate process so it can scale independently and run on a GPU host, and because Docker on macOS cannot use Metal.

## Security model

- **Secrets stay on the server.** They live only in the backend `.env`. Next.js proxies `/api/*`, so the browser never sees backend URLs, API keys or LiveKit secrets.
- **Auth.** argon2 password hashes. A 15-minute JWT access token and a rotating single-use refresh token (tracked in Redis), both in httpOnly SameSite=Lax cookies. Bearer tokens are also accepted, for future mobile clients.
- **User isolation.** Every repository function takes `user_id`; there is no unscoped getter. `tests/integration/test_isolation.py` checks that user B gets 404 on user A's conversations, memories and images.
- **LiveKit tokens.**
  - Minted by `POST /api/livekit/token`, with microphone-only publish permission.
  - The agent dispatch metadata (`user_id`, `conversation_id`, `session_id`) is written by the server. The client cannot choose whose memory the agent loads.
- **Images.**
  - Validated by magic bytes and Pillow, then re-encoded to WebP (which strips EXIF) and downscaled.
  - Stored under `data/uploads/{user_id}/`.
  - Served only through an ownership-checked endpoint.
- **Logs.** Structured JSON logs redact message text, transcripts, prompts, audio and images unless `LOG_CONTENT=true`.
- **Rate limits.** Redis fixed-window limits on auth, messages, uploads and LiveKit tokens.
- **Account deletion.** `DELETE /api/me` cascades all rows, removes upload files and clears working-memory keys. `GET /api/me/export` returns everything as JSON.
