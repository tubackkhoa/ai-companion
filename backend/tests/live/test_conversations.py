"""Full-stack sample conversations against the real LLM (tests/fixtures/conversations/*.yaml).

Wires the real LLM + vision, local bge-m3 embeddings from the inference server, the test DB and an
inline job queue, then drives the HTTP API exactly like the frontend does. Between sessions the
end-of-session consolidation job runs, so the second session exercises cross-session recall.

Needs: DEEPSEEK_API_KEY, `make infra`, `make inference`.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import pytest_asyncio
import yaml

from app.services.companion.language import detect_language
from tests.conftest import parse_sse, register

pytestmark = [pytest.mark.live, pytest.mark.integration]
FIXTURES = sorted((Path(__file__).parents[1] / "fixtures" / "conversations").glob("*.yaml"))


@pytest_asyncio.fixture
async def live_client(clean_db, live_settings, live_llm, live_vision):
    from app.services.companion.service import CompanionService, drain_background, set_companion_service
    from app.services.memory.service import MemoryService, set_memory_service
    from app.services.providers.factory import build_embedder, reset_providers, set_providers
    from app.workers.queue import InlineQueue, set_queue

    emb = build_embedder(live_settings.model_copy(update={"embedding_provider": "inference"}))
    try:
        await emb.embed(["ping"], kind="query")
    except Exception:  # noqa: BLE001
        pytest.skip("inference server (embeddings) not running: make inference")
    queue = InlineQueue()
    reset_providers()
    set_providers(llm=live_llm, vision=live_vision, embedder=emb)
    set_memory_service(MemoryService(llm=live_llm, embedder=emb))
    set_companion_service(CompanionService(llm=live_llm, queue=queue))
    set_queue(queue)

    from app.main import create_app

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://test", timeout=120) as c:
        data = await register(c, "live@example.com", name="Lan")
        c.headers["Authorization"] = f"Bearer {data['access_token']}"
        c.user_id = data["user"]["id"]  # type: ignore[attr-defined]
        yield c
    await drain_background()
    set_companion_service(None)
    set_memory_service(None)
    set_queue(None)
    reset_providers()


async def _say(c: httpx.AsyncClient, cid: str, text: str) -> tuple[str, list[str], dict]:
    r = await c.post(f"/api/conversations/{cid}/messages", json={"content": text})
    assert r.status_code == 200, r.text
    events = parse_sse(r.text)
    reply = "".join(d.get("text", "") for e, d in events if e == "delta")
    meta = next((d for e, d in events if e == "meta"), {})
    done = next((d for e, d in events if e == "done"), {})
    assert not any(e == "error" for e, _ in events), events
    return reply, [m["content"] for m in meta.get("memories", [])], done


@pytest.mark.parametrize("path", FIXTURES, ids=[p.stem for p in FIXTURES])
async def test_sample_conversation(live_client, path):
    from app.services.companion.service import drain_background
    from app.workers.jobs import end_of_session

    spec = yaml.safe_load(path.read_text())
    print(f"\n=== {spec['name']}: {spec['description']}")
    for i, session in enumerate(spec["sessions"]):
        cid = (await live_client.post("/api/conversations", json={})).json()["id"]
        for turn in session["turns"]:
            reply, recalled, done = await _say(live_client, cid, turn["user"])
            exp = turn.get("expect", {})
            print(f"[s{i}] USER: {turn['user']}\n[s{i}] MAI : {reply}\n      recalled={recalled} metrics={done.get('metrics')}")
            assert reply.strip()
            if "language" in exp:
                assert detect_language(reply).dominant == exp["language"], reply
            if "recalled_any" in exp:
                assert any(k.lower() in " ".join(recalled).lower() for k in exp["recalled_any"]), recalled
            if "reply_any" in exp:
                assert any(k.lower() in reply.lower() for k in exp["reply_any"]), reply
        await drain_background()
        rep = await end_of_session({}, user_id=live_client.user_id, conversation_id=cid)
        print(f"[s{i}] consolidation → {rep}")
