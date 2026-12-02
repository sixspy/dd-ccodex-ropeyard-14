"""操作审计。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from backend.db import rows_dict


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(conn: sqlite3.Connection, actor: str, action: str, entity: str, detail: str) -> None:
    conn.execute(
        "INSERT INTO audit_log(at,actor,action,entity,detail) VALUES(?,?,?,?,?)",
        (_now(), actor, action, entity, detail),
    )


def list_recent(conn: sqlite3.Connection, limit: int = 80) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return rows_dict(rows)


def search(conn: sqlite3.Connection, entity: str = "", action: str = "", limit: int = 100) -> list[dict]:
    sql = "SELECT * FROM audit_log WHERE 1=1"
    args: list = []
    if entity:
        sql += " AND entity LIKE ?"
        args.append(f"%{entity}%")
    if action:
        sql += " AND action LIKE ?"
        args.append(f"%{action}%")
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    return rows_dict(conn.execute(sql, args).fetchall())
