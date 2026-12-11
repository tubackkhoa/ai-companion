from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import Response

from app.core.config import get_settings
from app.core.deps import DB, CurrentUser
from app.core.rate_limit import rate_limit
from app.repositories.conversations import get_conversation
from app.repositories.images import get_image
from app.schemas.misc import ImageOut
from app.services.multimodal import image_service
from app.services.multimodal.storage import get_storage
from app.services.multimodal.validation import ImageValidationError

router = APIRouter(prefix="/images", tags=["images"])
_upload_limit = rate_limit("uploads", lambda: get_settings().rate_limit_uploads_per_min)


@router.post("", response_model=ImageOut, status_code=201, dependencies=[Depends(_upload_limit)])
async def upload(user: CurrentUser, db: DB, file: UploadFile = File(...), conversation_id: uuid.UUID | None = Form(None)):
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Image must be ≤ {get_settings().max_upload_mb} MB")
    if conversation_id is not None and await get_conversation(db, user.id, conversation_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    try:
        img = await image_service.upload_image(db, user.id, data, filename=file.filename, conversation_id=conversation_id)
    except ImageValidationError as e:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(e)) from e
    await db.commit()
    image_service.schedule_analysis(user.id, img.id)
    return img


@router.get("/{image_id}/meta", response_model=ImageOut)
async def meta(image_id: uuid.UUID, user: CurrentUser, db: DB):
    img = await get_image(db, user.id, image_id)
    if img is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    return img


@router.get("/{image_id}")
async def download(image_id: uuid.UUID, user: CurrentUser, db: DB) -> Response:
    img = await get_image(db, user.id, image_id)
    if img is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    data = await get_storage().get(img.storage_key)
    return Response(data, media_type=img.mime_type, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.delete("/{image_id}", status_code=204)
async def delete(image_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    img = await get_image(db, user.id, image_id)
    if img is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    await get_storage().delete(img.storage_key)
    await db.delete(img)
