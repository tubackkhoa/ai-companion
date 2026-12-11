from datetime import UTC, datetime, timedelta

from app.models import Memory
from app.services.memory.retrieval import rank, recency_score


def _mem(content, *, emb, days_old=0, importance=0.5, confidence=0.8, kind="semantic", event_in_days=None):
    now = datetime.now(UTC)
    m = Memory(content=content, kind=kind, importance=importance, confidence=confidence, embedding=emb)
    m.created_at = m.updated_at = now - timedelta(days=days_old)
    m.event_at = now + timedelta(days=event_in_days) if event_in_days is not None else None
    return m


def test_similarity_floor_excludes_unrelated():
    a = _mem("likes coffee", emb=[1, 0, 0], importance=1.0)
    out = rank([(a, 0.1)], top_k=5, min_similarity=0.3)
    assert out == []


def test_recency_and_importance_break_ties():
    old = _mem("old", emb=[1, 0, 0], days_old=120)
    new = _mem("new", emb=[0, 1, 0], days_old=1)
    out = rank([(old, 0.7), (new, 0.7)], top_k=2, min_similarity=0.3)
    assert [r.memory.content for r in out] == ["new", "old"]


def test_upcoming_event_boost():
    now = datetime.now(UTC)
    ev = _mem("interview friday", emb=[1, 0, 0], days_old=40, kind="episodic", event_in_days=3)
    assert recency_score(ev, now) == 1.0


def test_near_duplicates_are_deduplicated():
    a = _mem("User thích cà phê sữa đá", emb=[1.0, 0.0, 0.0])
    b = _mem("User likes iced milk coffee", emb=[0.99, 0.05, 0.0])
    c = _mem("User works at Acme", emb=[0.0, 1.0, 0.0])
    out = rank([(a, 0.9), (b, 0.89), (c, 0.6)], top_k=3, min_similarity=0.3)
    assert [r.memory.content for r in out] == ["User thích cà phê sữa đá", "User works at Acme"]


def test_top_k_limit():
    mems = [(_mem(f"m{i}", emb=[float(i == j) for j in range(10)]), 0.8) for i in range(10)]
    assert len(rank(mems, top_k=4, min_similarity=0.3)) == 4
