"""
向量存储模块：ChromaDB PersistentClient 封装。

Collection: feishu_knowledge
距离度量: cosine
向量维度: EMBEDDING_DIMENSION (4096)
"""

import logging
from dataclasses import dataclass

import chromadb

import config
from indexing.chunker import Chunk

logger = logging.getLogger(__name__)

_client: chromadb.PersistentClient | None = None
_collection: chromadb.Collection | None = None

COLLECTION_NAME = "feishu_knowledge"


@dataclass
class ScoredChunk:
    chunk_id: str
    text: str
    title: str
    source_path: str
    space_name: str
    node_token: str
    score: float


def _get_collection() -> chromadb.Collection:
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=config.CHROMA_DIR)
        _collection = _client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        logger.info(
            "ChromaDB collection '%s' ready (count=%d)",
            COLLECTION_NAME, _collection.count(),
        )
    return _collection


def upsert_chunks(chunks: list[Chunk], embeddings: list[list[float]]) -> None:
    """写入/更新 chunks 和对应的 embeddings。"""
    if not chunks:
        return

    collection = _get_collection()
    collection.upsert(
        ids=[c.chunk_id for c in chunks],
        embeddings=embeddings,
        documents=[c.text for c in chunks],
        metadatas=[
            {
                "node_token": c.node_token,
                "title": c.title,
                "source_path": c.source_path,
                "space_name": c.space_name,
                "seq": c.seq,
            }
            for c in chunks
        ],
    )
    logger.info("Upserted %d chunks to ChromaDB", len(chunks))


def delete_by_node_token(node_token: str) -> None:
    """删除指定文档的所有 chunks。"""
    collection = _get_collection()
    collection.delete(where={"node_token": node_token})
    logger.info("Deleted chunks for node_token=%s", node_token)


def query(embedding: list[float], n_results: int = 10) -> list[ScoredChunk]:
    """向量检索，返回最相似的 chunks。"""
    collection = _get_collection()

    if collection.count() == 0:
        return []

    results = collection.query(
        query_embeddings=[embedding],
        n_results=min(n_results, collection.count()),
        include=["documents", "metadatas", "distances"],
    )

    scored = []
    for i in range(len(results["ids"][0])):
        meta = results["metadatas"][0][i]
        # ChromaDB cosine distance: 0 = identical, 2 = opposite
        # 转为相似度分数: 1 - distance/2
        distance = results["distances"][0][i]
        score = 1.0 - distance / 2.0

        scored.append(ScoredChunk(
            chunk_id=results["ids"][0][i],
            text=results["documents"][0][i],
            title=meta["title"],
            source_path=meta["source_path"],
            space_name=meta.get("space_name", ""),
            node_token=meta["node_token"],
            score=score,
        ))

    return scored


def get_count() -> int:
    """返回 collection 中的 chunk 总数。"""
    return _get_collection().count()
