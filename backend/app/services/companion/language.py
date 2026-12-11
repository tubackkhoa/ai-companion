"""Fast, dependency-free Vietnamese/English/code-switch detection for the hot path.

Vietnamese is identified by its distinctive diacritics and by common syllables (including
unaccented "telex-less" typing such as "ko", "dc", "minh di lam roi"). Mixed sentences where
Vietnamese grammar carries English content words ("Mình vừa deploy cái project") are classified as
`mixed` with Vietnamese as the dominant language.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

LangCode = Literal["vi", "en", "mixed", "unknown"]

_VI_CHARS = set("ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ")
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)

# Common Vietnamese syllables typed without diacritics, chosen to rarely collide with English words.
_VI_PLAIN = {
    "khong", "ko", "hok", "dc", "duoc", "roi", "nhe", "nha", "minh", "hom", "nay", "toi", "vay", "sao",
    "gi", "lam", "thoi", "oi", "chua", "cung", "nhung", "voi", "cua", "biet", "muon", "dang", "nhieu",
    "nguoi", "ban", "anh", "chi", "em", "thi", "ma", "la", "va", "di", "ve", "nao", "dau", "vui",
    "buon", "met", "qua", "lun", "luon", "hen", "nhau", "giup", "cam", "on", "xin", "chao", "ah", "uh",
    "ui", "tui", "xong", "nua", "hong", "hem", "nhiem", "chiu", "lien", "khoe", "ngu", "an", "uong", "nhiu", "thui", "hix", "huhu", "ak", "nhen", "tao", "may", "bao", "gio", "mai", "hqua", "mn", "ny", "ck", "vk",
}
# English words that collide with the plain-Vietnamese list; only counted as Vietnamese if other
# Vietnamese evidence exists in the same utterance.
_AMBIGUOUS = {"an", "on", "may", "ban", "la", "ma", "di", "ve", "em", "anh", "chi", "mai", "bao", "nao", "toi", "gi", "uh", "ah"}

_EN_COMMON = {
    "the", "a", "an", "is", "are", "was", "were", "i", "you", "he", "she", "it", "we", "they", "to", "of",
    "and", "in", "that", "this", "for", "with", "my", "your", "have", "has", "do", "does", "did", "not",
    "what", "how", "why", "when", "where", "can", "could", "would", "should", "will", "just", "so", "but",
    "about", "like", "yeah", "yes", "no", "okay", "ok", "hi", "hello", "thanks", "today", "really", "me",
}


@dataclass(frozen=True, slots=True)
class LanguageResult:
    lang: LangCode  # vi | en | mixed | unknown
    dominant: Literal["vi", "en"]
    vi_ratio: float
    vi_tokens: int
    en_tokens: int


def _has_vi_chars(token: str) -> bool:
    return any(c in _VI_CHARS for c in token.lower())


def _strip(token: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", token) if unicodedata.category(c) != "Mn").replace("đ", "d")


def detect_language(text: str, *, hint: str | None = None, default: Literal["vi", "en"] = "vi") -> LanguageResult:
    """Classify `text`. `hint` (e.g. the STT-detected language) breaks ties for short inputs."""
    tokens = _WORD.findall(text)
    if not tokens:
        d = hint if hint in ("vi", "en") else default
        return LanguageResult("unknown", d, 0.0, 0, 0)  # type: ignore[arg-type]

    vi = en = ambiguous = 0
    strong_vi = 0
    for tok in tokens:
        low = tok.lower()
        if _has_vi_chars(low):
            vi += 1
            strong_vi += 1
        elif low in _VI_PLAIN and low not in _AMBIGUOUS:
            vi += 1
            strong_vi += 1
        elif low in _AMBIGUOUS:
            ambiguous += 1
        else:
            en += 1  # ASCII word with no Vietnamese evidence
    if strong_vi:
        vi += ambiguous
    else:
        en += ambiguous

    total = vi + en
    ratio = vi / total if total else 0.0
    if total <= 2 and strong_vi == 0:
        # "ok", "yeah", "hmm": language-neutral; follow the STT hint or the conversation.
        lang: LangCode = hint if hint in ("vi", "en") else "unknown"  # type: ignore[assignment]
    elif ratio >= 0.8:
        lang = "vi"
    elif ratio <= 0.12 or strong_vi == 0:
        lang = "en"
    else:
        lang = "mixed"
    # In code-switched speech Vietnamese usually provides the grammar; ~35% VI tokens is enough.
    if lang == "unknown":
        dominant: Literal["vi", "en"] = hint if hint in ("vi", "en") else default  # type: ignore[assignment]
    else:
        dominant = "vi" if (lang == "vi" or (lang == "mixed" and ratio >= 0.35)) else "en"
    return LanguageResult(lang, dominant, round(ratio, 3), vi, en)


def reply_language(current: LanguageResult, *, preferred: str = "auto", recent: list[str] | None = None) -> Literal["vi", "en"]:
    """Pick the reply language: follow the user's latest turn; fall back to preference/history."""
    if current.lang in ("vi", "en", "mixed"):
        return current.dominant
    if preferred in ("vi", "en"):
        return preferred  # type: ignore[return-value]
    for lang in reversed(recent or []):
        if lang in ("vi", "en"):
            return lang  # type: ignore[return-value]
    return current.dominant
