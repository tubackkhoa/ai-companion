"""Accuracy tests for the local inference server (Whisper STT, VieNeu TTS).

Input audio is synthesised independently with macOS `say` (voices Linh / Samantha), so STT is not
graded on its own TTS. TTS is graded by round-tripping through STT.

Requires `make inference`. Run: `uv run pytest -m voice -s`.
"""

from __future__ import annotations

import io
import re
import unicodedata
import wave

import httpx
import jiwer
import numpy as np
import pytest

from app.core.config import get_settings

pytestmark = pytest.mark.voice


def _client() -> httpx.Client:
    s = get_settings()
    headers = {"Authorization": f"Bearer {s.inference_api_key}"} if s.inference_api_key else {}
    return httpx.Client(base_url=s.inference_url, headers=headers, timeout=60)


@pytest.fixture(scope="module")
def inference():
    try:
        with _client() as c:
            if c.get("/health").status_code != 200:
                raise httpx.HTTPError("unhealthy")
    except httpx.HTTPError:
        pytest.skip("inference server not running (make inference)")
    with _client() as c:
        yield c


def _norm(text: str) -> str:
    t = unicodedata.normalize("NFC", text).lower()
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _stt(c: httpx.Client, pcm: np.ndarray, sr: int, language: str | None = None) -> dict:
    params = {"sample_rate": sr, **({"language": language} if language else {})}
    r = c.post("/stt", params=params, content=pcm.astype(np.int16).tobytes())
    r.raise_for_status()
    return r.json()


CASES = [
    # (voice, text, expected language, max CER)
    ("Linh", "Hôm nay trời Hà Nội se lạnh, mình muốn đi uống cà phê với bạn.", "vi", 0.10),
    ("Linh", "Cuối tuần này bạn có rảnh không? Mình định rủ cả nhóm đi Đà Lạt.", "vi", 0.10),
    ("Samantha", "I have a job interview tomorrow morning and I'm a little nervous.", "en", 0.08),
    ("Samantha", "Can you remind me to call my mother this weekend?", "en", 0.08),
    # code-switched: Vietnamese sentence with English work vocabulary
    ("Linh", "Chiều nay mình có meeting với team để review cái project mới.", "vi", 0.20),
]


@pytest.mark.parametrize(("voice", "text", "lang", "max_cer"), CASES)
def test_stt_accuracy(inference, voice, text, lang, max_cer):
    from tests.e2e.voice_client import SR, speech

    out = _stt(inference, speech(text, voice), SR)
    cer = jiwer.cer(_norm(text), _norm(out["text"]))
    print(f"\n[stt] {voice}/{lang} cer={cer:.3f} {out.get('latency_ms', '?')}ms → {out['text']!r}")
    assert out["language"] == lang
    assert cer <= max_cer


def test_stt_silence_returns_empty(inference):
    out = _stt(inference, np.zeros(48000, dtype=np.int16), 48000)
    assert out["text"] == ""


def _wav(c: httpx.Client, text: str) -> tuple[np.ndarray, int]:
    r = c.post("/tts", json={"text": text, "format": "wav"})
    r.raise_for_status()
    with wave.open(io.BytesIO(r.content)) as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2
        sr = w.getframerate()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return pcm, sr


@pytest.mark.parametrize(
    ("text", "lang", "max_cer"),
    [
        ("Chào bạn, hôm nay bạn thấy thế nào?", "vi", 0.15),
        ("Mình nhớ là bạn thích ăn phở bò lắm mà.", "vi", 0.15),
        # VieNeu's English is Vietnamese-accented (documented limitation): looser bound
        ("Good morning, how are you today?", "en", 0.35),
    ],
)
def test_tts_roundtrip(inference, text, lang, max_cer):
    pcm, sr = _wav(inference, text)
    seconds = len(pcm) / sr
    assert sr == 48000
    assert 0.8 < seconds < 12, seconds
    assert np.abs(pcm).max() > 1000  # not silence
    out = _stt(inference, pcm, sr, language=lang)
    cer = jiwer.cer(_norm(text), _norm(out["text"]))
    print(f"\n[tts] {lang} {seconds:.1f}s cer={cer:.3f} → {out['text']!r}")
    assert cer <= max_cer


def test_tts_stream_is_chunked_pcm(inference):
    chunks, first_at = [], None
    import time

    t0 = time.perf_counter()
    with inference.stream("POST", "/tts/stream", json={"text": "Một, hai, ba. Mình đang thử giọng nói nè."}) as r:
        r.raise_for_status()
        assert r.headers["x-sample-rate"] == "48000"
        for b in r.iter_bytes():
            if b and first_at is None:
                first_at = time.perf_counter() - t0
            chunks.append(b)
    total = b"".join(chunks)
    assert len(total) % 2 == 0 and len(total) > 48000  # > 0.5 s of 16-bit audio
    print(f"\n[tts] stream first bytes after {first_at * 1000:.0f} ms, {len(total) / 96000:.1f}s audio")
    assert first_at < 1.5
