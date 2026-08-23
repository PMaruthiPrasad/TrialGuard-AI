"""Deterministic offline embedder.

Hashed bag-of-words projected onto a fixed number of dimensions and L2-normalised.
It is not a semantic model: it captures lexical overlap only. It exists so that the
test suite, CI and an offline Mock-LLM demo can exercise the real retrieval path -
chunking, vector storage, similarity search, citation resolution - without a cloud
embedding API. For anything resembling semantic recall, configure Vertex AI or
OpenAI embeddings.
"""

from __future__ import annotations

import hashlib
import math
import re

from app.embeddings.base import BaseEmbeddingProvider

HASH_EMBEDDING_MODEL = "hash-embedding-v1"

_TOKEN_RE = re.compile(r"[a-z0-9]+")

# Very common words carry no retrieval signal and would dominate the vector.
_STOPWORDS = frozenset(
    """a an the and or of to in for on at by with from as is are was were be been
    this that these those it its shall will may can should would could not no if
    then than there here we you they he she i""".split()
)


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS and len(t) > 1]


class HashingEmbeddingProvider(BaseEmbeddingProvider):
    name = "hash"

    def __init__(self, dim: int = 768, model: str = HASH_EMBEDDING_MODEL) -> None:
        super().__init__(model, dim)

    def is_available(self) -> bool:
        return True

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        tokens = _tokenize(text)
        if not tokens:
            return vector

        counts: dict[str, int] = {}
        for token in tokens:
            counts[token] = counts.get(token, 0) + 1

        for token, count in counts.items():
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dim
            # Sign bit from a different part of the digest reduces collisions
            # cancelling each other out systematically.
            sign = 1.0 if digest[4] & 1 else -1.0
            # Sub-linear term weighting, as in classic tf-idf style scoring.
            vector[index] += sign * (1.0 + math.log(count))

            # A second slot per token makes accidental collisions less damaging.
            index2 = int.from_bytes(digest[5:9], "big") % self.dim
            sign2 = 1.0 if digest[9] & 1 else -1.0
            vector[index2] += sign2 * 0.5 * (1.0 + math.log(count))

        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0.0:
            return vector
        return [v / norm for v in vector]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)
