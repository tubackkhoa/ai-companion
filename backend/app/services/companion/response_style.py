"""Post-processing for spoken output (applied before TTS)."""

from __future__ import annotations

import re

_MD_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_MD_MARKS = re.compile(r"(\*\*|__|\*|`{1,3}|~~|^#{1,6}\s*|^>\s*)", re.MULTILINE)
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+", re.MULTILINE)
_URL = re.compile(r"https?://\S+")
_EMOJI = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f2ff\U0000fe0f\U0000200d]+", flags=re.UNICODE
)


def to_speakable(text: str) -> str:
    """Strip markdown, emoji, URLs and list markers so TTS reads naturally."""
    t = _MD_LINK.sub(r"\1", text)
    t = _URL.sub("", t)
    t = _BULLET.sub("", t)
    t = _MD_MARKS.sub("", t)
    t = _EMOJI.sub("", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t
