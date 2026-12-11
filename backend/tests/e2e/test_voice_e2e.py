"""End-to-end voice tests against a real LiveKit server, the local inference server (Whisper +
VieNeu) and a real AgentSession. The LLM is the scripted fake so results are deterministic and the
test needs no API key.

Requires: `make infra` (LiveKit, Postgres, Redis) and `make inference` running.
Run: `uv run pytest -m e2e -s tests/e2e`.
"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from app.core.config import get_settings

pytestmark = [pytest.mark.e2e, pytest.mark.integration]
BACKEND = Path(__file__).resolve().parents[2]


def _up(url: str) -> bool:
    try:
        return httpx.get(url, timeout=1).status_code == 200
    except httpx.HTTPError:
        return False


def _warm_inference(s) -> None:
    """Exercise STT + TTS once so the first measured turn doesn't pay MLX graph compilation /
    ONNX session warm-up for new input shapes."""
    from tests.e2e.voice_client import SR, speech

    headers = {"Authorization": f"Bearer {s.inference_api_key}"} if s.inference_api_key else {}
    pcm = speech("Xin chào, hôm nay trời đẹp quá.").tobytes()
    with httpx.Client(base_url=s.inference_url, headers=headers, timeout=60) as c:
        for _ in range(2):
            c.post("/stt", params={"sample_rate": SR}, content=pcm).raise_for_status()
        with c.stream("POST", "/tts/stream", json={"text": "Chào bạn, mình là Mai nè."}) as r:
            r.raise_for_status()
            for _ in r.iter_bytes():
                pass


def _livekit_up() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 7880), timeout=0.5):
            return True
    except OSError:
        return False


@pytest.fixture(scope="module")
def agent_worker():
    s = get_settings()
    if not _livekit_up() or not _up(f"{s.inference_url}/health"):
        pytest.skip("LiveKit server and inference server must be running")
    _warm_inference(s)
    name = f"companion-e2e-{uuid.uuid4().hex[:6]}"
    env = {
        **os.environ,
        "LIVEKIT_AGENT_NAME": name,
        "DATABASE_URL": s.database_url,  # conftest points this at the test DB
        "REDIS_URL": s.redis_url,
        "LLM_PROVIDER": "fake",
        "VISION_PROVIDER": "fake",
        "EMBEDDING_PROVIDER": "hash",
        "AGENT_NUM_IDLE_PROCESSES": "1",
        "LOG_LEVEL": "INFO",
    }
    log_path = Path(os.environ.get("E2E_AGENT_LOG", "/tmp/companion-e2e-agent.log"))
    log = open(log_path, "w")  # noqa: SIM115
    proc = subprocess.Popen([sys.executable, "-m", "voice_agent.agent", "start"], cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
    deadline = time.time() + 60
    while time.time() < deadline:
        if "registered worker" in log_path.read_text(errors="ignore"):
            break
        if proc.poll() is not None:
            pytest.fail(f"agent exited early, see {log_path}")
        time.sleep(0.5)
    else:
        proc.terminate()
        pytest.fail(f"agent did not register, see {log_path}")
    os.environ["LIVEKIT_AGENT_NAME"] = name
    get_settings.cache_clear()
    yield name
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    log.close()


@pytest_asyncio.fixture
async def voice_user(clean_db, agent_worker):
    from app.database.session import session_scope
    from app.models import User
    from app.repositories.conversations import create_conversation

    async with session_scope() as db:
        u = User(email=f"voice-{uuid.uuid4().hex[:6]}@test.local", password_hash="x", display_name="Tú")
        db.add(u)
        await db.flush()
        from app.repositories.settings import get_or_create_profile

        p = await get_or_create_profile(db, u.id)
        p.preferred_name = "Tú"
        conv = await create_conversation(db, u.id)
        return u.id, conv.id


async def _messages(user_id, conv_id):
    from app.database.session import session_scope
    from app.repositories.conversations import list_messages

    async with session_scope() as db:
        return await list_messages(db, user_id, conv_id)


def _cer(ref: str, hyp: str) -> float:
    import jiwer

    norm = lambda s: " ".join("".join(c for c in s.lower() if c.isalnum() or c.isspace()).split())  # noqa: E731
    return jiwer.cer(norm(ref), norm(hyp))


async def test_voice_turn_latency_transcript_and_persistence(voice_user):
    from tests.e2e.voice_client import connect, speech

    user_id, conv_id = voice_user
    probe = await connect(user_id, conv_id)
    try:
        await probe.wait_agent_speaking(after=0, timeout=20)  # greeting
        await probe.wait_agent_quiet()
        said = "Hôm nay mình đi làm hơi mệt, nhưng tối nay mình sẽ đi xem phim."
        t_end = await probe.play(speech(said))
        t_first = await probe.wait_agent_speaking(after=t_end, timeout=15)
        latency = t_first - t_end
        print(f"\n[e2e] end-of-speech → first agent audio: {latency * 1000:.0f} ms")
        await probe.wait_agent_quiet()
        assert latency < 3.0

        user_tx = [t for t in probe.transcripts if t["from"] != probe.agent_identity and t["text"].strip()]
        assert user_tx and _cer(said, user_tx[-1]["text"]) < 0.15, user_tx
        agent_tx = [t["text"] for t in probe.transcripts if t["from"] == probe.agent_identity]
        assert any("Mình nghe nè" in t for t in agent_tx), agent_tx

        await asyncio.sleep(1.0)
        msgs = await _messages(user_id, conv_id)
        roles = [(m.role, m.modality) for m in msgs]
        assert ("user", "voice") in roles and ("assistant", "voice") in roles
        assert any(m.metrics and "stt_ms" in m.metrics for m in msgs if m.role == "user")
    finally:
        await probe.room.disconnect()


async def test_barge_in_stops_agent_quickly(voice_user):
    from tests.e2e.voice_client import connect, speech

    user_id, conv_id = voice_user
    probe = await connect(user_id, conv_id)
    try:
        await probe.wait_agent_speaking(after=0, timeout=20)
        await probe.wait_agent_quiet()
        t_end = await probe.play(speech("Kể chuyện cho mình nghe đi."))
        t_story = await probe.wait_agent_speaking(after=t_end, timeout=15)
        await probe.keep_silent(2.0)  # let the story play
        t_interrupt = time.time()
        t_question_end = await probe.play(speech("Khoan đã, dừng lại một chút, mình muốn hỏi cái khác."))
        # agent audio must stop shortly after the user starts talking
        stopped = None
        for t0, t1 in probe.speaking_intervals():
            if t0 <= t_interrupt <= t1 + 0.2:
                stopped = t1
        stop_latency = (stopped - t_interrupt) if stopped else 0.0
        print(f"\n[e2e] barge-in → agent audio stopped after {stop_latency * 1000:.0f} ms")
        assert stop_latency < 1.2
        assert t_story < t_interrupt
        # Audio pauses on VAD immediately; the turn is committed (and the story marked
        # interrupted) once the transcript lands, after which the agent answers the new question.
        await probe.wait_agent_speaking(after=t_question_end, timeout=15)
        await probe.wait_agent_quiet(timeout=30)
        await asyncio.sleep(1.0)
        msgs = await _messages(user_id, conv_id)
        story = [m for m in msgs if m.role == "assistant" and m.content.startswith("Ngày xửa")]
        assert story and story[0].interrupted
    finally:
        await probe.room.disconnect()


async def test_backchannel_does_not_interrupt(voice_user):
    from tests.e2e.voice_client import connect, speech

    user_id, conv_id = voice_user
    probe = await connect(user_id, conv_id)
    try:
        await probe.wait_agent_speaking(after=0, timeout=20)
        await probe.wait_agent_quiet()
        t_end = await probe.play(speech("Kể chuyện cho mình nghe đi."))
        await probe.wait_agent_speaking(after=t_end, timeout=15)
        await probe.keep_silent(2.0)
        t_bc = time.time()
        await probe.play(speech("Ừ, ừ, đúng rồi."))
        await probe.keep_silent(7.0)
        # the agent keeps talking (resumes after the false-interruption timeout)
        resumed = probe.agent_audio_between(t_bc + 2.0, t_bc + 8.0)
        print(f"\n[e2e] agent audio after backchannel: {resumed:.1f}s; events={[e['type'] for e in probe.events]}")
        assert resumed > 2.0
        await probe.wait_agent_quiet(timeout=40)
        await asyncio.sleep(1.0)
        msgs = await _messages(user_id, conv_id)
        user_texts = [m.content for m in msgs if m.role == "user"]
        assert not any("đúng rồi" in t.lower() for t in user_texts), user_texts
    finally:
        await probe.room.disconnect()


async def test_mid_sentence_pause_is_not_end_of_turn(voice_user):
    from tests.e2e.voice_client import connect, silence, speech

    user_id, conv_id = voice_user
    probe = await connect(user_id, conv_id)
    try:
        await probe.wait_agent_speaking(after=0, timeout=20)
        await probe.wait_agent_quiet()
        part1, part2 = "Cuối tuần này mình định là", "đi Đà Lạt chơi với mấy đứa bạn."
        t1 = await probe.play(speech(part1))
        await probe.play(silence(1.1))  # natural thinking pause
        t2_start = time.time()
        t2 = await probe.play(speech(part2))
        early = probe.agent_audio_between(t1, t2_start + 0.3)
        print(f"\n[e2e] agent audio during the pause: {early:.2f}s")
        assert early < 0.1, "agent replied during a mid-sentence pause"
        await probe.wait_agent_speaking(after=t2, timeout=15)
        await probe.wait_agent_quiet()
        await asyncio.sleep(1.0)
        users = [m.content for m in await _messages(user_id, conv_id) if m.role == "user"]
        assert len(users) == 1 and "Lạt" in users[0] and "định" in users[0], users
    finally:
        await probe.room.disconnect()


async def test_english_turn_gets_english_reply(voice_user):
    from tests.e2e.voice_client import connect, speech

    user_id, conv_id = voice_user
    probe = await connect(user_id, conv_id)
    try:
        await probe.wait_agent_speaking(after=0, timeout=20)
        await probe.wait_agent_quiet()
        t_end = await probe.play(speech("I had a really long day at work today.", voice="Samantha"))
        await probe.wait_agent_speaking(after=t_end, timeout=15)
        await probe.wait_agent_quiet()
        agent_tx = [t["text"] for t in probe.transcripts if t["from"] == probe.agent_identity]
        assert any("I'm listening" in t for t in agent_tx), agent_tx
    finally:
        await probe.room.disconnect()
