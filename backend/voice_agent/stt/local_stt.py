"""LiveKit STT plugin backed by the local inference server (Whisper large-v3-turbo).

Non-streaming: LiveKit's `stt.StreamAdapter` segments speech with Silero VAD and sends each
segment here. Language is identified per utterance (restricted to vi/en), so users can switch
languages mid-conversation; code-switched utterances keep English words in Latin script."""

from __future__ import annotations

import time
import uuid

import httpx
import numpy as np
from livekit import rtc
from livekit.agents import APIConnectionError, APIConnectOptions, APIStatusError, stt, utils
from livekit.agents.language import LanguageCode
from livekit.agents.types import NOT_GIVEN, NotGivenOr

from app.core.logging import get_logger
from voice_agent.state import VoiceState
from voice_agent.turn_detection.backchannel import is_backchannel

log = get_logger("voice.stt")


class LocalSTT(stt.STT):
    def __init__(self, *, base_url: str, api_key: str, state: VoiceState, timeout_s: float = 15.0) -> None:
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self._state = state
        self._client = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_s, headers={"Authorization": f"Bearer {api_key}"} if api_key else {}
        )

    @property
    def model(self) -> str:
        return "whisper-large-v3-turbo"

    @property
    def provider(self) -> str:
        return "local"

    async def _recognize_impl(
        self, buffer: utils.AudioBuffer, *, language: NotGivenOr[str] = NOT_GIVEN, conn_options: APIConnectOptions
    ) -> stt.SpeechEvent:
        frame: rtc.AudioFrame = rtc.combine_audio_frames(buffer)
        samples = np.frombuffer(bytes(frame.data), dtype=np.int16)
        if frame.num_channels > 1:  # downmix to mono
            samples = samples.reshape(-1, frame.num_channels).mean(axis=1).astype(np.int16)
        pcm = samples.tobytes()
        hint = self._state.stt_hint()
        overlapped = self._state.agent_is_speaking()
        t0 = time.perf_counter()
        try:
            r = await self._client.post(
                "/stt", params={"sample_rate": frame.sample_rate, **({"language": hint} if hint else {})}, content=pcm,
                timeout=conn_options.timeout,
            )
        except httpx.TimeoutException as e:
            raise APIConnectionError("local STT timed out") from e
        except httpx.HTTPError as e:
            raise APIConnectionError(f"local STT unreachable: {type(e).__name__}") from e
        if r.status_code >= 400:
            raise APIStatusError("local STT error", status_code=r.status_code, body=r.text[:200])
        data = r.json()
        ms = round((time.perf_counter() - t0) * 1000, 1)
        text = (data.get("text") or "").strip()
        lang = data.get("language") or hint or "vi"

        if text and overlapped and is_backchannel(text):
            # Listening signal while the agent talks: don't turn it into a user turn. LiveKit's
            # false-interruption timer then resumes the paused agent speech.
            self._state.ignored_backchannels += 1
            log.info("backchannel_ignored", stt_ms=ms)
            await self._state.publish({"type": "backchannel", "language": lang})
            text = ""
        if text:
            self._state.last_language = lang
            self._state.pending_user_metrics = {"stt_ms": ms, "stt_language": lang, "audio_s": data.get("duration_s")}
        log.info("stt_result", stt_ms=ms, language=lang, chars=len(text), filtered=data.get("filtered"), overlapped=overlapped)
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            request_id=uuid.uuid4().hex,
            alternatives=[stt.SpeechData(language=LanguageCode(lang), text=text,
                                         confidence=float(data.get("language_prob") or 0.0))],
        )

    async def aclose(self) -> None:
        await self._client.aclose()
        await super().aclose()
