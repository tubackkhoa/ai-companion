"""User-level data isolation: user B must never see or modify user A's data."""

import io

import pytest
from PIL import Image

pytestmark = pytest.mark.integration


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (10, 20, 30)).save(buf, format="PNG")
    return buf.getvalue()


async def test_cross_user_access_is_denied(make_user):
    a = await make_user("alice@example.com")
    b = await make_user("bob@example.com")

    conv = (await a.post("/api/conversations", json={"title": "secret"})).json()
    mem = (await a.post("/api/memories", json={"content": "Alice's bank PIN hint is her cat's name"})).json()
    img = (await a.post("/api/images", files={"file": ("x.png", _png(), "image/png")})).json()

    for method, path in [
        ("get", f"/api/conversations/{conv['id']}"),
        ("get", f"/api/conversations/{conv['id']}/messages"),
        ("patch", f"/api/conversations/{conv['id']}"),
        ("delete", f"/api/conversations/{conv['id']}"),
        ("patch", f"/api/memories/{mem['id']}"),
        ("delete", f"/api/memories/{mem['id']}"),
        ("get", f"/api/images/{img['id']}"),
        ("get", f"/api/images/{img['id']}/meta"),
        ("delete", f"/api/images/{img['id']}"),
    ]:
        kwargs = {"json": {"title": "x", "content": "x"}} if method == "patch" else {}
        r = await getattr(b, method)(path, **kwargs)
        assert r.status_code == 404, (method, path, r.status_code)

    r = await b.post(f"/api/conversations/{conv['id']}/messages", json={"content": "hi"})
    assert r.status_code == 404
    r = await b.post("/api/livekit/token", json={"conversation_id": conv["id"]})
    assert r.status_code == 404

    assert (await b.get("/api/conversations")).json() == []
    assert (await b.get("/api/memories")).json() == []
    hits = (await b.get("/api/memories/search", params={"q": "bank PIN cat"})).json()
    assert hits == []

    # B cannot attach A's image to B's own conversation
    b_conv = (await b.post("/api/conversations", json={})).json()
    r = await b.post(f"/api/conversations/{b_conv['id']}/messages", json={"content": "look", "image_ids": [img["id"]]})
    assert r.status_code == 200
    msgs = (await b.get(f"/api/conversations/{b_conv['id']}/messages")).json()
    assert msgs[0]["image_ids"] == []

    # A still has everything
    assert (await a.get(f"/api/conversations/{conv['id']}")).status_code == 200
    assert len((await a.get("/api/memories")).json()) == 1


async def test_account_deletion_removes_data_and_files(make_user, providers):
    from pathlib import Path

    from app.core.config import get_settings

    a = await make_user("carol@example.com")
    uid = a.user["id"]
    await a.post("/api/images", files={"file": ("x.png", _png(), "image/png")})
    user_dir = Path(get_settings().upload_dir) / uid
    assert user_dir.is_dir()  # noqa: ASYNC240 (test-only, local tmp dir)
    assert (await a.delete("/api/me")).status_code == 204
    assert not user_dir.exists()  # noqa: ASYNC240
    assert (await a.get("/api/conversations")).status_code == 401
