"""Audio helpers: PCM conversion, resampling, WAV encoding and WSOLA time-stretching."""

from __future__ import annotations

import io
import struct

import numpy as np


def pcm16_to_float(data: bytes) -> np.ndarray:
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0


def float_to_pcm16(x: np.ndarray) -> bytes:
    return (np.clip(x, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out or x.size == 0:
        return x.astype(np.float32, copy=False)
    import soxr

    return soxr.resample(x, sr_in, sr_out, quality="HQ").astype(np.float32)


def wav_bytes(pcm16: bytes, sample_rate: int, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    buf.write(b"RIFF" + struct.pack("<I", 36 + len(pcm16)) + b"WAVE")
    buf.write(b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, sample_rate * channels * 2, channels * 2, 16))
    buf.write(b"data" + struct.pack("<I", len(pcm16)) + pcm16)
    return buf.getvalue()


def wsola_stretch(x: np.ndarray, speed: float, sr: int) -> np.ndarray:
    """Change speaking rate without changing pitch (WSOLA). speed > 1 → faster."""
    if abs(speed - 1.0) < 0.02 or x.size < sr // 10:
        return x
    frame = int(0.03 * sr)  # 30 ms
    hop_out = frame // 2
    hop_in = int(round(hop_out * speed))
    tol = int(0.01 * sr)  # ±10 ms search
    win = np.hanning(frame).astype(np.float32)
    n_frames = max(1, (len(x) - frame - tol) // hop_in)
    out = np.zeros(n_frames * hop_out + frame, dtype=np.float32)
    norm = np.zeros_like(out)
    prev_tail = x[:frame]
    pos_in = 0
    for i in range(n_frames):
        target = pos_in
        lo, hi = max(0, target - tol), min(len(x) - frame, target + tol)
        if i > 0 and hi > lo:
            # align with the natural continuation of the previous frame
            ref = prev_tail[:hop_out] if len(prev_tail) >= hop_out else prev_tail
            best, best_score = target, -np.inf
            for cand in range(lo, hi, 4):
                seg = x[cand : cand + len(ref)]
                score = float(np.dot(seg, ref))
                if score > best_score:
                    best, best_score = cand, score
            target = best
        seg = x[target : target + frame]
        if len(seg) < frame:
            break
        o = i * hop_out
        out[o : o + frame] += seg * win
        norm[o : o + frame] += win
        prev_tail = x[target + hop_out : target + hop_out + frame]
        pos_in += hop_in
    norm[norm < 1e-6] = 1.0
    return out / norm
