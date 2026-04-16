"""
定时任务：用 APScheduler 按配置间隔执行增量同步。
"""

import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from config import SYNC_INTERVAL_MINUTES
from feishu.auth import build_client
from sync.syncer import incremental_sync

logger = logging.getLogger(__name__)


def run_scheduler() -> None:
    client = build_client()

    # 启动时先立即执行一次
    logger.info("定时器启动，先执行一次增量同步...")
    incremental_sync(client)

    scheduler = BlockingScheduler()
    scheduler.add_job(
        incremental_sync,
        "interval",
        args=[client],
        minutes=SYNC_INTERVAL_MINUTES,
        id="incremental_sync",
    )
    logger.info("定时同步已启动，间隔 %d 分钟", SYNC_INTERVAL_MINUTES)
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("定时器已停止")
