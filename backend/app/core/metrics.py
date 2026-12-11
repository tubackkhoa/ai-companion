"""Lightweight latency tracking for a single turn (text or voice)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class TurnTimer:
    """Records named marks relative to the turn start, in milliseconds."""

    t0: float = field(default_factory=time.perf_counter)
    marks: dict[str, float] = field(default_factory=dict)

    def mark(self, name: str) -> float:
        ms = round((time.perf_counter() - self.t0) * 1000, 1)
        self.marks.setdefault(name, ms)
        return ms

    def span(self, name: str, start_ms: float) -> float:
        ms = round((time.perf_counter() - self.t0) * 1000 - start_ms, 1)
        self.marks[name] = ms
        return ms

    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self.t0) * 1000, 1)

    def as_dict(self) -> dict[str, float]:
        return dict(self.marks)
