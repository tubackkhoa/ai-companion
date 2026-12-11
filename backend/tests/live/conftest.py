"""Live tests call the real configured LLM/vision API (DeepSeek by default). They are skipped unless
an API key is configured. Run: `uv run pytest -m live -s` (costs a few cents)."""

from __future__ import annotations

import pytest

from app.core.config import Settings, get_settings


@pytest.fixture(scope="session")
def live_settings() -> Settings:
    # The root conftest forces fake providers for the rest of the suite; undo that here.
    s = get_settings().model_copy(update={"llm_provider": "openai_compatible", "vision_provider": "openai_compatible"})
    if not s.effective_llm_api_key:
        pytest.skip("no LLM API key configured (set DEEPSEEK_API_KEY in .env)")
    return s


@pytest.fixture(scope="session")
def live_llm(live_settings):
    from app.services.providers.factory import build_llm

    return build_llm(live_settings)


@pytest.fixture(scope="session")
def live_vision(live_settings):
    from app.services.providers.factory import build_vision

    v = build_vision(live_settings)
    if v is None:
        pytest.skip("vision disabled")
    return v
