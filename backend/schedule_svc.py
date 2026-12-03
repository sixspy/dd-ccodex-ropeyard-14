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


def active_shifts_for_machine(
    conn: sqlite3.Connection, machine_code: str, at: str
) -> list[dict]:
    """机台在 at 时刻仍覆盖中的班次窗（半开区间：起<=at<止）。"""
    rows = conn.execute(
        "SELECT * FROM shift_roster WHERE machine_code=? AND starts_at<=? AND ends_at>? "
        "ORDER BY starts_at",
        (machine_code, at, at),
    ).fetchall()
    return rows_dict(rows)


def machine_shift_guard(conn: sqlite3.Connection, machine_code: str, at: str) -> dict[str, Any]:
    """单台班次闸：活跃窗数 >=2 即重叠阻塞，禁止再开正式机次（甲路）。"""
    active = active_shifts_for_machine(conn, machine_code, at)
    return {
        "machine_code": machine_code,
        "at": at,
        "active_shift_count": len(active),
        "shift_codes": [s["shift_code"] for s in active],
        "windows": [
            {"shift_code": s["shift_code"], "starts_at": s["starts_at"], "ends_at": s["ends_at"]}
            for s in active
        ],
        "overlap": len(active) >= 2,
        "blocked": len(active) >= 2,
    }


def _overlap_machines(shifts: list[dict]) -> dict[str, list[dict]]:
    """按机台归组，返回当前数据中存在时间窗重叠的机台及其班次。"""
    grouped: dict[str, list[dict]] = {}
    for s in shifts:
        grouped.setdefault(s["machine_code"], []).append(s)
    flagged: dict[str, list[dict]] = {}
    for machine_code, rows in grouped.items():
        rows = sorted(rows, key=lambda x: x["starts_at"])
        for i, cur in enumerate(rows):
            for prev in rows[:i]:
                if not (cur["ends_at"] <= prev["starts_at"] or cur["starts_at"] >= prev["ends_at"]):
                    flagged.setdefault(machine_code, rows)
                    break
    return flagged


def board(conn: sqlite3.Connection) -> dict[str, Any]:
    shifts = list_shifts(conn)
    by_machine: dict[str, list] = {}
    overlap_map = _overlap_machines(shifts)
    for s in shifts:
        s["overlap"] = s["machine_code"] in overlap_map
        by_machine.setdefault(s["machine_code"], []).append(s)
    overlaps = [
        {
            "machine_code": machine_code,
            "overlap": True,
            "shift_codes": [s["shift_code"] for s in rows],
            "windows": [
                {"shift_code": s["shift_code"], "starts_at": s["starts_at"], "ends_at": s["ends_at"]}
                for s in rows
            ],
        }
        for machine_code, rows in sorted(overlap_map.items())
    ]
    return {"shifts": shifts, "by_machine": by_machine, "overlaps": overlaps}
