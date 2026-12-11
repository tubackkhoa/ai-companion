from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Query, status

from app.core.deps import DB, CurrentUser
from app.schemas.memory import MemoryCreate, MemoryOut, MemorySearchHit, MemoryUpdate
from app.services.memory.service import get_memory_service

router = APIRouter(prefix="/memories", tags=["memories"])


@router.get("", response_model=list[MemoryOut])
async def list_memories(user: CurrentUser, db: DB, kind: str | None = None, status_: str = Query("active", alias="status"), limit: int = Query(200, le=500)):
    return await get_memory_service().list_memories(db, user.id, kind=kind, status=status_, limit=limit)


@router.get("/search", response_model=list[MemorySearchHit])
async def search_memories(user: CurrentUser, db: DB, q: str = Query(min_length=1, max_length=500), k: int = Query(8, le=20)):
    hits = await get_memory_service().retrieve(db, user.id, q, top_k=k)
    return [MemorySearchHit(memory=MemoryOut.model_validate(h.memory), score=h.score, similarity=h.similarity) for h in hits]


@router.post("", response_model=MemoryOut, status_code=201)
async def create_memory(body: MemoryCreate, user: CurrentUser, db: DB):
    return await get_memory_service().create_memory(
        db, user.id, content=body.content, kind=body.kind, category=body.category, importance=body.importance, source="user", confidence=1.0
    )


@router.patch("/{memory_id}", response_model=MemoryOut)
async def update_memory(memory_id: uuid.UUID, body: MemoryUpdate, user: CurrentUser, db: DB):
    m = await get_memory_service().update_memory(db, user.id, memory_id, **body.model_dump(exclude_unset=True))
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Memory not found")
    return m


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(memory_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    if not await get_memory_service().delete_memory(db, user.id, memory_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Memory not found")


@router.delete("", status_code=200)
async def delete_all_memories(user: CurrentUser, db: DB, confirm: bool = False) -> dict[str, int]:
    if not confirm:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Pass confirm=true to delete all memories")
    return {"deleted": await get_memory_service().delete_all(db, user.id)}
