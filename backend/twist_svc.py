"""捻绳机次：开跑、读数、结批。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Any

from backend import audit_svc, locks_svc, schedule_svc, yarn_svc
from backend.db import row_dict, rows_dict
from backend.rules import (
    RuleError,
    assert_lot_locked_for_run,
    assert_run_open_for_reading,
    assert_tpi_sane,
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_machines(conn: sqlite3.Connection) -> list[dict]:
    return rows_dict(conn.execute("SELECT * FROM machines ORDER BY id").fetchall())


def list_runs(conn: sqlite3.Connection, status: str | None = None) -> list[dict]:
    if status:
        return rows_dict(
            conn.execute(
                "SELECT * FROM twist_runs WHERE status=? ORDER BY id DESC",
                (status,),
            ).fetchall()
        )
    return rows_dict(conn.execute("SELECT * FROM twist_runs ORDER BY id DESC").fetchall())


def get_run(conn: sqlite3.Connection, run_id: int) -> dict | None:
    return row_dict(conn.execute("SELECT * FROM twist_runs WHERE id=?", (run_id,)).fetchone())


def list_readings(conn: sqlite3.Connection, run_id: int) -> list[dict]:
    return rows_dict(
        conn.execute(
            "SELECT * FROM twist_readings WHERE run_id=? ORDER BY seq",
            (run_id,),
        ).fetchall()
    )


def list_links(conn: sqlite3.Connection, run_id: int) -> list[dict]:
    return rows_dict(
        conn.execute(
            "SELECT l.*, s.spool_code, s.residual_m FROM twist_spool_links l "
            "JOIN yarn_spools s ON s.id=l.spool_id WHERE l.run_id=? ORDER BY l.id",
            (run_id,),
        ).fetchall()
    )


def open_run(
    conn: sqlite3.Connection,
    run_code: str,
    machine_id: int,
    lot_id: int,
    target_tpi: float,
    spool_ids: list[int],
    actor: str,
    note: str = "",
) -> dict:
    lot = yarn_svc.get_lot(conn, lot_id)
    assert_lot_locked_for_run(lot)
    machine = row_dict(conn.execute("SELECT * FROM machines WHERE id=?", (machine_id,)).fetchone())
    if not machine:
        raise RuleError("设备不存在")
    if target_tpi <= 0:
        raise RuleError("目标捻度无效")
    if not spool_ids:
        raise RuleError("至少绑定一只纱锭")
    for sid in spool_ids:
        sp = row_dict(conn.execute("SELECT * FROM yarn_spools WHERE id=?", (sid,)).fetchone())
        if not sp or int(sp["lot_id"]) != int(lot_id):
            raise RuleError(f"纱锭 {sid} 不属于本批")
        if float(sp["residual_m"]) <= 0:
            raise RuleError(f"纱锭 {sid} 已用尽")
    # ropeyard-14 甲路：同机台班次时间重叠禁再开正式机次。
    # 班次重叠校验与正式机次落表处于同一数据库事务，
    # 由 per-machine 令牌串行化并发请求；任何失败整体回滚，正式机次区零新增。
    machine_code = str(machine["machine_code"])
    token = locks_svc.shift_machine_lock_key(machine_code)
    acquired = False
    try:
        locks_svc.acquire_exclusive(conn, token, actor, "班次窗内开正式机次")
        acquired = True
        guard = schedule_svc.machine_shift_guard(conn, machine_code, _now())
        if guard["overlap"]:
            # 重叠班次窗：首笔正式机次可落，已有时同事务硬拒第二笔，正式区零新增
            span_start = min(w["starts_at"] for w in guard["windows"])
            span_end = max(w["ends_at"] for w in guard["windows"])
            existing = conn.execute(
                "SELECT id FROM twist_runs WHERE machine_id=? "
                "AND created_at>=? AND created_at<? LIMIT 1",
                (machine_id, span_start, span_end),
            ).fetchone()
            if existing:
                raise RuleError(
                    "机台班次时间重叠，禁止再开正式机次: " + "/".join(guard["shift_codes"])
                )
        try:
            cur = conn.execute(
                "INSERT INTO twist_runs(run_code,machine_id,lot_id,target_tpi,status,closed,closed_at,operator,note,created_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    run_code.strip(),
                    machine_id,
                    lot_id,
                    float(target_tpi),
                    "运转中",
                    0,
                    "",
                    actor,
                    note or "",
                    _now(),
                ),
            )
        except sqlite3.IntegrityError as e:
            raise RuleError("机次号已存在") from e
        run_id = cur.lastrowid
        for sid in spool_ids:
            conn.execute(
                "INSERT INTO twist_spool_links(run_id,spool_id,meters_fed) VALUES(?,?,0)",
                (run_id, sid),
            )
        conn.execute("UPDATE machines SET status=? WHERE id=?", ("运转", machine_id))
        audit_svc.write(conn, actor, "open_run", run_code, f"machine={machine_id} lot={lot_id}")
    except sqlite3.OperationalError as e:
        if conn.in_transaction:
            conn.rollback()
        # 并发争用下的库级锁：归一为业务拒绝，不得向客户端漏 500
        raise RuleError(f"机台繁忙，请重试: {e}") from e
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        if acquired:
            locks_svc.release(conn, token, actor)
    # 直接用本事务写入的字段构造返回，避免并发下回查连接拿到 None
    return {
        "id": run_id,
        "run_code": run_code.strip(),
        "machine_id": machine_id,
        "lot_id": lot_id,
        "target_tpi": float(target_tpi),
        "status": "运转中",
        "closed": 0,
        "closed_at": "",
        "operator": actor,
        "note": note or "",
        "created_at": _now(),
    }


def add_reading(
    conn: sqlite3.Connection,
    run_id: int,
    tpi_value: float,
    tension_n: float,
    actor: str,
    source: str = "人工",
) -> dict:
    run = get_run(conn, run_id)
    assert_run_open_for_reading(run)
    assert_tpi_sane(float(run["target_tpi"]), float(tpi_value))  # type: ignore[index]
    if tension_n < 0:
        raise RuleError("张力无效")
    seq_row = conn.execute(
        "SELECT COALESCE(MAX(seq),0) AS m FROM twist_readings WHERE run_id=?",
        (run_id,),
    ).fetchone()
    seq = int(seq_row["m"]) + 1
    conn.execute(
        "INSERT INTO twist_readings(run_id,seq,tpi_value,tension_n,captured_at,source) VALUES(?,?,?,?,?,?)",
        (run_id, seq, float(tpi_value), float(tension_n), _now(), source),
    )
    rid = conn.execute("SELECT last_insert_rowid() AS i").fetchone()["i"]
    audit_svc.write(conn, actor, "add_reading", f"run:{run_id}", f"seq={seq} tpi={tpi_value}")
    return row_dict(conn.execute("SELECT * FROM twist_readings WHERE id=?", (rid,)).fetchone())  # type: ignore[return-value]


def feed_meters(conn: sqlite3.Connection, run_id: int, spool_id: int, meters: float, actor: str) -> dict:
    run = get_run(conn, run_id)
    assert_run_open_for_reading(run)
    if meters <= 0:
        raise RuleError("喂入米数无效")
    link = row_dict(
        conn.execute(
            "SELECT * FROM twist_spool_links WHERE run_id=? AND spool_id=?",
            (run_id, spool_id),
        ).fetchone()
    )
    if not link:
        raise RuleError("纱锭未绑定本机次")
    yarn_svc.consume_spool_meters(conn, spool_id, meters)
    conn.execute(
        "UPDATE twist_spool_links SET meters_fed=meters_fed+? WHERE id=?",
        (float(meters), link["id"]),
    )
    audit_svc.write(conn, actor, "feed_meters", f"run:{run_id}", f"spool={spool_id} m={meters}")
    return row_dict(
        conn.execute("SELECT * FROM twist_spool_links WHERE id=?", (link["id"],)).fetchone()
    )  # type: ignore[return-value]


def close_run(conn: sqlite3.Connection, run_id: int, actor: str) -> dict:
    run = get_run(conn, run_id)
    if not run:
        raise RuleError("机次不存在")
    if int(run["closed"]):
        return run
    readings = list_readings(conn, run_id)
    if len(readings) < 2:
        raise RuleError("至少两笔捻度读数方可结批")
    key = locks_svc.run_lock_key(run_id)
    locks_svc.acquire(conn, key, actor, "机次结批")
    try:
        conn.execute(
            "UPDATE twist_runs SET closed=1, status=?, closed_at=?, operator=? WHERE id=?",
            ("已结批", _now(), actor, run_id),
        )
        conn.execute(
            "UPDATE machines SET status=? WHERE id=?",
            ("空闲", run["machine_id"]),
        )
        audit_svc.write(conn, actor, "close_run", run["run_code"], f"readings={len(readings)}")
    finally:
        locks_svc.release(conn, key, actor)
    return get_run(conn, run_id)  # type: ignore[return-value]


def run_detail(conn: sqlite3.Connection, run_id: int) -> dict[str, Any]:
    run = get_run(conn, run_id)
    if not run:
        raise RuleError("机次不存在")
    return {
        "run": run,
        "readings": list_readings(conn, run_id),
        "links": list_links(conn, run_id),
        "avg_tpi": _avg_tpi(list_readings(conn, run_id)),
    }


def _avg_tpi(readings: list[dict]) -> float | None:
    if not readings:
        return None
    return round(sum(float(r["tpi_value"]) for r in readings) / len(readings), 3)


def board(conn: sqlite3.Connection) -> dict[str, Any]:
    runs = list_runs(conn)
    open_n = sum(1 for r in runs if not int(r["closed"]))
    closed_n = sum(1 for r in runs if int(r["closed"]))
    machines = list_machines(conn)
    at = _now()
    shift_guards = [
        schedule_svc.machine_shift_guard(conn, str(m["machine_code"]), at) for m in machines
    ]
    blocked_codes = {g["machine_code"] for g in shift_guards if g["blocked"]}
    for m in machines:
        m["shift_blocked"] = m["machine_code"] in blocked_codes
    return {
        "machines": machines,
        "shift_guards": shift_guards,
        "open_runs": open_n,
        "closed_runs": closed_n,
        "recent": runs[:12],
    }
