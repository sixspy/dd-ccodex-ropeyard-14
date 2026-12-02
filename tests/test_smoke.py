"""母仓冒烟：登录、种子、结批门禁、破断与裁切主链路。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# 隔离库文件，避免污染母仓 data/
_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["ROPEYARD_DB"] = _tmp.name

from app import app  # noqa: E402
from backend.db import bootstrap  # noqa: E402


@pytest.fixture(scope="module")
def client():
    bootstrap()
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, user="foreman", password="rope-demo") -> dict:
    r = client.post("/api/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    return {"X-Token": token}


def test_health_and_seed(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["lots"] >= 1


def test_login_dashboard(client):
    h = _login(client)
    r = client.get("/api/dashboard", headers=h)
    assert r.status_code == 200
    assert r.json()["data"]["lots"] >= 1


def test_open_run_requires_locked_lot(client):
    h = _login(client)
    # lot 3 未锁定
    r = client.post(
        "/api/twist/runs",
        headers=h,
        json={
            "run_code": "RUN-TEST-UNLOCK",
            "machine_id": 4,
            "lot_id": 3,
            "target_tpi": 14.0,
            "spool_ids": [6],
        },
    )
    assert r.status_code == 400
    assert "未锁定" in r.json()["error"]


def test_formal_proof_requires_closed_run(client):
    h = _login(client)
    # reel 4 属于未结批机次 2
    r = client.post(
        "/api/proof/tests",
        headers=h,
        json={
            "test_code": "PRF-FAIL-OPEN",
            "reel_id": 4,
            "break_kn": 40,
            "elongation_pct": 10,
            "mode": "formal",
        },
    )
    assert r.status_code == 400
    assert "未结批" in r.json()["error"]


def test_formal_cut_ok_on_graded_reel(client):
    h = _login(client)
    r = client.post(
        "/api/cut/orders",
        headers=h,
        json={
            "order_code": "CUT-TEST-01",
            "reel_id": 1,
            "cut_m": 50,
            "dest": "测试仓",
            "mode": "formal",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["item"]["is_shadow"] == 0


def test_stub_torque_fail_closed(client):
    h = _login(client)
    r = client.get("/api/stubs/torque/read", headers=h)
    assert r.status_code == 400
    assert "未接通" in r.json()["error"]


def test_pages_mounted():
    root = Path(__file__).resolve().parents[1] / "frontend" / "js" / "views"
    names = {p.name for p in root.glob("*.js")}
    for need in (
        "dashboard.js",
        "yarn_desk.js",
        "twist_board.js",
        "proof_desk.js",
        "reel_bay.js",
        "cut_ship.js",
        "stubs_bridge.js",
    ):
        assert need in names
