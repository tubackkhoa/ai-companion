"""Builds providers from settings. Swap implementations via environment variables only."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.services.providers.base import EmbeddingProvider, TextLLMProvider, VisionProvider

_llm: TextLLMProvider | None = None
_vision: VisionProvider | None = None
_vision_built = False
_embedder: EmbeddingProvider | None = None


def build_llm(s: Settings) -> TextLLMProvider:
    if s.llm_provider == "fake":
        from app.services.providers.fake import FakeLLM

        return FakeLLM()
    from app.services.providers.openai_compat import OpenAICompatibleLLM

    return OpenAICompatibleLLM(
        base_url=s.llm_base_url,
        api_key=s.effective_llm_api_key,
        model=s.llm_model,
        supports_vision=s.llm_supports_vision,
        reasoning_style=s.llm_reasoning_style,
        timeout_s=s.llm_timeout_s,
    )


def build_vision(s: Settings) -> VisionProvider | None:
    if s.vision_provider == "disabled":
        return None
    if s.vision_provider == "fake":
        from app.services.providers.fake import FakeVision

        return FakeVision()
    from app.services.providers.openai_compat import OpenAICompatibleLLM, OpenAICompatibleVision

    llm = OpenAICompatibleLLM(
        base_url=s.effective_vision_base_url,
        api_key=s.effective_vision_api_key,
        model=s.vision_model,
        supports_vision=True,
        reasoning_style=s.llm_reasoning_style,
        timeout_s=s.llm_timeout_s,
    )
    return OpenAICompatibleVision(llm)


def build_embedder(s: Settings) -> EmbeddingProvider:
    if s.embedding_provider == "hash":
        from app.services.providers.embeddings import HashEmbeddings

        return HashEmbeddings(s.embedding_dim)
    if s.embedding_provider == "openai_compatible":
        from app.services.providers.embeddings import OpenAICompatibleEmbeddings

        return OpenAICompatibleEmbeddings(
            base_url=s.embedding_base_url, api_key=s.embedding_api_key, model=s.embedding_model, dim=s.embedding_dim
        )
    from app.services.providers.embeddings import InferenceServerEmbeddings

    return InferenceServerEmbeddings(
        base_url=s.inference_url, api_key=s.inference_api_key, model=s.embedding_model, dim=s.embedding_dim
    )


def get_llm() -> TextLLMProvider:
    global _llm
    if _llm is None:
        _llm = build_llm(get_settings())
    return _llm


def get_vision() -> VisionProvider | None:
    global _vision, _vision_built
    if not _vision_built:
        _vision = build_vision(get_settings())
        _vision_built = True
    return _vision


def get_embedder() -> EmbeddingProvider:
    global _embedder
    if _embedder is None:
        _embedder = build_embedder(get_settings())
    return _embedder


def set_providers(
    *, llm: TextLLMProvider | None = None, vision: VisionProvider | None = None, embedder: EmbeddingProvider | None = None
) -> None:
    """Override providers (tests, or a host process that builds its own)."""
    global _llm, _vision, _vision_built, _embedder
    if llm is not None:
        _llm = llm
    if vision is not None:
        _vision, _vision_built = vision, True
    if embedder is not None:
        _embedder = embedder


def reset_providers() -> None:
    global _llm, _vision, _vision_built, _embedder
    _llm, _vision, _vision_built, _embedder = None, None, False, None
