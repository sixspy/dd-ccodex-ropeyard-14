"""破断拉力检定：正式检 vs 影子草案升正。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend import audit_svc, locks_svc, twist_svc
from backend.db import row_dict, rows_dict
from backend.rules import (
    RuleError,
    assert_reel_belongs_run,
    assert_run_closed_for_proof,
    grade_from_break,
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_tests(conn: sqlite3.Connection, include_shadow: bool = True) -> list[dict]:
    if include_shadow:
        return rows_dict(conn.execute("SELECT * FROM proof_tests ORDER BY id DESC").fetchall())
    return rows_dict(
        conn.execute("SELECT * FROM proof_tests WHERE is_shadow=0 ORDER BY id DESC").fetchall()
    )


def get_test(conn: sqlite3.Connection, test_id: int) -> dict | None:
    return row_dict(conn.execute("SELECT * FROM proof_tests WHERE id=?", (test_id,)).fetchone())


def _reel(conn: sqlite3.Connection, reel_id: int) -> dict | None:
    return row_dict(conn.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone())


def create_formal(
    conn: sqlite3.Connection,
    test_code: str,
    reel_id: int,
    break_kn: float,
    elongation_pct: float,
    actor: str,
) -> dict:
    """路径甲：机次已结批则同事务写正式检定；未结批整笔拒绝。"""
    reel = _reel(conn, reel_id)
    if not reel:
        raise RuleError("卷盘不存在")
    run = twist_svc.get_run(conn, int(reel["run_id"]))
    assert_run_closed_for_proof(run)
    assert_reel_belongs_run(reel, int(run["id"]))  # type: ignore[index]
    if break_kn <= 0 or elongation_pct < 0:
        raise RuleError("检定数值无效")
    existing = conn.execute(
        "SELECT id FROM proof_tests WHERE reel_id=? AND is_shadow=0",
        (reel_id,),
    ).fetchone()
    if existing:
        raise RuleError("该卷盘已有正式检定")
    grade = grade_from_break(float(break_kn), float(elongation_pct))
    key = locks_svc.run_lock_key(int(run["id"]))  # type: ignore[index]
    locks_svc.acquire(conn, key, actor, "正式破断检定")
    try:
        conn.execute(
            "INSERT INTO proof_tests(test_code,reel_id,run_id,break_kn,elongation_pct,grade,status,is_shadow,created_at,operator) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                test_code.strip(),
                reel_id,
                int(run["id"]),  # type: ignore[index]
                float(break_kn),
                float(elongation_pct),
                grade,
                "正式",
                0,
                _now(),
                actor,
            ),
        )
        status = "已检合格" if grade != "不合格" else "已检不合格"
        conn.execute("UPDATE reels SET status=? WHERE id=?", (status, reel_id))
        tid = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
        audit_svc.write(
            conn,
            actor,
            "proof_formal",
            test_code,
            f"reel={reel_id} grade={grade} kn={break_kn}",
        )
    finally:
        locks_svc.release(conn, key, actor)
    return get_test(conn, tid)  # type: ignore[return-value]


def create_shadow(
    conn: sqlite3.Connection,
    test_code: str,
    reel_id: int,
    break_kn: float,
    elongation_pct: float,
    actor: str,
) -> dict:
    """路径乙：允许在未结批时落影子草案；升正时再校验结批。"""
    reel = _reel(conn, reel_id)
    if not reel:
        raise RuleError("卷盘不存在")
    if break_kn <= 0 or elongation_pct < 0:
        raise RuleError("检定数值无效")
    grade = grade_from_break(float(break_kn), float(elongation_pct))
    try:
        conn.execute(
            "INSERT INTO proof_tests(test_code,reel_id,run_id,break_kn,elongation_pct,grade,status,is_shadow,created_at,operator) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                test_code.strip(),
                reel_id,
                int(reel["run_id"]),
                float(break_kn),
                float(elongation_pct),
                grade,
                "影子",
                1,
                _now(),
                actor,
            ),
        )
    except sqlite3.IntegrityError as e:
        raise RuleError("检定号已存在") from e
    tid = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
    audit_svc.write(conn, actor, "proof_shadow", test_code, f"reel={reel_id}")
    return get_test(conn, tid)  # type: ignore[return-value]


def promote_shadow(conn: sqlite3.Connection, test_id: int, actor: str) -> dict:
    """影子升正：校验机次已结批后原子改为正式并更新卷盘状态。"""
    test = get_test(conn, test_id)
    if not test or not int(test["is_shadow"]):
        raise RuleError("不是影子检定")
    run = twist_svc.get_run(conn, int(test["run_id"]))
    assert_run_closed_for_proof(run)
    formal = conn.execute(
        "SELECT id FROM proof_tests WHERE reel_id=? AND is_shadow=0",
        (test["reel_id"],),
    ).fetchone()
    if formal:
        raise RuleError("卷盘已有正式检定，影子不得升正")
    key = locks_svc.run_lock_key(int(test["run_id"]))
    locks_svc.acquire(conn, key, actor, "影子检定升正")
    try:
        conn.execute(
            "UPDATE proof_tests SET is_shadow=0, status=? WHERE id=?",
            ("正式", test_id),
        )
        status = "已检合格" if test["grade"] != "不合格" else "已检不合格"
        conn.execute("UPDATE reels SET status=? WHERE id=?", (status, test["reel_id"]))
        audit_svc.write(conn, actor, "proof_promote", test["test_code"], f"grade={test['grade']}")
    finally:
        locks_svc.release(conn, key, actor)
    return get_test(conn, test_id)  # type: ignore[return-value]


def desk(conn: sqlite3.Connection) -> dict[str, Any]:
    tests = list_tests(conn)
    return {
        "formal": [t for t in tests if not int(t["is_shadow"])],
        "shadow": [t for t in tests if int(t["is_shadow"])],
        "fail_count": sum(1 for t in tests if t["grade"] == "不合格" and not int(t["is_shadow"])),
    }
