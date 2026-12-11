from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UploadedImage


async def get_image(db: AsyncSession, user_id: uuid.UUID, image_id: uuid.UUID) -> UploadedImage | None:
    res = await db.execute(select(UploadedImage).where(UploadedImage.id == image_id, UploadedImage.user_id == user_id))
    return res.scalar_one_or_none()


async def get_images(db: AsyncSession, user_id: uuid.UUID, image_ids: list[uuid.UUID]) -> list[UploadedImage]:
    if not image_ids:
        return []
    res = await db.execute(
        select(UploadedImage).where(UploadedImage.id.in_(image_ids), UploadedImage.user_id == user_id)
    )
    by_id = {i.id: i for i in res.scalars()}
    return [by_id[i] for i in image_ids if i in by_id]


async def list_user_storage_keys(db: AsyncSession, user_id: uuid.UUID) -> list[str]:
    res = await db.execute(select(UploadedImage.storage_key).where(UploadedImage.user_id == user_id))
    return list(res.scalars())
