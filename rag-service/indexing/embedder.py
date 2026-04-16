"""
Embedding 模块：通过 OpenAI 兼容接口调用公司远程 Ollama (qwen3-embed-8b)。

使用 asyncio.Semaphore 控制并发，按 batch 分批请求。
"""

import asyncio
import logging

from openai import AsyncOpenAI

import config

logger = logging.getLogger(__name__)

_client: AsyncOpenAI | None = None
_semaphore: asyncio.Semaphore | None = None


def _get_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(
            base_url=config.OLLAMA_API_BASE,
            api_key="ollama",  # Ollama 不需要真实 key，但 SDK 要求非空
        )
    return _client


def _get_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(config.EMBEDDING_MAX_CONCURRENT)
    return _semaphore


async def _embed_batch(texts: list[str]) -> list[list[float]]:
    """单批次 embedding 请求（受 semaphore 限流）。"""
    client = _get_client()
    sem = _get_semaphore()
    async with sem:
        resp = await client.embeddings.create(
            model=config.OLLAMA_MODEL,
            input=texts,
        )
        return [d.embedding for d in resp.data]


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """对文本列表生成 embedding 向量。

    按 EMBEDDING_BATCH_SIZE 分批并发请求，总并发受 EMBEDDING_MAX_CONCURRENT 限制。
    """
    if not texts:
        return []

    batch_size = config.EMBEDDING_BATCH_SIZE
    batches = [texts[i:i + batch_size] for i in range(0, len(texts), batch_size)]

    logger.info(
        "Embedding %d texts in %d batches (batch_size=%d, max_concurrent=%d)",
        len(texts), len(batches), batch_size, config.EMBEDDING_MAX_CONCURRENT,
    )

    tasks = [_embed_batch(batch) for batch in batches]
    results = await asyncio.gather(*tasks)

    # 展平结果
    embeddings = []
    for batch_result in results:
        embeddings.extend(batch_result)

    return embeddings


def embed_texts_sync(texts: list[str]) -> list[list[float]]:
    """同步版本，在非 async 上下文中使用。"""
    return asyncio.run(embed_texts(texts))
