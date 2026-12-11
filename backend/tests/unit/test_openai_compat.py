"""Verifies the DeepSeek/OpenAI-compatible request shape and stream parsing with a mock transport
(no network): thinking disabled, tools, streamed tool-call assembly, image parts, JSON mode retry."""

import json

import httpx
import pytest
from pydantic import BaseModel

from app.services.providers.base import ChatMessage, ImagePart, TextPart, ToolSpec, collect
from app.services.providers.openai_compat import OpenAICompatibleLLM


def _sse(chunks):
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})


def _chunk(delta=None, finish=None, usage=None):
    c = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "deepseek-flash",
         "choices": [{"index": 0, "delta": delta or {}, "finish_reason": finish}] if delta is not None or finish else []}
    if usage:
        c["usage"] = usage
    return c


def _llm(handler, vision=True):
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return OpenAICompatibleLLM(base_url="https://api.deepseek.com", api_key="k", model="deepseek-flash",
                               supports_vision=vision, http_client=client, max_retries=0)


@pytest.mark.asyncio
async def test_stream_text_and_request_shape():
    seen = {}

    def handler(req: httpx.Request):
        seen.update(json.loads(req.content))
        return _sse([_chunk({"role": "assistant", "content": "Xin "}), _chunk({"content": "chào"}), _chunk(finish="stop"),
                     _chunk(None, usage={"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12})])

    out = await collect(_llm(handler).stream_chat([ChatMessage(role="user", content="hi")]))
    assert out.text == "Xin chào" and out.finish_reason == "stop" and out.usage.prompt_tokens == 10
    assert seen["model"] == "deepseek-flash" and seen["stream"] is True
    assert seen["thinking"] == {"type": "disabled"}  # thinking must be off for low latency


@pytest.mark.asyncio
async def test_streamed_tool_call_assembly():
    def handler(req):
        body = json.loads(req.content)
        assert body["tools"][0]["function"]["name"] == "search_memory"
        return _sse([
            _chunk({"tool_calls": [{"index": 0, "id": "call_1", "type": "function", "function": {"name": "search_memory", "arguments": "{\"que"}}]}),
            _chunk({"tool_calls": [{"index": 0, "function": {"arguments": "ry\": \"cà phê\"}"}}]}),
            _chunk(finish="tool_calls"),
        ])

    tools = [ToolSpec(name="search_memory", description="d", parameters={"type": "object", "properties": {}})]
    out = await collect(_llm(handler).stream_chat([ChatMessage(role="user", content="x")], tools=tools))
    assert out.tool_calls[0].name == "search_memory" and out.tool_calls[0].arguments == {"query": "cà phê"}


@pytest.mark.asyncio
async def test_image_parts_serialized_as_image_url():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return _sse([_chunk({"content": "ok"}), _chunk(finish="stop")])

    msg = ChatMessage(role="user", content=[ImagePart(url="data:image/webp;base64,AAA"), TextPart(text="what is this?")])
    await collect(_llm(handler).stream_chat([msg]))
    parts = seen["messages"][0]["content"]
    assert parts[0] == {"type": "image_url", "image_url": {"url": "data:image/webp;base64,AAA", "detail": "auto"}}


@pytest.mark.asyncio
async def test_images_rejected_for_non_vision_model():
    from app.services.providers.base import ProviderError

    llm = _llm(lambda r: _sse([]), vision=False)
    with pytest.raises(ProviderError):
        await collect(llm.stream_chat([ChatMessage(role="user", content=[ImagePart(url="data:,")])]))


class _Out(BaseModel):
    answer: str


@pytest.mark.asyncio
async def test_json_mode_retries_on_blank_content():
    calls = []

    def handler(req):
        body = json.loads(req.content)
        calls.append(body)
        content = "" if len(calls) == 1 else '{"answer": "42"}'
        return httpx.Response(200, json={"id": "x", "object": "chat.completion", "created": 0, "model": "deepseek-flash",
                                         "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]})

    out = await _llm(handler).complete_json([ChatMessage(role="user", content="q")], _Out)
    assert out.answer == "42" and len(calls) == 2
    assert calls[0]["response_format"] == {"type": "json_object"}
    assert "json" in calls[0]["messages"][0]["content"].lower()  # DeepSeek requires the word "json" in the prompt


@pytest.mark.asyncio
async def test_default_http_client_reports_connection_errors_as_provider_error():
    """Regression: openai>=3 builds its own httpx2 client; an `httpx.Timeout` made every request raise TypeError."""
    from app.services.providers.base import ProviderError

    llm = OpenAICompatibleLLM(base_url="http://127.0.0.1:9/v1", api_key="k", model="m", timeout_s=2.0, max_retries=0)
    with pytest.raises(ProviderError):
        await collect(llm.stream_chat([ChatMessage(role="user", content="hi")]))
