"""
SQLite 元数据管理：记录每个节点的同步状态，用于增量对比。

数据库文件位置：项目根目录下的 sync_metadata.db
"""

import sqlite3
import time
import os
from typing import Optional

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "sync_metadata.db")

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS sync_records (
    node_token      TEXT PRIMARY KEY,
    obj_token       TEXT NOT NULL,
    obj_type        TEXT NOT NULL,
    title           TEXT NOT NULL,
    space_id        TEXT NOT NULL,
    local_path      TEXT NOT NULL,
    feishu_edit_time INTEGER NOT NULL DEFAULT 0,
    synced_at       INTEGER NOT NULL DEFAULT 0
)
"""


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _conn() as conn:
        conn.execute(_CREATE_TABLE)


def get_record(node_token: str) -> Optional[sqlite3.Row]:
    with _conn() as conn:
        return conn.execute(
            "SELECT * FROM sync_records WHERE node_token = ?", (node_token,)
        ).fetchone()


def upsert_record(
    node_token: str,
    obj_token: str,
    obj_type: str,
    title: str,
    space_id: str,
    local_path: str,
    feishu_edit_time: int,
) -> None:
    now = int(time.time())
    with _conn() as conn:
        conn.execute(
            """
            INSERT INTO sync_records
                (node_token, obj_token, obj_type, title, space_id, local_path, feishu_edit_time, synced_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(node_token) DO UPDATE SET
                obj_token        = excluded.obj_token,
                obj_type         = excluded.obj_type,
                title            = excluded.title,
                space_id         = excluded.space_id,
                local_path       = excluded.local_path,
                feishu_edit_time = excluded.feishu_edit_time,
                synced_at        = excluded.synced_at
            """,
            (node_token, obj_token, obj_type, title, space_id, local_path, feishu_edit_time, now),
        )


def needs_sync(node_token: str, feishu_edit_time: int) -> bool:
    """如果没有记录，或者飞书上的编辑时间比已记录的更新，则需要同步。"""
    record = get_record(node_token)
    if record is None:
        return True
    return feishu_edit_time > record["feishu_edit_time"]
