"""卷盘计量与线架入位。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend import audit_svc, bay_svc, twist_svc
from backend.db import row_dict, rows_dict
from backend.rules import RuleError, assert_run_closed_for_proof, bay_has_room


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_reels(conn: sqlite3.Connection, run_id: int | None = None) -> list[dict]:
    if run_id is None:
        return rows_dict(conn.execute("SELECT * FROM reels ORDER BY id DESC").fetchall())
    return rows_dict(
        conn.execute("SELECT * FROM reels WHERE run_id=? ORDER BY id", (run_id,)).fetchall()
    )


def get_reel(conn: sqlite3.Connection, reel_id: int) -> dict | None:
    return row_dict(conn.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone())


def create_reel(
    conn: sqlite3.Connection,
    reel_code: str,
    run_id: int,
    length_m: float,
    diameter_mm: float,
    actor: str,
    require_closed: bool = True,
) -> dict:
    run = twist_svc.get_run(conn, run_id)
    if not run:
        raise RuleError("机次不存在")
    if require_closed:
        assert_run_closed_for_proof(run)
    if length_m <= 0 or diameter_mm <= 0:
        raise RuleError("卷盘尺寸无效")
    try:
        conn.execute(
            "INSERT INTO reels(reel_code,run_id,length_m,residual_m,diameter_mm,status,rack_bay,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                reel_code.strip(),
                run_id,
                float(length_m),
                float(length_m),
                float(diameter_mm),
                "待检",
                "",
                _now(),
            ),
        )
    except sqlite3.IntegrityError as e:
        raise RuleError("卷盘号已存在") from e
    rid = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
    audit_svc.write(conn, actor, "create_reel", reel_code, f"run={run_id} len={length_m}")
    return get_reel(conn, rid)  # type: ignore[return-value]


def assign_bay(conn: sqlite3.Connection, reel_id: int, bay_code: str, actor: str) -> dict:
    reel = get_reel(conn, reel_id)
    if not reel:
        raise RuleError("卷盘不存在")
    bay = bay_svc.get_bay_by_code(conn, bay_code)
    bay_has_room(bay)
    old = reel.get("rack_bay") or ""
    if old and old != bay_code:
        bay_svc.release_one(conn, old)
    if old != bay_code:
        bay_svc.occupy_one(conn, bay_code)
    conn.execute("UPDATE reels SET rack_bay=? WHERE id=?", (bay_code, reel_id))
    audit_svc.write(conn, actor, "assign_bay", reel["reel_code"], f"bay={bay_code}")
    return get_reel(conn, reel_id)  # type: ignore[return-value]


def adjust_residual(conn: sqlite3.Connection, reel_id: int, residual_m: float) -> dict:
    if residual_m < 0:
        raise RuleError("余长不能为负")
    conn.execute("UPDATE reels SET residual_m=? WHERE id=?", (float(residual_m), reel_id))
    return get_reel(conn, reel_id)  # type: ignore[return-value]


def inventory(conn: sqlite3.Connection) -> dict[str, Any]:
    reels = list_reels(conn)
    return {
        "count": len(reels),
        "total_residual_m": round(sum(float(r["residual_m"]) for r in reels), 2),
        "by_status": _group_status(reels),
        "items": reels,
    }


def _group_status(reels: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for r in reels:
        out[r["status"]] = out.get(r["status"], 0) + 1
    return out
