from __future__ import annotations

import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.deps import ACCESS_COOKIE, DB, REFRESH_COOKIE, CurrentUser
from app.core.rate_limit import rate_limit
from app.core.redis import get_redis
from app.core.security import create_token, decode_token, hash_password, verify_password
from app.models import User
from app.repositories.settings import (
    get_or_create_personality,
    get_or_create_profile,
    get_or_create_voice_settings,
)
from app.schemas.auth import AuthOut, LoginIn, RegisterIn, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])
_auth_limit = rate_limit("auth", lambda: get_settings().rate_limit_auth_per_min)


async def _issue(response: Response, user: User) -> AuthOut:
    s = get_settings()
    access, _, access_ttl = create_token(user.id, "access")
    refresh, jti, refresh_ttl = create_token(user.id, "refresh")
    await get_redis().set(f"rt:{jti}", str(user.id), ex=refresh_ttl)
    common = {"httponly": True, "secure": s.cookie_secure, "samesite": "lax"}
    response.set_cookie(ACCESS_COOKIE, access, max_age=access_ttl, path="/", **common)
    response.set_cookie(REFRESH_COOKIE, refresh, max_age=refresh_ttl, path="/api/auth", **common)
    return AuthOut(user=UserOut.model_validate(user), access_token=access, expires_in=access_ttl)


@router.post("/register", response_model=AuthOut, status_code=201, dependencies=[Depends(_auth_limit)])
async def register(body: RegisterIn, response: Response, db: DB) -> AuthOut:
    email = body.email.lower()
    exists = await db.scalar(select(func.count()).select_from(User).where(User.email == email))
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password), display_name=body.display_name)
    db.add(user)
    await db.flush()
    profile = await get_or_create_profile(db, user.id)
    if body.display_name:
        profile.preferred_name = body.display_name
        profile.field_meta = {"preferred_name": {"source": "user", "explicit": True, "confidence": 1.0}}
    await get_or_create_personality(db, user.id)
    await get_or_create_voice_settings(db, user.id)
    await db.commit()
    return await _issue(response, user)


@router.post("/login", response_model=AuthOut, dependencies=[Depends(_auth_limit)])
async def login(body: LoginIn, response: Response, db: DB) -> AuthOut:
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return await _issue(response, user)


@router.post("/refresh", response_model=AuthOut, dependencies=[Depends(_auth_limit)])
async def refresh(request: Request, response: Response, db: DB) -> AuthOut:
    token = request.cookies.get(REFRESH_COOKIE) or request.headers.get("x-refresh-token")
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No refresh token")
    try:
        payload = decode_token(token, "refresh")
    except jwt.PyJWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid refresh token") from e
    # Rotation: each refresh token is single-use.
    owner = await get_redis().getdel(f"rt:{payload['jti']}")
    if owner is None or owner != payload["sub"]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token revoked")
    user = await db.get(User, uuid.UUID(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found")
    return await _issue(response, user)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response) -> Response:
    token = request.cookies.get(REFRESH_COOKIE)
    if token:
        try:
            payload = decode_token(token, "refresh")
            await get_redis().delete(f"rt:{payload['jti']}")
        except jwt.PyJWTError:
            pass
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
    response.status_code = 204
    return response


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
