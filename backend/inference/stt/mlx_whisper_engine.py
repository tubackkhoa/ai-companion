"""Whisper on Apple Silicon via MLX (Metal). Short utterances (≤30 s, the common case for voice
turns) are decoded in a single pass that also performs language identification, restricted to the
allowed languages (vi/en) — roughly half the latency of `mlx_whisper.transcribe` with auto-detect."""

from __future__ import annotations

import numpy as np

from inference.stt.base import Transcript

SR = 16000


class MlxWhisperSTT:
    name = "mlx_whisper"

    def __init__(self, model: str, *, languages: list[str], vi_prompt: str | None = None) -> None:
        import mlx.core as mx
        from mlx_whisper.load_models import load_model

        self._mx = mx
        self.model_name = model
        self.model = load_model(model, dtype=mx.float16)
        self.languages = languages
        self.vi_prompt = vi_prompt
        self.transcribe(np.zeros(SR, dtype=np.float32), language_hint="vi")  # warm up kernels

    def _decode(self, mel, language: str | None):
        from mlx_whisper.decoding import DecodingOptions, decode

        prompt = self.vi_prompt if language == "vi" else None
        opts = DecodingOptions(language=language, without_timestamps=True, fp16=True, temperature=0.0, prompt=prompt)
        return decode(self.model, mel, opts)

    def transcribe(self, audio_16k: np.ndarray, *, language_hint: str | None) -> Transcript:
        from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim

        duration = len(audio_16k) / SR
        hint = language_hint if language_hint in self.languages else None
        if duration > 29.5:
            import mlx_whisper

            r = mlx_whisper.transcribe(audio_16k, path_or_hf_repo=self.model_name, language=hint,
                                       condition_on_previous_text=False, temperature=(0.0, 0.2, 0.4))
            lang = r.get("language")
            return Transcript(text=r["text"].strip(), language=lang, duration_s=duration,
                              segments=[{"start": s["start"], "end": s["end"], "text": s["text"]} for s in r["segments"]])

        mel = log_mel_spectrogram(audio_16k, n_mels=self.model.dims.n_mels, padding=N_SAMPLES)
        mel = pad_or_trim(mel[:N_FRAMES], N_FRAMES, axis=-2).astype(self._mx.float16)
        res = self._decode(mel, hint)
        lang, lang_prob = res.language, None
        if hint is None and res.language_probs:
            allowed = {k: v for k, v in res.language_probs.items() if k in self.languages}
            if allowed:
                best = max(allowed, key=allowed.__getitem__)
                lang_prob = float(allowed[best])
                if res.language != best:  # e.g. short vi clip misdetected as zh → re-decode as vi
                    res = self._decode(mel, best)
                    lang = best
        if res.compression_ratio > 2.4 or res.avg_logprob < -1.0:
            from mlx_whisper.decoding import DecodingOptions, decode

            retry = decode(self.model, mel, DecodingOptions(language=lang, without_timestamps=True, fp16=True, temperature=0.4))
            if retry.avg_logprob > res.avg_logprob:
                res = retry
        return Transcript(text=res.text.strip(), language=lang, language_prob=lang_prob, avg_logprob=float(res.avg_logprob),
                          no_speech_prob=float(res.no_speech_prob), duration_s=duration)
