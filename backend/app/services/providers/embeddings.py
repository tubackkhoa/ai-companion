"""Embedding providers. DeepSeek offers no embeddings API, so the default is a local multilingual
model (BAAI/bge-m3) served by the inference server."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata

import httpx

from app.services.providers.base import EmbedKind, ProviderError


class InferenceServerEmbeddings:
    def __init__(self, *, base_url: str, api_key: str, model: str, dim: int, timeout_s: float = 20.0) -> None:
        self.model = model
        self.dim = dim
        self._client = httpx.AsyncClient(
            base_url=base_url, timeout=timeout_s, headers={"Authorization": f"Bearer {api_key}"} if api_key else {}
        )

    async def embed(self, texts: list[str], *, kind: EmbedKind = "document") -> list[list[float]]:
        if not texts:
            return []
        try:
            r = await self._client.post("/embed", json={"texts": texts, "kind": kind})
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise ProviderError(f"embedding request failed: {type(e).__name__}") from e
        data = r.json()
        vecs = data["embeddings"]
        if vecs and len(vecs[0]) != self.dim:
            raise ProviderError(f"embedding dim mismatch: got {len(vecs[0])}, expected {self.dim}")
        return vecs


class OpenAICompatibleEmbeddings:
    def __init__(self, *, base_url: str, api_key: str, model: str, dim: int) -> None:
        from openai import AsyncOpenAI

        self.model = model
        self.dim = dim
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key)

    async def embed(self, texts: list[str], *, kind: EmbedKind = "document") -> list[list[float]]:
        if not texts:
            return []
        try:
            resp = await self._client.embeddings.create(model=self.model, input=texts)
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"embedding request failed: {type(e).__name__}") from e
        return [d.embedding for d in resp.data]


_WORD = re.compile(r"\w+", re.UNICODE)


def _strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


class HashEmbeddings:
    """Deterministic bag-of-words hashing embedder. For tests and offline development only."""

    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim
        self.model = "hash"

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        tokens = [t.lower() for t in _WORD.findall(text)]
        feats = tokens + [_strip_accents(t) for t in tokens] + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:], strict=False)]
        for tok in feats:
            h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += 1.0 if (h >> 63) == 0 else -1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    async def embed(self, texts: list[str], *, kind: EmbedKind = "document") -> list[list[float]]:
        return [self._vec(t) for t in texts]
