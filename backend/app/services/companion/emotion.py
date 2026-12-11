"""Cheap lexical emotional signal for the hot path (vi + en). A richer LLM-derived estimate is
computed asynchronously by the `analyze_turn` job and stored in working memory."""

from __future__ import annotations

import re
from dataclasses import dataclass

_LEXICON: dict[str, tuple[str, ...]] = {
    "sad": ("buồn", "chán", "khóc", "cô đơn", "tủi", "thất vọng", "sad", "lonely", "depressed", "upset", "cry", "heartbroken", "miss"),
    "stressed": ("stress", "áp lực", "căng thẳng", "deadline", "quá tải", "overwhelmed", "pressure", "burned out", "burnout", "đuối"),
    "anxious": ("lo lắng", "lo quá", "sợ", "hồi hộp", "anxious", "worried", "nervous", "scared", "afraid", "panic"),
    "tired": ("mệt", "buồn ngủ", "kiệt sức", "đuối", "tired", "exhausted", "sleepy", "drained"),
    "angry": ("bực", "tức", "điên", "khó chịu", "angry", "furious", "annoyed", "pissed", "frustrated"),
    "excited": ("háo hức", "phấn khích", "quá đã", "đỉnh", "excited", "can't wait", "pumped", "awesome", "yay"),
    "happy": ("vui", "hạnh phúc", "tuyệt", "thích quá", "happy", "glad", "great", "love it", "haha", "hihi", "😊", "😄"),
    "grateful": ("cảm ơn", "biết ơn", "thank", "thanks", "grateful", "appreciate"),
}
_NEGATORS = ("không", "chẳng", "chả", "ko", "not", "don't", "isn't", "no longer")


@dataclass(frozen=True, slots=True)
class EmotionSignal:
    label: str  # neutral | sad | stressed | anxious | tired | angry | excited | happy | grateful
    intensity: float  # 0..1

    @property
    def is_negative(self) -> bool:
        return self.label in {"sad", "stressed", "anxious", "tired", "angry"}


def detect_emotion(text: str) -> EmotionSignal:
    low = text.lower()
    scores: dict[str, float] = {}
    for label, cues in _LEXICON.items():
        for cue in cues:
            for m in re.finditer(re.escape(cue), low):
                window = low[max(0, m.start() - 12) : m.start()]
                if any(n in window for n in _NEGATORS):
                    continue
                scores[label] = scores.get(label, 0.0) + 1.0
    if not scores:
        return EmotionSignal("neutral", 0.0)
    label = max(scores, key=scores.__getitem__)
    intensity = min(1.0, 0.35 + 0.2 * scores[label] + 0.1 * low.count("!") + (0.15 if "quá" in low or "so " in low else 0))
    return EmotionSignal(label, round(intensity, 2))
