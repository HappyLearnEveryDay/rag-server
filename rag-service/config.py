import os
from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    value = os.getenv(key)
    if not value:
        raise EnvironmentError(f"Missing required environment variable: {key}")
    return value


# ── 飞书同步数据源 ──────────────────────────────────────────────────────────
FEISHU_OUTPUT_DIR = os.path.abspath(os.getenv("FEISHU_OUTPUT_DIR", "../feishu-to-local/output"))
FEISHU_METADATA_DB = os.path.abspath(os.getenv("FEISHU_METADATA_DB", "../feishu-to-local/sync_metadata.db"))

# ── Embedding ──────────────────────────────────────────────────────────────
OLLAMA_API_BASE = _require("OLLAMA_API_BASE")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3-embed-8b")
EMBEDDING_DIMENSION = int(os.getenv("EMBEDDING_DIMENSION", "4096"))
EMBEDDING_MAX_CONCURRENT = int(os.getenv("EMBEDDING_MAX_CONCURRENT", "10"))
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "50"))

# ── 向量数据库 ─────────────────────────────────────────────────────────────
CHROMA_DIR = os.path.abspath(os.getenv("CHROMA_DIR", "./chroma_db"))

# ── BM25 索引 ──────────────────────────────────────────────────────────────
BM25_INDEX_PATH = os.path.abspath(os.getenv("BM25_INDEX_PATH", "./bm25_index.pkl"))

# ── 索引追踪数据库 ─────────────────────────────────────────────────────────
RAG_INDEX_DB = os.path.abspath(os.getenv("RAG_INDEX_DB", "./rag_index.db"))

# ── 检索参数 ───────────────────────────────────────────────────────────────
RETRIEVAL_TOP_K = int(os.getenv("RETRIEVAL_TOP_K", "8"))
VECTOR_WEIGHT = float(os.getenv("VECTOR_WEIGHT", "0.7"))
KEYWORD_WEIGHT = float(os.getenv("KEYWORD_WEIGHT", "0.3"))
RRF_K = int(os.getenv("RRF_K", "60"))

# ── 分块参数 ───────────────────────────────────────────────────────────────
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "512"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "64"))

# ── 索引轮询 ───────────────────────────────────────────────────────────────
INDEX_POLL_INTERVAL_MINUTES = int(os.getenv("INDEX_POLL_INTERVAL_MINUTES", "5"))

# ── HTTP 服务 ──────────────────────────────────────────────────────────────
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
