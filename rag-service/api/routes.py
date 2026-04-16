"""
FastAPI 路由定义：GET /search, GET /status
"""

from fastapi import FastAPI, Query

from indexing.indexer import RAGIndexer
from indexing.bm25_index import BM25Index
from retrieval.hybrid_retriever import HybridRetriever

_indexer: RAGIndexer | None = None
_retriever: HybridRetriever | None = None


def _get_indexer() -> RAGIndexer:
    global _indexer
    if _indexer is None:
        _indexer = RAGIndexer()
    return _indexer


def _get_retriever() -> HybridRetriever:
    global _retriever
    if _retriever is None:
        bm25 = BM25Index()
        bm25.load()  # 从 pickle 加载已构建的 BM25 索引
        _retriever = HybridRetriever(bm25_index=bm25)
    return _retriever


def create_app() -> FastAPI:
    app = FastAPI(
        title="Feishu RAG Service",
        description="企业飞书知识库 RAG 检索服务",
        version="1.0.0",
    )

    @app.get("/search")
    async def search(
        query: str,
        top_k: int = Query(default=8, ge=1, le=50),
        vector_weight: float = Query(default=0.7, ge=0.0, le=1.0),
    ):
        """混合检索：向量 + BM25 + RRF 融合，返回最相关的文档片段。"""
        retriever = _get_retriever()
        results = retriever.retrieve(query=query, top_k=top_k, vector_weight=vector_weight)

        return {
            "results": [
                {
                    "text": r.text,
                    "title": r.title,
                    "source_path": r.source_path,
                    "score": round(r.score, 6),
                    "retriever": "rrf",
                }
                for r in results
            ],
            "total": len(results),
        }

    @app.get("/status")
    async def status():
        """返回索引状态。"""
        indexer = _get_indexer()
        return indexer.get_status()

    return app
