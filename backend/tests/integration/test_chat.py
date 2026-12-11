import pytest

from tests.conftest import parse_sse

pytestmark = pytest.mark.integration


async def _send(client, cid, content, **kw):
    r = await client.post(f"/api/conversations/{cid}/messages", json={"content": content, **kw})
    assert r.status_code == 200, r.text
    return parse_sse(r.text)


async def test_streaming_reply_persists_both_turns(make_user, providers):
    from app.services.companion.service import drain_background

    u = await make_user("chat@example.com")
    cid = (await u.post("/api/conversations", json={})).json()["id"]
    events = await _send(u, cid, "Hôm nay mình hơi mệt")
    kinds = [e for e, _ in events]
    assert kinds[0] == "meta" and kinds[-1] == "done" and "delta" in kinds
    meta = events[0][1]
    assert meta["language"] == "vi" and meta["reply_language"] == "vi" and meta["emotion"] == "tired"
    reply = "".join(d["text"] for e, d in events if e == "delta")
    assert reply == "Mình nghe nè. Bạn kể tiếp đi!"
    assert "llm_ttft_ms" in events[-1][1]["metrics"]

    await drain_background()
    msgs = (await u.get(f"/api/conversations/{cid}/messages")).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["content"] == reply and msgs[1]["language"] == "vi"
    # analyze_turn job was enqueued after the reply, not before
    assert any(name == "analyze_turn" for name, _ in providers["queue"].jobs)


async def test_history_is_sent_and_language_follows_user(make_user, providers):
    from app.services.companion.service import drain_background

    u = await make_user("hist@example.com")
    cid = (await u.post("/api/conversations", json={})).json()["id"]
    await _send(u, cid, "Chào em, anh tên Tú")
    await drain_background()
    events = await _send(u, cid, "Can we switch to English?")
    assert events[0][1]["reply_language"] == "en"
    last_call = providers["llm"].calls[-1]
    assert "Reply in English" in last_call[0].text()
    assert any("anh tên Tú" in m.text() for m in last_call[1:])


async def test_tool_loop_remember_and_search(make_user, providers):
    from app.services.companion.service import drain_background
    from app.services.providers.base import ToolCall

    state = {"n": 0}

    def responder(messages, tools):
        state["n"] += 1
        if state["n"] == 1:
            return [ToolCall(id="c1", name="remember", arguments={"content": "Người dùng dị ứng đậu phộng", "kind": "semantic"})]
        return "Ok, mình nhớ rồi nhé."

    providers["llm"].responder = responder
    u = await make_user("tool@example.com")
    cid = (await u.post("/api/conversations", json={})).json()["id"]
    events = await _send(u, cid, "Nhớ giúp mình là mình dị ứng đậu phộng nha")
    assert ("tool", {"name": "remember"}) in events
    assert events[-1][0] == "done"
    await drain_background()
    mems = (await u.get("/api/memories")).json()
    assert mems[0]["content"] == "Người dùng dị ứng đậu phộng" and mems[0]["source"] == "tool"


async def test_llm_failure_returns_friendly_error(make_user, providers):
    from app.services.providers.base import ProviderError

    def boom(messages, tools):
        raise ProviderError("down")

    providers["llm"].responder = boom
    u = await make_user("err@example.com")
    cid = (await u.post("/api/conversations", json={})).json()["id"]
    events = await _send(u, cid, "hello there my friend")
    assert events[-1][0] == "error" and "Sorry" in events[-1][1]["message"]


async def test_empty_message_rejected(make_user):
    u = await make_user("empty@example.com")
    cid = (await u.post("/api/conversations", json={})).json()["id"]
    r = await u.post(f"/api/conversations/{cid}/messages", json={"content": "   "})
    assert r.status_code == 422
