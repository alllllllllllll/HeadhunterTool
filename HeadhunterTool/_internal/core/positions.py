"""岗位数据层 — SQLite 持久化，与 tracker.py 共享 contacts.db"""

import sqlite3
import os
import uuid
from typing import List, Dict, Optional
from datetime import datetime, date
import config

DB_PATH = os.path.join(config.DATA_DIR, "contacts.db")


def _get_conn():
    return sqlite3.connect(DB_PATH)


def init_positions_db():
    """创建 positions 表，并为 contacts 表添加 position_id 列（兼容旧库）"""
    conn = _get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS positions (
            id TEXT PRIMARY KEY,
            client_name TEXT NOT NULL DEFAULT '',
            position_title TEXT NOT NULL DEFAULT '未命名岗位',
            jd_text TEXT DEFAULT '',
            daily_target INTEGER DEFAULT 20,
            is_active INTEGER DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    # 为 contacts 表添加 position_id 列
    existing = {r[1] for r in conn.execute("PRAGMA table_info(contacts)")}
    if "position_id" not in existing:
        conn.execute("ALTER TABLE contacts ADD COLUMN position_id TEXT DEFAULT ''")
    conn.commit()
    conn.close()


def add_position(client_name: str, position_title: str, jd_text: str, daily_target: int = 20) -> Dict:
    """新增岗位"""
    conn = _get_conn()
    pos_id = uuid.uuid4().hex[:12]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """INSERT INTO positions (id, client_name, position_title, jd_text,
           daily_target, is_active, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
        (pos_id, client_name, position_title, jd_text, daily_target, now, now),
    )
    conn.commit()
    conn.close()
    return {
        "id": pos_id, "client_name": client_name, "position_title": position_title,
        "jd_text": jd_text, "daily_target": daily_target, "is_active": 1,
        "created_at": now, "updated_at": now,
    }


def update_position(pos_id: str, **fields) -> bool:
    """更新岗位字段"""
    if not fields:
        return False
    fields["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sets = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [pos_id]
    conn = _get_conn()
    conn.execute(f"UPDATE positions SET {sets} WHERE id = ?", values)
    conn.commit()
    affected = conn.total_changes > 0
    conn.close()
    return affected


def delete_position(pos_id: str) -> bool:
    """删除岗位（联系人不级联删除，保留 position_id 供历史查询）"""
    conn = _get_conn()
    conn.execute("DELETE FROM positions WHERE id = ?", (pos_id,))
    conn.commit()
    affected = conn.total_changes > 0
    conn.close()
    return affected


def get_position(pos_id: str) -> Optional[Dict]:
    """获取单个岗位"""
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM positions WHERE id = ?", (pos_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_positions() -> List[Dict]:
    """获取全部岗位"""
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM positions ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_active_positions() -> List[Dict]:
    """获取今日活跃岗位"""
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM positions WHERE is_active = 1 ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def toggle_position_active(pos_id: str) -> Optional[bool]:
    """切换岗位活跃状态，返回切换后的状态"""
    pos = get_position(pos_id)
    if not pos:
        return None
    new_state = 0 if pos["is_active"] else 1
    update_position(pos_id, is_active=new_state)
    return bool(new_state)


def get_position_today_stats(pos_id: str) -> Dict:
    """查询某岗位今日联系统计"""
    conn = _get_conn()
    today = date.today().strftime("%Y-%m-%d")
    total = conn.execute(
        "SELECT COUNT(*) FROM contacts WHERE contact_date = ? AND position_id = ?",
        (today, pos_id),
    ).fetchone()[0]
    conn.close()
    pos = get_position(pos_id)
    target = pos["daily_target"] if pos else 20
    return {"total": total, "target": target, "remaining": max(0, target - total)}


def get_active_count() -> int:
    """获取活跃岗位数量"""
    conn = _get_conn()
    count = conn.execute("SELECT COUNT(*) FROM positions WHERE is_active = 1").fetchone()[0]
    conn.close()
    return count


init_positions_db()
