from __future__ import annotations

from collections.abc import Iterator
from typing import Protocol

import numpy as np


class TTSEngine(Protocol):
    name: str
    sample_rate: int

    def voices(self) -> list[dict]: ...
    def default_voice(self) -> str: ...
    def synthesize_stream(self, text: str, *, voice: str | None, speed: float = 1.0) -> Iterator[np.ndarray]: ...
