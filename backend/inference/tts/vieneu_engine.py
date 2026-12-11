"""VieNeu-TTS v3 Turbo (Apache-2.0): 48 kHz, Vietnamese + English + code-switching via sea-g2p,
frame-level streaming. On Apple Silicon it runs on CPU via ONNX Runtime (measured on M1 Pro:
~150 ms to first audio, RTF ≈ 0.28). Known limitation (documented by the model authors): English is
pronounced with a Vietnamese accent and is less stable than Vietnamese.

Workaround: onnxruntime ≥1.20 refuses ONNX external-data files reached through the Hugging Face
cache's symlinks ("External data path ... escapes model directory"). We copy fetched artifacts into
a real directory under data/models/hf-materialized before the engine opens them.
"""

from __future__ import annotations

import hashlib
import shutil
import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from inference.audio import wsola_stretch

_MATERIALIZED = Path(__file__).resolve().parents[3] / "data" / "models" / "hf-materialized"
_patch_lock = threading.Lock()
_patched = False


def _patch_vieneu_fetch() -> None:
    global _patched
    with _patch_lock:
        if _patched:
            return
        from vieneu._v3_turbo_engine import onnx_runtime_lite as orl

        orig = orl.OnnxV3LiteEngine._fetch

        def _fetch(repo, files, subfolder):
            src = Path(orig(repo, files, subfolder))
            dst = _MATERIALIZED / hashlib.sha1(str(src).encode()).hexdigest()[:12]
            if not dst.exists():
                tmp = dst.with_name(dst.name + ".tmp")
                shutil.rmtree(tmp, ignore_errors=True)
                shutil.copytree(src, tmp, symlinks=False)
                tmp.rename(dst)
            return dst

        orl.OnnxV3LiteEngine._fetch = staticmethod(_fetch)
        _patched = True


def ensure_model_dir(model_dir: str) -> Path:
    """Return a real (non-symlinked) copy of the VieNeu-TTS-v3-Turbo snapshot."""
    p = Path(model_dir)
    if (p / "onnx_update").is_dir():
        return p
    from huggingface_hub import snapshot_download

    src = Path(snapshot_download("pnnbao-ump/VieNeu-TTS-v3-Turbo"))
    p.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, p, symlinks=False, dirs_exist_ok=True)
    return p


class VieNeuTTS:
    name = "vieneu"
    sample_rate = 48_000

    def __init__(self, model_dir: str, *, default_voice: str, threads: int = 0, watermark: bool = True) -> None:
        _patch_vieneu_fetch()
        from vieneu import Vieneu

        d = ensure_model_dir(model_dir)
        self.tts = Vieneu("v3turbo", backbone_repo=str(d), onnx_dir=str(d / "onnx_update"), threads=threads)
        self.watermark = watermark
        names = [n for _, n in self.tts.list_preset_voices()]
        self._default = default_voice if default_voice in names else (names[0] if names else None)
        self._lock = threading.Lock()  # ONNX/CPU engine serves one stream at a time
        # warm-up
        for _ in self.synthesize_stream("Xin chào.", voice=None):
            pass

    def voices(self) -> list[dict]:
        out = []
        for label, name in self.tts.list_preset_voices():
            desc = label.replace("⭐", "").strip()
            parts = [p.strip() for p in desc.split("—", 1)[-1].split("·")]
            out.append({
                "id": name,
                "name": name,
                "gender": "female" if parts and parts[0].startswith("Nữ") else "male",
                "accent": parts[1] if len(parts) > 1 else None,  # Bắc / Trung / Nam
                "style": parts[2] if len(parts) > 2 else None,
                "featured": label.startswith("⭐"),
            })
        return out

    def default_voice(self) -> str:
        return self._default or ""

    def resolve_voice(self, voice: str | None) -> str | None:
        if voice:
            resolved = self.tts.resolve_voice_name(voice) if hasattr(self.tts, "resolve_voice_name") else voice
            if resolved:
                return resolved
        return self._default

    def synthesize_stream(self, text: str, *, voice: str | None, speed: float = 1.0) -> Iterator[np.ndarray]:
        voice_name = self.resolve_voice(voice)
        with self._lock:
            preset = self.tts.get_preset_voice(voice_name) if voice_name else None
            gen = self.tts.infer_stream(text, voice=preset, apply_watermark=self.watermark)
            if abs(speed - 1.0) < 0.02:
                for chunk in gen:
                    yield chunk.astype(np.float32, copy=False)
            else:
                # Rate change needs context; stretch per synthesized text chunk (sentence-sized).
                buf = [c.astype(np.float32, copy=False) for c in gen]
                if buf:
                    yield wsola_stretch(np.concatenate(buf), speed, self.sample_rate)
