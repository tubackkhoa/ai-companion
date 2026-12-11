"""Memory Service: retrieval for the hot path, consolidation for background jobs, and user-facing
CRUD. Independent of LiveKit and of any specific LLM provider."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.base import utcnow
from app.database.session import session_scope
from app.models import Conversation, Memory, Message, UserProfile
from app.repositories.settings import get_or_create_profile
from app.services.companion.language import detect_language
from app.services.memory import retrieval
from app.services.memory.extraction import (
    CandidateMemory,
    ProfileFieldUpdate,
    adjudicate,
    extract_candidates,
)
from app.services.providers.base import EmbeddingProvider, TextLLMProvider
from app.services.providers.factory import get_embedder, get_llm

log = get_logger(__name__)

LIST_FIELDS = {"interests", "hobbies", "goals"}
SCALAR_FIELDS = {"preferred_name", "address_form", "occupation", "location", "timezone", "communication_style", "language_pref"}


@dataclass(slots=True)
class ConsolidationReport:
    inserted: int = 0
    merged: int = 0
    superseded: int = 0
    skipped: int = 0
    profile_fields: int = 0


class MemoryService:
    def __init__(self, llm: TextLLMProvider | None = None, embedder: EmbeddingProvider | None = None) -> None:
        self._llm = llm
        self._embedder = embedder

    @property
    def llm(self) -> TextLLMProvider:
        return self._llm or get_llm()

    @property
    def embedder(self) -> EmbeddingProvider:
        return self._embedder or get_embedder()

    # ── hot path ─────────────────────────────────────────────────────────────
    async def retrieve(
        self, db: AsyncSession, user_id: uuid.UUID, query: str, *, top_k: int | None = None
    ) -> list[retrieval.RetrievedMemory]:
        s = get_settings()
        if not query.strip():
            return []
        [qvec] = await self.embedder.embed([query], kind="query")
        cands = await retrieval.vector_candidates(db, user_id, qvec, limit=max(30, (top_k or s.memory_top_k) * 4))
        ranked = retrieval.rank(cands, top_k=top_k or s.memory_top_k, min_similarity=s.memory_min_similarity)
        if ranked:
            await db.execute(
                update(Memory)
                .where(Memory.id.in_([r.memory.id for r in ranked]), Memory.user_id == user_id)
                .values(last_accessed_at=utcnow(), access_count=Memory.access_count + 1)
            )
        return ranked

    # ── user-facing CRUD ─────────────────────────────────────────────────────
    async def create_memory(
        self,
        db: AsyncSession,
        user_id: uuid.UUID,
        *,
        content: str,
        kind: str = "semantic",
        category: str | None = None,
        importance: float = 0.6,
        confidence: float = 0.95,
        source: str = "user",
        conversation_id: uuid.UUID | None = None,
    ) -> Memory:
        [vec] = await self.embedder.embed([content], kind="document")
        m = Memory(
            user_id=user_id,
            kind=kind,
            category=category,
            content=content,
            language=detect_language(content).dominant,
            embedding=vec,
            importance=importance,
            confidence=confidence,
            source=source,
            source_conversation_id=conversation_id,
            source_message_ids=[],
            image_ids=[],
            history=[{"at": utcnow().isoformat(), "op": "created", "source": source}],
        )
        db.add(m)
        await db.flush()
        return m

    async def update_memory(self, db: AsyncSession, user_id: uuid.UUID, memory_id: uuid.UUID, **changes: Any) -> Memory | None:
        m = await self.get(db, user_id, memory_id)
        if m is None:
            return None
        if "content" in changes and changes["content"] and changes["content"] != m.content:
            [vec] = await self.embedder.embed([changes["content"]], kind="document")
            m.history = [*m.history, {"at": utcnow().isoformat(), "op": "user_edit", "previous": m.content}]
            m.content = changes["content"]
            m.embedding = vec
            m.language = detect_language(m.content).dominant
            m.confidence = 1.0
            m.source = "user"
        for key in ("importance", "kind"):
            if changes.get(key) is not None:
                setattr(m, key, changes[key])
        await db.flush()
        return m

    async def get(self, db: AsyncSession, user_id: uuid.UUID, memory_id: uuid.UUID) -> Memory | None:
        res = await db.execute(select(Memory).where(Memory.id == memory_id, Memory.user_id == user_id))
        return res.scalar_one_or_none()

    async def delete_memory(self, db: AsyncSession, user_id: uuid.UUID, memory_id: uuid.UUID) -> bool:
        """Hard delete — the user asked to forget it."""
        res = await db.execute(delete(Memory).where(Memory.id == memory_id, Memory.user_id == user_id))
        return (res.rowcount or 0) > 0

    async def delete_all(self, db: AsyncSession, user_id: uuid.UUID) -> int:
        res = await db.execute(delete(Memory).where(Memory.user_id == user_id))
        return res.rowcount or 0

    async def list_memories(
        self, db: AsyncSession, user_id: uuid.UUID, *, kind: str | None = None, status: str = "active", limit: int = 200
    ) -> list[Memory]:
        q = select(Memory).where(Memory.user_id == user_id, Memory.status == status)
        if kind:
            q = q.where(Memory.kind == kind)
        q = q.order_by(Memory.updated_at.desc()).limit(limit)
        return list((await db.execute(q)).scalars())

    # ── background consolidation ─────────────────────────────────────────────
    async def consolidate_conversation(self, user_id: uuid.UUID, conversation_id: uuid.UUID, *, force: bool = False) -> ConsolidationReport:
        """Extract memories from the turns not yet processed in this conversation and merge them."""
        async with session_scope() as db:
            conv = (
                await db.execute(
                    select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id).with_for_update()
                )
            ).scalar_one_or_none()
            if conv is None:
                return ConsolidationReport()
            profile = await get_or_create_profile(db, user_id)
            if not profile.memory_enabled:
                return ConsolidationReport()
            msgs = list(
                (
                    await db.execute(
                        select(Message)
                        .where(Message.conversation_id == conversation_id, Message.user_id == user_id)
                        .order_by(Message.created_at)
                    )
                ).scalars()
            )
            user_msgs = [m for m in msgs if m.role == "user"]
            new_user_count = len(user_msgs) - conv.memory_processed_count
            if new_user_count <= 0:
                return ConsolidationReport()
            # Window: unprocessed user turns plus a little preceding context.
            first_new = user_msgs[conv.memory_processed_count]
            start = max(0, msgs.index(first_new) - 4)
            window = msgs[start:]
            turns = [(m.role, m.content) for m in window if m.content]
            known = [m.content for m in await self.list_memories(db, user_id, limit=40)]
            conv.memory_processed_count = len(user_msgs)
            window_user_ids = [m.id for m in window if m.role == "user"]

        result = await extract_candidates(self.llm, turns, known=known, today=datetime.now(UTC))
        report = await self.apply_candidates(
            user_id, conversation_id, result.memories, result.profile_updates, source_message_ids=window_user_ids
        )
        log.info(
            "memory_consolidated",
            conversation_id=str(conversation_id),
            candidates=len(result.memories),
            inserted=report.inserted,
            merged=report.merged,
            superseded=report.superseded,
            profile_fields=report.profile_fields,
        )
        return report

    async def apply_candidates(
        self,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID | None,
        candidates: list[CandidateMemory],
        profile_updates: list[ProfileFieldUpdate],
        *,
        source_message_ids: list[uuid.UUID] | None = None,
    ) -> ConsolidationReport:
        s = get_settings()
        report = ConsolidationReport()
        cands = [c for c in candidates if c.confidence >= 0.5 and c.content.strip()]
        report.skipped += len(candidates) - len(cands)
        vecs = await self.embedder.embed([c.content for c in cands], kind="document") if cands else []

        async with session_scope() as db:
            to_adjudicate: list[tuple[int, Memory]] = []
            decisions: dict[int, tuple[str, Memory | None]] = {}
            for i, vec in enumerate(vecs):
                nearest = await retrieval.vector_candidates(db, user_id, vec, limit=1)
                if nearest:
                    mem, sim = nearest[0]
                    if sim >= s.memory_merge_similarity:
                        decisions[i] = ("duplicate", mem)
                        continue
                    if sim >= s.memory_conflict_similarity:
                        to_adjudicate.append((i, mem))
                        continue
                decisions[i] = ("insert", None)

            if to_adjudicate:
                try:
                    verdicts = await adjudicate(self.llm, [(mem.content, cands[i].content) for i, mem in to_adjudicate])
                except Exception as e:  # noqa: BLE001 — be conservative: keep both
                    log.warning("memory_adjudication_failed", error=type(e).__name__)
                    verdicts = {}
                for j, (i, mem) in enumerate(to_adjudicate):
                    rel = verdicts.get(j, "unrelated")
                    decisions[i] = (rel if rel != "unrelated" else "insert", mem)

            now = utcnow()
            for i, (c, vec) in enumerate(zip(cands, vecs, strict=True)):
                action, existing = decisions[i]
                if action == "duplicate" and existing is not None:
                    existing.confidence = min(1.0, max(existing.confidence, c.confidence) + 0.05)
                    existing.importance = max(existing.importance, c.importance)
                    existing.source_message_ids = list({*existing.source_message_ids, *(source_message_ids or [])})
                    existing.history = [*existing.history, {"at": now.isoformat(), "op": "reinforced", "content": c.content}]
                    existing.updated_at = now
                    report.merged += 1
                    continue
                new = Memory(
                    user_id=user_id,
                    kind=c.kind,
                    category=c.category,
                    content=c.content,
                    language=c.language,
                    embedding=vec,
                    importance=c.importance,
                    confidence=c.confidence,
                    source="extraction",
                    source_conversation_id=conversation_id,
                    source_message_ids=list(source_message_ids or []),
                    image_ids=[],
                    event_at=_parse_date(c.event_date),
                    expires_at=now + timedelta(days=c.expires_in_days) if c.expires_in_days else None,
                    history=[{"at": now.isoformat(), "op": "extracted"}],
                )
                db.add(new)
                await db.flush()
                report.inserted += 1
                if action in ("update", "contradiction") and existing is not None:
                    existing.status = "superseded"
                    existing.superseded_by = new.id
                    existing.history = [*existing.history, {"at": now.isoformat(), "op": action, "by": str(new.id)}]
                    report.superseded += 1

            if profile_updates:
                profile = await get_or_create_profile(db, user_id)
                report.profile_fields = apply_profile_updates(profile, profile_updates, conversation_id)
        return report


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value)
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    except ValueError:
        return None


def apply_profile_updates(profile: UserProfile, updates: list[ProfileFieldUpdate], conversation_id: uuid.UUID | None) -> int:
    """Only confident (≥0.8) or explicitly stated facts change the stable profile."""
    changed = 0
    meta = dict(profile.field_meta or {})
    for u in updates:
        if not (u.explicit or u.confidence >= 0.8):
            continue
        value = u.value.strip()
        if not value:
            continue
        if u.field in SCALAR_FIELDS:
            if u.field == "language_pref" and value not in ("auto", "vi", "en"):
                continue
            prev = meta.get(u.field, {})
            # Never let a weaker inference overwrite a field the user set or stated explicitly.
            if prev.get("source") == "user" or (prev.get("explicit") and not u.explicit):
                continue
            if getattr(profile, u.field) != value:
                setattr(profile, u.field, value[:500])
                changed += 1
        elif u.field in LIST_FIELDS:
            current = list(getattr(profile, u.field) or [])
            if value.lower() not in {x.lower() for x in current}:
                setattr(profile, u.field, [*current, value][-30:])
                changed += 1
        elif u.field == "relationships":
            rels = list(profile.relationships or [])
            if not any(r.get("name", "").lower() == value.lower() for r in rels):
                rels.append({"name": value, "relation": u.relation or ""})
                profile.relationships = rels[-50:]
                changed += 1
        meta[u.field] = {
            "confidence": u.confidence,
            "explicit": u.explicit,
            "source": "extraction",
            "conversation_id": str(conversation_id) if conversation_id else None,
            "updated_at": utcnow().isoformat(),
        }
    profile.field_meta = meta
    return changed


_default: MemoryService | None = None


def get_memory_service() -> MemoryService:
    global _default
    if _default is None:
        _default = MemoryService()
    return _default


def set_memory_service(svc: MemoryService | None) -> None:
    global _default
    _default = svc


async def gather_with_timeout(coro, timeout_s: float, default):
    try:
        return await asyncio.wait_for(coro, timeout_s)
    except TimeoutError:
        log.warning("timeout", what=getattr(coro, "__name__", "task"), timeout_s=timeout_s)
        return default
