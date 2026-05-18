import sqlite3
import os
import uuid
from typing import List, Dict, Optional
from datetime import datetime, date
import config

DB_PATH = os.path.join(config.DATA_DIR, "contacts.db")


def _get_conn():
    return sqlite3.connect(DB_PATH)


def init_db():
    conn = _get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS contacts (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            title TEXT DEFAULT '',
            company TEXT DEFAULT '',
            experience TEXT DEFAULT '',
            education TEXT DEFAULT '',
            salary_expect TEXT DEFAULT '',
            skills TEXT DEFAULT '',
            boss_url TEXT DEFAULT '',
            status TEXT DEFAULT '已打招呼',
            contact_time TEXT NOT NULL,
            contact_date TEXT NOT NULL,
            notes TEXT DEFAULT ''
        )
    """)
    # 添加可能缺失的列（兼容旧表）
    existing = {r[1] for r in conn.execute("PRAGMA table_info(contacts)")}
    if "boss_url" not in existing:
        conn.execute("ALTER TABLE contacts ADD COLUMN boss_url TEXT DEFAULT ''")
    if "position_id" not in existing:
        conn.execute("ALTER TABLE contacts ADD COLUMN position_id TEXT DEFAULT ''")
    conn.commit()
    conn.close()


def add_contact(data: Dict) -> Dict:
    """添加一条联系记录"""
    conn = _get_conn()
    contact_id = uuid.uuid4().hex[:12]
    now = datetime.now()
    conn.execute(
        """INSERT INTO contacts (id, name, title, company, experience, education,
           salary_expect, skills, boss_url, status, contact_time, contact_date, notes, position_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            contact_id,
            data.get("name", ""),
            data.get("title", ""),
            data.get("company", ""),
            data.get("experience", ""),
            data.get("education", ""),
            data.get("salary_expect", ""),
            data.get("skills", ""),
            data.get("boss_url", ""),
            data.get("status", "已打招呼"),
            now.strftime("%Y-%m-%d %H:%M:%S"),
            now.strftime("%Y-%m-%d"),
            data.get("notes", ""),
            data.get("position_id", ""),
        ),
    )
    conn.commit()
    conn.close()
    data["id"] = contact_id
    data["contact_time"] = now.strftime("%Y-%m-%d %H:%M:%S")
    return data


def get_today_contacts() -> List[Dict]:
    """获取今天的联系记录"""
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    today = date.today().strftime("%Y-%m-%d")
    rows = conn.execute(
        "SELECT * FROM contacts WHERE contact_date = ? ORDER BY contact_time DESC",
        (today,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_contact(contact_id: str) -> Optional[Dict]:
    """获取单条联系记录"""
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_contacts(limit: int = 100) -> List[Dict]:
    """获取历史联系记录"""
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT * FROM contacts ORDER BY contact_time DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_today_stats() -> Dict:
    """获取今日统计"""
    conn = _get_conn()
    today = date.today().strftime("%Y-%m-%d")
    total = conn.execute(
        "SELECT COUNT(*) FROM contacts WHERE contact_date = ?", (today,)
    ).fetchone()[0]
    conn.close()
    return {"total": total, "limit": config.DAILY_LIMIT, "remaining": config.DAILY_LIMIT - total}


init_db()
