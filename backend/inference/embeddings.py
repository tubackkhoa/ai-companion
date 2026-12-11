"""Local multilingual embeddings (default BAAI/bge-m3, 1024-dim, strong for Vietnamese)."""

from __future__ import annotations

import threading

import numpy as np


class LocalEmbedder:
    def __init__(self, model: str, *, device: str = "auto") -> None:
        import torch
        from sentence_transformers import SentenceTransformer

        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")
        self.model_name = model
        self.model = SentenceTransformer(model, device=device)
        self.dim = self.model.get_sentence_embedding_dimension()
        self.device = device
        self._lock = threading.Lock()
        self.embed(["warm up"])

    def embed(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            vecs = self.model.encode(texts, batch_size=16, normalize_embeddings=True, convert_to_numpy=True)
        return np.asarray(vecs, dtype=np.float32).tolist()
