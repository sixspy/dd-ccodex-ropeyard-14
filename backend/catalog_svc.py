"""纤维目录与捻制规格。"""
from __future__ import annotations

import sqlite3
from typing import Any

from backend.db import row_dict, rows_dict
from backend.rules import FIBER_NOTES, RuleError, MACHINE_HINTS, PROOF_HINTS


def list_fibers(conn: sqlite3.Connection) -> list[dict]:
    rows = rows_dict(conn.execute("SELECT * FROM fiber_catalog ORDER BY fiber_code").fetchall())
    for r in rows:
        r["blurb"] = FIBER_NOTES.get(r["fiber_code"], "")
    return rows


def list_specs(conn: sqlite3.Connection, fiber_code: str | None = None) -> list[dict]:
    if fiber_code:
        return rows_dict(
            conn.execute(
                "SELECT * FROM twist_specs WHERE fiber_code=? ORDER BY spec_code",
                (fiber_code,),
            ).fetchall()
        )
    return rows_dict(conn.execute("SELECT * FROM twist_specs ORDER BY spec_code").fetchall())


def get_spec(conn: sqlite3.Connection, spec_code: str) -> dict | None:
    return row_dict(
        conn.execute("SELECT * FROM twist_specs WHERE spec_code=?", (spec_code,)).fetchone()
    )


def upsert_fiber(
    conn: sqlite3.Connection,
    fiber_code: str,
    name_zh: str,
    min_denier: float,
    max_denier: float,
    note: str = "",
) -> dict:
    if min_denier <= 0 or max_denier < min_denier:
        raise RuleError("纤度范围无效")
    existing = row_dict(
        conn.execute("SELECT * FROM fiber_catalog WHERE fiber_code=?", (fiber_code,)).fetchone()
    )
    if existing:
        conn.execute(
            "UPDATE fiber_catalog SET name_zh=?, min_denier=?, max_denier=?, note=? WHERE fiber_code=?",
            (name_zh, min_denier, max_denier, note, fiber_code),
        )
    else:
        conn.execute(
            "INSERT INTO fiber_catalog(fiber_code,name_zh,min_denier,max_denier,note) VALUES(?,?,?,?,?)",
            (fiber_code, name_zh, min_denier, max_denier, note),
        )
    return row_dict(
        conn.execute("SELECT * FROM fiber_catalog WHERE fiber_code=?", (fiber_code,)).fetchone()
    )  # type: ignore[return-value]


def upsert_spec(
    conn: sqlite3.Connection,
    spec_code: str,
    fiber_code: str,
    target_tpi: float,
    min_break_kn: float,
    max_elongation_pct: float,
    note: str = "",
) -> dict:
    if target_tpi <= 0 or min_break_kn <= 0:
        raise RuleError("规格数值无效")
    existing = get_spec(conn, spec_code)
    if existing:
        conn.execute(
            "UPDATE twist_specs SET fiber_code=?, target_tpi=?, min_break_kn=?, max_elongation_pct=?, note=? WHERE spec_code=?",
            (fiber_code, target_tpi, min_break_kn, max_elongation_pct, note, spec_code),
        )
    else:
        conn.execute(
            "INSERT INTO twist_specs(spec_code,fiber_code,target_tpi,min_break_kn,max_elongation_pct,note) VALUES(?,?,?,?,?,?)",
            (spec_code, fiber_code, target_tpi, min_break_kn, max_elongation_pct, note),
        )
    return get_spec(conn, spec_code)  # type: ignore[return-value]


def match_spec(conn: sqlite3.Connection, fiber: str, denier: float) -> list[dict]:
    specs = list_specs(conn, fiber)
    # 纤度落在纤维目录窗口内才推荐
    fiber_row = row_dict(
        conn.execute("SELECT * FROM fiber_catalog WHERE fiber_code=?", (fiber,)).fetchone()
    )
    if fiber_row and not (float(fiber_row["min_denier"]) <= denier <= float(fiber_row["max_denier"])):
        return []
    return specs


def tips() -> dict[str, Any]:
    return {
        "machine_hints": MACHINE_HINTS,
        "proof_hints": PROOF_HINTS,
        "fiber_notes": FIBER_NOTES,
    }
