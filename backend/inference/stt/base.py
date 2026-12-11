from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np


@dataclass(slots=True)
class Transcript:
    text: str
    language: str | None
    language_prob: float | None = None
    avg_logprob: float | None = None
    no_speech_prob: float | None = None
    duration_s: float = 0.0
    segments: list[dict] = field(default_factory=list)
    filtered: str | None = None  # reason if the text was discarded as a hallucination


class STTEngine(Protocol):
    name: str

    def transcribe(self, audio_16k: np.ndarray, *, language_hint: str | None) -> Transcript: ...


# Phrases Whisper is known to hallucinate on silence/noise (esp. Vietnamese YouTube-caption artifacts).
_HALLUCINATIONS = [
    r"ghiền mì gõ", r"subscribe cho kênh", r"đăng ký kênh", r"hãy subscribe", r"like và share",
    r"cảm ơn các bạn đã (theo dõi|xem)", r"hẹn gặp lại các bạn trong (những|các) video",
    r"thank(s| you) for watching", r"please subscribe", r"subtitles by", r"amara\.org",
    r"la la school", r"^\W*(ừm|ờ|uh|um)\W*$",
]
_HALLU_RE = re.compile("|".join(_HALLUCINATIONS), re.IGNORECASE)


def hallucination_reason(t: Transcript) -> str | None:
    text = t.text.strip()
    if not text:
        return "empty"
    if t.no_speech_prob is not None and t.avg_logprob is not None and t.no_speech_prob > 0.6 and t.avg_logprob < -1.0:
        return "no_speech"
    if _HALLU_RE.search(text) and len(text) < 120:
        return "known_hallucination"
    words = text.split()
    if len(words) >= 8 and len(set(words)) / len(words) < 0.25:
        return "repetition"
    return None
