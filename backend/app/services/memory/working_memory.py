"""Working memory: short-lived per-conversation state in Redis (recent turns, topic, intent,
emotion, unresolved questions, language). Rebuilt from Postgres if Redis lost it."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any

from app.core.config import get_settings
from app.core.redis import get_redis


@dataclass(slots=True)
class WMTurn:
    role: str
    content: str
    lang: str | None = None
    modality: str = "text"
    images: list[dict[str, str]] = field(default_factory=list)  # [{id, caption}]
    ts: float = 0.0
    interrupted: bool = False


@dataclass(slots=True)
class WorkingMemory:
    conversation_id: str
    turns: list[WMTurn] = field(default_factory=list)
    topic: str | None = None
    intent: str | None = None
    emotion: str | None = None
    emotion_intensity: float = 0.0
    unresolved: list[str] = field(default_factory=list)
    lang_history: list[str] = field(default_factory=list)
    user_turns: int = 0
    summary: str | None = None  # rolling summary of turns that fell out of the window
    loaded_from_db: bool = False

    @property
    def dominant_language(self) -> str | None:
        langs = [lang for lang in self.lang_history[-8:] if lang in ("vi", "en")]
        if not langs:
            return None
        return Counter(langs).most_common(1)[0][0]

    def add_turn(self, turn: WMTurn) -> None:
        self.turns.append(turn)
        if turn.role == "user":
            self.user_turns += 1
            if turn.lang:
                self.lang_history.append(turn.lang)
                self.lang_history = self.lang_history[-20:]
        limit = get_settings().working_memory_turns
        if len(self.turns) > limit:
            self.turns = self.turns[-limit:]

    def to_json(self) -> str:
        d = asdict(self)
        d.pop("loaded_from_db", None)
        return json.dumps(d, ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> WorkingMemory:
        d: dict[str, Any] = json.loads(raw)
        d["turns"] = [WMTurn(**t) for t in d.get("turns", [])]
        return cls(**d)


def _key(conversation_id: uuid.UUID | str) -> str:
    return f"wm:{conversation_id}"


async def load(conversation_id: uuid.UUID | str) -> WorkingMemory | None:
    raw = await get_redis().get(_key(conversation_id))
    return WorkingMemory.from_json(raw) if raw else None


async def save(wm: WorkingMemory) -> None:
    await get_redis().set(_key(wm.conversation_id), wm.to_json(), ex=get_settings().working_memory_ttl_s)


async def update_fields(conversation_id: uuid.UUID | str, **fields: Any) -> None:
    """Merge analysis results (topic/intent/emotion/unresolved/summary) without clobbering turns."""
    r = get_redis()
    key = _key(conversation_id)
    raw = await r.get(key)
    if not raw:
        return
    wm = WorkingMemory.from_json(raw)
    for k, v in fields.items():
        if hasattr(wm, k):
            setattr(wm, k, v)
    await save(wm)


async def delete(conversation_id: uuid.UUID | str) -> None:
    await get_redis().delete(_key(conversation_id))


async def mark_last_assistant_interrupted(conversation_id: uuid.UUID | str, spoken_text: str | None) -> None:
    wm = await load(conversation_id)
    if wm is None:
        return
    head = (spoken_text or "").strip()[:24]
    assistants = [t for t in reversed(wm.turns) if t.role == "assistant"]
    target = next((t for t in assistants if head and t.content.strip().startswith(head)), assistants[0] if assistants else None)
    if target is None:
        return
    target.interrupted = True
    if spoken_text and spoken_text.strip():
        target.content = spoken_text.strip()
    await save(wm)
