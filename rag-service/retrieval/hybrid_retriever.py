"""
混合检索模块：向量检索 + BM25 关键词检索 → RRF 融合。

RRF 算法移植自 WeKnora/internal/application/service/knowledgebase_search_fusion.go
"""

import logging

import config
from indexing.embedder import embed_texts_sync
from indexing.vector_store import ScoredChunk, query as vector_query
from indexing.bm25_index import BM25Index

logger = logging.getLogger(__name__)


def rrf_fusion(
    vec_results: list[ScoredChunk],
    bm25_results: list[ScoredChunk],
    k: int = 60,
) -> list[ScoredChunk]:
    """Reciprocal Rank Fusion：将两路检索结果合并为统一排名。

    score = sum(1 / (k + rank + 1)) across all retriever lists
    k=60 is the standard constant (same as WeKnora default).
    """
    # chunk_id → (score, ScoredChunk)
    scores: dict[str, float] = {}
    chunk_map: dict[str, ScoredChunk] = {}

    for rank, chunk in enumerate(vec_results):
        scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0) + 1 / (k + rank + 1)
        chunk_map[chunk.chunk_id] = chunk

    for rank, chunk in enumerate(bm25_results):
        scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0) + 1 / (k + rank + 1)
        if chunk.chunk_id not in chunk_map:
            chunk_map[chunk.chunk_id] = chunk

    # 按 RRF 分数排序
    sorted_ids = sorted(scores.keys(), key=lambda cid: scores[cid], reverse=True)

    results = []
    for cid in sorted_ids:
        chunk = chunk_map[cid]
        results.append(ScoredChunk(
            chunk_id=chunk.chunk_id,
            text=chunk.text,
            title=chunk.title,
            source_path=chunk.source_path,
            space_name=chunk.space_name,
            node_token=chunk.node_token,
            score=scores[cid],
        ))

    return results


class HybridRetriever:
    """混合检索器：向量 + BM25 + RRF 融合。"""

    def __init__(self, bm25_index: BM25Index):
        self.bm25 = bm25_index

    def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        vector_weight: float | None = None,
    ) -> list[ScoredChunk]:
        """执行混合检索。

        Args:
            query: 检索文本
            top_k: 最终返回数量
            vector_weight: 向量权重（当前 RRF 实现中两路平等，此参数预留）
        """
        top_k = top_k or config.RETRIEVAL_TOP_K
        fetch_k = top_k * 2  # 每路多取一些再融合

        # 1. 向量检索
        query_embedding = embed_texts_sync([query])[0]
        vec_results = vector_query(query_embedding, n_results=fetch_k)

        # 2. BM25 检索
        bm25_results = self.bm25.search(query, n=fetch_k)

        # 3. RRF 融合
        fused = rrf_fusion(vec_results, bm25_results, k=config.RRF_K)

        logger.info(
            "Hybrid retrieval: query='%s', vec=%d, bm25=%d, fused=%d, returning top-%d",
            query[:50], len(vec_results), len(bm25_results), len(fused), top_k,
        )

        return fused[:top_k]
