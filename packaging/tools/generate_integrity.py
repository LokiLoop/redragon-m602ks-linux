#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Создать integrity.json для установленного дерева приложения."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

MANIFEST_NAME = "integrity.json"
CHECKER_NAME = "integrity.py"
SKIP_DIRS = {"__pycache__", ".git", "build", "dist", ".mypy_cache",
             ".pytest_cache"}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def files(root: Path):
    for path in sorted(root.rglob("*")):
        if path.is_dir():
            continue
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if rel == Path(MANIFEST_NAME) or rel == Path(CHECKER_NAME):
            continue
        if path.suffix in (".pyc", ".pyo"):
            continue
        yield path, rel


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", help="каталог установки приложения")
    parser.add_argument("--app", default="Redragon M602-KS")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    entries = {str(rel): digest(path) for path, rel in files(root)}
    data = {
        "format": "redragon-integrity-v1",
        "app": args.app,
        "created": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": entries,
    }
    out = root / MANIFEST_NAME
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                   "utf-8")
    print(f"{out}: {len(entries)} файлов")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
