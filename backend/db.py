"""SQLite 连接、建表与种子导入。"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "ropeyard.db"
FIXTURES = ROOT / "fixtures" / "seed.json"


def db_path() -> Path:
    raw = os.environ.get("ROPEYARD_DB")
    return Path(raw) if raw else DEFAULT_DB


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password TEXT NOT NULL,
  display_name TEXT NOT NULL,
  role TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS yarn_lots (
  id INTEGER PRIMARY KEY,
  lot_code TEXT NOT NULL UNIQUE,
  fiber TEXT NOT NULL,
  denier REAL NOT NULL,
  locked INTEGER NOT NULL DEFAULT 0,
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS yarn_spools (
  id INTEGER PRIMARY KEY,
  lot_id INTEGER NOT NULL REFERENCES yarn_lots(id),
  spool_code TEXT NOT NULL UNIQUE,
  residual_m REAL NOT NULL,
  status TEXT NOT NULL DEFAULT '在架',
  rack_bay TEXT DEFAULT '',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS machines (
  id INTEGER PRIMARY KEY,
  machine_code TEXT NOT NULL UNIQUE,
  twist_capacity REAL NOT NULL,
  status TEXT NOT NULL DEFAULT '空闲',
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS twist_runs (
  id INTEGER PRIMARY KEY,
  run_code TEXT NOT NULL UNIQUE,
  machine_id INTEGER NOT NULL REFERENCES machines(id),
  lot_id INTEGER NOT NULL REFERENCES yarn_lots(id),
  target_tpi REAL NOT NULL,
  status TEXT NOT NULL DEFAULT '运转中',
  closed INTEGER NOT NULL DEFAULT 0,
  closed_at TEXT DEFAULT '',
  operator TEXT DEFAULT '',
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS twist_spool_links (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES twist_runs(id),
  spool_id INTEGER NOT NULL REFERENCES yarn_spools(id),
  meters_fed REAL NOT NULL DEFAULT 0,
  UNIQUE(run_id, spool_id)
);

CREATE TABLE IF NOT EXISTS twist_readings (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES twist_runs(id),
  seq INTEGER NOT NULL,
  tpi_value REAL NOT NULL,
  tension_n REAL NOT NULL,
  captured_at TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT '人工',
  UNIQUE(run_id, seq)
);

CREATE TABLE IF NOT EXISTS reels (
  id INTEGER PRIMARY KEY,
  reel_code TEXT NOT NULL UNIQUE,
  run_id INTEGER NOT NULL REFERENCES twist_runs(id),
  length_m REAL NOT NULL,
  residual_m REAL NOT NULL,
  diameter_mm REAL NOT NULL,
  status TEXT NOT NULL DEFAULT '待检',
  rack_bay TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proof_tests (
  id INTEGER PRIMARY KEY,
  test_code TEXT NOT NULL UNIQUE,
  reel_id INTEGER NOT NULL REFERENCES reels(id),
  run_id INTEGER NOT NULL REFERENCES twist_runs(id),
  break_kn REAL NOT NULL,
  elongation_pct REAL NOT NULL,
  grade TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT '正式',
  is_shadow INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  operator TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS cut_orders (
  id INTEGER PRIMARY KEY,
  order_code TEXT NOT NULL UNIQUE,
  reel_id INTEGER NOT NULL REFERENCES reels(id),
  cut_m REAL NOT NULL,
  dest TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT '正式',
  is_shadow INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  operator TEXT DEFAULT '',
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS rack_bays (
  id INTEGER PRIMARY KEY,
  bay_code TEXT NOT NULL UNIQUE,
  zone TEXT NOT NULL,
  capacity INTEGER NOT NULL,
  occupied INTEGER NOT NULL DEFAULT 0,
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS yard_locks (
  id INTEGER PRIMARY KEY,
  lock_key TEXT NOT NULL UNIQUE,
  holder TEXT NOT NULL,
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  entity TEXT NOT NULL,
  detail TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stub_bridge (
  id INTEGER PRIMARY KEY,
  stub_name TEXT NOT NULL UNIQUE,
  connected INTEGER NOT NULL DEFAULT 0,
  last_ping TEXT DEFAULT '',
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS fiber_catalog (
  id INTEGER PRIMARY KEY,
  fiber_code TEXT NOT NULL UNIQUE,
  name_zh TEXT NOT NULL,
  min_denier REAL NOT NULL,
  max_denier REAL NOT NULL,
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS twist_specs (
  id INTEGER PRIMARY KEY,
  spec_code TEXT NOT NULL UNIQUE,
  fiber_code TEXT NOT NULL,
  target_tpi REAL NOT NULL,
  min_break_kn REAL NOT NULL,
  max_elongation_pct REAL NOT NULL,
  note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS shift_roster (
  id INTEGER PRIMARY KEY,
  shift_code TEXT NOT NULL UNIQUE,
  crew TEXT NOT NULL,
  machine_code TEXT NOT NULL,
  starts_at TEXT NOT NULL,
  ends_at TEXT NOT NULL
);
"""


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def _ins_many(conn: sqlite3.Connection, sql: str, rows: Iterable[tuple[Any, ...]]) -> None:
    conn.executemany(sql, list(rows))


def seed_if_empty(conn: sqlite3.Connection, fixture: Path | None = None) -> None:
    n = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    if n > 0:
        return
    path = fixture or FIXTURES
    data = json.loads(path.read_text(encoding="utf-8"))

    _ins_many(
        conn,
        "INSERT INTO users(id,username,password,display_name,role) VALUES(?,?,?,?,?)",
        [tuple(u) for u in data["users"]],
    )
    _ins_many(
        conn,
        "INSERT INTO fiber_catalog(id,fiber_code,name_zh,min_denier,max_denier,note) VALUES(?,?,?,?,?,?)",
        [tuple(x) for x in data["fiber_catalog"]],
    )
    _ins_many(
        conn,
        "INSERT INTO twist_specs(id,spec_code,fiber_code,target_tpi,min_break_kn,max_elongation_pct,note) VALUES(?,?,?,?,?,?,?)",
        [tuple(x) for x in data["twist_specs"]],
    )
    _ins_many(
        conn,
        "INSERT INTO machines(id,machine_code,twist_capacity,status,note) VALUES(?,?,?,?,?)",
        [tuple(x) for x in data["machines"]],
    )
    _ins_many(
        conn,
        "INSERT INTO rack_bays(id,bay_code,zone,capacity,occupied,note) VALUES(?,?,?,?,?,?)",
        [tuple(x) for x in data["rack_bays"]],
    )
    _ins_many(
        conn,
        "INSERT INTO yarn_lots(id,lot_code,fiber,denier,locked,note,created_at) VALUES(?,?,?,?,?,?,?)",
        [tuple(x) for x in data["yarn_lots"]],
    )
    _ins_many(
        conn,
        "INSERT INTO yarn_spools(id,lot_id,spool_code,residual_m,status,rack_bay,updated_at) VALUES(?,?,?,?,?,?,?)",
        [tuple(x) for x in data["yarn_spools"]],
    )
    _ins_many(
        conn,
        "INSERT INTO twist_runs(id,run_code,machine_id,lot_id,target_tpi,status,closed,closed_at,operator,note,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        [tuple(x) for x in data["twist_runs"]],
    )
    _ins_many(
        conn,
        "INSERT INTO twist_spool_links(id,run_id,spool_id,meters_fed) VALUES(?,?,?,?)",
        [tuple(x) for x in data["twist_spool_links"]],
    )
    _ins_many(
        conn,
        "INSERT INTO twist_readings(id,run_id,seq,tpi_value,tension_n,captured_at,source) VALUES(?,?,?,?,?,?,?)",
        [tuple(x) for x in data["twist_readings"]],
    )
    _ins_many(
        conn,
        "INSERT INTO reels(id,reel_code,run_id,length_m,residual_m,diameter_mm,status,rack_bay,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        [tuple(x) for x in data["reels"]],
    )
    _ins_many(
        conn,
        "INSERT INTO proof_tests(id,test_code,reel_id,run_id,break_kn,elongation_pct,grade,status,is_shadow,created_at,operator) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        [tuple(x) for x in data["proof_tests"]],
    )
    _ins_many(
        conn,
        "INSERT INTO cut_orders(id,order_code,reel_id,cut_m,dest,status,is_shadow,created_at,operator,note) VALUES(?,?,?,?,?,?,?,?,?,?)",
        [tuple(x) for x in data["cut_orders"]],
    )
    _ins_many(
        conn,
        "INSERT INTO shift_roster(id,shift_code,crew,machine_code,starts_at,ends_at) VALUES(?,?,?,?,?,?)",
        [tuple(x) for x in data["shift_roster"]],
    )
    _ins_many(
        conn,
        "INSERT INTO stub_bridge(id,stub_name,connected,last_ping,note) VALUES(?,?,?,?,?)",
        [tuple(x) for x in data["stub_bridge"]],
    )
    _ins_many(
        conn,
        "INSERT INTO audit_log(id,at,actor,action,entity,detail) VALUES(?,?,?,?,?,?)",
        [tuple(x) for x in data["audit_log"]],
    )
    conn.commit()


def bootstrap(path: Path | None = None) -> sqlite3.Connection:
    conn = connect(path)
    init_schema(conn)
    seed_if_empty(conn)
    return conn


def row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def rows_dict(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [row_dict(r) for r in rows]  # type: ignore[misc]
