"""纱锭配组：批、锭、锁定。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend import audit_svc, locks_svc
from backend.db import row_dict, rows_dict
from backend.rules import RuleError, assert_lot_unlocked_for_edit


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_lots(conn: sqlite3.Connection) -> list[dict]:
    return rows_dict(
        conn.execute("SELECT * FROM yarn_lots ORDER BY id DESC").fetchall()
    )


def get_lot(conn: sqlite3.Connection, lot_id: int) -> dict | None:
    return row_dict(conn.execute("SELECT * FROM yarn_lots WHERE id=?", (lot_id,)).fetchone())


def list_spools(conn: sqlite3.Connection, lot_id: int | None = None) -> list[dict]:
    if lot_id is None:
        return rows_dict(conn.execute("SELECT * FROM yarn_spools ORDER BY id").fetchall())
    return rows_dict(
        conn.execute("SELECT * FROM yarn_spools WHERE lot_id=? ORDER BY id", (lot_id,)).fetchall()
    )


def create_lot(
    conn: sqlite3.Connection,
    lot_code: str,
    fiber: str,
    denier: float,
    note: str,
    actor: str,
) -> dict:
    if not lot_code.strip():
        raise RuleError("批号不能为空")
    if denier <= 0:
        raise RuleError("纤度必须大于零")
    try:
        conn.execute(
            "INSERT INTO yarn_lots(lot_code,fiber,denier,locked,note,created_at) VALUES(?,?,?,?,?,?)",
            (lot_code.strip(), fiber.strip(), float(denier), 0, note or "", _now()),
        )
    except sqlite3.IntegrityError as e:
        raise RuleError("批号已存在") from e
    lot = get_lot(conn, conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"])
    audit_svc.write(conn, actor, "创建_lot", lot_code, f"fiber={fiber} denier={denier}")
    return lot  # type: ignore[return-value]


def update_lot_meta(
    conn: sqlite3.Connection,
    lot_id: int,
    fiber: str | None,
    denier: float | None,
    note: str | None,
    actor: str,
) -> dict:
    lot = get_lot(conn, lot_id)
    assert_lot_unlocked_for_edit(lot)
    fiber_v = fiber if fiber is not None else lot["fiber"]  # type: ignore[index]
    denier_v = float(denier) if denier is not None else float(lot["denier"])  # type: ignore[index]
    note_v = note if note is not None else lot["note"]  # type: ignore[index]
    if denier_v <= 0:
        raise RuleError("纤度必须大于零")
    conn.execute(
        "UPDATE yarn_lots SET fiber=?, denier=?, note=? WHERE id=?",
        (fiber_v, denier_v, note_v, lot_id),
    )
    audit_svc.write(conn, actor, "update_lot", str(lot_id), f"{fiber_v}/{denier_v}")
    return get_lot(conn, lot_id)  # type: ignore[return-value]


def lock_lot(conn: sqlite3.Connection, lot_id: int, actor: str) -> dict:
    lot = get_lot(conn, lot_id)
    if not lot:
        raise RuleError("纱锭批不存在")
    if int(lot["locked"]):
        return lot
    key = locks_svc.lot_lock_key(lot_id)
    locks_svc.acquire(conn, key, actor, "锁定配组")
    try:
        spools = list_spools(conn, lot_id)
        if len(spools) < 1:
            raise RuleError("无纱锭不可锁定")
        conn.execute("UPDATE yarn_lots SET locked=1 WHERE id=?", (lot_id,))
        audit_svc.write(conn, actor, "lock_lot", lot["lot_code"], f"spools={len(spools)}")
    finally:
        locks_svc.release(conn, key, actor)
    return get_lot(conn, lot_id)  # type: ignore[return-value]


def add_spool(
    conn: sqlite3.Connection,
    lot_id: int,
    spool_code: str,
    residual_m: float,
    rack_bay: str,
    actor: str,
) -> dict:
    lot = get_lot(conn, lot_id)
    assert_lot_unlocked_for_edit(lot)
    if residual_m <= 0:
        raise RuleError("余长必须大于零")
    try:
        conn.execute(
            "INSERT INTO yarn_spools(lot_id,spool_code,residual_m,status,rack_bay,updated_at) VALUES(?,?,?,?,?,?)",
            (lot_id, spool_code.strip(), float(residual_m), "在架", rack_bay or "", _now()),
        )
    except sqlite3.IntegrityError as e:
        raise RuleError("纱锭号已存在") from e
    sid = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
    audit_svc.write(conn, actor, "add_spool", spool_code, f"lot={lot_id}")
    return row_dict(conn.execute("SELECT * FROM yarn_spools WHERE id=?", (sid,)).fetchone())  # type: ignore[return-value]


def consume_spool_meters(conn: sqlite3.Connection, spool_id: int, meters: float) -> dict:
    row = row_dict(conn.execute("SELECT * FROM yarn_spools WHERE id=?", (spool_id,)).fetchone())
    if not row:
        raise RuleError("纱锭不存在")
    left = float(row["residual_m"]) - float(meters)
    if left < -1e-9:
        raise RuleError("纱锭余长不足")
    status = "用尽" if left <= 0.01 else "在用"
    conn.execute(
        "UPDATE yarn_spools SET residual_m=?, status=?, updated_at=? WHERE id=?",
        (max(0.0, left), status, _now(), spool_id),
    )
    return row_dict(conn.execute("SELECT * FROM yarn_spools WHERE id=?", (spool_id,)).fetchone())  # type: ignore[return-value]


def lot_summary(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    lots = list_lots(conn)
    out = []
    for lot in lots:
        spools = list_spools(conn, lot["id"])
        out.append(
            {
                **lot,
                "spool_count": len(spools),
                "total_residual_m": round(sum(float(s["residual_m"]) for s in spools), 2),
            }
        )
    return out
