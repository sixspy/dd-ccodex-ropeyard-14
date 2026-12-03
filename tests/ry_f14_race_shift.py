"""ropeyard-14 夹具丙（争用）：班次机次令牌争用，败方第二正式机次不得落库。

双连接并发开同机台正式机次（重叠班次窗内）：
甲路要求 per-machine 班次机次令牌把两笔串行化，
赢家落一笔正式机次，败方吃 RuleError（锁占用或班次重叠），
twist_runs 正式机次区每轮恰好新增一行。
"""
from __future__ import annotations

import os
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp.close()
os.environ["ROPEYARD_DB"] = _tmp.name

from backend.db import bootstrap, connect  # noqa: E402
from backend.rules import RuleError  # noqa: E402
from backend import twist_svc  # noqa: E402

MACHINE_ID = 4
MACHINE_CODE = "TW-04"
LOT_ID = 4
SPOOL_ID = 7
ROUNDS = 25


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture()
def racedb():
    path = Path(tempfile.NamedTemporaryFile(suffix=".db", delete=False).name)
    seed_conn = bootstrap(path)
    seed_conn.commit()
    yield path
    seed_conn.close()
    path.unlink(missing_ok=True)


def _add_fresh_overlap(conn, rnd: int) -> None:
    """每轮一对全新且当前活跃的重叠班次窗（班次号不同，互不重叠）。"""
    base = datetime.now(timezone.utc)
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        (f"S-RACE-{rnd}-A", "甲班", MACHINE_CODE, _iso(base - timedelta(hours=1)), _iso(base + timedelta(hours=3))),
    )
    conn.execute(
        "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
        "VALUES(?,?,?,?,?)",
        (f"S-RACE-{rnd}-B", "乙班", MACHINE_CODE, _iso(base - timedelta(minutes=30)), _iso(base + timedelta(hours=2))),
    )
    conn.commit()


def _attempt(path: Path, run_code: str, actor: str, barrier: threading.Barrier, sink: dict) -> None:
    conn = connect(path)
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        barrier.wait()
        run = twist_svc.open_run(conn, run_code, MACHINE_ID, LOT_ID, 8.5, [SPOOL_ID], actor)
        conn.commit()
        sink["ok"].append(run["run_code"])
    except RuleError as e:
        conn.rollback()
        sink["rejected"].append((run_code, str(e)))
    except Exception as e:  # pragma: no cover - 只允许 RuleError，其它一律失败
        conn.rollback()
        sink["errors"].append((run_code, repr(e)))
    finally:
        conn.close()


def test_concurrent_double_open_only_one_formal_row(racedb):
    total_ok = 0
    total_rejected = 0
    for rnd in range(ROUNDS):
        conn = connect(racedb)
        # 本轮先开一对全新重叠窗，再清空旧机次（模拟上一班次已腾出），
        # 保证每轮都是干净的“双请求争一个正式名额”。
        _add_fresh_overlap(conn, rnd)
        conn.execute("DELETE FROM twist_spool_links")
        conn.execute("DELETE FROM twist_runs WHERE machine_id=?", (MACHINE_ID,))
        conn.commit()
        before = conn.execute(
            "SELECT COUNT(*) AS c FROM twist_runs WHERE machine_id=?", (MACHINE_ID,)
        ).fetchone()["c"]
        conn.close()

        barrier = threading.Barrier(2)
        sink: dict = {"ok": [], "rejected": [], "errors": []}
        t1 = threading.Thread(
            target=_attempt,
            args=(racedb, f"RUN-RACE-{rnd}-X", "foreman", barrier, sink),
        )
        t2 = threading.Thread(
            target=_attempt,
            args=(racedb, f"RUN-RACE-{rnd}-Y", "twister", barrier, sink),
        )
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert sink["errors"] == [], f"第{rnd}轮出现非业务异常: {sink['errors']}"
        assert len(sink["ok"]) + len(sink["rejected"]) == 2
        assert len(sink["ok"]) == 1, f"第{rnd}轮必须恰有一笔赢家，实际 {sink['ok']}"
        assert len(sink["rejected"]) == 1, f"第{rnd}轮必须恰有一笔败方，实际 {sink['rejected']}"
        loser_msg = sink["rejected"][0][1]
        assert ("锁" in loser_msg) or ("重叠" in loser_msg)

        conn = connect(racedb)
        after = conn.execute(
            "SELECT COUNT(*) AS c FROM twist_runs WHERE machine_id=?", (MACHINE_ID,)
        ).fetchone()["c"]
        assert after - before == 1, "败方第二正式机次不得落库"
        assert after == 1, "清表后本轮应只剩一笔正式机次"

        # 赢家行核账：状态正式运转中、未结批、机台/批对齐
        winner_code = sink["ok"][0]
        winner = conn.execute(
            "SELECT * FROM twist_runs WHERE run_code=?", (winner_code,)
        ).fetchone()
        assert winner is not None
        assert winner["machine_id"] == MACHINE_ID
        assert winner["lot_id"] == LOT_ID
        assert winner["status"] == "运转中"
        assert int(winner["closed"]) == 0
        # 败方机次号在正式机次区零残留
        loser_code = sink["rejected"][0][0]
        ghost = conn.execute(
            "SELECT COUNT(*) AS c FROM twist_runs WHERE run_code=?", (loser_code,)
        ).fetchone()["c"]
        assert ghost == 0, "败方第二正式机次不得落库"
        # 赢家的 spool 链接恰好一条，败方无链接
        link_n = conn.execute(
            "SELECT COUNT(*) AS c FROM twist_spool_links WHERE run_id=?", (winner["id"],)
        ).fetchone()["c"]
        assert link_n == 1
        total_links = conn.execute("SELECT COUNT(*) AS c FROM twist_spool_links").fetchone()["c"]
        assert total_links == 1, "败方不得留下任何 spool link"
        # 机台已置运转
        mstatus = conn.execute(
            "SELECT status FROM machines WHERE id=?", (MACHINE_ID,)
        ).fetchone()["status"]
        assert mstatus == "运转"
        dangling = conn.execute(
            "SELECT COUNT(*) AS c FROM yard_locks WHERE lock_key=?",
            (f"shift-machine:{MACHINE_CODE}",),
        ).fetchone()["c"]
        assert dangling == 0, "令牌用完即释，不得残留"
        conn.close()
        total_ok += len(sink["ok"])
        total_rejected += len(sink["rejected"])

    assert total_ok == ROUNDS
    assert total_rejected == ROUNDS

    # 终账：每轮双请求只落一笔，清表重建后最终恰留最后一轮的一笔正式机次
    conn = connect(racedb)
    final_rows = conn.execute(
        "SELECT COUNT(*) AS c FROM twist_runs WHERE machine_id=? AND run_code LIKE 'RUN-RACE-%'",
        (MACHINE_ID,),
    ).fetchone()["c"]
    assert final_rows == 1
    conn.close()
