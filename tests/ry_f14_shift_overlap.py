"""ropeyard-14 夹具甲：班次重叠却开第二正式机次。

复现链路：shift_roster 已存在同机台重叠班次窗（模拟既有脏数据/调度状态），
捻绳机次写口仍把第二笔正式机次落进 twist_runs。
甲路口径：班次重叠校验与正式机次落表同一数据库事务，
败笔请求在 twist_runs 正式机次区保持零新增行。
"""
from __future__ import annotations

import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# 隔离库，绝不污染母仓 data/ropeyard.db
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["ROPEYARD_DB"] = _tmp.name

from app import app  # noqa: E402
from backend import schedule_svc, twist_svc  # noqa: E402
from backend.db import bootstrap, connect  # noqa: E402
from backend.rules import RuleError  # noqa: E402

MACHINE_ID = 4  # TW-04
MACHINE_CODE = "TW-04"
LOT_ID = 4  # LOT-HMPE-2404 已锁定
SPOOL_ID = 7  # SP-HM-01 有余长


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _insert_overlapping_shifts(conn, base: datetime) -> None:
    """直接落两笔同机台重叠班次窗（create_shift 自身会拒重叠，故模拟既有排班态）。"""
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-F14-A", "甲班", MACHINE_CODE, _iso(base - timedelta(hours=1)), _iso(base + timedelta(hours=2))),
    )
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-F14-B", "乙班", MACHINE_CODE, _iso(base - timedelta(minutes=30)), _iso(base + timedelta(hours=1))),
    )
    conn.commit()


@pytest.fixture()
def isolated():
    path = Path(tempfile.NamedTemporaryFile(suffix=".db", delete=False).name)
    conn = bootstrap(path)
    base = datetime.now(timezone.utc)
    _insert_overlapping_shifts(conn, base)
    yield {"conn": conn, "path": path, "base": base}
    conn.close()
    path.unlink(missing_ok=True)


@pytest.fixture()
def client():
    # 让 HTTP 层也指向本模块隔离库并重新引导
    app._conn = None  # type: ignore[attr-defined]
    bootstrap()
    with TestClient(app) as c:
        yield c


def _headers(client: TestClient) -> dict:
    r = client.post("/api/login", json={"username": "foreman", "password": "rope-demo"})
    assert r.status_code == 200, r.text
    return {"X-Token": r.json()["token"]}


def _formal_count(conn, machine_id: int, span_start: str, span_end: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM twist_runs "
        "WHERE machine_id=? AND created_at>=? AND created_at<?",
        (machine_id, span_start, span_end),
    ).fetchone()
    return int(row["c"])


def test_fixture_state_has_overlapping_shift_windows(isolated):
    """夹具自检：同机台确有两笔在当前时刻重叠的活跃班次窗。"""
    conn = isolated["conn"]
    now = _iso(isolated["base"])
    active = schedule_svc.active_shifts_for_machine(conn, MACHINE_CODE, now)
    assert len(active) == 2
    codes = {s["shift_code"] for s in active}
    assert codes == {"S-F14-A", "S-F14-B"}
    # 两窗确实时间相交（互不包含边界）
    a, b = active[0], active[1]
    assert not (a["ends_at"] <= b["starts_at"] or a["starts_at"] >= b["ends_at"])
    # 干净机台 TW-02 在此时刻无活跃窗
    assert schedule_svc.active_shifts_for_machine(conn, "TW-02", now) == []
    # 闸口对象字段完整且置阻塞
    guard = schedule_svc.machine_shift_guard(conn, MACHINE_CODE, now)
    assert guard["overlap"] is True
    assert guard["blocked"] is True
    assert guard["active_shift_count"] == 2
    assert set(guard["shift_codes"]) == codes
    assert len(guard["windows"]) == 2
    assert guard["machine_code"] == MACHINE_CODE
    # 窗口起止透传
    for w in guard["windows"]:
        assert w["shift_code"] in codes
        assert "starts_at" in w and "ends_at" in w
    # 非重叠机台闸口不阻塞
    clean_guard = schedule_svc.machine_shift_guard(conn, "TW-02", now)
    assert clean_guard["overlap"] is False
    assert clean_guard["blocked"] is False
    assert clean_guard["active_shift_count"] == 0


def test_first_formal_run_lands_second_is_rejected(isolated):
    """事故复现：重叠窗内第一笔可落，第二笔正式机次必须被同一事务硬拒。"""
    conn = isolated["conn"]
    span_start = _iso(isolated["base"] - timedelta(hours=1))
    span_end = _iso(isolated["base"] + timedelta(hours=2))

    before = _formal_count(conn, MACHINE_ID, span_start, span_end)
    assert before == 0

    first = twist_svc.open_run(
        conn, "RUN-F14-A", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman", "重叠窗首笔"
    )
    conn.commit()
    assert first["run_code"] == "RUN-F14-A"
    assert int(first["closed"]) == 0
    after_first = _formal_count(conn, MACHINE_ID, span_start, span_end)
    assert after_first == 1

    # 第二笔：必须抛 RuleError，且正式机次区零新增
    with pytest.raises(RuleError) as ei:
        twist_svc.open_run(
            conn, "RUN-F14-B", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman", "重叠窗第二笔"
        )
    assert "重叠" in str(ei.value)
    conn.rollback()

    after_second = _formal_count(conn, MACHINE_ID, span_start, span_end)
    assert after_second == 1, "失败后正式机次区必须保持零新增行"
    assert conn.execute(
        "SELECT COUNT(*) AS c FROM twist_runs WHERE run_code=?", ("RUN-F14-B",)
    ).fetchone()["c"] == 0


def test_rejected_run_leaves_no_spool_links_or_machine_mutation(isolated):
    """同事务口径：拒写后不得留下 spool link、机台状态改动或脏锁。"""
    conn = isolated["conn"]
    twist_svc.open_run(conn, "RUN-F14-L1", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman")
    conn.commit()
    links_before = conn.execute("SELECT COUNT(*) AS c FROM twist_spool_links").fetchone()["c"]
    machine_before = conn.execute(
        "SELECT status FROM machines WHERE id=?", (MACHINE_ID,)
    ).fetchone()["status"]

    with pytest.raises(RuleError):
        twist_svc.open_run(
            conn, "RUN-F14-L2", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman"
        )
    conn.rollback()

    assert conn.execute("SELECT COUNT(*) AS c FROM twist_spool_links").fetchone()["c"] == links_before
    assert conn.execute(
        "SELECT status FROM machines WHERE id=?", (MACHINE_ID,)
    ).fetchone()["status"] == machine_before
    dangling = conn.execute(
        "SELECT COUNT(*) AS c FROM yard_locks WHERE lock_key=?",
        (f"shift-machine:{MACHINE_CODE}",),
    ).fetchone()["c"]
    assert dangling == 0, "令牌必须在请求结束时释放，不得留脏锁"


def test_http_second_formal_run_returns_400_and_zero_rows(client):
    """HTTP 写口：第二笔正式机次 400，库内正式机次不增。"""
    h = _headers(client)
    base = datetime.now(timezone.utc)
    # client 指向隔离库，补一对重叠窗
    conn = connect()
    _insert_overlapping_shifts(conn, base)

    r1 = client.post(
        "/api/twist/runs",
        headers=h,
        json={
            "run_code": "RUN-F14-HTTP-A",
            "machine_id": MACHINE_ID,
            "lot_id": LOT_ID,
            "target_tpi": 8.5,
            "spool_ids": [SPOOL_ID],
        },
    )
    assert r1.status_code == 200, r1.text

    r2 = client.post(
        "/api/twist/runs",
        headers=h,
        json={
            "run_code": "RUN-F14-HTTP-B",
            "machine_id": MACHINE_ID,
            "lot_id": LOT_ID,
            "target_tpi": 8.5,
            "spool_ids": [SPOOL_ID],
        },
    )
    assert r2.status_code == 400
    assert "重叠" in r2.json()["error"]

    rows = conn.execute(
        "SELECT COUNT(*) AS c FROM twist_runs WHERE run_code IN (?,?)",
        ("RUN-F14-HTTP-A", "RUN-F14-HTTP-B"),
    ).fetchone()["c"]
    assert rows == 1
    conn.close()


def test_non_overlapping_machine_still_opens_runs(isolated):
    """闸口不得误伤：无重叠班次的机台（TW-02）开跑不受影响。"""
    conn = isolated["conn"]
    base = isolated["base"]
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-F14-C", "丙班", "TW-02", _iso(base - timedelta(hours=1)), _iso(base + timedelta(hours=1))),
    )
    conn.commit()
    run = twist_svc.open_run(conn, "RUN-F14-OK", 2, 1, 12.5, [1], "foreman")
    conn.commit()
    assert run["machine_id"] == 2


def test_successful_first_run_writes_audit_and_machine_status(isolated):
    """首笔成功路径：审计留痕、机台置运转，且只写一条 open_run。"""
    conn = isolated["conn"]
    twist_svc.open_run(conn, "RUN-F14-AUD", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman")
    conn.commit()
    audits = conn.execute(
        "SELECT * FROM audit_log WHERE action='open_run' AND entity=?",
        ("RUN-F14-AUD",),
    ).fetchall()
    assert len(audits) == 1
    assert audits[0]["actor"] == "foreman"
    assert "machine=4" in audits[0]["detail"]
    assert conn.execute(
        "SELECT status FROM machines WHERE id=?", (MACHINE_ID,)
    ).fetchone()["status"] == "运转"


def test_rejected_second_run_writes_no_audit(isolated):
    """拒写路径：不得为失败的第二笔机次写审计。"""
    conn = isolated["conn"]
    twist_svc.open_run(conn, "RUN-F14-N1", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman")
    conn.commit()
    with pytest.raises(RuleError):
        twist_svc.open_run(conn, "RUN-F14-N2", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman")
    conn.rollback()
    n = conn.execute(
        "SELECT COUNT(*) AS c FROM audit_log WHERE entity=?", ("RUN-F14-N2",)
    ).fetchone()["c"]
    assert n == 0


def test_board_marks_overlap_machine(isolated):
    """排班看板把重叠机台列入 overlaps，且班次行带 overlap 红标。"""
    board = schedule_svc.board(isolated["conn"])
    codes = {o["machine_code"] for o in board["overlaps"]}
    assert MACHINE_CODE in codes
    flagged_rows = [s for s in board["shifts"] if s["machine_code"] == MACHINE_CODE]
    assert len(flagged_rows) == 2
    assert all(s["overlap"] is True for s in flagged_rows)
    clean_rows = [s for s in board["shifts"] if s["machine_code"] != MACHINE_CODE]
    assert all(s["overlap"] is False for s in clean_rows)
    # by_machine 仍按机台归组
    assert MACHINE_CODE in board["by_machine"]


def test_duplicate_run_code_still_rejected_under_overlap(isolated):
    """既有唯一约束仍生效：同机次号即便首笔也不能重复。"""
    conn = isolated["conn"]
    twist_svc.open_run(conn, "RUN-F14-DUP", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman")
    conn.commit()
    with pytest.raises(RuleError) as ei:
        twist_svc.open_run(conn, "RUN-F14-DUP", MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], "foreman")
    conn.rollback()
    # 可能撞机次号唯一约束，也可能先撞重叠闸，二者都必须是业务拒绝
    assert isinstance(ei.value, RuleError)
