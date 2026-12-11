"""LiveKit TTS plugin backed by the local inference server (VieNeu-TTS v3 Turbo, 48 kHz).

The server streams raw PCM16 while generating, so first audio arrives before the sentence is fully
synthesized. Wrapped in `tts.StreamAdapter` with a sentence tokenizer, so speech starts with the
first sentence of the LLM reply while the rest is still being generated."""

from __future__ import annotations

import uuid

import httpx
from livekit.agents import APIConnectionError, APIConnectOptions, APIStatusError, tts
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS

from app.services.companion.response_style import to_speakable
from voice_agent.state import VoiceState

SAMPLE_RATE = 48_000


class LocalTTS(tts.TTS):
    def __init__(self, *, base_url: str, api_key: str, state: VoiceState, timeout_s: float = 30.0) -> None:
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=SAMPLE_RATE, num_channels=1)
        self._state = state
        self._client = httpx.AsyncClient(
            base_url=base_url, timeout=httpx.Timeout(timeout_s, connect=3.0),
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
        )

    @property
    def model(self) -> str:
        return "vieneu-tts-v3-turbo"

    @property
    def provider(self) -> str:
        return "local"

    def synthesize(self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS) -> tts.ChunkedStream:
        return LocalChunkedStream(tts=self, input_text=text, conn_options=conn_options)

    async def aclose(self) -> None:
        await self._client.aclose()


class LocalChunkedStream(tts.ChunkedStream):
    def __init__(self, *, tts: LocalTTS, input_text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._local: LocalTTS = tts

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        text = to_speakable(self._input_text).strip()
        output_emitter.initialize(request_id=uuid.uuid4().hex, sample_rate=SAMPLE_RATE, num_channels=1, mime_type="audio/pcm")
        if not text:
            output_emitter.flush()
            return
        st = self._local._state
        payload = {"text": text, "voice": st.voice, "speed": st.speed, "format": "pcm"}
        carry = b""
        try:
            async with self._local._client.stream("POST", "/tts/stream", json=payload) as r:
                if r.status_code >= 400:
                    body = (await r.aread())[:200].decode(errors="replace")
                    raise APIStatusError("local TTS error", status_code=r.status_code, body=body)
                async for chunk in r.aiter_bytes():
                    data = carry + chunk
                    cut = len(data) - (len(data) % 2)  # keep PCM16 samples aligned
                    if cut:
                        output_emitter.push(data[:cut])
                    carry = data[cut:]
        except httpx.TimeoutException as e:
            raise APIConnectionError("local TTS timed out") from e
        except httpx.HTTPError as e:
            raise APIConnectionError(f"local TTS unreachable: {type(e).__name__}") from e
        output_emitter.flush()
