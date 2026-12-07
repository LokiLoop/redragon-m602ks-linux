# SPDX-License-Identifier: GPL-3.0-or-later
"""Проверка целостности установленных файлов.

Это не DRM и не «невзламываемая» защита: Python-приложение нельзя сделать
абсолютно неизменяемым. Проверка поднимает планку и не даёт незаметно
подменить установленные модули или подложить лишний файл. Пакетный
менеджер и подпись релиза — основной уровень доверия; этот модуль —
дополнительный контроль при запуске.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

MANIFEST_NAME = "integrity.json"
CHECKER_NAME = "integrity.py"
MAX_MANIFEST = 2 * 1024 * 1024
SKIP_DIRS = {"__pycache__", ".git", "build", "dist", ".mypy_cache",
             ".pytest_cache"}


def _iter_files(root: Path):
    for path in root.rglob("*"):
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


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check(root: str | Path, app_name: str = "Redragon") -> tuple[bool, str]:
    """Проверить манифест. Возвращает (ok, сообщение)."""
    root = Path(root)
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.exists():
        return True, "манифест не найден — режим разработки"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        return False, "integrity.json не является обычным файлом"
    try:
        if manifest_path.stat().st_size > MAX_MANIFEST:
            return False, "integrity.json слишком большой"
        data = json.loads(manifest_path.read_text("utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        return False, f"не удалось прочитать integrity.json: {exc}"
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        return False, "integrity.json не содержит списка файлов"

    expected: set[str] = set()
    for rel, wanted in files.items():
        rel = str(rel)
        expected.add(rel)
        path = root / rel
        try:
            if path.is_symlink() or not path.is_file():
                return False, f"отсутствует файл: {rel}"
            actual = _digest(path)
        except OSError as exc:
            return False, f"не удалось прочитать {rel}: {exc}"
        if actual != wanted:
            return False, f"изменён файл: {rel}"

    actual_files = {str(rel) for _path, rel in _iter_files(root)}
    extra = sorted(actual_files - expected)
    if extra:
        return False, f"лишний файл: {extra[0]}"
    return True, f"{app_name}: целостность подтверждена"


def verify_or_exit(app_name: str, root: str | Path | None = None) -> None:
    if root is None:
        here = Path(__file__).resolve()
        root = here.parent.parent if here.parent.name == "redragon_m602ks" \
            else here.parent
    ok, message = check(root, app_name)
    if ok:
        return
    if os.environ.get("REDRAGON_ALLOW_MODIFIED") == "1":
        print(f"{app_name}: предупреждение — {message}. "
              "Продолжаю из-за REDRAGON_ALLOW_MODIFIED=1.",
              file=sys.stderr)
        return
    print(
        f"{app_name}: целостность установленных файлов нарушена.\n"
        f"{message}\n"
        "Приложение остановлено. Переустановите пакет из официального "
        "релиза. Для разработки: REDRAGON_ALLOW_MODIFIED=1.\n",
        file=sys.stderr,
    )
    raise SystemExit(3)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Проверка целостности")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent))
    parser.add_argument("--app", default="Redragon M602-KS")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    ok, message = check(args.root, args.app)
    print(message)
    return 0 if ok else 3


if __name__ == "__main__":
    raise SystemExit(main())
