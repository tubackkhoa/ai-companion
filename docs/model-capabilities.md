# Model capabilities (verified 2026-12-11)

These were checked against official documentation before implementation. Where a capability has been exercised by tests, the test is named.

## DeepSeek

| Item | Finding | How the code uses it |
|---|---|---|
| Model ID | `deepseek-flash` = DeepSeek-V4.1-Flash. `deepseek-v4-flash*` is temporarily routed there. | `LLM_MODEL=deepseek-flash` (env only) |
| Base URL | `https://api.deepseek.com`, OpenAI-compatible Chat Completions, 1M context | `OpenAICompatibleLLM` |
| Streaming | Supported | SSE text chat and voice |
| Tool calling | Supported. `tool_choice=required` is not allowed in thinking mode. | `search_memory`, `remember`, `get_current_datetime`; max 2 rounds |
| JSON mode | `response_format={"type":"json_object"}`. The prompt must contain the word "json", and the API **can return empty content**. | `complete_json` adds a schema hint containing "json" and retries once on empty or invalid output |
| Thinking | **On by default.** Disable with `extra_body={"thinking":{"type":"disabled"}}`. | Always disabled for chat, voice and extraction (latency) |
| Vision | `deepseek-flash` accepts OpenAI `image_url` parts (data URL or https; JPEG/PNG/GIF/WebP; ≤ 32 MiB; about 1024 tokens per image). Images are not allowed in `assistant` messages. **`deepseek-v4-pro` has no vision.** | The current turn attaches the image to the chat model (`LLM_SUPPORTS_VISION=true`). `OpenAICompatibleVision` stores a structured `ImageContext` for later turns. |
| Embeddings | **Not offered** | Local bge-m3 |

Unit tests with a mocked transport (`tests/unit/test_openai_compat.py`) cover the request shapes:
- thinking disabled;
- tool-call delta assembly;
- `image_url` parts;
- refusing images when vision is off;
- the JSON retry.

Live tests (`tests/live/`) exercise the real API once `DEEPSEEK_API_KEY` is set. **They have not been run yet, because no key was available while building.**

## LiveKit Agents 1.9.2

- `TurnHandlingOptions(turn_detection, endpointing, interruption, preemptive_generation)` replaces the older per-option arguments.
- The built-in turn detectors (multilingual and English) **do not support Vietnamese**, so we use a custom `BilingualTurnDetector`.
- "Adaptive" interruption needs LiveKit Cloud inference, so we use `mode="vad"`.
- The session skips replies when no `llm` is set. That is why there is a `CompanionLLM` adapter rather than an `llm_node`-only override.
- `dev` and `console` CLI subcommands are marked deprecated in favour of the `lk` CLI but still work. `make agent` uses `start`.
- The default worker load function samples system-wide CPU. On a machine that also runs the inference server, this made the worker refuse jobs, so the agent reports load as active sessions / `AGENT_MAX_JOBS` instead.

## Whisper large-v3-turbo

- **On Apple Silicon** it runs via `mlx-whisper` on Metal, at 0.65–0.75 s per utterance. Auto language detection through `transcribe()` cost 1.3–2 s, so the server does a single decode with language ID restricted to vi/en.
- **Measured accuracy** (`tests/voice`): character error rate 0–1.7 % on Vietnamese and 0 % on English and code-switched sentences.
- **Silence hallucinations.** Pure silence produced "you". Silent audio is now gated (RMS < 0.002), and known hallucinations ("Hãy subscribe…", "ghiền mì gõ", repeated n-grams) are filtered out.
- **On Linux/CUDA** use `STT_ENGINE=faster_whisper`. CTranslate2 has no Metal backend.

## VieNeu-TTS v3 Turbo

- Apache-2.0, 48 kHz, 25 preset voices (default "Trúc Ly"). It streams on CPU via ONNX: first audio in 150–260 ms, real-time factor about 0.28 on an M1 Pro.
- **English is spoken with a Vietnamese accent** and is less stable than Vietnamese, as its own docs state. Round-trip intelligibility on a simple English sentence was still 0 % CER.
- There is no speed parameter, so speed is applied by WSOLA time-stretching (pitch preserved).
- onnxruntime 1.26 rejects model files reached through Hugging Face cache symlinks. The server therefore copies the snapshot to `data/models/vieneu-v3-turbo` (real files) on first start.

## bge-m3

1024-dimensional, multilingual, and strong on Vietnamese. Runs on MPS through sentence-transformers. Warm embedding takes 30–300 ms depending on batch size.
