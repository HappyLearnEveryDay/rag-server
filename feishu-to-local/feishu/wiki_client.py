"""
遍历飞书知识库，返回所有节点的平铺列表（含层级路径）。

节点数据结构：
{
    "node_token": str,
    "obj_token": str,
    "obj_type": str,       # docx / sheet / bitable / file / ...
    "title": str,
    "space_id": str,
    "space_name": str,
    "edit_time": int,      # Unix 时间戳（秒）
    "path": str,           # 本地相对路径，如 "技术团队/后端/API设计"
}
"""

import re
import logging
from typing import Generator

import lark_oapi as lark
from lark_oapi.api.wiki.v2 import (
    ListSpaceRequest,
    ListSpaceNodeRequest,
)

logger = logging.getLogger(__name__)

# 导出时跳过这些类型（无法通过 drive/v1/export_tasks 导出）
EXPORTABLE_TYPES = {"docx", "doc", "sheet", "bitable"}


def _safe_name(name: str) -> str:
    """将标题中的非法文件名字符替换为下划线。"""
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip()


def _iter_spaces(client: lark.Client) -> Generator[dict, None, None]:
    """分页获取所有团队知识空间（不含个人库）。"""
    page_token = None
    while True:
        req = (
            ListSpaceRequest.builder()
            .page_size(50)
        )
        if page_token:
            req = req.page_token(page_token)
        resp = client.wiki.v2.space.list(req.build())
        if not resp.success():
            logger.error("获取知识空间列表失败: %s %s", resp.code, resp.msg)
            break
        for space in (resp.data.items or []):
            yield {"space_id": space.space_id, "space_name": space.name or space.space_id}
        if not resp.data.has_more:
            break
        page_token = resp.data.page_token


def _iter_nodes(
    client: lark.Client,
    space_id: str,
    space_name: str,
    parent_node_token: str | None = None,
    parent_path: str = "",
) -> Generator[dict, None, None]:
    """递归分页获取某个空间下的所有节点。"""
    page_token = None
    while True:
        req = (
            ListSpaceNodeRequest.builder()
            .space_id(space_id)
            .page_size(50)
        )
        if parent_node_token:
            req = req.parent_node_token(parent_node_token)
        if page_token:
            req = req.page_token(page_token)

        resp = client.wiki.v2.space_node.list(req.build())
        if not resp.success():
            logger.error(
                "获取节点列表失败 space=%s parent=%s: %s %s",
                space_id, parent_node_token, resp.code, resp.msg,
            )
            break

        for node in (resp.data.items or []):
            # 跳过快捷方式（避免重复导出）
            if node.node_type == "shortcut":
                continue

            title = _safe_name(node.title or "untitled")
            current_path = f"{parent_path}/{title}" if parent_path else title

            if node.obj_type in EXPORTABLE_TYPES:
                yield {
                    "node_token": node.node_token,
                    "obj_token": node.obj_token,
                    "obj_type": node.obj_type,
                    "title": node.title or "untitled",
                    "space_id": space_id,
                    "space_name": space_name,
                    "edit_time": int(node.obj_edit_time or 0),
                    "path": current_path,
                }

            # 递归子节点
            if node.has_child:
                yield from _iter_nodes(
                    client, space_id, space_name, node.node_token, current_path
                )

        if not resp.data.has_more:
            break
        page_token = resp.data.page_token


def get_all_nodes(client: lark.Client) -> list[dict]:
    """
    获取全部知识空间（含个人库）下的所有可导出节点。
    返回平铺列表，每项含 path 字段（相对 output/ 的路径，已拼入空间名）。
    """
    nodes = []

    # 团队知识空间
    for space in _iter_spaces(client):
        logger.info("扫描空间: %s (%s)", space["space_name"], space["space_id"])
        for node in _iter_nodes(
            client,
            space["space_id"],
            space["space_name"],
            parent_path=_safe_name(space["space_name"]),
        ):
            nodes.append(node)

    # 个人文档库（space_id 固定为 my_library）
    logger.info("扫描个人文档库")
    for node in _iter_nodes(client, "my_library", "个人文档库", parent_path="个人文档库"):
        nodes.append(node)

    logger.info("共扫描到 %d 个可导出节点", len(nodes))
    return nodes
