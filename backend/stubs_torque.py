"""外置扭矩仪空桩：未接通不得回填机次张力。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from backend.db import row_dict
from backend.rules import RuleError

STUB_NAME = "torque_meter"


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


def read_tension(conn: sqlite3.Connection) -> float:
    st = status(conn)
    if not int(st.get("connected") or 0):
        raise RuleError("扭矩仪未接通，禁止读取张力；不得用缓存顶替")
    # 接通后才允许返回示意读数；真实设备对接前仍视为演示通道
    return 128.5


def handbook() -> dict:
    return {
        "name": "扭矩仪桥",
        "rule": "未接通时任何机次张力不得引用外置读数，只许人工录入并标明来源。",
        "fail_closed": True,
    }
