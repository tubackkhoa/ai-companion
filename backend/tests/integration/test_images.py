import io

import pytest
from PIL import Image

from tests.conftest import parse_sse

pytestmark = pytest.mark.integration


def _png(color=(255, 140, 0)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 240), color).save(buf, format="PNG")
    return buf.getvalue()


async def _wait_ready(client, image_id, tries=50):
    import asyncio

    for _ in range(tries):
        meta = (await client.get(f"/api/images/{image_id}/meta")).json()
        if meta["vision_status"] != "pending":
            return meta
        await asyncio.sleep(0.05)
    raise AssertionError("vision analysis did not finish")


async def test_upload_validate_and_vision_context(make_user, providers):
    u = await make_user("img@example.com")
    r = await u.post("/api/images", files={"file": ("cat.png", _png(), "image/png")})
    assert r.status_code == 201
    img = r.json()
    assert img["mime_type"] == "image/webp" and img["width"] == 320
    meta = await _wait_ready(u, img["id"])
    assert meta["vision_status"] == "ready" and "cat" in meta["vision_context"]["caption"]
    raw = await u.get(f"/api/images/{img['id']}")
    assert raw.status_code == 200 and raw.headers["content-type"] == "image/webp"


async def test_rejects_invalid_upload(make_user):
    u = await make_user("bad@example.com")
    r = await u.post("/api/images", files={"file": ("evil.png", b"<script>alert(1)</script>", "image/png")})
    assert r.status_code == 415


async def test_image_plus_text_turn_and_later_reference(make_user, providers):
    from app.services.companion.service import drain_background

    u = await make_user("imgchat@example.com")
    cid = (await u.post("/api/conversations", json={})).json()["id"]
    img = (await u.post("/api/images", files={"file": ("cat.png", _png(), "image/png")}, data={"conversation_id": cid})).json()
    await _wait_ready(u, img["id"])

    r = await u.post(f"/api/conversations/{cid}/messages", json={"content": "Con mèo này giống gì?", "image_ids": [img["id"]]})
    events = parse_sse(r.text)
    assert events[0][1]["image_ids"] == [img["id"]] and events[-1][0] == "done"
    # current turn: the actual image is attached for the vision-capable chat model
    current = providers["llm"].calls[-1][-1]
    assert current.has_images() and current.text() == "Con mèo này giống gì?"
    await drain_background()

    # later turn: the image is NOT re-sent; only its stored description is referenced
    await u.post(f"/api/conversations/{cid}/messages", json={"content": "Lúc nãy con mèo nằm trên cái gì vậy?"})
    later = providers["llm"].calls[-1]
    assert not any(m.has_images() for m in later)
    assert any("image #" in m.text() and "laptop" in m.text() for m in later[1:])


async def test_non_vision_llm_uses_structured_context(make_user, providers):
    providers["llm"].capabilities.vision = False
    u = await make_user("novision@example.com")
    cid = (await u.post("/api/conversations", json={})).json()["id"]
    img = (await u.post("/api/images", files={"file": ("c.png", _png(), "image/png")})).json()
    r = await u.post(f"/api/conversations/{cid}/messages", json={"content": "What is it?", "image_ids": [img["id"]]})
    assert parse_sse(r.text)[-1][0] == "done"
    current = providers["llm"].calls[-1][-1]
    assert not current.has_images() and "orange cat" in current.text().lower()
