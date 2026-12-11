"""End-of-turn detector for Vietnamese, English and code-switched speech.

LiveKit's built-in turn detectors do not support Vietnamese (verified 2026-12-11), so this detector
implements LiveKit's `_TurnDetector` protocol with a lexical model of utterance completeness:
it returns a low end-of-turn probability when the transcript ends in a way that signals the speaker
is not done (trailing conjunctions, fillers, "là", "thì", "mà", "and", "because", "um", ellipsis),
which makes LiveKit wait up to `max_delay`; complete-sounding endings (sentence-final particles
"nhé/nha/ạ/nhỉ", questions, terminal punctuation) get a high probability → reply after `min_delay`.
Combined with Silero VAD this is VAD + semantic endpointing, not silence-only.
"""

from __future__ import annotations

import re
import unicodedata

from livekit.agents import llm

UNLIKELY_THRESHOLD = 0.3

_TRAILING_INCOMPLETE = {
    # Vietnamese conjunctions / connectors / fillers that usually continue a clause
    "và", "với", "nhưng", "mà", "thì", "là", "vì", "tại", "tại vì", "bởi vì", "nên", "cho nên", "nếu", "khi", "lúc",
    "hay", "hoặc", "hay là", "rồi thì", "kiểu", "kiểu như", "như là", "giống như", "ờ", "ừm", "ờm", "ơ", "thế là",
    "của", "cho", "để", "cái", "những", "các", "mấy", "một", "rằng", "là vì", "chứ", "còn", "với lại", "sau đó",
    "trong", "ở", "từ", "về", "bị", "được", "đang", "sẽ", "đã", "muốn", "định", "tính",
    # English
    "and", "but", "so", "because", "cause", "or", "the", "a", "an", "to", "of", "with", "like", "um", "uh", "er",
    "if", "when", "that", "which", "my", "your", "i'm", "i", "is", "are", "was", "for", "in", "on", "at", "about",
    "then", "maybe", "just", "kind of", "sort of", "you know", "i mean", "gonna", "wanna", "going to", "want to",
}
_FINAL_PARTICLES = {
    "nhé", "nha", "nhá", "nhỉ", "ạ", "đó", "đấy", "rồi", "luôn", "thôi", "á", "ha", "hen", "nè", "đi", "chứ", "vậy",
    "thế", "ấy", "nhen", "hông", "không", "chưa", "hả", "sao", "gì", "nào", "đâu", "không ạ", "được không",
}
_QUESTION_START_EN = ("what", "why", "how", "when", "where", "who", "which", "can", "could", "would", "should",
                      "do", "does", "did", "is", "are", "will", "have")
_WORD = re.compile(r"[\w'-]+", re.UNICODE)


def _last_user_text(chat_ctx: llm.ChatContext) -> str:
    for item in reversed(chat_ctx.items):
        if getattr(item, "type", None) == "message" and item.role == "user":
            return item.text_content or ""
    return ""


def score_completeness(text: str) -> float:
    """Probability-like score that `text` is a complete turn."""
    raw = unicodedata.normalize("NFC", text).strip()
    if not raw:
        return 0.0
    if raw.endswith(("...", "…", ",", "-", "–")):
        return 0.08
    low = raw.lower()
    words = _WORD.findall(low)
    if not words:
        return 0.5
    last1 = words[-1]
    last2 = " ".join(words[-2:]) if len(words) >= 2 else last1
    if last2 in _TRAILING_INCOMPLETE or last1 in _TRAILING_INCOMPLETE:
        # "…là." / "and." with a period is still Whisper's guess, not the speaker finishing
        return 0.1
    if raw.endswith("?") or last1 in _FINAL_PARTICLES or last2 in _FINAL_PARTICLES:
        return 0.95
    if words[0] in _QUESTION_START_EN and len(words) >= 3:
        return 0.9
    if raw.endswith((".", "!", "。")):
        return 0.85 if len(words) >= 3 else 0.7
    if len(words) <= 2:
        return 0.45
    return 0.6


class BilingualTurnDetector:
    """Implements livekit.agents.voice.turn._TurnDetector."""

    @property
    def model(self) -> str:
        return "companion-bilingual-eou-v1"

    @property
    def provider(self) -> str:
        return "local"

    async def unlikely_threshold(self, language) -> float | None:
        return UNLIKELY_THRESHOLD

    async def supports_language(self, language) -> bool:
        return True

    async def predict_end_of_turn(self, chat_ctx: llm.ChatContext, *, timeout: float | None = None) -> float:
        return score_completeness(_last_user_text(chat_ctx))
