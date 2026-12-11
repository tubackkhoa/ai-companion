"""Image Understanding Service.

upload → validate/normalize → store → VisionProvider (background) → structured `vision_context`.
The current turn may additionally attach the image itself to a vision-capable chat model; later
turns only reference the stored structured context (images are never re-sent)."""

from __future__ import annotations

import asyncio
import base64
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.database.session import session_scope
from app.models import UploadedImage
from app.repositories.images import get_image
from app.services.multimodal.storage import get_storage
from app.services.multimodal.validation import validate_and_normalize
from app.services.providers.base import ImageContext, ImageInput, ImagePart, Lang
from app.services.providers.factory import get_vision

log = get_logger(__name__)

_tasks: dict[uuid.UUID, asyncio.Task[None]] = {}


async def upload_image(
    db: AsyncSession, user_id: uuid.UUID, data: bytes, *, filename: str | None, conversation_id: uuid.UUID | None
) -> UploadedImage:
    s = get_settings()
    norm = await asyncio.to_thread(
        validate_and_normalize, data, max_bytes=s.max_upload_mb * 1024 * 1024, max_pixels=s.max_image_pixels, max_side=s.image_max_side
    )
    image_id = uuid.uuid4()
    key = f"{user_id}/{image_id}.webp"
    await get_storage().put(key, norm.data)
    img = UploadedImage(
        id=image_id,
        user_id=user_id,
        conversation_id=conversation_id,
        storage_key=key,
        mime_type=norm.mime_type,
        width=norm.width,
        height=norm.height,
        size_bytes=len(norm.data),
        sha256=norm.sha256,
        original_filename=_safe_name(filename),
        vision_status="pending",
    )
    db.add(img)
    await db.flush()
    return img


def _safe_name(name: str | None) -> str | None:
    if not name:
        return None
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(c for c in base if c.isprintable())[:200] or None


def schedule_analysis(user_id: uuid.UUID, image_id: uuid.UUID, *, language: Lang = "en") -> None:
    """Start vision analysis in the background right after upload (before the user hits send)."""
    if image_id in _tasks and not _tasks[image_id].done():
        return
    task = asyncio.create_task(_analyze(user_id, image_id, language=language, question=None))
    _tasks[image_id] = task
    task.add_done_callback(lambda _t: _tasks.pop(image_id, None))


async def _analyze(user_id: uuid.UUID, image_id: uuid.UUID, *, language: Lang, question: str | None) -> None:
    vision = get_vision()
    async with session_scope() as db:
        img = await get_image(db, user_id, image_id)
        if img is None or img.vision_status == "ready":
            return
        key, mime = img.storage_key, img.mime_type
    if vision is None:
        async with session_scope() as db:
            img = await get_image(db, user_id, image_id)
            if img:
                img.vision_status = "failed"
        return
    try:
        data = await get_storage().get(key)
        ctx = await vision.analyze([ImageInput(data=data, mime_type=mime, image_id=str(image_id))], question=question, language=language)
        status, payload = "ready", ctx.model_dump()
    except Exception as e:  # noqa: BLE001
        log.warning("vision_failed", image_id=str(image_id), error=type(e).__name__)
        status, payload = "failed", None
    async with session_scope() as db:
        img = await get_image(db, user_id, image_id)
        if img is not None:
            img.vision_status = status
            img.vision_context = payload


async def ensure_contexts(user_id: uuid.UUID, image_ids: list[uuid.UUID], *, timeout_s: float = 20.0, language: Lang = "en") -> None:
    """Wait for (or run) vision analysis of the given images, bounded by a timeout."""
    pending = []
    for iid in image_ids:
        task = _tasks.get(iid)
        if task is None:
            async with session_scope() as db:
                img = await get_image(db, user_id, iid)
                if img is None or img.vision_status != "pending":
                    continue
            schedule_analysis(user_id, iid, language=language)
            task = _tasks.get(iid)
        if task is not None:
            pending.append(task)
    if pending:
        await asyncio.wait(pending, timeout=timeout_s)


async def image_parts(images: list[UploadedImage]) -> list[ImagePart]:
    parts = []
    for img in images:
        data = await get_storage().get(img.storage_key)
        parts.append(ImagePart(url=f"data:{img.mime_type};base64,{base64.b64encode(data).decode()}", detail="auto"))
    return parts


def context_line(img: UploadedImage, *, short_id: bool = True) -> str:
    ident = str(img.id)[:8] if short_id else str(img.id)
    if img.vision_status == "ready" and img.vision_context:
        c = ImageContext.model_validate(img.vision_context)
        bits = [c.caption]
        if c.description:
            bits.append(c.description)
        if c.visible_text:
            bits.append(f'Visible text: "{c.visible_text}"')
        return f"[image #{ident}] " + " ".join(bits)
    if img.vision_status == "failed":
        return f"[image #{ident}] (could not be analyzed)"
    return f"[image #{ident}] (analysis pending)"
