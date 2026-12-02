"""裁切发运：正式扣减 vs 影子升正。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend import audit_svc, bay_svc, locks_svc, proof_svc, reel_svc
from backend.db import row_dict, rows_dict
from backend.rules import RuleError, assert_cut_within_residual, assert_proof_grade_ok


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_orders(conn: sqlite3.Connection, include_shadow: bool = True) -> list[dict]:
    if include_shadow:
        return rows_dict(conn.execute("SELECT * FROM cut_orders ORDER BY id DESC").fetchall())
    return rows_dict(
        conn.execute("SELECT * FROM cut_orders WHERE is_shadow=0 ORDER BY id DESC").fetchall()
    )


def get_order(conn: sqlite3.Connection, order_id: int) -> dict | None:
    return row_dict(conn.execute("SELECT * FROM cut_orders WHERE id=?", (order_id,)).fetchone())


def _formal_proof_for_reel(conn: sqlite3.Connection, reel_id: int) -> dict | None:
    return row_dict(
        conn.execute(
            "SELECT * FROM proof_tests WHERE reel_id=? AND is_shadow=0",
            (reel_id,),
        ).fetchone()
    )


def create_formal(
    conn: sqlite3.Connection,
    order_code: str,
    reel_id: int,
    cut_m: float,
    dest: str,
    actor: str,
    note: str = "",
) -> dict:
    """路径甲：校验正式合格检定后同事务扣余长并写发运单。"""
    reel = reel_svc.get_reel(conn, reel_id)
    assert_cut_within_residual(reel, cut_m)
    proof = _formal_proof_for_reel(conn, reel_id)
    if not proof:
        raise RuleError("无正式破断检定，禁止裁切发运")
    assert_proof_grade_ok(proof["grade"])
    key = locks_svc.reel_lock_key(reel_id)
    locks_svc.acquire(conn, key, actor, "正式裁切发运")
    try:
        left = float(reel["residual_m"]) - float(cut_m)  # type: ignore[index]
        conn.execute("UPDATE reels SET residual_m=? WHERE id=?", (left, reel_id))
        if left <= 0.01:
            conn.execute("UPDATE reels SET status=? WHERE id=?", ("已发运清空", reel_id))
            bay = reel.get("rack_bay") if reel else ""  # type: ignore[union-attr]
            if bay:
                bay_svc.release_one(conn, bay)
                conn.execute("UPDATE reels SET rack_bay='' WHERE id=?", (reel_id,))
        else:
            conn.execute("UPDATE reels SET status=? WHERE id=?", ("部分发运", reel_id))
        conn.execute(
            "INSERT INTO cut_orders(order_code,reel_id,cut_m,dest,status,is_shadow,created_at,operator,note) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                order_code.strip(),
                reel_id,
                float(cut_m),
                dest.strip(),
                "正式",
                0,
                _now(),
                actor,
                note or "",
            ),
        )
        oid = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        audit_svc.write(
            conn,
            actor,
            "cut_formal",
            order_code,
            f"reel={reel_id} cut={cut_m} left={left}",
        )
    finally:
        locks_svc.release(conn, key, actor)
    return get_order(conn, oid)  # type: ignore[return-value]


def create_shadow(
    conn: sqlite3.Connection,
    order_code: str,
    reel_id: int,
    cut_m: float,
    dest: str,
    actor: str,
    note: str = "",
) -> dict:
    """路径乙：只写影子裁切单，不扣余长；升正时再扣。"""
    reel = reel_svc.get_reel(conn, reel_id)
    assert_cut_within_residual(reel, cut_m)
    try:
        conn.execute(
            "INSERT INTO cut_orders(order_code,reel_id,cut_m,dest,status,is_shadow,created_at,operator,note) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                order_code.strip(),
                reel_id,
                float(cut_m),
                dest.strip(),
                "影子",
                1,
                _now(),
                actor,
                note or "",
            ),
        )
    except sqlite3.IntegrityError as e:
        raise RuleError("发运单号已存在") from e
    oid = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
    audit_svc.write(conn, actor, "cut_shadow", order_code, f"reel={reel_id} cut={cut_m}")
    return get_order(conn, oid)  # type: ignore[return-value]


def promote_shadow(conn: sqlite3.Connection, order_id: int, actor: str) -> dict:
    order = get_order(conn, order_id)
    if not order or not int(order["is_shadow"]):
        raise RuleError("不是影子发运单")
    reel_id = int(order["reel_id"])
    reel = reel_svc.get_reel(conn, reel_id)
    assert_cut_within_residual(reel, float(order["cut_m"]))
    proof = _formal_proof_for_reel(conn, reel_id)
    if not proof:
        raise RuleError("升正前须有正式破断检定")
    assert_proof_grade_ok(proof["grade"])
    key = locks_svc.reel_lock_key(reel_id)
    locks_svc.acquire(conn, key, actor, "影子裁切升正")
    try:
        left = float(reel["residual_m"]) - float(order["cut_m"])  # type: ignore[index]
        conn.execute("UPDATE reels SET residual_m=? WHERE id=?", (left, reel_id))
        if left <= 0.01:
            conn.execute("UPDATE reels SET status=? WHERE id=?", ("已发运清空", reel_id))
            bay = reel.get("rack_bay") if reel else ""  # type: ignore[union-attr]
            if bay:
                bay_svc.release_one(conn, bay)
                conn.execute("UPDATE reels SET rack_bay='' WHERE id=?", (reel_id,))
        else:
            conn.execute("UPDATE reels SET status=? WHERE id=?", ("部分发运", reel_id))
        conn.execute(
            "UPDATE cut_orders SET is_shadow=0, status=? WHERE id=?",
            ("正式", order_id),
        )
        audit_svc.write(conn, actor, "cut_promote", order["order_code"], f"left={left}")
    finally:
        locks_svc.release(conn, key, actor)
    return get_order(conn, order_id)  # type: ignore[return-value]


def desk(conn: sqlite3.Connection) -> dict[str, Any]:
    orders = list_orders(conn)
    return {
        "formal": [o for o in orders if not int(o["is_shadow"])],
        "shadow": [o for o in orders if int(o["is_shadow"])],
        "total_cut_m": round(
            sum(float(o["cut_m"]) for o in orders if not int(o["is_shadow"])), 2
        ),
    }
