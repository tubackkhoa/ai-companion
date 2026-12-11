"""Local inference server: STT, TTS and embeddings on the host GPU/CPU.

Run: `uv run python -m inference.server` (binds 127.0.0.1:8100 by default).
All model calls run in worker threads so the event loop never blocks; TTS audio is streamed as raw
PCM16 mono while it is being generated.
"""

from __future__ import annotations

import asyncio
import platform
import secrets
import sys
import threading
import time
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app.core.logging import configure_logging, get_logger
from inference.audio import float_to_pcm16, pcm16_to_float, resample, wav_bytes
from inference.config import get_inference_settings
from inference.stt.base import hallucination_reason

log = get_logger("inference")


class Engines:
    stt = None
    tts = None
    embed = None
    # MLX and the ONNX TTS engine each get a dedicated thread (MLX streams are per-thread).
    stt_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stt")
    tts_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tts")
    embed_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="embed")
    load_lock = threading.Lock()


E = Engines()


def _load(which: str):
    s = get_inference_settings()
    with E.load_lock:
        if which == "stt" and E.stt is None:
            langs = [x.strip() for x in s.stt_languages.split(",") if x.strip()]
            t0 = time.perf_counter()
            if s.stt_engine == "mlx_whisper":
                if sys.platform != "darwin" or platform.machine() != "arm64":
                    raise RuntimeError(
                        "STT_ENGINE=mlx_whisper needs Apple Silicon. On Linux set STT_ENGINE=faster_whisper and "
                        "STT_MODEL=mobiuslabsgmbh/faster-whisper-large-v3-turbo in .env"
                    )
                if not s.stt_model.startswith("mlx-community/") and "mlx" not in s.stt_model.lower():
                    raise RuntimeError(f"STT_MODEL={s.stt_model!r} is not an MLX model; use mlx-community/whisper-large-v3-turbo")
                from inference.stt.mlx_whisper_engine import MlxWhisperSTT

                E.stt = MlxWhisperSTT(s.stt_model, languages=langs, vi_prompt=s.stt_vi_prompt)
            else:
                if s.stt_model.startswith("mlx-community/"):
                    raise RuntimeError(
                        f"STT_MODEL={s.stt_model!r} is an MLX model; faster_whisper needs a CTranslate2 model such as "
                        "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
                    )
                from inference.stt.faster_whisper_engine import FasterWhisperSTT

                E.stt = FasterWhisperSTT(s.stt_model, device=s.stt_device, languages=langs, vi_prompt=s.stt_vi_prompt)
            log.info("stt_loaded", engine=s.stt_engine, model=s.stt_model, s=round(time.perf_counter() - t0, 1))
        elif which == "tts" and E.tts is None:
            from inference.tts.vieneu_engine import VieNeuTTS

            t0 = time.perf_counter()
            E.tts = VieNeuTTS(s.tts_model_dir, default_voice=s.tts_default_voice, threads=s.tts_threads, watermark=s.tts_watermark)
            log.info("tts_loaded", engine="vieneu", s=round(time.perf_counter() - t0, 1))
        elif which == "embed" and E.embed is None:
            from inference.embeddings import LocalEmbedder

            t0 = time.perf_counter()
            E.embed = LocalEmbedder(s.embedding_model, device=s.embedding_device)
            log.info("embed_loaded", model=s.embedding_model, dim=E.embed.dim, device=E.embed.device, s=round(time.perf_counter() - t0, 1))
    return getattr(E, which)


async def _ensure(which: str, pool: ThreadPoolExecutor):
    eng = getattr(E, which)
    if eng is None:
        eng = await asyncio.get_running_loop().run_in_executor(pool, _load, which)
    return eng


@asynccontextmanager
async def lifespan(_app: FastAPI):
    configure_logging()
    s = get_inference_settings()
    pools = {"stt": E.stt_pool, "tts": E.tts_pool, "embed": E.embed_pool}
    wanted = [w.strip() for w in s.inference_preload.split(",") if w.strip() in pools]
    await asyncio.gather(*(_ensure(w, pools[w]) for w in wanted))
    log.info("inference_ready", loaded=wanted)
    yield


app = FastAPI(title="Companion local inference", lifespan=lifespan, docs_url=None, redoc_url=None)


def require_key(request: Request) -> None:
    key = get_inference_settings().inference_api_key
    if not key:
        return
    auth = request.headers.get("authorization", "")
    if not secrets.compare_digest(auth, f"Bearer {key}"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid inference key")


@app.get("/health")
async def health() -> dict:
    return {"status": "ok", "stt": E.stt is not None, "tts": E.tts is not None, "embed": E.embed is not None}


# ── STT ──────────────────────────────────────────────────────────────────────
@app.post("/stt", dependencies=[Depends(require_key)])
async def stt(request: Request, sample_rate: int = Query(16000, ge=8000, le=48000),
              language: str | None = Query(None, max_length=8)) -> dict:
    """Body: raw PCM16 mono little-endian. Returns transcript + detected language."""
    body = await request.body()
    if len(body) < 2 or len(body) > sample_rate * 2 * 120:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "audio must be between 0 and 120 s")
    engine = await _ensure("stt", E.stt_pool)
    audio = resample(pcm16_to_float(body), sample_rate, 16000)
    rms = float((audio.astype("float64") ** 2).mean() ** 0.5) if audio.size else 0.0
    if rms < 0.002:  # digital silence / near-silence: Whisper would hallucinate ("you", "Cảm ơn các bạn")
        return {"text": "", "language": language, "language_prob": None, "avg_logprob": None, "no_speech_prob": None,
                "duration_s": len(audio) / 16000, "filtered": "silence", "latency_ms": 0.0}
    t0 = time.perf_counter()
    tr = await asyncio.get_running_loop().run_in_executor(
        E.stt_pool, lambda: engine.transcribe(audio, language_hint=language if language not in (None, "", "auto") else None)
    )
    reason = hallucination_reason(tr)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    log.info("stt", ms=ms, audio_s=round(tr.duration_s, 2), language=tr.language, filtered=reason)
    return {
        "text": "" if reason else tr.text,
        "language": tr.language,
        "language_prob": tr.language_prob,
        "avg_logprob": tr.avg_logprob,
        "no_speech_prob": tr.no_speech_prob,
        "duration_s": tr.duration_s,
        "filtered": reason,
        "latency_ms": ms,
    }


# ── TTS ──────────────────────────────────────────────────────────────────────
class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    voice: str | None = Field(default=None, max_length=80)
    speed: float = Field(default=1.0, ge=0.7, le=1.4)
    format: Literal["wav", "pcm"] = "wav"


async def _tts_iter(body: TTSIn) -> AsyncIterator[bytes]:
    engine = await _ensure("tts", E.tts_pool)
    loop = asyncio.get_running_loop()
    q: asyncio.Queue[bytes | BaseException | None] = asyncio.Queue(maxsize=64)
    stop = threading.Event()

    def produce() -> None:
        try:
            for chunk in engine.synthesize_stream(body.text, voice=body.voice, speed=body.speed):
                if stop.is_set():
                    break
                asyncio.run_coroutine_threadsafe(q.put(float_to_pcm16(chunk)), loop).result()
        except BaseException as e:  # noqa: BLE001
            asyncio.run_coroutine_threadsafe(q.put(e), loop).result()
        finally:
            asyncio.run_coroutine_threadsafe(q.put(None), loop).result()

    fut = loop.run_in_executor(E.tts_pool, produce)
    t0 = time.perf_counter()
    first = True
    try:
        while True:
            item = await q.get()
            if item is None:
                break
            if isinstance(item, BaseException):
                raise item
            if first:
                log.info("tts_first_audio", ms=round((time.perf_counter() - t0) * 1000, 1), chars=len(body.text))
                first = False
            yield item
    finally:
        stop.set()  # client disconnected / barge-in → stop generating
        while not q.empty():  # unblock the producer; it exits at its next stop check
            q.get_nowait()
        _ = fut


@app.post("/tts/stream", dependencies=[Depends(require_key)])
async def tts_stream(body: TTSIn) -> StreamingResponse:
    engine = await _ensure("tts", E.tts_pool)
    return StreamingResponse(_tts_iter(body), media_type="application/octet-stream",
                             headers={"X-Sample-Rate": str(engine.sample_rate), "X-Channels": "1", "Cache-Control": "no-store"})


@app.post("/tts", dependencies=[Depends(require_key)])
async def tts_full(body: TTSIn) -> Response:
    engine = await _ensure("tts", E.tts_pool)
    pcm = b"".join([c async for c in _tts_iter(body)])
    if body.format == "pcm":
        return Response(pcm, media_type="application/octet-stream", headers={"X-Sample-Rate": str(engine.sample_rate)})
    return Response(wav_bytes(pcm, engine.sample_rate), media_type="audio/wav")


@app.get("/voices", dependencies=[Depends(require_key)])
async def voices() -> dict:
    engine = await _ensure("tts", E.tts_pool)
    return {"voices": engine.voices(), "default": engine.default_voice(), "available": True, "engine": engine.name,
            "sample_rate": engine.sample_rate}


# ── Embeddings ───────────────────────────────────────────────────────────────
class EmbedIn(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=64)
    kind: Literal["query", "document"] = "document"


@app.post("/embed", dependencies=[Depends(require_key)])
async def embed(body: EmbedIn) -> dict:
    engine = await _ensure("embed", E.embed_pool)
    texts = [t[:4000] for t in body.texts]
    t0 = time.perf_counter()
    vecs = await asyncio.get_running_loop().run_in_executor(E.embed_pool, engine.embed, texts)
    log.debug("embed", n=len(texts), ms=round((time.perf_counter() - t0) * 1000, 1))
    return {"embeddings": vecs, "dim": engine.dim, "model": engine.model_name}


def main() -> None:
    import uvicorn

    s = get_inference_settings()
    uvicorn.run("inference.server:app", host=s.inference_host, port=s.inference_port, log_level="warning")


if __name__ == "__main__":
    main()
