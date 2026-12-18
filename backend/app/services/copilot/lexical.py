"""BM25 keyword scoring (no dependencies). Used next to the dense embeddings: embeddings capture meaning,
BM25 catches exact technical terms ("cutbacks", "backer rod") that a small embedding model can rank poorly."""
from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np

_TOKEN = re.compile(r"[a-z0-9]{2,}")
_STOP = frozenset(
    "the and for are was were with that this from have has had not but can may will shall should would could "
    "into onto than then them they their there these those which what when where who whom why how does did "
    "its out any all per also been being such each other more most only some very".split()
)


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


class BM25:
    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self._tf = [Counter(tokenize(t)) for t in texts]
        self._len = np.array([sum(c.values()) for c in self._tf], dtype=np.float32)
        self._avg = float(self._len.mean()) if len(texts) else 0.0
        df: Counter = Counter()
        for c in self._tf:
            df.update(c.keys())
        n = len(texts)
        self._idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: str) -> np.ndarray:
        out = np.zeros(len(self._tf), dtype=np.float32)
        terms = set(tokenize(query)) & self._idf.keys()
        if not terms or self._avg == 0:
            return out
        norm = self.k1 * (1 - self.b + self.b * self._len / self._avg)
        for i, tf in enumerate(self._tf):
            s = 0.0
            for t in terms:
                f = tf.get(t, 0)
                if f:
                    s += self._idf[t] * f * (self.k1 + 1) / (f + norm[i])
            out[i] = s
        return out
