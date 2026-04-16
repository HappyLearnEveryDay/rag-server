"""
索引编排器：串联 parser → chunker → embedder → vector_store + bm25。

通过轮询 feishu-to-local 的 sync_metadata.db，对比文件 SHA-256 hash 实现增量索引。
"""

import hashlib
import logging
import os
import sqlite3
import time
from datetime import datetime, timezone

import config
from indexing.parser import parse_file
from indexing.chunker import RecursiveChunker
from indexing.embedder import embed_texts_sync
from indexing import vector_store
from indexing.bm25_index import BM25Index

logger = logging.getLogger(__name__)


# ── RAG Index DB (SQLite) ──────────────────────────────────────────────────

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS indexed_docs (
    node_token   TEXT PRIMARY KEY,
    local_path   TEXT NOT NULL,
    title        TEXT NOT NULL,
    space_name   TEXT NOT NULL,
    indexed_at   INTEGER NOT NULL,
    chunk_count  INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT NOT NULL
)
"""


class RAGIndexDB:
    """管理 rag_index.db，追踪哪些文档已索引及其 hash。"""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or config.RAG_INDEX_DB
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._conn() as conn:
            conn.execute(_CREATE_TABLE)

    def get_record(self, node_token: str) -> sqlite3.Row | None:
        with self._conn() as conn:
            return conn.execute(
                "SELECT * FROM indexed_docs WHERE node_token = ?", (node_token,)
            ).fetchone()

    def upsert(self, node_token: str, local_path: str, title: str,
               space_name: str, chunk_count: int, content_hash: str):
        now = int(time.time())
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO indexed_docs
                    (node_token, local_path, title, space_name, indexed_at, chunk_count, content_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(node_token) DO UPDATE SET
                    local_path   = excluded.local_path,
                    title        = excluded.title,
                    space_name   = excluded.space_name,
                    indexed_at   = excluded.indexed_at,
                    chunk_count  = excluded.chunk_count,
                    content_hash = excluded.content_hash
                """,
                (node_token, local_path, title, space_name, now, chunk_count, content_hash),
            )

    def delete(self, node_token: str):
        with self._conn() as conn:
            conn.execute("DELETE FROM indexed_docs WHERE node_token = ?", (node_token,))

    def clear(self):
        with self._conn() as conn:
            conn.execute("DELETE FROM indexed_docs")

    def get_all(self) -> list[sqlite3.Row]:
        with self._conn() as conn:
            return conn.execute("SELECT * FROM indexed_docs").fetchall()

    def get_stats(self) -> dict:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT COUNT(*) as doc_count, COALESCE(SUM(chunk_count), 0) as chunk_count, "
                "COALESCE(MAX(indexed_at), 0) as last_indexed_at FROM indexed_docs"
            ).fetchone()
            last_at = ""
            if row["last_indexed_at"]:
                last_at = datetime.fromtimestamp(
                    row["last_indexed_at"], tz=timezone.utc
                ).isoformat()
            return {
                "indexed_documents": row["doc_count"],
                "total_chunks": row["chunk_count"],
                "last_indexed_at": last_at,
            }


# ── 工具函数 ────────────────────────────────────────────────────────────────

def _file_hash(path: str) -> str:
    """计算文件的 SHA-256 hash。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(8192), b""):
            h.update(block)
    return h.hexdigest()


def _read_sync_metadata() -> list[dict]:
    """读取 feishu-to-local 的 sync_metadata.db 中所有同步记录。"""
    db_path = config.FEISHU_METADATA_DB
    if not os.path.exists(db_path):
        logger.warning("Feishu metadata DB not found: %s", db_path)
        return []

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM sync_records").fetchall()
    conn.close()

    records = []
    for row in rows:
        local_path = row["local_path"]
        # local_path 可能是相对于 feishu-to-local 的路径，需要转换
        if not os.path.isabs(local_path):
            local_path = os.path.join(os.path.dirname(db_path), local_path)

        records.append({
            "node_token": row["node_token"],
            "title": row["title"],
            "space_id": row["space_id"],
            "local_path": local_path,
        })

    return records


def _resolve_space_name(local_path: str) -> str:
    """从本地路径推断 space_name（output/ 下的第一级目录名）。"""
    output_dir = config.FEISHU_OUTPUT_DIR
    try:
        rel = os.path.relpath(local_path, output_dir)
        parts = rel.split(os.sep)
        return parts[0] if parts else ""
    except ValueError:
        return ""


def _resolve_source_path(local_path: str) -> str:
    """计算相对于 FEISHU_OUTPUT_DIR 的路径作为 source_path。"""
    output_dir = config.FEISHU_OUTPUT_DIR
    try:
        return os.path.relpath(local_path, output_dir)
    except ValueError:
        return os.path.basename(local_path)


# ── 索引编排器 ──────────────────────────────────────────────────────────────

class RAGIndexer:
    """RAG 索引编排器。"""

    def __init__(self):
        self.db = RAGIndexDB()
        self.chunker = RecursiveChunker(
            chunk_size=config.CHUNK_SIZE,
            chunk_overlap=config.CHUNK_OVERLAP,
        )
        self.bm25 = BM25Index()

    def index_document(self, node_token: str, local_path: str,
                       title: str, space_name: str) -> int:
        """索引单个文档，返回 chunk 数量。"""
        source_path = _resolve_source_path(local_path)
        content_hash = _file_hash(local_path)

        # 1. 解析
        text = parse_file(local_path)
        if not text.strip():
            logger.warning("Empty content from %s, skipping", local_path)
            return 0

        # 2. 分块
        chunks = self.chunker.chunk_text(
            text=text,
            node_token=node_token,
            source_path=source_path,
            title=title,
            space_name=space_name,
        )
        if not chunks:
            return 0

        # 3. Embedding
        texts = [c.text for c in chunks]
        embeddings = embed_texts_sync(texts)

        # 4. 写入向量存储（先删旧的）
        vector_store.delete_by_node_token(node_token)
        vector_store.upsert_chunks(chunks, embeddings)

        # 5. 更新 RAG Index DB
        self.db.upsert(
            node_token=node_token,
            local_path=local_path,
            title=title,
            space_name=space_name,
            chunk_count=len(chunks),
            content_hash=content_hash,
        )

        logger.info("Indexed %s: %d chunks", title, len(chunks))
        return len(chunks)

    def _rebuild_bm25(self):
        """从 ChromaDB 中读取所有 chunks 重建 BM25 索引。"""
        collection = vector_store._get_collection()
        count = collection.count()
        if count == 0:
            self.bm25.build([])
            self.bm25.save()
            return

        result = collection.get(
            include=["documents", "metadatas"],
            limit=count,
        )

        entries = []
        for i in range(len(result["ids"])):
            meta = result["metadatas"][i]
            entries.append({
                "chunk_id": result["ids"][i],
                "node_token": meta["node_token"],
                "text": result["documents"][i],
                "title": meta["title"],
                "source_path": meta["source_path"],
                "space_name": meta.get("space_name", ""),
            })

        self.bm25.build(entries)
        self.bm25.save()

    def run_incremental_index(self) -> dict:
        """增量索引：对比 hash，只重建有变化的文档。"""
        records = _read_sync_metadata()
        stats = {"total": len(records), "indexed": 0, "skipped": 0, "failed": 0}

        changed = False
        for rec in records:
            node_token = rec["node_token"]
            local_path = rec["local_path"]

            if not os.path.exists(local_path):
                logger.warning("File not found: %s, skipping", local_path)
                stats["skipped"] += 1
                continue

            # 检查是否需要重新索引
            current_hash = _file_hash(local_path)
            existing = self.db.get_record(node_token)
            if existing and existing["content_hash"] == current_hash:
                stats["skipped"] += 1
                continue

            # 需要重新索引
            try:
                space_name = _resolve_space_name(local_path)
                self.index_document(node_token, local_path, rec["title"], space_name)
                stats["indexed"] += 1
                changed = True
            except Exception:
                logger.exception("Failed to index %s", local_path)
                stats["failed"] += 1

        # 如果有变化，重建 BM25
        if changed:
            self._rebuild_bm25()

        logger.info(
            "Incremental index done: total=%d, indexed=%d, skipped=%d, failed=%d",
            stats["total"], stats["indexed"], stats["skipped"], stats["failed"],
        )
        return stats

    def run_full_index(self) -> dict:
        """全量索引：清空后重建一切。"""
        # 清空
        self.db.clear()
        collection = vector_store._get_collection()
        # ChromaDB: 删除后重建 collection
        client = vector_store._client
        if client:
            client.delete_collection(vector_store.COLLECTION_NAME)
            vector_store._collection = None  # 强制重新创建

        records = _read_sync_metadata()
        stats = {"total": len(records), "indexed": 0, "skipped": 0, "failed": 0}

        for rec in records:
            local_path = rec["local_path"]
            if not os.path.exists(local_path):
                logger.warning("File not found: %s, skipping", local_path)
                stats["skipped"] += 1
                continue

            try:
                space_name = _resolve_space_name(local_path)
                self.index_document(rec["node_token"], local_path, rec["title"], space_name)
                stats["indexed"] += 1
            except Exception:
                logger.exception("Failed to index %s", local_path)
                stats["failed"] += 1

        # 重建 BM25
        self._rebuild_bm25()

        logger.info(
            "Full index done: total=%d, indexed=%d, skipped=%d, failed=%d",
            stats["total"], stats["indexed"], stats["skipped"], stats["failed"],
        )
        return stats

    def get_status(self) -> dict:
        """返回索引状态。"""
        db_stats = self.db.get_stats()
        db_stats["chroma_count"] = vector_store.get_count()
        db_stats["bm25_size"] = self.bm25.size
        return db_stats
