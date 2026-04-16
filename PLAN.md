# RAG Skill 实现计划

> 将企业飞书知识库以 RAG 方式封装为 **HTTP 检索服务 + Agent Skill**，供智能体平台调用。

---

## 背景与目标

### 现有资产

| 组件 | 状态 | 说明 |
|------|------|------|
| `feishu-to-local/` | **已完成** | 飞书云文档 → 本地 docx/xlsx，APScheduler 定时增量同步，SQLite 元数据追踪 |
| `WeKnora/` | 参考项目 | 企业级 Go RAG 框架，架构模式来源 |

### 目标

构建两个独立组件：

1. **`rag-service/`** — RAG 检索 HTTP 服务（FastAPI），单独部署运行，提供检索 API
2. **`knowledge-base-skill/`** — Agent Skill，独立目录，部署到智能体平台。Agent 通过渐进式披露机制学会调用 RAG 服务

> **设计原则**：RAG 服务只负责索引 + 检索，生成由调用它的智能体自行完成。服务无需任何 LLM API Key。

---

## 整体架构

```
飞书云文档
    │
    ▼  [feishu-to-local — 已完成，60min 增量同步]
本地文档 (feishu-to-local/output/*.docx / *.xlsx)
    │
    ▼  [索引层 — 后台轮询，每 5min 检测变更]
┌──────────────────────────────────────────────┐
│  ChromaDB (向量，dim=4096)                    │
│  BM25 Index (rank_bm25 + jieba，pickle)      │
│  rag_index.db (SQLite，元数据/hash 追踪)      │
└──────────────────────────────────────────────┘
    │
    ▼  [RAG HTTP Service — FastAPI，常驻运行]
    │
    │   GET  /search?query=...&top_k=8
    │   GET  /status
    │
    ▼
┌──────────────────────────────────────────────┐
│  Agent Skill (knowledge-base-skill/)          │
│  ├── SKILL.md        # Agent 学习使用说明     │
│  └── scripts/                                │
│      └── search.py   # 调用 RAG HTTP API      │
└──────────────────────────────────────────────┘
    │
    ▼  [execute_skill_script — 传参调用]
智能体 (Claude Code / Codex / 自研 Agent)
```

### 三层分工

| 层次 | 运行模式 | 核心组件 |
|------|----------|----------|
| **索引层** | 离线后台（定时） | parser → chunker → embedder → ChromaDB + BM25 |
| **检索层** | 在线实时（HTTP API） | 向量检索 + BM25 关键词检索 → RRF 融合 → 返回 chunks |
| **生成层** | 由智能体自行完成 | Agent 接收 chunks 后自行综合生成答案 |

---

## 技术选型

| 组件 | 选型 | 理由 |
|------|------|------|
| 语言 | **Python** | 与 feishu-to-local 一致，无跨语言依赖 |
| HTTP 框架 | **FastAPI + uvicorn** | 异步原生，自动 OpenAPI 文档，轻量 |
| 向量库 | **ChromaDB (embedded)** | 零额外进程，文件持久化，Python SDK 成熟，可无缝升级为 Qdrant |
| Embedding | **公司远程 Ollama: qwen3-embed-8b** | OpenAI 兼容接口 `/v1`，dim=4096，asyncio.Semaphore(10) 限流 |
| 关键词检索 | **rank_bm25 + jieba** | 中文分词必须，纯 Python，零额外服务 |
| 文档解析 | **python-docx + openpyxl** | 轻量纯文本提取，无需 gRPC 服务 |
| Skill 机制 | **Agent Skill（SKILL.md + scripts）** | 渐进式披露，非侵入式扩展 Agent 能力 |

### 为什么用混合检索（向量 + BM25）？

企业知识库含大量专有名词（部门名、系统名、产品代号、缩写），纯向量检索会漏掉；BM25 精确词匹配补全盲区。两路结果经 **RRF（Reciprocal Rank Fusion）** 融合，综合效果优于单路。额外开销极小（BM25 检索 < 5ms，完全在内存中）。

---

## 目录结构

两个独立组件，各自独立部署：

### 组件 1：RAG 检索服务

```
rag-service/                     # 独立 HTTP 服务
├── .env                         # 本地配置（不提交 git）
├── .env.example                 # 配置模板
├── requirements.txt
├── config.py                    # 环境变量读取（同 feishu-to-local 风格）
├── main.py                      # CLI 入口：--index / --serve / --index-and-serve
│
├── api/
│   ├── __init__.py
│   └── routes.py                # FastAPI 路由：GET /search, GET /status
│
├── indexing/
│   ├── __init__.py
│   ├── parser.py                # parse_docx + parse_xlsx → 纯文本
│   ├── chunker.py               # RecursiveChunker（中文分隔符）
│   ├── embedder.py              # OpenAI 兼容客户端，Semaphore 限流，批处理
│   ├── vector_store.py          # ChromaDB PersistentClient 封装
│   ├── bm25_index.py            # jieba 分词 + BM25Okapi，pickle 持久化
│   └── indexer.py               # 编排器：轮询 sync_metadata.db，hash 比对，增量索引
│
└── retrieval/
    ├── __init__.py
    └── hybrid_retriever.py      # 向量 + BM25 + RRF 融合
```

### 组件 2：Agent Skill

```
knowledge-base-skill/            # 独立 Skill 目录，部署到智能体平台
├── SKILL.md                     # 必需：元数据 + Agent 使用指令
└── scripts/
    └── search.py                # 调用 RAG HTTP API 的脚本
```

---

## 与 feishu-to-local 的集成方式

**零侵入**：不修改 feishu-to-local 任何代码，只读取共享文件。

```
feishu-to-local/sync_metadata.db  ←──只读──  rag-service/indexing/indexer.py
feishu-to-local/output/           ←──只读──  rag-service/indexing/parser.py
```

**增量判断逻辑**：对比本地文件的 SHA-256 hash 与 `rag_index.db` 中的记录。Hash 变化则重新索引该文档（删除旧 chunks → 解析 → 分块 → 向量化 → 写入），保持幂等。

---

## HTTP API 定义

### `GET /search`（核心接口）

**参数：**

| 参数 | 类型 | 必填 | 默认值 | 说明 |
|------|------|------|--------|------|
| `query` | string | 是 | — | 检索关键词或问题（中英文均可） |
| `top_k` | int | 否 | 8 | 返回 chunk 数量 |
| `vector_weight` | float | 否 | 0.7 | RRF 中向量权重 (0~1)，余下为 BM25 权重 |

**返回：**

```json
{
  "results": [
    {
      "text":        "chunk 原文内容",
      "title":       "文档标题",
      "source_path": "相对路径，如 测试/C++/UE C++.docx",
      "score":       0.032,
      "retriever":   "rrf"
    }
  ],
  "total": 8
}
```

### `GET /status`（索引状态）

无参数，返回：

```json
{
  "indexed_documents": 16,
  "total_chunks": 342,
  "last_indexed_at": "2026-04-16T10:30:00"
}
```

---

## Agent Skill 定义

### SKILL.md

```markdown
---
name: knowledge-base
description: 在企业飞书知识库中检索信息。当用户询问公司政策、流程、技术文档、内部规范等问题时使用。
---

# 企业知识库检索

## 使用方式

当用户提出关于公司内部信息的问题时，通过 `search.py` 脚本检索相关文档片段，然后根据检索结果生成回答。

### 检索

调用 `search.py` 进行知识库检索：

execute_skill_script("search.py", query="用户的问题", top_k=8)

参数说明：
- `query`（必填）：检索关键词或用户问题
- `top_k`（可选，默认 8）：返回的文档片段数量

### 生成回答

收到检索结果后：
1. 阅读返回的文档片段
2. 基于片段内容综合回答用户问题
3. 标注信息来源（文档标题和路径）
4. 如果检索结果不足以回答问题，如实告知用户

### 使用示例

用户问："如何创建知识空间？"

1. 调用：execute_skill_script("search.py", query="如何创建知识空间")
2. 获得相关文档片段
3. 综合回答并引用来源
```

### scripts/search.py

```python
"""调用 RAG HTTP Service 进行知识库检索"""
import argparse
import json
import urllib.request

RAG_SERVICE_URL = "http://localhost:8000"

def search(query: str, top_k: int = 8) -> dict:
    params = urllib.parse.urlencode({"query": query, "top_k": top_k})
    url = f"{RAG_SERVICE_URL}/search?{params}"
    with urllib.request.urlopen(url) as resp:
        return json.loads(resp.read())

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True)
    parser.add_argument("--top_k", type=int, default=8)
    args = parser.parse_args()

    result = search(args.query, args.top_k)
    print(json.dumps(result, ensure_ascii=False, indent=2))
```

> 脚本仅依赖 Python 标准库，无需额外安装。RAG_SERVICE_URL 可通过环境变量覆盖。

---

## 配置项（rag-service/.env.example）

```dotenv
# ── 飞书同步数据源（feishu-to-local 输出）─────────────────────────────────
FEISHU_OUTPUT_DIR=../feishu-to-local/output
FEISHU_METADATA_DB=../feishu-to-local/sync_metadata.db

# ── Embedding（公司远程 Ollama，OpenAI 兼容接口）─────────────────────────
OLLAMA_API_BASE=http://192.168.10.22:11434/v1
OLLAMA_MODEL=qwen3-embed-8b
EMBEDDING_DIMENSION=4096
EMBEDDING_MAX_CONCURRENT=10
EMBEDDING_BATCH_SIZE=50

# ── 向量数据库（ChromaDB embedded）──────────────────────────────────────
CHROMA_DIR=./chroma_db

# ── BM25 索引 ────────────────────────────────────────────────────────────
BM25_INDEX_PATH=./bm25_index.pkl

# ── 索引追踪数据库 ────────────────────────────────────────────────────────
RAG_INDEX_DB=./rag_index.db

# ── 检索参数 ──────────────────────────────────────────────────────────────
RETRIEVAL_TOP_K=8
VECTOR_WEIGHT=0.7
KEYWORD_WEIGHT=0.3
RRF_K=60

# ── 分块参数 ──────────────────────────────────────────────────────────────
CHUNK_SIZE=512
CHUNK_OVERLAP=64

# ── 索引轮询间隔（分钟） ──────────────────────────────────────────────────
INDEX_POLL_INTERVAL_MINUTES=5

# ── HTTP 服务 ─────────────────────────────────────────────────────────────
HOST=0.0.0.0
PORT=8000
```

---

## 实现阶段

### Phase 0：项目骨架

- `rag-service/requirements.txt`（pinned 依赖：fastapi, uvicorn, chromadb, openai, rank-bm25, jieba, python-docx, openpyxl, python-dotenv）
- `rag-service/config.py`（`load_dotenv` + `_require()` 模式，复用 feishu-to-local 风格）
- `rag-service/.env.example`
- `rag-service/main.py` CLI（`--index` / `--serve` / `--index-and-serve`）

### Phase 1：文档解析（`indexing/parser.py`）

- `parse_docx(path)`：python-docx 遍历段落 + 表格，`\n\n` 连接
- `parse_xlsx(path)`：openpyxl 逐行读取，格式化为 `列名: 值` 文本
- `parse_file(path)`：根据扩展名分发

### Phase 2：文本分块（`indexing/chunker.py`）

移植 `WeKnora/docreader/splitter/splitter.py` 核心逻辑：
- 中文分隔符：`["\n\n", "\n", "。", "？", "！", "，", "；", " "]`
- 每个 `Chunk` 包含：`chunk_id, node_token, seq, text, source_path, title, space_name`

### Phase 3：Embedding（`indexing/embedder.py`）

```python
client = AsyncOpenAI(base_url=OLLAMA_API_BASE, api_key="ollama")
semaphore = asyncio.Semaphore(EMBEDDING_MAX_CONCURRENT)

async def embed_texts(texts: list[str]) -> list[list[float]]:
    async with semaphore:
        resp = await client.embeddings.create(model=OLLAMA_MODEL, input=texts)
        return [d.embedding for d in resp.data]
```

按 `EMBEDDING_BATCH_SIZE=50` 分批，避免单次请求过大。

### Phase 4：向量存储（`indexing/vector_store.py`）

- ChromaDB `PersistentClient(path=CHROMA_DIR)`
- Collection `feishu_knowledge`，`embedding_function=None`（自行提供向量），cosine 距离
- `upsert_chunks(chunks, embeddings)` / `delete_by_node_token(node_token)` / `query(embedding, n)`

### Phase 5：BM25 索引（`indexing/bm25_index.py`）

- `jieba.lcut` 中文分词 → `rank_bm25.BM25Okapi`
- `pickle` 持久化到 `BM25_INDEX_PATH`
- `build(all_chunks)` / `search(query, n)` / 增量更新（从 `rag_index.db` 重建，~16 篇文档 < 1s）

### Phase 6：索引编排器（`indexing/indexer.py`）

- `RAGIndexDB`（SQLite）：`indexed_chunks (node_token PK, local_path, title, space_name, indexed_at, chunk_count, content_hash)`
- `needs_reindex(node_token, local_path)`：SHA-256 hash 对比
- `index_document(...)` 完整流程：解析 → 分块 → Embedding → ChromaDB upsert → BM25 rebuild → 更新 DB
- `run_incremental_index()`：轮询 `sync_metadata.db` + hash 比对

### Phase 7：混合检索（`retrieval/hybrid_retriever.py`）

移植 `WeKnora/internal/application/service/knowledgebase_search_fusion.go`：

```python
def rrf_fusion(vec_results, bm25_results, k=60):
    scores = {}
    for rank, chunk in enumerate(vec_results):
        scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0) + 1 / (k + rank + 1)
    for rank, chunk in enumerate(bm25_results):
        scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0) + 1 / (k + rank + 1)
    return sorted(scores.keys(), key=lambda cid: scores[cid], reverse=True)
```

### Phase 8：HTTP API（`api/routes.py` + `main.py`）

```python
from fastapi import FastAPI, Query

app = FastAPI(title="Feishu RAG Service")

@app.get("/search")
async def search(
    query: str,
    top_k: int = Query(default=8),
    vector_weight: float = Query(default=0.7),
):
    results = await retriever.retrieve(query, top_k, vector_weight)
    return {"results": results, "total": len(results)}

@app.get("/status")
async def status():
    return indexer.get_status()
```

`main.py` 启动模式：
- `--index`：执行一次全量/增量索引后退出
- `--serve`：启动 FastAPI HTTP 服务（uvicorn）
- `--index-and-serve`：后台索引轮询线程 + HTTP 服务同时运行

### Phase 9：Agent Skill（`knowledge-base-skill/`）

- `SKILL.md`：YAML frontmatter（name, description）+ 使用指令 + 示例
- `scripts/search.py`：纯标准库，argparse 接收参数，urllib 调用 RAG HTTP API，stdout 输出 JSON

---

## 关键参考文件

| 文件 | 参考内容 |
|------|----------|
| `feishu-to-local/sync/metadata.py` | `sync_metadata.db` 表结构和读取模式 |
| `feishu-to-local/config.py` | `_require()` / `load_dotenv()` 配置模式 |
| `WeKnora/docreader/splitter/splitter.py` | 中文 RecursiveChunker 核心算法 |
| `WeKnora/internal/application/service/knowledgebase_search_fusion.go` | RRF 融合（k=60, vw=0.7, kw=0.3） |

---

## 环境准备

```bash
# 1. 创建虚拟环境
cd /home/administrator/projects/rag-skill
python -m venv rag-service/.venv
source rag-service/.venv/bin/activate

# 2. 安装依赖（Phase 0 完成后）
pip install -r rag-service/requirements.txt

# 3. 配置环境变量
cp rag-service/.env.example rag-service/.env
# 编辑 .env，确认 OLLAMA_API_BASE 等配置正确

# 4. 确认 feishu-to-local 已有数据
ls feishu-to-local/output/
```

## 快速启动

```bash
cd rag-service

# 首次全量索引（需 Embedding 服务可达）
python main.py --index

# 启动 HTTP 服务（默认 0.0.0.0:8000）
python main.py --serve

# 索引 + 服务同时运行（推荐生产方式）
python main.py --index-and-serve
```

## 部署 Skill 到智能体平台

将 `knowledge-base-skill/` 目录复制到智能体平台的 Skills 目录下即可。Agent 启动后自动加载 SKILL.md 元数据。

---

## 验证方案

| 步骤 | 命令 / 方式 | 预期结果 |
|------|------------|----------|
| 文档解析 | 单元测试 `tests/test_parser.py` | 真实 docx/xlsx 输出非空中文文本 |
| 分块 | 单元测试 `tests/test_chunker.py` | chunk 长度 ≤ CHUNK_SIZE，文本无丢失 |
| BM25 | 单元测试 `tests/test_bm25.py` | 精确查询自身排名第一 |
| 全量索引 | `python main.py --index` | rag_index.db 16 行，ChromaDB chunk 数 > 0 |
| HTTP 冒烟 | `curl "localhost:8000/status"` | 返回正确文档数和 chunk 数 |
| 检索测试 | `curl "localhost:8000/search?query=如何创建知识空间"` | 返回相关 chunks + 正确 source_path |
| Skill 脚本 | `python scripts/search.py --query "测试"` | JSON 输出检索结果 |
| 端到端 | Agent 调用 knowledge-base skill | Agent 自行检索 → 生成答案 → 引用来源 |
| 增量索引 | touch 一个 docx → `--index` | 只该文档 chunk 数变化 |
