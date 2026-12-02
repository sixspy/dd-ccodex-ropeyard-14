"""班次与机台排班。"""
from __future__ import annotations

import sqlite3
from typing import Any

from backend.db import row_dict, rows_dict
from backend.rules import RuleError


def list_shifts(conn: sqlite3.Connection) -> list[dict]:
    return rows_dict(conn.execute("SELECT * FROM shift_roster ORDER BY starts_at").fetchall())


def create_shift(
    conn: sqlite3.Connection,
    shift_code: str,
    crew: str,
    machine_code: str,
    starts_at: str,
    ends_at: str,
) -> dict:
    if not shift_code.strip() or not crew.strip():
        raise RuleError("班次或班组为空")
    if starts_at >= ends_at:
        raise RuleError("班次时间窗无效")
    # 同机台时间重叠检测
    overlap = conn.execute(
        "SELECT * FROM shift_roster WHERE machine_code=? AND NOT (ends_at<=? OR starts_at>=?)",
        (machine_code, starts_at, ends_at),
    ).fetchone()
    if overlap:
        raise RuleError("机台班次时间重叠")
    try:
        conn.execute(
            "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) VALUES(?,?,?,?,?)",
            (shift_code.strip(), crew.strip(), machine_code.strip(), starts_at, ends_at),
        )
    except sqlite3.IntegrityError as e:
        raise RuleError("班次号已存在") from e
    return row_dict(
        conn.execute("SELECT * FROM shift_roster WHERE shift_code=?", (shift_code,)).fetchone()
    )  # type: ignore[return-value]


def board(conn: sqlite3.Connection) -> dict[str, Any]:
    shifts = list_shifts(conn)
    by_machine: dict[str, list] = {}
    for s in shifts:
        by_machine.setdefault(s["machine_code"], []).append(s)
    return {"shifts": shifts, "by_machine": by_machine}
