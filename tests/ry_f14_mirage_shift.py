"""ropeyard-14 夹具乙（假绿侧）：手册排班区把重叠映成可开跑假绿。

盯点：班次排班服务必须把同机台重叠窗暴露为红色闸口（overlap 标记），
捻绳机次页必须把班次窗与机次号同屏，并把重叠机台标记为禁止开跑。
甲路锁死：系统内不得存在任何影子机次匣（twist_runs 无 is_shadow、无升正口）。
"""
from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["ROPEYARD_DB"] = _tmp.name

from app import app  # noqa: E402
from backend import schedule_svc, twist_svc  # noqa: E402
from backend.db import bootstrap  # noqa: E402

MACHINE_CODE = "TW-04"
MACHINE_ID = 4


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture()
def isolated():
    path = Path(tempfile.NamedTemporaryFile(suffix=".db", delete=False).name)
    conn = bootstrap(path)
    base = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-MG-A", "甲班", MACHINE_CODE, _iso(base - timedelta(hours=1)), _iso(base + timedelta(hours=2))),
    )
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-MG-B", "乙班", MACHINE_CODE, _iso(base - timedelta(minutes=20)), _iso(base + timedelta(hours=1))),
    )
    # 干净机台 TW-02 只有一笔班次，作对照
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-MG-C", "丙班", "TW-02", _iso(base - timedelta(hours=1)), _iso(base + timedelta(hours=1))),
    )
    conn.commit()
    yield {"conn": conn, "path": path, "base": base}
    conn.close()
    path.unlink(missing_ok=True)


@pytest.fixture()
def client():
    app._conn = None  # type: ignore[attr-defined]
    bootstrap()
    with TestClient(app) as c:
        yield c


def _headers(client: TestClient) -> dict:
    r = client.post("/api/login", json={"username": "foreman", "password": "rope-demo"})
    assert r.status_code == 200
    return {"X-Token": r.json()["token"]}


def test_schedule_board_flags_overlap_not_green(isolated):
    """排班看板：重叠机台必须显式 overlap 红色标记，干净机台不得误标。"""
    board = schedule_svc.board(isolated["conn"])
    by_machine = board["by_machine"]
    flagged = {m["machine_code"]: m for m in board["overlaps"]}
    assert MACHINE_CODE in flagged
    item = flagged[MACHINE_CODE]
    assert item["overlap"] is True
    assert len(item["shift_codes"]) == 2
    assert "TW-02" not in flagged

    # 每条班次行自身也要带 overlap 标记，页面不能再把它渲染成普通绿窗
    rows = [s for s in board["shifts"] if s["machine_code"] == MACHINE_CODE]
    assert rows and all(s["overlap"] is True for s in rows)
    clean = [s for s in board["shifts"] if s["machine_code"] == "TW-02"]
    assert clean and all(s["overlap"] is False for s in clean)


def test_twist_board_carries_shift_windows_same_screen(isolated):
    """捻绳机次看板：班次窗与机次号同屏，并给出阻塞标记。"""
    data = twist_svc.board(isolated["conn"])
    guards = {g["machine_code"]: g for g in data["shift_guards"]}
    assert MACHINE_CODE in guards
    g = guards[MACHINE_CODE]
    assert g["active_shift_count"] == 2
    assert g["blocked"] is True
    assert g["overlap"] is True
    assert len(g["shift_codes"]) == 2
    assert len(g["windows"]) == 2
    # 同屏必须能拿到机台清单（机次号所在看板的机台行）
    assert data["machines"], "机台行必须与班次窗同屏返回"
    machine_codes = {m["machine_code"] for m in data["machines"]}
    assert MACHINE_CODE in machine_codes
    # 机台行也带 blocked，前端可在开机次表单同屏置红
    machines = {m["machine_code"]: m for m in data["machines"]}
    assert machines[MACHINE_CODE]["shift_blocked"] is True
    assert machines["TW-02"]["shift_blocked"] is False
    # 干净机台的 guard 不阻塞
    assert guards["TW-02"]["blocked"] is False
    assert guards["TW-02"]["active_shift_count"] == 1
    # recent 机次列表仍在，保证机次号与班次窗同一 payload
    assert "recent" in data
    assert "open_runs" in data and "closed_runs" in data


def test_schedule_http_surfaces_overlap(client):
    """HTTP /api/schedule 必须把重叠状态带出去，供手册页去假绿。"""
    h = _headers(client)
    base = datetime.now(timezone.utc)
    conn = bootstrap()
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-MG-HTTP-A", "甲班", MACHINE_CODE, _iso(base - timedelta(hours=1)), _iso(base + timedelta(hours=2))),
    )
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-MG-HTTP-B", "乙班", MACHINE_CODE, _iso(base - timedelta(minutes=10)), _iso(base + timedelta(hours=1))),
    )
    conn.commit()

    r = client.get("/api/schedule", headers=h)
    assert r.status_code == 200
    payload = r.json()["data"]
    assert "overlaps" in payload
    hit = [o for o in payload["overlaps"] if o["machine_code"] == MACHINE_CODE]
    assert len(hit) == 1 and hit[0]["overlap"] is True


def test_twist_board_http_blocks_overlap_machine(client):
    h = _headers(client)
    base = datetime.now(timezone.utc)
    conn = bootstrap()
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-MG-T-A", "甲班", MACHINE_CODE, _iso(base - timedelta(hours=1)), _iso(base + timedelta(hours=2))),
    )
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        ("S-MG-T-B", "乙班", MACHINE_CODE, _iso(base - timedelta(minutes=10)), _iso(base + timedelta(hours=1))),
    )
    conn.commit()

    r = client.get("/api/twist/board", headers=h)
    assert r.status_code == 200
    data = r.json()["data"]
    assert isinstance(data["shift_guards"], list) and data["shift_guards"]
    hit = [g for g in data["shift_guards"] if g["machine_code"] == MACHINE_CODE][0]
    assert hit["blocked"] is True
    assert hit["active_shift_count"] >= 2
    machine_row = [m for m in data["machines"] if m["machine_code"] == MACHINE_CODE][0]
    assert machine_row["shift_blocked"] is True


def test_no_shadow_run_machinery_exists():
    """甲路锁死：twist_runs 不得有影子列，twist_svc 不得暴露影子机次/升正 API。"""
    from backend.db import SCHEMA

    twist_ddl = SCHEMA.split("CREATE TABLE IF NOT EXISTS twist_runs")[1].split("CREATE TABLE")[0]
    assert "is_shadow" not in twist_ddl
    assert "run_code" in twist_ddl and "machine_id" in twist_ddl
    forbidden = [name for name in dir(twist_svc) if "shadow" in name.lower() or "promote" in name.lower()]
    assert forbidden == []
    # 写口签名不接受任何 mode/shadow 入参
    import inspect

    sig = inspect.signature(twist_svc.open_run)
    assert "mode" not in sig.parameters
    assert "is_shadow" not in sig.parameters
    # 对照：proof/cutship 的乙路影子机制存在，但机次侧不得借用
    assert hasattr(__import__("backend.proof_svc", fromlist=["x"]), "create_shadow")
    assert hasattr(__import__("backend.cutship_svc", fromlist=["x"]), "promote_shadow")


def test_frontend_renders_overlap_red_and_same_screen():
    """页面侧：手册页须渲染 overlap 红标，捻绳机次页须同屏班次窗并置灰/置红开跑。"""
    root = Path(__file__).resolve().parents[1] / "frontend" / "js" / "views"
    handbook = (root / "handbook.js").read_text(encoding="utf-8")
    twist = (root / "twist_board.js").read_text(encoding="utf-8")
    api_js = (root.parent / "api.js").read_text(encoding="utf-8")

    assert "overlap" in handbook, "手册排班区必须消费 overlap 标记，不得再显示假绿"
    assert "tag" in handbook and "bad" in handbook
    assert "schedule" in twist or "shift_guards" in twist, "捻绳机次页须把班次窗与机次号同屏"
    assert "shift" in twist.lower()
    assert "blocked" in twist, "重叠机台开跑按钮必须可见拒写态"
    assert "scheduleCreate" in api_js, "排班写口要接进前端 API 层"


def test_schedule_create_endpoint_rejects_overlap_http(client):
    """排班写口 HTTP：同机台重叠班次直接 400，不落第二笔班次。"""
    h = _headers(client)
    base = datetime.now(timezone.utc)
    body_a = {
        "shift_code": "S-HTTP-CR-A",
        "crew": "甲班",
        "machine_code": "TW-03",
        "starts_at": _iso(base - timedelta(hours=1)),
        "ends_at": _iso(base + timedelta(hours=2)),
    }
    r1 = client.post("/api/schedule/shifts", headers=h, json=body_a)
    assert r1.status_code == 200, r1.text
    body_b = dict(body_a, shift_code="S-HTTP-CR-B", starts_at=_iso(base - timedelta(minutes=20)))
    r2 = client.post("/api/schedule/shifts", headers=h, json=body_b)
    assert r2.status_code == 400
    assert "重叠" in r2.json()["error"]
    conn = bootstrap()
    n = conn.execute(
        "SELECT COUNT(*) AS c FROM shift_roster WHERE shift_code=?", ("S-HTTP-CR-B",)
    ).fetchone()["c"]
    assert n == 0
    # 成功的首笔班次带审计
    aud = conn.execute(
        "SELECT COUNT(*) AS c FROM audit_log WHERE action='create_shift' AND entity=?",
        ("S-HTTP-CR-A",),
    ).fetchone()["c"]
    assert aud == 1


def test_viewer_role_cannot_open_run_or_shift(client):
    """只读账号不得触写口：开机次、排班次均 401。"""
    r = client.post("/api/login", json={"username": "viewer", "password": "view123"})
    assert r.status_code == 200
    h = {"X-Token": r.json()["token"]}
    base = datetime.now(timezone.utc)
    r_shift = client.post(
        "/api/schedule/shifts",
        headers=h,
        json={
            "shift_code": "S-RO",
            "crew": "甲班",
            "machine_code": "TW-01",
            "starts_at": _iso(base),
            "ends_at": _iso(base + timedelta(hours=4)),
        },
    )
    assert r_shift.status_code == 401
    r_run = client.post(
        "/api/twist/runs",
        headers=h,
        json={"run_code": "RUN-RO", "machine_id": 1, "lot_id": 1, "target_tpi": 12.5, "spool_ids": [1]},
    )
    assert r_run.status_code == 401
