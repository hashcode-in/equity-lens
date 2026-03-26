"""
Embedding generation with Redis-backed caching.

Delegates to app.llm.client which dispatches to the configured
EMBEDDING_PROVIDER (openai or google).
"""
import hashlib
import json
import logging
from typing import Optional

import redis.asyncio as aioredis

from app.config import get_settings
from app.llm.client import embed_texts_async

settings = get_settings()
logger = logging.getLogger(__name__)

_CACHE_TTL = 86_400 * 7   # 7 days
_redis: Optional[aioredis.Redis] = None


def _get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.redis_url, decode_responses=False)
    return _redis


def _cache_key(text: str) -> str:
    # Key includes embedding model so changing provider invalidates the cache
    digest = hashlib.sha256(f"{settings.embedding_model}:{text}".encode()).hexdigest()
    return f"emb:{digest}"


async def embed_texts(
    texts: list[str],
    batch_size: int = 100,
) -> list[list[float]]:
    redis = _get_redis()
    results: list[Optional[list[float]]] = [None] * len(texts)

    miss_indices: list[int] = []
    for i, text in enumerate(texts):
        cached = await redis.get(_cache_key(text))
        if cached:
            results[i] = json.loads(cached)
        else:
            miss_indices.append(i)

    logger.debug("Embedding: %d hits, %d misses", len(texts) - len(miss_indices), len(miss_indices))

    if miss_indices:
        miss_texts = [texts[i] for i in miss_indices]
        vectors = await embed_texts_async(miss_texts, batch_size=batch_size)
        for offset, i in enumerate(miss_indices):
            results[i] = vectors[offset]
            await redis.setex(_cache_key(texts[i]), _CACHE_TTL, json.dumps(vectors[offset]))

    return results  # type: ignore[return-value]


async def embed_query(query: str) -> list[float]:
    vectors = await embed_texts([query])
    return vectors[0]
