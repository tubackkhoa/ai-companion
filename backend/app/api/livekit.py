from __future__ import annotations

import json
import secrets
from datetime import timedelta
from urllib.parse import urlsplit, urlunsplit

from fastapi import APIRouter, Depends, HTTPException, Request, status
from livekit import api

from app.core.config import get_settings
from app.core.deps import DB, CurrentUser
from app.core.rate_limit import rate_limit
from app.models import AgentSession
from app.repositories import conversations as repo
from app.schemas.misc import LiveKitTokenIn, LiveKitTokenOut

router = APIRouter(prefix="/livekit", tags=["voice"])
_lk_limit = rate_limit("livekit", lambda: get_settings().rate_limit_livekit_per_min)
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def public_livekit_url(configured: str, request_host: str | None) -> str:
    """The LiveKit URL to hand a browser.

    When LIVEKIT_PUBLIC_URL still points at localhost but the browser reached us through another
    address (a droplet's IP, a LAN IP), "localhost" would be the browser's own machine. Swap in the
    hostname the browser used, keeping scheme and port. Anything else configured is returned as is."""
    parts = urlsplit(configured)
    if parts.hostname not in _LOOPBACK or not request_host:
        return configured
    host = urlsplit(f"//{request_host.split(',')[0].strip()}").hostname
    if not host or host in _LOOPBACK:
        return configured
    netloc = f"[{host}]" if ":" in host else host
    if parts.port:
        netloc += f":{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))


@router.post("/token", response_model=LiveKitTokenOut, dependencies=[Depends(_lk_limit)])
async def create_token(body: LiveKitTokenIn, user: CurrentUser, db: DB, request: Request) -> LiveKitTokenOut:
    """Mint a short-lived LiveKit token for a fresh room and dispatch the companion agent into it.

    The agent learns who it is talking to from the dispatch metadata, which only this server can set
    (it is inside the signed token), so a client cannot impersonate another user."""
    s = get_settings()
    if body.conversation_id is not None:
        conv = await repo.get_conversation(db, user.id, body.conversation_id)
        if conv is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    else:
        conv = await repo.create_conversation(db, user.id, None)

    room = f"companion-{str(user.id)[:8]}-{secrets.token_hex(6)}"
    session = AgentSession(user_id=user.id, conversation_id=conv.id, room_name=room, status="created", metrics={})
    db.add(session)
    await db.flush()

    metadata = json.dumps({"user_id": str(user.id), "conversation_id": str(conv.id), "session_id": str(session.id)})
    identity = f"user-{user.id}"
    token = (
        api.AccessToken(s.livekit_api_key, s.livekit_api_secret)
        .with_identity(identity)
        .with_name(user.display_name or "User")
        .with_ttl(timedelta(seconds=s.livekit_token_ttl_s))
        .with_grants(api.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True,
                                     can_publish_data=True, can_publish_sources=["microphone"]))
        .with_room_config(
            api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=s.livekit_agent_name, metadata=metadata)])
        )
        .to_jwt()
    )
    # Behind the Next.js proxy the browser-facing host arrives as x-forwarded-host.
    url = public_livekit_url(s.livekit_public_url, request.headers.get("x-forwarded-host") or request.headers.get("host"))
    return LiveKitTokenOut(token=token, url=url, room=room, conversation_id=conv.id, identity=identity)
