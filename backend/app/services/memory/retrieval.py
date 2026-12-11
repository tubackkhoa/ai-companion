"""Vector retrieval + ranking for long-term memories.

score = w_sim·cosine + w_rec·recency + w_imp·importance + w_conf·confidence, followed by an MMR-style
near-duplicate filter. Only memories above a similarity floor are considered at all, so unrelated
memories are never injected just because they are recent or important.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Memory

W_SIM, W_REC, W_IMP, W_CONF = 0.55, 0.20, 0.15, 0.10
RECENCY_HALF_LIFE_DAYS = 30.0
UPCOMING_WINDOW_DAYS = 14.0
DUP_THRESHOLD = 0.92


@dataclass(slots=True)
class RetrievedMemory:
    memory: Memory
    similarity: float
    score: float


def recency_score(m: Memory, now: datetime) -> float:
    if m.kind == "episodic" and m.event_at is not None:
        days_until = (m.event_at - now).total_seconds() / 86400
        if 0 <= days_until <= UPCOMING_WINDOW_DAYS:
            return 1.0  # upcoming events are highly relevant
    ref = m.updated_at or m.created_at
    age_days = max(0.0, (now - ref).total_seconds() / 86400)
    return math.exp(-math.log(2) * age_days / RECENCY_HALF_LIFE_DAYS)


def rank(candidates: list[tuple[Memory, float]], *, top_k: int, min_similarity: float, now: datetime | None = None) -> list[RetrievedMemory]:
    now = now or datetime.now(UTC)
    scored = [
        RetrievedMemory(
            memory=m,
            similarity=sim,
            score=W_SIM * sim + W_REC * recency_score(m, now) + W_IMP * m.importance + W_CONF * m.confidence,
        )
        for m, sim in candidates
        if sim >= min_similarity
    ]
    scored.sort(key=lambda r: r.score, reverse=True)
    selected: list[RetrievedMemory] = []
    selected_vecs: list[np.ndarray] = []
    for r in scored:
        vec = np.asarray(r.memory.embedding, dtype=np.float32) if r.memory.embedding is not None else None
        if vec is not None and selected_vecs:
            n = np.linalg.norm(vec) or 1.0
            if max(float(np.dot(vec, s) / (n * (np.linalg.norm(s) or 1.0))) for s in selected_vecs) >= DUP_THRESHOLD:
                continue
        selected.append(r)
        if vec is not None:
            selected_vecs.append(vec)
        if len(selected) >= top_k:
            break
    return selected


async def vector_candidates(
    db: AsyncSession, user_id: uuid.UUID, query_vec: list[float], *, limit: int = 30, kinds: tuple[str, ...] | None = None
) -> list[tuple[Memory, float]]:
    distance = Memory.embedding.cosine_distance(query_vec)
    now = datetime.now(UTC)
    q = (
        select(Memory, distance.label("dist"))
        .where(
            Memory.user_id == user_id,
            Memory.status == "active",
            Memory.embedding.is_not(None),
            or_(Memory.expires_at.is_(None), Memory.expires_at > now),
        )
        .order_by(distance)
        .limit(limit)
    )
    if kinds:
        q = q.where(and_(Memory.kind.in_(kinds)))
    rows = (await db.execute(q)).all()
    return [(m, 1.0 - float(dist)) for m, dist in rows]
