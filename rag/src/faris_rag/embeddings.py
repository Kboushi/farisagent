from __future__ import annotations

import hashlib
import math
import re
from typing import List

from llama_index.core.embeddings import BaseEmbedding
from pydantic import PrivateAttr

_WORD = re.compile(r"[a-z0-9]+")
_CJK = re.compile(r"[\u4e00-\u9fff]")


class HashingEmbedder:
    """Offline embedding model: hashed bag of word tokens + CJK unigrams/bigrams."""

    def __init__(self, dim: int = 1024):
        self.dim = dim

    def _tokens(self, text: str) -> List[str]:
        lowered = text.lower()
        tokens = _WORD.findall(lowered)
        chars = _CJK.findall(lowered)
        tokens.extend(chars)
        tokens.extend(chars[i] + chars[i + 1] for i in range(len(chars) - 1))
        return tokens

    def embed(self, text: str) -> List[float]:
        vec = [0.0] * self.dim
        for token in self._tokens(text):
            digest = hashlib.md5(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec


def cosine(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


class HashingEmbedding(BaseEmbedding):
    """LlamaIndex BaseEmbedding adapter around the offline HashingEmbedder."""

    _embedder: HashingEmbedder = PrivateAttr()

    def __init__(self, embedder: HashingEmbedder | None = None, **kwargs):
        super().__init__(**kwargs)
        self._embedder = embedder or HashingEmbedder()

    @classmethod
    def class_name(cls) -> str:
        return "HashingEmbedding"

    def _get_query_embedding(self, query: str) -> List[float]:
        return self._embedder.embed(query)

    async def _aget_query_embedding(self, query: str) -> List[float]:
        return self._get_query_embedding(query)

    def _get_text_embedding(self, text: str) -> List[float]:
        return self._embedder.embed(text)

    def _get_text_embeddings(self, texts: List[str]) -> List[List[float]]:
        return [self._embedder.embed(text) for text in texts]

    async def _aget_text_embedding(self, text: str) -> List[float]:
        return self._get_text_embedding(text)

    async def _aget_text_embeddings(self, texts: List[str]) -> List[List[float]]:
        return self._get_text_embeddings(texts)
