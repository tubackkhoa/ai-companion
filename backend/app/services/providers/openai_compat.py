"""OpenAI-compatible Chat Completions providers (DeepSeek is configured through these).

DeepSeek specifics handled here (verified against api-docs.deepseek.com, 2026-12-11):
* thinking mode is ON by default; it is disabled with `extra_body={"thinking": {"type": "disabled"}}`
* JSON mode can return blank content → retried once with a stricter instruction
* images are only allowed in user/system/tool messages (never assistant)
"""

from __future__ import annotations

import base64
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI, RateLimitError, Timeout
from pydantic import ValidationError

from app.core.logging import get_logger

try:  # openai>=3 runs on httpx2 by default; a legacy httpx client can still be injected (tests do)
    import httpx2

    _TRANSPORT_ERRORS: tuple[type[BaseException], ...] = (httpx.HTTPError, httpx2.HTTPError)
except ImportError:  # pragma: no cover - openai<3
    _TRANSPORT_ERRORS = (httpx.HTTPError,)
from app.services.providers.base import (
    ChatMessage,
    FinishedEvent,
    ImageContext,
    ImageInput,
    ImagePart,
    Lang,
    LLMCapabilities,
    LLMEvent,
    ProviderError,
    Reasoning,
    T,
    TextDelta,
    TextPart,
    ToolCall,
    ToolCallEvent,
    ToolSpec,
    UsageEvent,
)

log = get_logger(__name__)


def _to_openai_message(m: ChatMessage) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": m.role}
    if isinstance(m.content, str):
        msg["content"] = m.content
    else:
        if m.role == "assistant":  # providers reject images in assistant turns
            msg["content"] = m.text()
        else:
            parts: list[dict[str, Any]] = []
            for p in m.content:
                if isinstance(p, TextPart):
                    parts.append({"type": "text", "text": p.text})
                elif isinstance(p, ImagePart):
                    parts.append({"type": "image_url", "image_url": {"url": p.url, "detail": p.detail}})
            msg["content"] = parts
    if m.tool_calls:
        msg["tool_calls"] = [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.name, "arguments": tc.raw_arguments or json.dumps(tc.arguments)},
            }
            for tc in m.tool_calls
        ]
        if not msg.get("content"):
            msg["content"] = None
    if m.tool_call_id:
        msg["tool_call_id"] = m.tool_call_id
    return msg


def _tool_param(t: ToolSpec) -> dict[str, Any]:
    return {"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}


class OpenAICompatibleLLM:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        supports_vision: bool = False,
        reasoning_style: str = "deepseek",
        timeout_s: float = 60.0,
        max_retries: int = 2,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_key:
            raise ProviderError("LLM API key is not configured (set DEEPSEEK_API_KEY or LLM_API_KEY)")
        self.model = model
        self.capabilities = LLMCapabilities(streaming=True, tools=True, json_mode=True, vision=supports_vision)
        self._reasoning_style = reasoning_style
        self._client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=Timeout(timeout_s, connect=10.0),
            max_retries=max_retries,
            http_client=http_client,
        )

    def _reasoning_kwargs(self, reasoning: Reasoning) -> dict[str, Any]:
        if self._reasoning_style == "deepseek":
            if reasoning == "off":
                return {"extra_body": {"thinking": {"type": "disabled"}}}
            return {"extra_body": {"thinking": {"type": "enabled"}}, "reasoning_effort": reasoning}
        if self._reasoning_style == "openai" and reasoning != "off":
            return {"reasoning_effort": reasoning}
        return {}

    async def stream_chat(
        self,
        messages: list[ChatMessage],
        *,
        tools: list[ToolSpec] | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        reasoning: Reasoning = "off",
    ) -> AsyncIterator[LLMEvent]:
        if not self.capabilities.vision and any(m.has_images() for m in messages):
            raise ProviderError(f"model {self.model} is not configured for image input")
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_openai_message(m) for m in messages],
            "stream": True,
            "stream_options": {"include_usage": True},
            **self._reasoning_kwargs(reasoning),
        }
        if tools:
            kwargs["tools"] = [_tool_param(t) for t in tools]
            kwargs["tool_choice"] = "auto"
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
        if temperature is not None:
            kwargs["temperature"] = temperature

        t0 = time.perf_counter()
        try:
            stream = await self._client.chat.completions.create(**kwargs)
        except (APIConnectionError, APITimeoutError, RateLimitError, APIStatusError) as e:
            raise ProviderError(f"LLM request failed: {type(e).__name__}: {getattr(e, 'message', e)}") from e

        pending: dict[int, dict[str, Any]] = {}
        finish_reason: str | None = None
        first = True
        try:
            async for chunk in stream:
                if chunk.usage:
                    details = getattr(chunk.usage, "prompt_tokens_details", None)
                    cached = getattr(chunk.usage, "prompt_cache_hit_tokens", None) or (
                        getattr(details, "cached_tokens", 0) if details else 0
                    )
                    yield UsageEvent(
                        prompt_tokens=chunk.usage.prompt_tokens or 0,
                        completion_tokens=chunk.usage.completion_tokens or 0,
                        cached_prompt_tokens=cached or 0,
                    )
                if not chunk.choices:
                    continue
                choice = chunk.choices[0]
                delta = choice.delta
                if delta is not None:
                    if delta.content:
                        if first:
                            log.debug("llm_first_token", model=self.model, ttft_ms=round((time.perf_counter() - t0) * 1000))
                            first = False
                        yield TextDelta(delta.content)
                    for tc in delta.tool_calls or []:
                        slot = pending.setdefault(tc.index, {"id": "", "name": "", "args": ""})
                        if tc.id:
                            slot["id"] = tc.id
                        if tc.function and tc.function.name:
                            slot["name"] = tc.function.name
                        if tc.function and tc.function.arguments:
                            slot["args"] += tc.function.arguments
                if choice.finish_reason:
                    finish_reason = choice.finish_reason
        except (APIConnectionError, APITimeoutError, APIStatusError, *_TRANSPORT_ERRORS) as e:
            raise ProviderError(f"LLM stream interrupted: {type(e).__name__}") from e

        for _, slot in sorted(pending.items()):
            try:
                args = json.loads(slot["args"]) if slot["args"].strip() else {}
            except json.JSONDecodeError:
                args = {"_invalid_json": slot["args"]}
            yield ToolCallEvent(ToolCall(id=slot["id"], name=slot["name"], arguments=args, raw_arguments=slot["args"]))
        yield FinishedEvent(finish_reason)

    async def complete_json(
        self,
        messages: list[ChatMessage],
        schema: type[T],
        *,
        max_tokens: int | None = None,
        reasoning: Reasoning = "off",
    ) -> T:
        """JSON-mode completion validated against a Pydantic schema (one repair retry)."""
        schema_hint = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        sys_msg = ChatMessage(
            role="system",
            content="Respond with a single valid json object only, matching this JSON schema:\n" + schema_hint,
        )
        convo = [sys_msg, *messages]
        last_err: Exception | None = None
        for attempt in range(2):
            try:
                resp = await self._client.chat.completions.create(
                    model=self.model,
                    messages=[_to_openai_message(m) for m in convo],
                    response_format={"type": "json_object"},
                    max_tokens=max_tokens or 2000,
                    **self._reasoning_kwargs(reasoning),
                )
            except (APIConnectionError, APITimeoutError, RateLimitError, APIStatusError) as e:
                raise ProviderError(f"LLM JSON request failed: {type(e).__name__}") from e
            content = (resp.choices[0].message.content or "").strip()
            try:
                if not content:
                    raise ValueError("blank JSON content")
                return schema.model_validate_json(content)
            except (ValueError, ValidationError) as e:
                last_err = e
                log.warning("llm_json_invalid", attempt=attempt, error=type(e).__name__)
                convo = [
                    *convo,
                    ChatMessage(
                        role="user",
                        content="Your previous reply was not valid json for the schema. Reply again with only the json object.",
                    ),
                ]
        raise ProviderError(f"LLM did not return valid JSON: {last_err}")


VISION_SYSTEM = (
    "You are a precise visual analyst for a companion app. Describe what is actually visible; never guess "
    "identities of real people, never invent details. Transcribe visible text verbatim in its original "
    "language. Write descriptive fields in {lang}. If the user asked a question about the image, answer it in "
    "`answer`. Output json."
)


class OpenAICompatibleVision:
    """Vision via any OpenAI-compatible multimodal chat model (default: DeepSeek `deepseek-flash`)."""

    def __init__(self, llm: OpenAICompatibleLLM) -> None:
        if not llm.capabilities.vision:
            raise ProviderError(f"vision model {llm.model} is not marked as vision-capable")
        self._llm = llm
        self.model = llm.model

    async def analyze(self, images: list[ImageInput], *, question: str | None, language: Lang) -> ImageContext:
        lang_name = "Vietnamese" if language == "vi" else "English"
        parts: list[TextPart | ImagePart] = []
        for img in images:
            b64 = base64.b64encode(img.data).decode()
            parts.append(ImagePart(url=f"data:{img.mime_type};base64,{b64}", detail="auto"))
        parts.append(TextPart(text=f"User question about the image(s): {question}" if question else "Describe the image(s)."))
        msgs = [
            ChatMessage(role="system", content=VISION_SYSTEM.format(lang=lang_name)),
            ChatMessage(role="user", content=parts),
        ]
        return await self._llm.complete_json(msgs, ImageContext, max_tokens=1200)
