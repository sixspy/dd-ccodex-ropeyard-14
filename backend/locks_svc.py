"""争用锁：机次结批、卷盘裁切、配组锁定互斥。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from backend.db import row_dict, rows_dict
from backend.rules import RuleError


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def acquire(conn: sqlite3.Connection, lock_key: str, holder: str, reason: str) -> dict:
    existing = conn.execute("SELECT * FROM yard_locks WHERE lock_key=?", (lock_key,)).fetchone()
    if existing:
        row = row_dict(existing)
        if row and row["holder"] != holder:
            raise RuleError(f"锁被占用: {lock_key} / {row['holder']}")
        return row  # type: ignore[return-value]
    conn.execute(
        "INSERT INTO yard_locks(lock_key,holder,reason,created_at) VALUES(?,?,?,?)",
        (lock_key, holder, reason, _now()),
    )
    return row_dict(conn.execute("SELECT * FROM yard_locks WHERE lock_key=?", (lock_key,)).fetchone())  # type: ignore[return-value]


def acquire_exclusive(conn: sqlite3.Connection, lock_key: str, holder: str, reason: str) -> dict:
    """非重入排他获取：令牌已被任何 holder（含本人）占用即拒，供并发争用串行化。"""
    existing = conn.execute("SELECT 1 AS i FROM yard_locks WHERE lock_key=?", (lock_key,)).fetchone()
    if existing:
        row = row_dict(
            conn.execute("SELECT * FROM yard_locks WHERE lock_key=?", (lock_key,)).fetchone()
        )
        raise RuleError(f"锁被占用: {lock_key} / {row['holder'] if row else '?'}")
    try:
        conn.execute(
            "INSERT INTO yard_locks(lock_key,holder,reason,created_at) VALUES(?,?,?,?)",
            (lock_key, holder, reason, _now()),
        )
    except sqlite3.IntegrityError as e:
        row = row_dict(
            conn.execute("SELECT * FROM yard_locks WHERE lock_key=?", (lock_key,)).fetchone()
        )
        raise RuleError(f"锁被占用: {lock_key} / {row['holder'] if row else '?'}") from e
    return row_dict(conn.execute("SELECT * FROM yard_locks WHERE lock_key=?", (lock_key,)).fetchone())  # type: ignore[return-value]


def release(conn: sqlite3.Connection, lock_key: str, holder: str) -> None:
    row = conn.execute("SELECT * FROM yard_locks WHERE lock_key=?", (lock_key,)).fetchone()
    if not row:
        return
    if row["holder"] != holder:
        raise RuleError("无权释放他人锁")
    conn.execute("DELETE FROM yard_locks WHERE lock_key=?", (lock_key,))


def list_locks(conn: sqlite3.Connection) -> list[dict]:
    return rows_dict(conn.execute("SELECT * FROM yard_locks ORDER BY id").fetchall())


def run_lock_key(run_id: int) -> str:
    return f"twist-run:{run_id}"


def reel_lock_key(reel_id: int) -> str:
    return f"reel-cut:{reel_id}"


def lot_lock_key(lot_id: int) -> str:
    return f"yarn-lot:{lot_id}"


def shift_machine_lock_key(machine_code: str) -> str:
    """同机台班次窗内开正式机次的串行令牌（ropeyard-14）。"""
    return f"shift-machine:{machine_code}"
