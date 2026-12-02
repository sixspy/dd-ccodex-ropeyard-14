"""线架货位。"""
from __future__ import annotations

import sqlite3

from backend.db import row_dict, rows_dict
from backend.rules import RuleError, bay_has_room


def list_bays(conn: sqlite3.Connection) -> list[dict]:
    return rows_dict(conn.execute("SELECT * FROM rack_bays ORDER BY bay_code").fetchall())


def get_bay_by_code(conn: sqlite3.Connection, bay_code: str) -> dict | None:
    return row_dict(
        conn.execute("SELECT * FROM rack_bays WHERE bay_code=?", (bay_code,)).fetchone()
    )


def occupy_one(conn: sqlite3.Connection, bay_code: str) -> dict:
    bay = get_bay_by_code(conn, bay_code)
    bay_has_room(bay)
    conn.execute(
        "UPDATE rack_bays SET occupied=occupied+1 WHERE bay_code=?",
        (bay_code,),
    )
    return get_bay_by_code(conn, bay_code)  # type: ignore[return-value]


def release_one(conn: sqlite3.Connection, bay_code: str) -> dict | None:
    bay = get_bay_by_code(conn, bay_code)
    if not bay:
        return None
    occ = max(0, int(bay["occupied"]) - 1)
    conn.execute("UPDATE rack_bays SET occupied=? WHERE bay_code=?", (occ, bay_code))
    return get_bay_by_code(conn, bay_code)


def create_bay(
    conn: sqlite3.Connection,
    bay_code: str,
    zone: str,
    capacity: int,
    note: str = "",
) -> dict:
    if capacity <= 0:
        raise RuleError("容量无效")
    try:
        conn.execute(
            "INSERT INTO rack_bays(bay_code,zone,capacity,occupied,note) VALUES(?,?,?,?,?)",
            (bay_code.strip(), zone.strip(), int(capacity), 0, note or ""),
        )
    except sqlite3.IntegrityError as e:
        raise RuleError("货位号已存在") from e
    return get_bay_by_code(conn, bay_code)  # type: ignore[return-value]


def zone_summary(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT zone, COUNT(*) AS bays, SUM(capacity) AS cap, SUM(occupied) AS occ "
        "FROM rack_bays GROUP BY zone ORDER BY zone"
    ).fetchall()
    return rows_dict(rows)
