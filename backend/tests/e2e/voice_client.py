"""Scripted LiveKit participant for end-to-end voice tests.

Joins a room as a "user", dispatches the companion agent with signed metadata, publishes
pre-recorded speech (macOS `say` voices: Linh for Vietnamese, Samantha for English — independent of
the TTS under test), records the agent's audio with timestamps, and collects transcripts.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import numpy as np
from livekit import api, rtc

from app.core.config import get_settings

SR = 48000
FRAME = 480  # 10 ms
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "audio"


def speech(text: str, voice: str = "Linh", rate: int | None = None) -> np.ndarray:
    """Synthesize test speech with macOS `say` (cached under tests/fixtures/audio)."""
    FIXTURES.mkdir(parents=True, exist_ok=True)
    key = uuid.uuid5(uuid.NAMESPACE_URL, f"{voice}|{rate}|{text}").hex[:16]
    raw = FIXTURES / f"{voice.lower()}_{key}.s16"
    if not raw.exists():
        if shutil.which("say") is None:  # Linux: the committed fixtures cover every phrase the tests use
            import pytest

            pytest.skip(f"speech fixture {raw.name} is not cached and macOS `say` is unavailable to create it")
        aiff = raw.with_suffix(".aiff")
        cmd = ["say", "-v", voice, "-o", str(aiff)] + (["-r", str(rate)] if rate else []) + [text]
        subprocess.run(cmd, check=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(aiff), "-ar", str(SR), "-ac", "1", "-f", "s16le", str(raw)], check=True)
        aiff.unlink(missing_ok=True)
    return np.frombuffer(raw.read_bytes(), dtype=np.int16)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SR * seconds), dtype=np.int16)


@dataclass
class VoiceProbe:
    room: rtc.Room
    source: rtc.AudioSource
    agent_audio: list[tuple[float, float]] = field(default_factory=list)  # (t, rms)
    transcripts: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    agent_identity: str | None = None

    async def play(self, samples: np.ndarray) -> float:
        """Publish audio in real time; returns wall-clock time when the last sample was sent."""
        t_next = time.perf_counter()
        for i in range(0, len(samples), FRAME):
            chunk = samples[i : i + FRAME]
            if len(chunk) < FRAME:
                chunk = np.pad(chunk, (0, FRAME - len(chunk)))
            frame = rtc.AudioFrame(chunk.tobytes(), SR, 1, FRAME)
            await self.source.capture_frame(frame)
            t_next += FRAME / SR
            await asyncio.sleep(max(0.0, t_next - time.perf_counter()))
        return time.time()

    async def keep_silent(self, seconds: float) -> None:
        await self.play(silence(seconds))

    def speaking_intervals(self, threshold: float = 0.01, gap: float = 0.35) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for t, rms in self.agent_audio:
            if rms < threshold:
                continue
            if out and t - out[-1][1] <= gap:
                out[-1] = (out[-1][0], t)
            else:
                out.append((t, t))
        return out

    def first_agent_audio_after(self, t0: float, threshold: float = 0.01) -> float | None:
        for t, rms in self.agent_audio:
            if t > t0 and rms >= threshold:
                return t
        return None

    def agent_audio_between(self, t0: float, t1: float, threshold: float = 0.01) -> float:
        """Seconds of audible agent audio in [t0, t1]."""
        return sum(0.01 for t, rms in self.agent_audio if t0 <= t <= t1 and rms >= threshold)

    async def wait_agent_quiet(self, quiet_for: float = 1.2, timeout: float = 30.0) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            loud = [t for t, rms in self.agent_audio[-400:] if rms >= 0.01]
            if (not loud or time.time() - loud[-1] > quiet_for) and self.agent_audio:
                return
            await self.keep_silent(0.2)
        raise TimeoutError("agent kept talking")

    async def wait_agent_speaking(self, after: float, timeout: float = 20.0) -> float:
        deadline = time.time() + timeout
        while time.time() < deadline:
            t = self.first_agent_audio_after(after)
            if t:
                return t
            await self.keep_silent(0.1)
        raise TimeoutError("agent did not speak")


async def connect(user_id: uuid.UUID, conversation_id: uuid.UUID) -> VoiceProbe:
    s = get_settings()
    room_name = f"e2e-{secrets.token_hex(5)}"
    meta = json.dumps({"user_id": str(user_id), "conversation_id": str(conversation_id)})
    token = (
        api.AccessToken(s.livekit_api_key, s.livekit_api_secret)
        .with_identity(f"user-{user_id}")
        .with_ttl(timedelta(minutes=10))
        .with_grants(api.VideoGrants(room_join=True, room=room_name))
        .with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=s.livekit_agent_name, metadata=meta)]))
        .to_jwt()
    )
    room = rtc.Room()
    source = rtc.AudioSource(SR, 1)
    probe = VoiceProbe(room=room, source=source)

    @room.on("track_subscribed")
    def _on_track(track: rtc.Track, pub, participant: rtc.RemoteParticipant) -> None:
        if track.kind != rtc.TrackKind.KIND_AUDIO:
            return
        probe.agent_identity = participant.identity

        async def _consume() -> None:
            stream = rtc.AudioStream(track, sample_rate=SR, num_channels=1)
            async for ev in stream:
                data = np.frombuffer(bytes(ev.frame.data), dtype=np.int16).astype(np.float32) / 32768.0
                probe.agent_audio.append((time.time(), float(np.sqrt(np.mean(data**2))) if data.size else 0.0))

        asyncio.ensure_future(_consume())

    @room.on("data_received")
    def _on_data(pkt: rtc.DataPacket) -> None:
        if pkt.topic == "companion.events":
            probe.events.append(json.loads(pkt.data))

    async def _on_transcription(reader: rtc.TextStreamReader, participant_identity: str) -> None:
        text = await reader.read_all()
        attrs = reader.info.attributes or {}
        probe.transcripts.append({"from": participant_identity, "text": text, "final": attrs.get("lk.transcription_final"),
                                  "t": time.time()})

    room.register_text_stream_handler("lk.transcription", lambda r, pid: asyncio.ensure_future(_on_transcription(r, pid)))
    await room.connect(s.livekit_url, token)
    track = rtc.LocalAudioTrack.create_audio_track("mic", source)
    await room.local_participant.publish_track(track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
    return probe
