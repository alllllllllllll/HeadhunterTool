"""简历数据库 — 未识别简历库 + 人才库"""

import sqlite3
import os
import uuid
from typing import List, Dict, Optional
from datetime import datetime
import config

DB_PATH = os.path.join(config.DATA_DIR, "contacts.db")


def _get_conn():
    return sqlite3.connect(DB_PATH)


def init_resume_db():
    conn = _get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS resume_raw (
            id TEXT PRIMARY KEY,
            file_path TEXT NOT NULL,
            file_name TEXT NOT NULL,
            file_type TEXT DEFAULT '',
            file_size INTEGER DEFAULT 0,
            raw_text TEXT DEFAULT '',
            status TEXT DEFAULT 'pending',
            added_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS talent_pool (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL DEFAULT '未知',
            phone TEXT DEFAULT '',
            email TEXT DEFAULT '',
            tech_direction TEXT DEFAULT '',
            job_hopping TEXT DEFAULT '',
            work_duration TEXT DEFAULT '',
            company_bg TEXT DEFAULT '',
            skills TEXT DEFAULT '',
            education TEXT DEFAULT '',
            school TEXT DEFAULT '',
            current_company TEXT DEFAULT '',
            current_title TEXT DEFAULT '',
            total_years TEXT DEFAULT '',
            raw_text TEXT DEFAULT '',
            resume_file_id TEXT DEFAULT '',
            ai_score INTEGER DEFAULT 0,
            ai_summary TEXT DEFAULT '',
            status TEXT DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    # Migrations
    existing = {r[1] for r in conn.execute("PRAGMA table_info(talent_pool)")}
    for col in [("current_title", "TEXT DEFAULT ''"), ("total_years", "TEXT DEFAULT ''")]:
        if col[0] not in existing:
            conn.execute(f"ALTER TABLE talent_pool ADD COLUMN {col[0]} {col[1]}")
    conn.commit()
    conn.close()


# ---- 未识别简历库 ----

def add_raw_resume(file_path: str, file_name: str, file_type: str, file_size: int, raw_text: str = "") -> Dict:
    conn = _get_conn()
    rid = uuid.uuid4().hex[:12]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """INSERT INTO resume_raw (id, file_path, file_name, file_type, file_size, raw_text, status, added_at)
           VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)""",
        (rid, file_path, file_name, file_type, file_size, raw_text, now),
    )
    conn.commit()
    conn.close()
    return {"id": rid, "file_path": file_path, "file_name": file_name, "file_type": file_type,
            "file_size": file_size, "raw_text": raw_text, "status": "pending", "added_at": now}


def get_raw_resumes() -> List[Dict]:
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM resume_raw ORDER BY added_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_raw_resume(rid: str) -> Optional[Dict]:
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM resume_raw WHERE id = ?", (rid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_raw_resume(rid: str, **fields) -> bool:
    if not fields:
        return False
    sets = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [rid]
    conn = _get_conn()
    conn.execute(f"UPDATE resume_raw SET {sets} WHERE id = ?", values)
    conn.commit()
    conn.close()
    return True


def delete_raw_resume(rid: str):
    conn = _get_conn()
    conn.execute("DELETE FROM resume_raw WHERE id = ?", (rid,))
    conn.commit()
    conn.close()


def get_raw_resume_count() -> int:
    conn = _get_conn()
    count = conn.execute("SELECT COUNT(*) FROM resume_raw").fetchone()[0]
    conn.close()
    return count


# ---- 人才库 ----

def add_talent(data: Dict) -> Dict:
    conn = _get_conn()
    tid = uuid.uuid4().hex[:12]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """INSERT INTO talent_pool (id, name, phone, email, tech_direction, job_hopping,
           work_duration, company_bg, skills, education, school, current_company,
           current_title, total_years, raw_text, resume_file_id, ai_score, ai_summary,
           status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (tid, data.get("name", "未知"), data.get("phone", ""), data.get("email", ""),
         data.get("tech_direction", ""), data.get("job_hopping", ""),
         data.get("work_duration", ""), data.get("company_bg", ""),
         data.get("skills", ""), data.get("education", ""), data.get("school", ""),
         data.get("current_company", ""), data.get("current_title", ""),
         data.get("total_years", ""), data.get("raw_text", ""),
         data.get("resume_file_id", ""), data.get("ai_score", 0),
         data.get("ai_summary", ""), "active", now, now),
    )
    conn.commit()
    conn.close()
    data["id"] = tid
    data["created_at"] = now
    return data


def get_talent_list(search: str = "", tech_filter: str = "", duration_filter: str = "",
                    bg_filter: str = "", hopping_filter: str = "", limit: int = 500) -> List[Dict]:
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    query = "SELECT * FROM talent_pool WHERE status = 'active'"
    params = []
    if search:
        query += " AND (name LIKE ? OR skills LIKE ? OR current_company LIKE ? OR tech_direction LIKE ?)"
        s = f"%{search}%"
        params.extend([s, s, s, s])
    if tech_filter:
        query += " AND tech_direction = ?"
        params.append(tech_filter)
    if duration_filter:
        query += " AND work_duration = ?"
        params.append(duration_filter)
    if bg_filter:
        query += " AND company_bg = ?"
        params.append(bg_filter)
    if hopping_filter:
        if hopping_filter == "频繁":
            query += " AND job_hopping LIKE ?"
            params.append("%频繁%")
        else:
            query += " AND (job_hopping = ? OR job_hopping = '' OR job_hopping IS NULL)"
            params.append(hopping_filter)
    query += " ORDER BY ai_score DESC, created_at DESC LIMIT ?"
    params.append(limit)
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_talent(tid: str) -> Optional[Dict]:
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM talent_pool WHERE id = ?", (tid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def update_talent(tid: str, **fields) -> bool:
    if not fields:
        return False
    fields["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sets = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [tid]
    conn = _get_conn()
    conn.execute(f"UPDATE talent_pool SET {sets} WHERE id = ?", values)
    conn.commit()
    conn.close()
    return True


def delete_talent(tid: str):
    conn = _get_conn()
    conn.execute("DELETE FROM talent_pool WHERE id = ?", (tid,))
    conn.commit()
    conn.close()


def get_talent_count() -> int:
    conn = _get_conn()
    count = conn.execute("SELECT COUNT(*) FROM talent_pool WHERE status = 'active'").fetchone()[0]
    conn.close()
    return count


def get_talent_stats() -> Dict:
    conn = _get_conn()
    conn.row_factory = sqlite3.Row
    total = conn.execute("SELECT COUNT(*) as c FROM talent_pool WHERE status = 'active'").fetchone()["c"]
    raw = conn.execute("SELECT COUNT(*) as c FROM resume_raw").fetchone()["c"]
    by_tech = conn.execute(
        "SELECT tech_direction, COUNT(*) as c FROM talent_pool WHERE status = 'active' AND tech_direction != '' GROUP BY tech_direction ORDER BY c DESC"
    ).fetchall()
    by_bg = conn.execute(
        "SELECT company_bg, COUNT(*) as c FROM talent_pool WHERE status = 'active' AND company_bg != '' GROUP BY company_bg ORDER BY c DESC"
    ).fetchall()
    conn.close()
    return {
        "total": total, "raw_count": raw,
        "by_tech": [dict(r) for r in by_tech],
        "by_bg": [dict(r) for r in by_bg],
    }


init_resume_db()
