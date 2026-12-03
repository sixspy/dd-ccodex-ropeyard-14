#!/usr/bin/env python3
"""ropeyard-14 并发双请求脚本：race_ry_f14_shift。

对处于重叠班次窗的机台，经真实 HTTP 并发开两笔正式机次，
验收甲路口径：恰一笔成功、另一笔 400 业务拒绝，twist_runs 正式机次区只新增一行。

用法：
    python scripts/race_ry_f14_shift.py
环境：
    RACE_ROUNDS  并发轮次（默认 4，每轮换一台机台以保证窗间不串）
"""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402

LOT_ID = 4
SPOOL_ID = 7
# 每轮换机台，避免上一轮重叠窗在当前时刻仍活跃而污染本轮判定。
# 每台机台绑定其种子中同机台已结/在跑机次所属的锁定批与在架纱锭，避免跨机台数据冲突。
ROUND_MACHINES = [
    (1, "TW-01", 1, 1),
    (2, "TW-02", 2, 4),
    (3, "TW-03", 4, 7),
    (4, "TW-04", 4, 8),
]
ROUNDS = int(os.environ.get("RACE_ROUNDS", "4"))


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _request(base: str, path: str, body: dict, token: str | None, method: str = "POST"):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Token"] = token
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except json.JSONDecodeError:
            return e.code, {"error": raw or f"HTTP {e.code}"}


def main() -> int:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    os.environ["ROPEYARD_DB"] = tmp.name

    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    config = uvicorn.Config("app:app", host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/health", timeout=2)
            break
        except Exception:
            time.sleep(0.1)

    failures: list[str] = []
    try:
        _, login = _request(base, "/api/login", {"username": "foreman", "password": "rope-demo"}, None)
        token = login["token"]

        for rnd in range(ROUNDS):
            machine_id, machine_code, lot_id, spool_id = ROUND_MACHINES[rnd % len(ROUND_MACHINES)]
            conn = sqlite3.connect(tmp.name)
            now = datetime.now(timezone.utc)
            conn.execute(
                "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
                "VALUES(?,?,?,?,?)",
                (f"S-RACES-{rnd}-A", "甲班", machine_code,
                 _iso(now - timedelta(hours=1)), _iso(now + timedelta(hours=3))),
            )
            conn.execute(
                "INSERT INTO shift_roster(shift_code,crew,machine_code,starts_at,ends_at) "
                "VALUES(?,?,?,?,?)",
                (f"S-RACES-{rnd}-B", "乙班", machine_code,
                 _iso(now - timedelta(minutes=30)), _iso(now + timedelta(hours=2))),
            )
            conn.commit()
            conn.close()

            barrier = threading.Barrier(2)
            results: dict = {}
            code_x, code_y = f"RUN-RACES-{rnd}-X", f"RUN-RACES-{rnd}-Y"

            def hit(tag: str, run_code: str) -> None:
                barrier.wait()
                code, payload = _request(
                    base,
                    "/api/twist/runs",
                    {
                        "run_code": run_code,
                        "machine_id": machine_id,
                        "lot_id": lot_id,
                        "target_tpi": 8.5,
                        "spool_ids": [spool_id],
                    },
                    token,
                )
                results[tag] = (code, payload)

            t1 = threading.Thread(target=hit, args=("X", code_x))
            t2 = threading.Thread(target=hit, args=("Y", code_y))
            t1.start()
            t2.start()
            t1.join()
            t2.join()

            codes = sorted(results[k][0] for k in results)
            if codes != [200, 400]:
                failures.append(f"轮{rnd}: 期望[200,400] 实际{codes} {results}")
                continue
            loser_payload = next(p for c, p in results.values() if c == 400)
            msg = loser_payload.get("error", "")
            if "重叠" not in msg and "锁" not in msg:
                failures.append(f"轮{rnd}: 败方拒绝信息不符 {loser_payload}")

            conn = sqlite3.connect(tmp.name)
            landed = conn.execute(
                "SELECT COUNT(*) AS c FROM twist_runs WHERE run_code IN (?,?)",
                (code_x, code_y),
            ).fetchone()[0]
            if landed != 1:
                failures.append(f"轮{rnd}: 两机次号应恰有一笔落库，实际{landed}")
            locks_left = conn.execute(
                "SELECT COUNT(*) AS c FROM yard_locks WHERE lock_key=?",
                (f"shift-machine:{machine_code}",),
            ).fetchone()[0]
            if locks_left != 0:
                failures.append(f"轮{rnd}: 令牌残留 {locks_left}")

            _, board_resp = _request(base, "/api/twist/board", None, token, method="GET")
            guard = next(
                g for g in board_resp["data"]["shift_guards"] if g["machine_code"] == machine_code
            )
            if not guard["blocked"]:
                failures.append(f"轮{rnd}: 看板未将重叠机台 {machine_code} 标记为 blocked")
            conn.close()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        Path(tmp.name).unlink(missing_ok=True)

    if failures:
        print("race_ry_f14_shift 失败：")
        for f in failures:
            print(" -", f)
        return 1
    print(f"race_ry_f14_shift 通过：{ROUNDS} 轮并发，每轮恰一笔正式机次落库、败方 400、无令牌残留。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
