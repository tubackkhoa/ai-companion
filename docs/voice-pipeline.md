# Voice pipeline

```
mic ─WebRTC─▶ LiveKit ─▶ agent: Silero VAD ─▶ LocalSTT (POST /stt, Whisper) ─▶ backchannel filter
                                  │                                              │
                                  ▼                                              ▼
                     BilingualTurnDetector + endpointing ───────────▶ CompanionLLM → CompanionService
                                                                                 │ text deltas
speaker ◀─WebRTC─ LiveKit ◀─ agent: LocalTTS (POST /tts/stream, VieNeu) ◀─ sentence tokenizer
```

Entry point: `backend/voice_agent/agent.py`. The agent registers as `LIVEKIT_AGENT_NAME` and is dispatched explicitly: the token endpoint attaches a `RoomAgentDispatch` with signed metadata.

## Components

| Piece | File | Notes |
|---|---|---|
| VAD | Silero, loaded in `prewarm` | min speech 0.08 s, min silence 0.4 s, 0.3 s pre-roll |
| STT | `voice_agent/stt/local_stt.py` | Non-streaming STT wrapped in LiveKit's `StreamAdapter` (one request per VAD segment) |
| Turn detection | `voice_agent/turn_detection/bilingual_detector.py` | Implements LiveKit's turn-detector protocol (see below) |
| Backchannels | `voice_agent/turn_detection/backchannel.py` | "ừ", "dạ", "đúng rồi", "yeah", "uh-huh"… |
| LLM | `voice_agent/pipeline/companion_llm.py` | Adapter that calls `CompanionService` with voice style |
| TTS | `voice_agent/tts/local_tts.py` | Streams 48 kHz PCM from the inference server; wrapped in a sentence `StreamAdapter`, so the first sentence plays while the LLM is still generating |

## Turn detection for Vietnamese

LiveKit's built-in turn detectors (verified for livekit-agents 1.9) do not support Vietnamese. `BilingualTurnDetector` scores how complete the latest transcript sounds:

| Transcript ends with… | Score | Effect |
|---|---|---|
| ellipsis, comma, dash | 0.08 | wait up to `max_delay` |
| conjunction or filler: *là, thì, mà, và, nhưng, tại vì, kiểu, ờ…, and, because, um* | 0.10 | wait up to `max_delay` |
| question mark or final particle: *nhé, nha, ạ, nhỉ, không, chưa, hả, đi…* | 0.95 | reply after `min_delay` |
| English wh-/aux question | 0.90 | reply after `min_delay` |
| terminal punctuation | 0.85 | reply after `min_delay` |
| very short, no signal | 0.45 | reply after `min_delay` |

A score below 0.3 makes LiveKit use `max_delay`. So "Hôm qua mình định là…" followed by a pause does not end the turn, while "Bạn nhớ không?" gets a fast reply. This is VAD plus a semantic signal, not silence alone. The e2e test `test_mid_sentence_pause_does_not_end_turn` pauses 1.1 s mid-sentence and asserts the agent stays silent and stores one combined user message.

Endpointing delays come from **Settings → Voice → Pause patience**:

| Patience | min_delay | max_delay |
|---|---|---|
| low | 0.3 s | 1.8 s |
| medium | 0.5 s | 2.5 s |
| high | 0.8 s | 3.5 s |

## Interruptions and backchannels

- **Barge-in.** Interruption `mode="vad"` with `min_duration` set by **Interruption sensitivity**:

  | Sensitivity | min_duration |
  |---|---|
  | high | 0.3 s |
  | medium | 0.5 s |
  | low | 0.8 s |

  The agent's audio pauses as soon as speech is detected. When the transcript arrives, the turn is committed and the in-flight LLM and TTS work is cancelled. The assistant message is stored with `interrupted=true` and only the text actually spoken, and the full generated text is kept in `metrics.generated_text`.
- **False interruptions.** With `resume_false_interruption`, if no real words follow within 1.2 s (a cough, background noise), the agent resumes where it paused.
- **Backchannels.**
  - If the user says "ừ", "đúng rồi" or "yeah" while the agent is speaking, `LocalSTT` returns an empty transcript. LiveKit therefore treats it as a false interruption and resumes the agent's sentence, and nothing is stored.
  - The same words said after the agent finished (for example, answering "Kể tiếp nhé?") are a real turn.
- LiveKit's "adaptive" interruption mode needs LiveKit Cloud inference, so it is not used.

## Language handling

- Whisper runs a single decode pass with language ID restricted to vi/en. A Vietnamese initial prompt keeps English loanwords intact in Vietnamese sentences ("meeting với team để review cái project mới" transcribes exactly).
- Settings → Voice → Recognition language can force vi or en.
- The reply language follows the user's latest turn (`services/companion/language.py`). Mixed input gets a reply in its dominant language, with natural code-switching allowed.
- One VieNeu voice speaks both languages. English sounds Vietnamese-accented (documented limitation).

## Latency budget (M1 Pro, measured)

| Stage | Time |
|---|---|
| VAD end-of-speech (min silence) | 0.4 s |
| Endpointing `min_delay` (medium) | 0.5 s, overlapping with STT |
| STT (Whisper large-v3-turbo, MLX) | 0.65–0.75 s |
| LLM time to first token | DeepSeek network + generation (not yet measured; the scripted LLM takes 50–90 ms) |
| TTS first audio | 150–260 ms |
| **Agent-measured end of speech → first audio** | **1.31–1.44 s** with the scripted LLM |
| Measured at the remote participant | 1.7–2.0 s |

Whisper's padded 30 s window makes STT a fixed cost of about 0.65 s, even for one word. Options for lowering latency:
- A streaming ASR model (for example a Vietnamese Zipformer). The STT plugin is swappable.
- Enabling `preemptive_generation`. It is disabled now because the non-streaming STT gives no interim transcripts to act on.
- Lowering Pause patience.

Per-turn metrics (`stt_ms`, `retrieval_ms`, `llm_ttft_ms`, LiveKit's `e2e_latency`, `tts_node_ttfb`) are logged as `voice_turn` events, stored on the message, and shown in the browser at `?debug=1`.

## Console mode

`make console` (`python -m voice_agent.agent console`) runs the full pipeline with your local mic and speakers, with no LiveKit server or browser. It talks as the user `CONSOLE_USER_EMAIL` (default `console@local.test`, created on first use). LiveKit marks the in-process console command as deprecated in favour of `lk agent console`, but it still works in 1.9.
