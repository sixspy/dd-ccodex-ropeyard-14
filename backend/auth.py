"""会话与角色。"""
from __future__ import annotations

import secrets
import sqlite3
from typing import Any

from backend.db import row_dict

_SESSIONS: dict[str, dict[str, Any]] = {}


def login(conn: sqlite3.Connection, username: str, password: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT * FROM users WHERE username=? AND password=?",
        (username, password),
    ).fetchone()
    if not row:
        raise PermissionError("账密错误")
    user = row_dict(row)
    assert user is not None
    token = secrets.token_hex(16)
    _SESSIONS[token] = user
    return {"token": token, "user": user}


def logout(token: str) -> None:
    _SESSIONS.pop(token, None)


def current(token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    return _SESSIONS.get(token)


def require(token: str | None, write: bool = False) -> dict[str, Any]:
    user = current(token)
    if not user:
        raise PermissionError("未登录")
    if write and user.get("role") == "只读":
        raise PermissionError("只读账号禁止写入")
    return user
