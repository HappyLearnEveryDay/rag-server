"""
同步逻辑：全量同步 / 增量同步。
"""

import os
import logging

import lark_oapi as lark

from config import OUTPUT_DIR
from feishu.wiki_client import get_all_nodes
from feishu.export_client import export_document
from sync.metadata import init_db, upsert_record, needs_sync

logger = logging.getLogger(__name__)


def _save_file(relative_path: str, extension: str, content: bytes) -> str:
    """将文件内容写入 output/ 目录，返回完整本地路径。"""
    full_path = os.path.join(OUTPUT_DIR, f"{relative_path}.{extension}")
    os.makedirs(os.path.dirname(full_path), exist_ok=True)
    with open(full_path, "wb") as f:
        f.write(content)
    return full_path


def _sync_nodes(client: lark.Client, nodes: list[dict], force: bool = False) -> None:
    """
    对给定节点列表执行导出 + 保存。
    force=True 时跳过增量判断，全量同步。
    """
    total = len(nodes)
    success = 0
    skipped = 0
    failed = 0

    for i, node in enumerate(nodes, 1):
        node_token = node["node_token"]
        obj_token = node["obj_token"]
        edit_time = node["edit_time"]

        if not force and not needs_sync(node_token, edit_time):
            logger.debug("[%d/%d] 跳过（未变更）: %s", i, total, node["title"])
            skipped += 1
            continue

        logger.info("[%d/%d] 导出: %s (%s)", i, total, node["title"], node["obj_type"])
        result = export_document(client, obj_token, node["obj_type"])

        if result is None:
            logger.warning("导出失败，跳过: %s (token=%s)", node["title"], obj_token)
            failed += 1
            continue

        file_bytes, extension = result
        local_path = _save_file(node["path"], extension, file_bytes)

        upsert_record(
            node_token=node_token,
            obj_token=obj_token,
            obj_type=node["obj_type"],
            title=node["title"],
            space_id=node["space_id"],
            local_path=local_path,
            feishu_edit_time=edit_time,
        )
        logger.info("已保存: %s", local_path)
        success += 1

    logger.info(
        "同步完成：成功 %d，跳过 %d，失败 %d（共 %d）",
        success, skipped, failed, total,
    )


def full_sync(client: lark.Client) -> None:
    """全量同步：不管是否有变更，重新导出所有文档。"""
    logger.info("===== 开始全量同步 =====")
    init_db()
    nodes = get_all_nodes(client)
    _sync_nodes(client, nodes, force=True)


def incremental_sync(client: lark.Client) -> None:
    """增量同步：只同步飞书上有变更的文档。"""
    logger.info("===== 开始增量同步 =====")
    init_db()
    nodes = get_all_nodes(client)
    _sync_nodes(client, nodes, force=False)
