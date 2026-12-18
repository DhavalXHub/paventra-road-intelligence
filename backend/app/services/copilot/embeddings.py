"""Embedding models. The default runs locally (no API cost); tests inject a deterministic one."""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from typing import Protocol

import numpy as np

from app.core.config import settings

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str

    def encode(self, texts: list[str]) -> np.ndarray:
        """Return an (n, dim) float32 array of L2-normalised vectors."""


class SentenceTransformerEmbedder:
    """Loads the model on first use (it takes a few seconds) and then reuses it."""

    def __init__(self, name: str):
        self.name = name
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer
                logger.info("Loading embedding model %s", self.name)
                self._model = SentenceTransformer(self.name, device="cpu")
        return self._model

    def encode(self, texts: list[str]) -> np.ndarray:
        vectors = self._load().encode(
            texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False, convert_to_numpy=True
        )
        return np.asarray(vectors, dtype=np.float32)


class HashingEmbedder:
    """Dependency-free bag-of-words embedder for tests and offline smoke runs.

    It matches on shared words, not meaning, so it is NOT a substitute for a real model in evaluation.
    """

    name = "test-hashing-256"

    def __init__(self, dim: int = 256):
        self.dim = dim

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"[a-z0-9]{3,}", text.lower()):
                digest = hashlib.blake2b(word.encode(), digest_size=4).digest()
                out[row, int.from_bytes(digest, "little") % self.dim] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.where(norms == 0, 1.0, norms)


_embedder: Embedder | None = None


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is None or (isinstance(_embedder, SentenceTransformerEmbedder)
                             and _embedder.name != settings.COPILOT_EMBEDDING_MODEL):
        _embedder = SentenceTransformerEmbedder(settings.COPILOT_EMBEDDING_MODEL)
    return _embedder


def set_embedder(embedder: Embedder | None) -> None:
    """Replace the process-wide embedder (tests); None restores the configured default."""
    global _embedder
    _embedder = embedder
