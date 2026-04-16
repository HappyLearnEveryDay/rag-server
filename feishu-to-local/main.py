"""
feishu-to-local 入口

用法：
  python main.py --full          全量同步（重新导出所有文档）
  python main.py --incremental   增量同步（只同步有变更的文档）
  python main.py --schedule      启动定时同步（按 SYNC_INTERVAL_MINUTES 配置）
"""

import argparse
import logging
import sys

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def main() -> None:
    parser = argparse.ArgumentParser(description="飞书文档同步到本地知识库")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--full", action="store_true", help="全量同步")
    group.add_argument("--incremental", action="store_true", help="增量同步")
    group.add_argument("--schedule", action="store_true", help="启动定时同步")
    args = parser.parse_args()

    from feishu.auth import build_client

    if args.full:
        from sync.syncer import full_sync
        full_sync(build_client())

    elif args.incremental:
        from sync.syncer import incremental_sync
        incremental_sync(build_client())

    elif args.schedule:
        from scheduler import run_scheduler
        run_scheduler()


if __name__ == "__main__":
    main()
