"""统计业务源码行数（排除 vendor / 缓存 / Docker / README）。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules", "data"}
SKIP_FILES = {"vue.global.prod.js"}
EXTS = {".py", ".js", ".html", ".css", ".vue"}


def main() -> None:
    total = 0
    by_ext: dict[str, int] = {}
    files = 0
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        if p.name in SKIP_FILES:
            continue
        if p.suffix.lower() not in EXTS:
            continue
        if p.name in {"Dockerfile"}:
            continue
        n = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
        total += n
        by_ext[p.suffix] = by_ext.get(p.suffix, 0) + n
        files += 1
        print(f"{n:5d}  {p.relative_to(ROOT)}")
    print("---")
    print("files", files, "total", total, "by_ext", by_ext)
    print("PASS" if total >= 3000 else "FAIL_LOC")


if __name__ == "__main__":
    main()
