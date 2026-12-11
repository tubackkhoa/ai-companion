"""Memory extraction, updates/contradictions, user controls, and cross-session recall."""

import uuid

import pytest

from app.services.memory.extraction import ExtractionResult, PairVerdicts
from tests.conftest import parse_sse

pytestmark = pytest.mark.integration


def _json_responder(extraction: dict, verdicts: dict | None = None):
    def respond(messages, schema):
        if schema is ExtractionResult:
            return extraction
        if schema is PairVerdicts:
            return verdicts or {"verdicts": []}
        return {}

    return respond


async def _chat(client, cid, text):
    r = await client.post(f"/api/conversations/{cid}/messages", json={"content": text})
    assert r.status_code == 200
    return parse_sse(r.text)


async def test_extraction_then_cross_session_recall(make_user, providers):
    from app.services.companion.service import drain_background
    from app.workers.jobs import end_of_session

    providers["llm"].json_responder = _json_responder({
        "memories": [
            {"kind": "episodic", "category": "event", "content": "Người dùng có buổi phỏng vấn ở công ty Acme vào thứ Sáu",
             "language": "vi", "importance": 0.8, "confidence": 0.9, "event_date": "2026-12-18"},
            {"kind": "semantic", "category": "preference", "content": "Người dùng thích uống cà phê sữa đá",
             "language": "vi", "importance": 0.4, "confidence": 0.9},
            {"kind": "semantic", "category": "other", "content": "maybe likes aliens (joke)", "language": "en",
             "importance": 0.1, "confidence": 0.2},
        ],
        "profile_updates": [{"field": "occupation", "value": "kỹ sư phần mềm", "confidence": 0.95, "explicit": True}],
    })
    u = await make_user("recall@example.com")
    uid = u.user["id"]

    # Session 1
    c1 = (await u.post("/api/conversations", json={})).json()["id"]
    await _chat(u, c1, "Thứ Sáu này mình có buổi phỏng vấn ở Acme, hồi hộp ghê")
    await _chat(u, c1, "À mình là kỹ sư phần mềm, sáng nào cũng uống cà phê sữa đá")
    await drain_background()
    rep = await end_of_session({}, user_id=uid, conversation_id=c1)
    assert rep["inserted"] == 2  # low-confidence joke filtered out

    mems = (await u.get("/api/memories")).json()
    assert {m["kind"] for m in mems} == {"episodic", "semantic"}
    interview = next(m for m in mems if "phỏng vấn" in m["content"])
    assert interview["source_conversation_id"] == c1 and interview["event_at"].startswith("2026-12-18")
    assert (await u.get("/api/profile")).json()["occupation"] == "kỹ sư phần mềm"

    # Session 2: a brand-new conversation recalls the interview
    c2 = (await u.post("/api/conversations", json={})).json()["id"]
    events = await _chat(u, c2, "Mai là phỏng vấn ở Acme rồi, mình hơi lo")
    recalled = [m["content"] for m in events[0][1]["memories"]]
    assert any("phỏng vấn" in c for c in recalled)
    system_prompt = providers["llm"].calls[-1][0].text()
    assert "Acme" in system_prompt and "kỹ sư phần mềm" in system_prompt

    # Re-running consolidation without new turns is a no-op
    assert (await end_of_session({}, user_id=uid, conversation_id=c1))["inserted"] == 0


async def test_duplicates_merge_and_contradictions_supersede(make_user, providers):
    from app.services.memory.extraction import CandidateMemory
    from app.services.memory.service import get_memory_service

    u = await make_user("update@example.com")
    uid = uuid.UUID(u.user["id"])
    svc = get_memory_service()
    first = CandidateMemory(kind="semantic", category="work", content="User works at Acme Corp as a backend engineer",
                            language="en", importance=0.6, confidence=0.8)
    rep = await svc.apply_candidates(uid, None, [first], [])
    assert rep.inserted == 1

    # exact restatement → merge (confidence reinforced, no new row)
    rep = await svc.apply_candidates(uid, None, [first.model_copy(update={"confidence": 0.85})], [])
    assert rep.merged == 1 and rep.inserted == 0
    mems = (await u.get("/api/memories")).json()
    assert len(mems) == 1 and mems[0]["confidence"] > 0.85

    # similar but changed fact → adjudicated as update → old one superseded
    providers["llm"].json_responder = _json_responder({}, {"verdicts": [{"index": 0, "relation": "update"}]})
    changed = CandidateMemory(kind="semantic", category="work", content="User works at Globex Corp as a backend engineer",
                              language="en", importance=0.6, confidence=0.9)
    rep = await svc.apply_candidates(uid, None, [changed], [])
    assert rep.superseded == 1 and rep.inserted == 1
    active = (await u.get("/api/memories")).json()
    assert [m["content"] for m in active] == ["User works at Globex Corp as a backend engineer"]
    superseded = (await u.get("/api/memories", params={"status": "superseded"})).json()
    assert superseded[0]["content"].startswith("User works at Acme")


async def test_user_can_edit_delete_and_disable_memory(make_user, providers):
    from app.workers.jobs import end_of_session

    u = await make_user("controls@example.com")
    m = (await u.post("/api/memories", json={"content": "Tôi thích mèo", "kind": "semantic"})).json()
    r = await u.patch(f"/api/memories/{m['id']}", json={"content": "Tôi thích chó"})
    assert r.json()["content"] == "Tôi thích chó" and r.json()["confidence"] == 1.0
    hits = (await u.get("/api/memories/search", params={"q": "thích chó"})).json()
    assert hits and hits[0]["memory"]["id"] == m["id"]
    assert (await u.delete(f"/api/memories/{m['id']}")).status_code == 204
    assert (await u.get("/api/memories")).json() == []

    # memory disabled → no extraction and no retrieval
    await u.patch("/api/profile", json={"memory_enabled": False})
    providers["llm"].json_responder = _json_responder({"memories": [
        {"kind": "semantic", "content": "User has a dog named Mochi", "language": "en", "importance": 0.5, "confidence": 0.9}]})
    cid = (await u.post("/api/conversations", json={})).json()["id"]
    await _chat(u, cid, "My dog Mochi is so cute")
    rep = await end_of_session({}, user_id=u.user["id"], conversation_id=cid)
    assert rep["inserted"] == 0 and (await u.get("/api/memories")).json() == []


async def test_delete_all_requires_confirmation(make_user):
    u = await make_user("wipe@example.com")
    await u.post("/api/memories", json={"content": "a"})
    assert (await u.delete("/api/memories")).status_code == 400
    assert (await u.delete("/api/memories", params={"confirm": "true"})).json() == {"deleted": 1}
