"""
RAG Service 入口

用法:
    python main.py --index              # 执行一次索引后退出
    python main.py --serve              # 启动 HTTP 服务
    python main.py --index-and-serve    # 后台索引轮询 + HTTP 服务
"""

import argparse
import asyncio
import logging
import threading
import time
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)
logger = logging.getLogger(__name__)


def run_index(full: bool = False):
    """执行一次索引（增量或全量）。"""
    from indexing.indexer import RAGIndexer

    indexer = RAGIndexer()
    if full:
        logger.info("Starting full index...")
        indexer.run_full_index()
    else:
        logger.info("Starting incremental index...")
        indexer.run_incremental_index()
    logger.info("Indexing complete.")


def _index_poll_loop(interval_minutes: int):
    """后台索引轮询线程。"""
    from indexing.indexer import RAGIndexer

    indexer = RAGIndexer()
    while True:
        try:
            indexer.run_incremental_index()
        except Exception:
            logger.exception("Index poll failed")
        time.sleep(interval_minutes * 60)


def run_serve():
    """启动 FastAPI HTTP 服务。"""
    import uvicorn
    import config

    from api.routes import create_app

    app = create_app()
    uvicorn.run(app, host=config.HOST, port=config.PORT)


def run_index_and_serve():
    """后台索引轮询 + HTTP 服务同时运行。"""
    import config

    # 先执行一次增量索引
    run_index(full=False)

    # 启动后台索引轮询线程
    poll_thread = threading.Thread(
        target=_index_poll_loop,
        args=(config.INDEX_POLL_INTERVAL_MINUTES,),
        daemon=True,
    )
    poll_thread.start()
    logger.info(
        "Index poll thread started (interval=%d min)",
        config.INDEX_POLL_INTERVAL_MINUTES,
    )

    # 启动 HTTP 服务（阻塞主线程）
    run_serve()


def main():
    parser = argparse.ArgumentParser(description="RAG Service")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--index", action="store_true", help="Run indexing once then exit")
    group.add_argument("--serve", action="store_true", help="Start HTTP server")
    group.add_argument("--index-and-serve", action="store_true", help="Index poll + HTTP server")
    parser.add_argument("--full", action="store_true", help="Force full re-index (with --index)")

    args = parser.parse_args()

    if args.index:
        run_index(full=args.full)
    elif args.serve:
        run_serve()
    elif args.index_and_serve:
        run_index_and_serve()


if __name__ == "__main__":
    main()
