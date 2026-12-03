"""ropeyard · 缆绳捻制台 FastAPI 入口。"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import (
    audit_svc,
    auth,
    bay_svc,
    calc_svc,
    catalog_svc,
    cutship_svc,
    domain_ref,
    locks_svc,
    proof_svc,
    reel_svc,
    reports_svc,
    schedule_svc,
    stubs_dens,
    stubs_torque,
    twist_svc,
    yarn_svc,
)
from backend.db import bootstrap
from backend.rules import RuleError

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"

app = FastAPI(title="缆绳捻制台", version="1.0.0")
_conn: sqlite3.Connection | None = None
# 单 sqlite 连接被多工作线程共享，写请求须整体串行，
# 否则两线程语句交错会导致回滚误抹他人已写行、外键悬空（ropeyard-14）。
_write_lock = threading.RLock()


@contextmanager
def write_serialized():
    with _write_lock:
        yield


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = bootstrap()
    return _conn


@app.on_event("startup")
def _startup() -> None:
    conn()


def _token(authorization: str | None = None, x_token: str | None = None) -> str | None:
    if x_token:
        return x_token
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return None


def _user(authorization: str | None = None, x_token: str | None = None, write: bool = False):
    try:
        return auth.require(_token(authorization, x_token), write=write)
    except PermissionError as e:
        raise HTTPException(401, str(e)) from e


@app.exception_handler(RuleError)
async def _rule_err(_: Request, exc: RuleError):
    return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)


@app.exception_handler(PermissionError)
async def _perm_err(_: Request, exc: PermissionError):
    return JSONResponse({"ok": False, "error": str(exc)}, status_code=401)


# ---- auth ----
class LoginBody(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def api_login(body: LoginBody):
    try:
        return {"ok": True, **auth.login(conn(), body.username, body.password)}
    except PermissionError as e:
        raise HTTPException(401, str(e)) from e


@app.post("/api/logout")
def api_logout(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    tok = _token(authorization, x_token)
    if tok:
        auth.logout(tok)
    return {"ok": True}


@app.get("/api/me")
def api_me(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    u = auth.current(_token(authorization, x_token))
    if not u:
        raise HTTPException(401, "未登录")
    return {"ok": True, "user": u}


@app.get("/api/health")
def api_health():
    c = conn()
    n = c.execute("SELECT COUNT(*) AS c FROM yarn_lots").fetchone()["c"]
    return {"ok": True, "lots": n, "product": "ropeyard"}


# ---- dashboard / handbook ----
@app.get("/api/dashboard")
def api_dashboard(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "data": reports_svc.dashboard(conn())}


@app.get("/api/reference")
def api_reference(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "data": domain_ref.reference_pack()}


@app.get("/api/catalog/fibers")
def api_fibers(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "items": catalog_svc.list_fibers(conn())}


@app.get("/api/catalog/specs")
def api_specs(
    fiber: str | None = None,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "items": catalog_svc.list_specs(conn(), fiber)}


@app.get("/api/catalog/tips")
def api_tips(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "data": catalog_svc.tips()}


# ---- yarn ----
@app.get("/api/yarn/lots")
def api_yarn_lots(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "items": yarn_svc.lot_summary(conn())}


class LotBody(BaseModel):
    lot_code: str
    fiber: str
    denier: float
    note: str = ""


@app.post("/api/yarn/lots")
def api_yarn_create(
    body: LotBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = yarn_svc.create_lot(conn(), body.lot_code, body.fiber, body.denier, body.note, u["username"])
    conn().commit()
    return {"ok": True, "item": item}


class LotPatch(BaseModel):
    fiber: str | None = None
    denier: float | None = None
    note: str | None = None


@app.patch("/api/yarn/lots/{lot_id}")
def api_yarn_patch(
    lot_id: int,
    body: LotPatch,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = yarn_svc.update_lot_meta(conn(), lot_id, body.fiber, body.denier, body.note, u["username"])
    conn().commit()
    return {"ok": True, "item": item}


@app.post("/api/yarn/lots/{lot_id}/lock")
def api_yarn_lock(
    lot_id: int,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = yarn_svc.lock_lot(conn(), lot_id, u["username"])
    conn().commit()
    return {"ok": True, "item": item}


@app.get("/api/yarn/spools")
def api_spools(
    lot_id: int | None = None,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "items": yarn_svc.list_spools(conn(), lot_id)}


class SpoolBody(BaseModel):
    lot_id: int
    spool_code: str
    residual_m: float
    rack_bay: str = ""


@app.post("/api/yarn/spools")
def api_spool_add(
    body: SpoolBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = yarn_svc.add_spool(
        conn(), body.lot_id, body.spool_code, body.residual_m, body.rack_bay, u["username"]
    )
    conn().commit()
    return {"ok": True, "item": item}


# ---- twist ----
@app.get("/api/twist/board")
def api_twist_board(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "data": twist_svc.board(conn())}


@app.get("/api/twist/runs")
def api_twist_runs(
    status: str | None = None,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "items": twist_svc.list_runs(conn(), status)}


@app.get("/api/twist/runs/{run_id}")
def api_twist_detail(
    run_id: int,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "data": twist_svc.run_detail(conn(), run_id)}


class OpenRunBody(BaseModel):
    run_code: str
    machine_id: int
    lot_id: int
    target_tpi: float
    spool_ids: list[int] = Field(default_factory=list)
    note: str = ""


@app.post("/api/twist/runs")
def api_open_run(
    body: OpenRunBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    with write_serialized():
        try:
            item = twist_svc.open_run(
                conn(),
                body.run_code,
                body.machine_id,
                body.lot_id,
                body.target_tpi,
                body.spool_ids,
                u["username"],
                body.note,
            )
        except Exception:
            conn().rollback()
            raise
        conn().commit()
    return {"ok": True, "item": item}


class ReadingBody(BaseModel):
    tpi_value: float
    tension_n: float
    source: str = "人工"


@app.post("/api/twist/runs/{run_id}/readings")
def api_add_reading(
    run_id: int,
    body: ReadingBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = twist_svc.add_reading(
        conn(), run_id, body.tpi_value, body.tension_n, u["username"], body.source
    )
    conn().commit()
    return {"ok": True, "item": item}


class FeedBody(BaseModel):
    spool_id: int
    meters: float


@app.post("/api/twist/runs/{run_id}/feed")
def api_feed(
    run_id: int,
    body: FeedBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = twist_svc.feed_meters(conn(), run_id, body.spool_id, body.meters, u["username"])
    conn().commit()
    return {"ok": True, "item": item}


@app.post("/api/twist/runs/{run_id}/close")
def api_close_run(
    run_id: int,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = twist_svc.close_run(conn(), run_id, u["username"])
    conn().commit()
    return {"ok": True, "item": item}


@app.get("/api/twist/machines")
def api_machines(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "items": twist_svc.list_machines(conn())}


# ---- reels ----
@app.get("/api/reels")
def api_reels(
    run_id: int | None = None,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "items": reel_svc.list_reels(conn(), run_id), "inventory": reel_svc.inventory(conn())}


class ReelBody(BaseModel):
    reel_code: str
    run_id: int
    length_m: float
    diameter_mm: float
    require_closed: bool = True


@app.post("/api/reels")
def api_create_reel(
    body: ReelBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = reel_svc.create_reel(
        conn(),
        body.reel_code,
        body.run_id,
        body.length_m,
        body.diameter_mm,
        u["username"],
        body.require_closed,
    )
    conn().commit()
    return {"ok": True, "item": item}


class BayAssign(BaseModel):
    bay_code: str


@app.post("/api/reels/{reel_id}/bay")
def api_reel_bay(
    reel_id: int,
    body: BayAssign,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = reel_svc.assign_bay(conn(), reel_id, body.bay_code, u["username"])
    conn().commit()
    return {"ok": True, "item": item}


@app.get("/api/bays")
def api_bays(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "items": bay_svc.list_bays(conn()), "zones": bay_svc.zone_summary(conn())}


# ---- proof ----
@app.get("/api/proof/desk")
def api_proof_desk(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "data": proof_svc.desk(conn())}


class ProofBody(BaseModel):
    test_code: str
    reel_id: int
    break_kn: float
    elongation_pct: float
    mode: str = "formal"  # formal | shadow


@app.post("/api/proof/tests")
def api_proof_create(
    body: ProofBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    if body.mode == "shadow":
        item = proof_svc.create_shadow(
            conn(), body.test_code, body.reel_id, body.break_kn, body.elongation_pct, u["username"]
        )
    else:
        item = proof_svc.create_formal(
            conn(), body.test_code, body.reel_id, body.break_kn, body.elongation_pct, u["username"]
        )
    conn().commit()
    return {"ok": True, "item": item}


@app.post("/api/proof/tests/{test_id}/promote")
def api_proof_promote(
    test_id: int,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = proof_svc.promote_shadow(conn(), test_id, u["username"])
    conn().commit()
    return {"ok": True, "item": item}


class GradeExplain(BaseModel):
    break_kn: float
    elongation_pct: float


@app.post("/api/proof/explain")
def api_proof_explain(
    body: GradeExplain,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "data": domain_ref.explain_grade(body.break_kn, body.elongation_pct)}


# ---- cutship ----
@app.get("/api/cut/desk")
def api_cut_desk(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "data": cutship_svc.desk(conn())}


class CutBody(BaseModel):
    order_code: str
    reel_id: int
    cut_m: float
    dest: str
    note: str = ""
    mode: str = "formal"


@app.post("/api/cut/orders")
def api_cut_create(
    body: CutBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    if body.mode == "shadow":
        item = cutship_svc.create_shadow(
            conn(), body.order_code, body.reel_id, body.cut_m, body.dest, u["username"], body.note
        )
    else:
        item = cutship_svc.create_formal(
            conn(), body.order_code, body.reel_id, body.cut_m, body.dest, u["username"], body.note
        )
    conn().commit()
    return {"ok": True, "item": item}


@app.post("/api/cut/orders/{order_id}/promote")
def api_cut_promote(
    order_id: int,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    item = cutship_svc.promote_shadow(conn(), order_id, u["username"])
    conn().commit()
    return {"ok": True, "item": item}


# ---- stubs / locks / audit / schedule / reconcile ----
@app.get("/api/stubs")
def api_stubs(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {
        "ok": True,
        "torque": stubs_torque.status(conn()),
        "dens": stubs_dens.status(conn()),
        "handbooks": [stubs_torque.handbook(), stubs_dens.handbook()],
    }


class StubBody(BaseModel):
    connected: bool
    note: str = ""


@app.post("/api/stubs/torque")
def api_stub_torque(
    body: StubBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token, write=True)
    item = stubs_torque.set_connected(conn(), body.connected, body.note)
    conn().commit()
    return {"ok": True, "item": item}


@app.post("/api/stubs/dens")
def api_stub_dens(
    body: StubBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token, write=True)
    item = stubs_dens.set_connected(conn(), body.connected, body.note)
    conn().commit()
    return {"ok": True, "item": item}


@app.get("/api/stubs/torque/read")
def api_torque_read(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "tension_n": stubs_torque.read_tension(conn())}


@app.get("/api/stubs/dens/read")
def api_dens_read(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "denier": stubs_dens.read_denier(conn())}


@app.get("/api/locks")
def api_locks(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "items": locks_svc.list_locks(conn())}


@app.get("/api/audit")
def api_audit(
    entity: str = "",
    action: str = "",
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "items": audit_svc.search(conn(), entity, action)}


@app.get("/api/schedule")
def api_schedule(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "data": schedule_svc.board(conn())}


class ShiftBody(BaseModel):
    shift_code: str
    crew: str
    machine_code: str
    starts_at: str
    ends_at: str


@app.post("/api/schedule/shifts")
def api_schedule_create(
    body: ShiftBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    u = _user(authorization, x_token, write=True)
    with write_serialized():
        try:
            item = schedule_svc.create_shift(
                conn(),
                body.shift_code,
                body.crew,
                body.machine_code,
                body.starts_at,
                body.ends_at,
            )
        except Exception:
            conn().rollback()
            raise
        audit_svc.write(
            conn(),
            u["username"],
            "create_shift",
            body.shift_code,
            f"machine={body.machine_code} {body.starts_at}~{body.ends_at}",
        )
        conn().commit()
    return {"ok": True, "item": item}


@app.get("/api/reconcile/{run_id}")
def api_reconcile(
    run_id: int,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "data": reports_svc.reconcile_run(conn(), run_id)}


@app.get("/api/calc/scenarios")
def api_scenarios(authorization: str | None = Header(None), x_token: str | None = Header(None)):
    _user(authorization, x_token)
    return {"ok": True, "items": calc_svc.scenarios()}


class MassBody(BaseModel):
    length_m: float
    diameter_mm: float
    fiber: str


@app.post("/api/calc/mass")
def api_mass(
    body: MassBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "data": calc_svc.reel_mass(body.length_m, body.diameter_mm, body.fiber)}


class HealthBody(BaseModel):
    target_tpi: float
    readings: list[float]


@app.post("/api/calc/twist-health")
def api_twist_health(
    body: HealthBody,
    authorization: str | None = Header(None),
    x_token: str | None = Header(None),
):
    _user(authorization, x_token)
    return {"ok": True, "data": calc_svc.twist_health(body.target_tpi, body.readings)}


# ---- static ----
if FRONTEND.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND)), name="assets")


@app.get("/")
def index():
    return FileResponse(FRONTEND / "index.html")
