"""线密度仪空桩：未接通不得回填纤度校准。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from backend.db import row_dict
from backend.rules import RuleError

STUB_NAME = "dens_meter"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def status(conn: sqlite3.Connection) -> dict:
    row = row_dict(
        conn.execute("SELECT * FROM stub_bridge WHERE stub_name=?", (STUB_NAME,)).fetchone()
    )
    if not row:
        return {"stub_name": STUB_NAME, "connected": 0, "note": "未登记"}
    return row


def set_connected(conn: sqlite3.Connection, connected: bool, note: str = "") -> dict:
    conn.execute(
        "UPDATE stub_bridge SET connected=?, last_ping=?, note=? WHERE stub_name=?",
        (1 if connected else 0, _now(), note or "", STUB_NAME),
    )
    return status(conn)


def read_denier(conn: sqlite3.Connection) -> float:
    st = status(conn)
    if not int(st.get("connected") or 0):
        raise RuleError("线密度仪未接通，禁止自动回填纤度；不得用缓存顶替")
    return 1260.0


def handbook() -> dict:
    return {
        "name": "线密度仪桥",
        "rule": "配组锁定前若需仪器校准纤度，必须先接通；断开后只许人工改未锁定批。",
        "fail_closed": True,
    }
