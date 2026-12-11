"""faster-whisper (CTranslate2) — CUDA on Linux/NVIDIA, CPU elsewhere."""

from __future__ import annotations

import numpy as np

from inference.stt.base import Transcript


class FasterWhisperSTT:
    name = "faster_whisper"

    def __init__(self, model: str, *, device: str = "auto", languages: list[str], vi_prompt: str | None = None) -> None:
        from faster_whisper import WhisperModel

        if device == "auto":
            try:
                import ctranslate2

                device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
            except Exception:  # noqa: BLE001
                device = "cpu"
        compute = "float16" if device == "cuda" else "int8"
        self.model = WhisperModel(model, device=device, compute_type=compute)
        self.languages = languages
        self.vi_prompt = vi_prompt

    def transcribe(self, audio_16k: np.ndarray, *, language_hint: str | None) -> Transcript:
        hint = language_hint if language_hint in self.languages else None
        lang_prob = None
        if hint is None:
            lang, prob, all_probs = self.model.detect_language(audio_16k)
            allowed = {k: v for k, v in (all_probs or []) if k in self.languages}
            hint = max(allowed, key=allowed.__getitem__) if allowed else lang
            lang_prob = allowed.get(hint, prob)
        segments, info = self.model.transcribe(
            audio_16k, language=hint, beam_size=1, condition_on_previous_text=False, without_timestamps=True,
            initial_prompt=self.vi_prompt if hint == "vi" else None, vad_filter=False,
        )
        segs = list(segments)
        text = "".join(s.text for s in segs).strip()
        avg = float(np.mean([s.avg_logprob for s in segs])) if segs else None
        nsp = float(np.max([s.no_speech_prob for s in segs])) if segs else None
        return Transcript(text=text, language=info.language, language_prob=lang_prob, avg_logprob=avg, no_speech_prob=nsp,
                          duration_s=len(audio_16k) / 16000,
                          segments=[{"start": s.start, "end": s.end, "text": s.text} for s in segs])
