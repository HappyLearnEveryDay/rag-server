"""
飞书文档导出：创建导出任务 → 轮询结果 → 下载文件。

导出格式规则：
  - docx / doc  → docx（或 pdf，取决于配置）
  - sheet       → xlsx
  - bitable     → xlsx
"""

import time
import logging
from typing import Optional

import lark_oapi as lark
from lark_oapi.api.drive.v1 import (
    CreateExportTaskRequest,
    ExportTask,
    GetExportTaskRequest,
    DownloadExportTaskRequest,
)

from config import EXPORT_FORMAT

logger = logging.getLogger(__name__)

# 轮询参数
_POLL_INTERVAL = 2      # 秒
_POLL_MAX_WAIT = 120    # 秒

# 限流：导出任务创建不超过 100 次/分钟，即每次至少间隔 0.6 秒
_RATE_LIMIT_SLEEP = 0.7


def _resolve_extension(obj_type: str) -> str:
    """根据文档类型确定导出格式。"""
    if obj_type in ("sheet", "bitable"):
        return "xlsx"
    # docx / doc
    return EXPORT_FORMAT if EXPORT_FORMAT in ("docx", "pdf") else "docx"


def export_document(
    client: lark.Client,
    obj_token: str,
    obj_type: str,
) -> Optional[tuple[bytes, str]]:
    """
    完整导出流程：创建任务 → 轮询 → 下载。

    Returns:
        (file_bytes, file_extension) 成功时返回文件字节与扩展名；失败返回 None。
    """
    extension = _resolve_extension(obj_type)

    # Step 1: 创建导出任务
    time.sleep(_RATE_LIMIT_SLEEP)  # 限流间隔
    body = (
        ExportTask.builder()
        .file_extension(extension)
        .token(obj_token)
        .type(obj_type)
        .build()
    )
    req = CreateExportTaskRequest.builder().request_body(body).build()
    resp = client.drive.v1.export_task.create(req)
    if not resp.success():
        logger.error("创建导出任务失败 token=%s: %s %s", obj_token, resp.code, resp.msg)
        return None

    ticket = resp.data.ticket
    logger.debug("导出任务已创建 ticket=%s", ticket)

    # Step 2: 轮询任务状态
    deadline = time.time() + _POLL_MAX_WAIT
    while time.time() < deadline:
        time.sleep(_POLL_INTERVAL)
        poll_req = (
            GetExportTaskRequest.builder()
            .ticket(ticket)
            .token(obj_token)
            .build()
        )
        poll_resp = client.drive.v1.export_task.get(poll_req)
        if not poll_resp.success():
            logger.error("查询导出任务失败 ticket=%s: %s %s", ticket, poll_resp.code, poll_resp.msg)
            return None

        job = poll_resp.data.result
        status = job.job_status

        if status == 0:
            file_token = job.file_token
            logger.debug("导出任务完成 ticket=%s file_token=%s", ticket, file_token)
            break
        elif status in (1, 2):
            logger.debug("导出任务处理中 ticket=%s status=%s", ticket, status)
            continue
        else:
            logger.error("导出任务失败 ticket=%s status=%s error=%s", ticket, status, job.job_error_msg)
            return None
    else:
        logger.error("导出任务超时 ticket=%s", ticket)
        return None

    # Step 3: 下载文件（必须在10分钟内完成）
    dl_req = DownloadExportTaskRequest.builder().file_token(file_token).build()
    dl_resp = client.drive.v1.export_task.download(dl_req)
    if not dl_resp.success():
        logger.error("下载导出文件失败 file_token=%s: %s %s", file_token, dl_resp.code, dl_resp.msg)
        return None

    return dl_resp.raw.content, extension
