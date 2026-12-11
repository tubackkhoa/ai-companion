"""Provider-level checks against the real API: streaming, thinking disabled, tools, JSON, vision."""

from __future__ import annotations

import base64
import io
import time
from datetime import UTC, datetime

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.services.companion.language import detect_language
from app.services.memory.extraction import extract_candidates
from app.services.providers.base import (
    ChatMessage,
    FinishedEvent,
    ImageInput,
    ImagePart,
    TextDelta,
    TextPart,
    ToolSpec,
    UsageEvent,
    collect,
)

pytestmark = pytest.mark.live


async def test_streaming_vietnamese_reply_and_ttft(live_llm):
    msgs = [
        ChatMessage(role="system", content="Bạn là một người bạn thân thiện. Trả lời ngắn gọn bằng tiếng Việt."),
        ChatMessage(role="user", content="Chào bạn! Hôm nay mình hơi mệt."),
    ]
    t0 = time.perf_counter()
    ttft, text, usage, finish = None, "", None, None
    async for ev in live_llm.stream_chat(msgs, max_tokens=120):
        if isinstance(ev, TextDelta):
            ttft = ttft or time.perf_counter() - t0
            text += ev.text
        elif isinstance(ev, UsageEvent):
            usage = ev
        elif isinstance(ev, FinishedEvent):
            finish = ev.reason
    print(f"\n[live] ttft={ttft * 1000:.0f} ms total={(time.perf_counter() - t0) * 1000:.0f} ms usage={usage} → {text!r}")
    assert text.strip()
    assert detect_language(text).dominant == "vi"
    assert finish in ("stop", "length")
    assert usage is not None and usage.completion_tokens > 0
    assert ttft < 5.0


async def test_english_reply_follows_user_language(live_llm):
    msgs = [
        ChatMessage(role="system", content="You are a friendly companion. Reply in the user's language, one sentence."),
        ChatMessage(role="user", content="I just got back from a long run, feeling great!"),
    ]
    out = await collect(live_llm.stream_chat(msgs, max_tokens=80))
    assert detect_language(out.text).dominant == "en", out.text


async def test_tool_call_round_trip(live_llm):
    tool = ToolSpec(
        name="get_current_datetime",
        description="Get the current date and time for the user. Call this whenever the user asks about the date or time.",
        parameters={"type": "object", "properties": {}, "additionalProperties": False},
    )
    msgs = [
        ChatMessage(role="system", content="Use tools when needed. Answer briefly."),
        ChatMessage(role="user", content="Hôm nay là thứ mấy vậy?"),
    ]
    first = await collect(live_llm.stream_chat(msgs, tools=[tool], max_tokens=200))
    assert first.tool_calls, f"expected a tool call, got text {first.text!r}"
    call = first.tool_calls[0]
    assert call.name == "get_current_datetime"
    msgs += [
        ChatMessage(role="assistant", content=first.text, tool_calls=first.tool_calls),
        ChatMessage(role="tool", tool_call_id=call.id, content='{"date": "2026-12-11", "weekday": "Thursday", "time": "09:30"}'),
    ]
    second = await collect(live_llm.stream_chat(msgs, tools=[tool], max_tokens=200))
    print(f"\n[live] tool answer → {second.text!r}")
    assert any(k in second.text.lower() for k in ("thứ năm", "thứ 5", "11")), second.text


@pytest.mark.parametrize(
    ("turns", "expect_any"),
    [
        ([("user", "Mình tên là Lan, đang làm kỹ sư phần mềm ở Đà Nẵng. Cuối tuần mình hay đi bơi.")],
         ["Lan", "kỹ sư", "bơi"]),
        ([("user", "My sister Mia is getting married next Saturday and I'm giving a speech.")], ["Mia", "speech", "married", "wedding"]),
        ([("user", "Tuần sau mình có deadline cho cái feature mới, team đang hơi stress.")], ["deadline", "feature"]),
    ],
)
async def test_json_memory_extraction(live_llm, turns, expect_any):
    res = await extract_candidates(live_llm, turns, known=[], today=datetime(2026, 12, 11, tzinfo=UTC))
    print(f"\n[live] extraction → {res.model_dump()}")
    assert res.memories
    joined = " ".join(m.content for m in res.memories)
    assert any(k.lower() in joined.lower() for k in expect_any)
    user_lang = detect_language(turns[0][1]).dominant
    assert any(detect_language(m.content).dominant == user_lang for m in res.memories)


async def test_extraction_skips_hypotheticals_and_questions(live_llm):
    turns = [("user", "Nếu mình là tỷ phú thì mình sẽ mua một hòn đảo, haha. Mà bạn nghĩ sao về AI?")]
    res = await extract_candidates(live_llm, turns, known=[], today=datetime(2026, 12, 11, tzinfo=UTC))
    print(f"\n[live] hypothetical → {res.model_dump()}")
    assert not any("đảo" in m.content and m.confidence >= 0.5 for m in res.memories)


def _test_image() -> bytes:
    img = Image.new("RGB", (640, 400), (250, 245, 230))
    d = ImageDraw.Draw(img)
    d.ellipse((60, 80, 300, 320), fill=(220, 30, 30))
    d.rectangle((360, 120, 580, 300), fill=(30, 80, 220))
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 56)
    except OSError:
        font = ImageFont.load_default(size=56)
    d.text((390, 180), "B42", fill=(255, 255, 255), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def test_vision_structured_context(live_vision):
    png = _test_image()
    ctx = await live_vision.analyze([ImageInput(data=png, mime_type="image/png")], question="Có gì trong ảnh?", language="vi")
    print(f"\n[live] vision → {ctx.model_dump()}")
    blob = " ".join([ctx.caption, ctx.description, ctx.visible_text, ctx.answer, *ctx.objects]).lower()
    assert "42" in blob
    assert any(k in blob for k in ("đỏ", "red", "tròn", "circle"))


async def test_image_in_chat_message(live_llm):
    url = "data:image/png;base64," + base64.b64encode(_test_image()).decode()
    msgs = [ChatMessage(role="user", content=[TextPart("What text is written on the blue shape? Answer with the text only."), ImagePart(url)])]
    out = await collect(live_llm.stream_chat(msgs, max_tokens=30))
    assert "B42" in out.text.replace(" ", "").upper(), out.text
