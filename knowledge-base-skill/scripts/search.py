"""
知识库检索脚本：调用 RAG HTTP Service 进行混合检索。

仅依赖 Python 标准库，无需额外安装。

用法:
    python search.py --query "如何创建知识空间" --top_k 8

环境变量:
    RAG_SERVICE_URL  RAG 服务地址（默认 http://localhost:8000）
"""

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request


RAG_SERVICE_URL = os.getenv("RAG_SERVICE_URL", "http://localhost:8000")


def search(query: str, top_k: int = 8) -> dict:
    """调用 RAG Service 的 /search 接口。"""
    params = urllib.parse.urlencode({"query": query, "top_k": top_k})
    url = f"{RAG_SERVICE_URL}/search?{params}"

    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as e:
        return {"error": f"RAG 服务不可达: {e}", "results": [], "total": 0}
    except Exception as e:
        return {"error": str(e), "results": [], "total": 0}


def main():
    parser = argparse.ArgumentParser(description="企业知识库检索")
    parser.add_argument("--query", required=True, help="检索关键词或问题")
    parser.add_argument("--top_k", type=int, default=8, help="返回数量（默认 8）")
    args = parser.parse_args()

    result = search(args.query, args.top_k)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
