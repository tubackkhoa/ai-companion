"""Backchannel recognition ("ừ", "dạ", "yeah", "uh-huh"...).

When such an utterance overlaps the agent's speech it is a listening signal, not a turn: the STT
plugin drops it so LiveKit's false-interruption logic resumes the paused agent speech. When it comes
after the agent finished (e.g. answering "Bạn muốn nghe tiếp không?" with "ừ"), it is a real turn.
"""

from __future__ import annotations

import re
import unicodedata

_PHRASES = {
    # Vietnamese
    "ừ", "ừm", "ừ ừ", "ừ hử", "ờ", "ờm", "ờ ờ", "à", "à à", "ồ", "ồ ồ", "dạ", "dạ dạ", "vâng", "vâng ạ", "dạ vâng",
    "ừ đúng", "đúng rồi", "đúng", "ừ đúng rồi", "ok", "oke", "okê", "okie", "ô kê", "thế à", "vậy à", "vậy hả",
    "thật à", "thiệt hả", "ừ ha", "ờ ha", "hử", "hả", "ừa", "uh", "um", "hm", "hmm", "ừ hm",
    # English
    "yeah", "yeah yeah", "yep", "yup", "yes", "uh huh", "uh-huh", "mhm", "mm", "mmm", "mm hmm", "mhmm",
    "okay", "ok ok", "right", "i see", "sure", "got it", "oh", "oh okay", "ah", "cool", "nice", "wow", "really",
}
# Short combinations of these tokens ("ừ ừ đúng rồi", "yeah right", "ờ ha") are also backchannels.
_TOKENS = {
    "ừ", "ừm", "ờ", "ờm", "à", "ồ", "dạ", "vâng", "ạ", "ok", "oke", "okê", "okie", "đúng", "rồi", "ha", "hả", "hử",
    "yeah", "yep", "yup", "uh", "huh", "mhm", "mm", "mmm", "hmm", "hm", "ah", "oh", "okay", "right", "ừa",
}
_PUNCT = re.compile(r"[^\w\s-]", re.UNICODE)


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFC", text).lower()
    t = _PUNCT.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def is_backchannel(text: str) -> bool:
    t = normalize(text)
    if not t or len(t.split()) > 4:
        return False
    return t in _PHRASES or all(tok in _TOKENS for tok in t.replace("-", " ").split())
