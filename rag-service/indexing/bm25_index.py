"""
BM25 关键词索引模块：jieba 中文分词 + rank_bm25。

索引通过 pickle 持久化到 BM25_INDEX_PATH，支持全量重建。
对于小文档集（~16 篇），全量重建 < 1s。
"""

import logging
import os
import pickle
from dataclasses import dataclass, field

import jieba
from rank_bm25 import BM25Okapi

import config
from indexing.vector_store import ScoredChunk

logger = logging.getLogger(__name__)


@dataclass
class _CorpusEntry:
    chunk_id: str
    node_token: str
    text: str
    title: str
    source_path: str
    space_name: str
    tokens: list[str] = field(default_factory=list)


class BM25Index:
    """BM25 关键词检索索引。"""

    def __init__(self):
        self._corpus: list[_CorpusEntry] = []
        self._bm25: BM25Okapi | None = None

    def build(self, entries: list[dict]) -> None:
        """从 entries 全量构建 BM25 索引。

        entries: [{"chunk_id", "node_token", "text", "title", "source_path", "space_name"}]
        """
        self._corpus = []
        for e in entries:
            tokens = list(jieba.cut(e["text"]))
            self._corpus.append(_CorpusEntry(
                chunk_id=e["chunk_id"],
                node_token=e["node_token"],
                text=e["text"],
                title=e["title"],
                source_path=e["source_path"],
                space_name=e.get("space_name", ""),
                tokens=tokens,
            ))

        if self._corpus:
            tokenized = [entry.tokens for entry in self._corpus]
            self._bm25 = BM25Okapi(tokenized)
        else:
            self._bm25 = None

        logger.info("BM25 index built with %d entries", len(self._corpus))

    def search(self, query: str, n: int = 10) -> list[ScoredChunk]:
        """BM25 检索，返回 top-n 结果。"""
        if not self._corpus or self._bm25 is None:
            return []

        query_tokens = list(jieba.cut(query))
        scores = self._bm25.get_scores(query_tokens)

        # 获取 top-n 索引
        top_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:n]

        results = []
        for idx in top_indices:
            if scores[idx] <= 0:
                break
            entry = self._corpus[idx]
            results.append(ScoredChunk(
                chunk_id=entry.chunk_id,
                text=entry.text,
                title=entry.title,
                source_path=entry.source_path,
                space_name=entry.space_name,
                node_token=entry.node_token,
                score=float(scores[idx]),
            ))

        return results

    def save(self, path: str | None = None) -> None:
        """持久化到 pickle 文件。"""
        path = path or config.BM25_INDEX_PATH
        with open(path, "wb") as f:
            pickle.dump({"corpus": self._corpus, "bm25": self._bm25}, f)
        logger.info("BM25 index saved to %s (%d entries)", path, len(self._corpus))

    def load(self, path: str | None = None) -> bool:
        """从 pickle 文件加载。返回是否成功加载。"""
        path = path or config.BM25_INDEX_PATH
        if not os.path.exists(path):
            logger.info("BM25 index file not found: %s", path)
            return False

        with open(path, "rb") as f:
            data = pickle.load(f)

        self._corpus = data["corpus"]
        self._bm25 = data["bm25"]
        logger.info("BM25 index loaded from %s (%d entries)", path, len(self._corpus))
        return True

    @property
    def size(self) -> int:
        return len(self._corpus)
