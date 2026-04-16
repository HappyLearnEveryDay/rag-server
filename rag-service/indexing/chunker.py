"""
文本分块模块：将长文本递归分割为指定大小的 chunks。

核心逻辑移植自 WeKnora/docreader/splitter/splitter.py，
简化掉 protected_regex 和 header_hook（docx 纯文本场景不需要）。
"""

import hashlib
from dataclasses import dataclass
from typing import Callable


# 中文优先的分隔符列表（按粒度从粗到细）
DEFAULT_SEPARATORS = ["\n\n", "\n", "。", "？", "！", "；", "，", " "]


@dataclass
class Chunk:
    chunk_id: str       # sha256(node_token + seq)[:16]
    node_token: str     # 飞书 node_token（关联 sync_metadata.db）
    seq: int            # 在文档内的序号
    text: str           # chunk 文本内容
    source_path: str    # 相对路径，如 "测试/C++/UE C++.docx"
    title: str          # 文档标题
    space_name: str     # 知识空间名


def _make_chunk_id(node_token: str, seq: int) -> str:
    raw = f"{node_token}:{seq}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class RecursiveChunker:
    """递归文本分块器。

    按分隔符优先级递归拆分文本，保证每个 chunk 不超过 chunk_size，
    相邻 chunks 之间有 chunk_overlap 字符的重叠。
    """

    def __init__(
        self,
        chunk_size: int = 512,
        chunk_overlap: int = 64,
        separators: list[str] | None = None,
        length_function: Callable[[str], int] = len,
    ):
        if chunk_overlap >= chunk_size:
            raise ValueError(
                f"chunk_overlap ({chunk_overlap}) must be less than chunk_size ({chunk_size})"
            )
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separators = separators or DEFAULT_SEPARATORS
        self.len_fn = length_function

    def chunk_text(
        self,
        text: str,
        node_token: str,
        source_path: str,
        title: str,
        space_name: str,
    ) -> list[Chunk]:
        """将文本分块并返回 Chunk 列表。"""
        if not text.strip():
            return []

        # 1. 递归拆分为小于 chunk_size 的片段
        splits = self._split(text)
        # 2. 合并为带重叠的 chunks
        merged = self._merge(splits)

        chunks = []
        for seq, chunk_text in enumerate(merged):
            chunks.append(Chunk(
                chunk_id=_make_chunk_id(node_token, seq),
                node_token=node_token,
                seq=seq,
                text=chunk_text,
                source_path=source_path,
                title=title,
                space_name=space_name,
            ))
        return chunks

    def _split(self, text: str) -> list[str]:
        """递归拆分文本，确保每个片段 <= chunk_size。"""
        if self.len_fn(text) <= self.chunk_size:
            return [text]

        # 依次尝试每个分隔符
        for sep in self.separators:
            parts = self._split_by_sep(text, sep)
            if len(parts) > 1:
                # 对超长片段递归拆分
                result = []
                for part in parts:
                    if self.len_fn(part) <= self.chunk_size:
                        result.append(part)
                    else:
                        result.extend(self._split(part))
                return result

        # 所有分隔符都无法拆分（极少见），按字符硬切
        return self._split_by_chars(text)

    @staticmethod
    def _split_by_sep(text: str, sep: str) -> list[str]:
        """按分隔符拆分，保留分隔符在前一个片段末尾。"""
        parts = text.split(sep)
        if len(parts) <= 1:
            return [text]
        # 将分隔符附加到前一个片段（最后一个片段除外）
        result = []
        for i, part in enumerate(parts):
            if i < len(parts) - 1:
                result.append(part + sep)
            elif part:  # 最后一个片段可能为空
                result.append(part)
        return result

    def _split_by_chars(self, text: str) -> list[str]:
        """按字符硬切（最后手段）。"""
        result = []
        for i in range(0, len(text), self.chunk_size):
            result.append(text[i:i + self.chunk_size])
        return result

    def _merge(self, splits: list[str]) -> list[str]:
        """将小片段合并为不超过 chunk_size 的 chunks，相邻 chunks 有 overlap。"""
        chunks: list[str] = []
        current: list[str] = []
        current_len = 0

        for split in splits:
            split_len = self.len_fn(split)

            # 如果加入当前 split 会超出 chunk_size，先完成当前 chunk
            if current and current_len + split_len > self.chunk_size:
                chunks.append("".join(current))

                # 从当前 chunk 尾部保留 overlap 部分
                while current and current_len > self.chunk_overlap:
                    removed = current.pop(0)
                    current_len -= self.len_fn(removed)

            current.append(split)
            current_len += split_len

        # 最后一个 chunk
        if current:
            chunks.append("".join(current))

        return chunks
