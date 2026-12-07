# SPDX-License-Identifier: GPL-3.0-or-later
"""Проверка целостности установленных файлов."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from redragon_m602ks.integrity import check  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestIntegrity(unittest.TestCase):
    def test_detects_change_and_extra(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pkg").mkdir()
            file = root / "pkg" / "mod.py"
            file.write_text("x = 1\n")
            manifest = {
                "format": "redragon-integrity-v1",
                "app": "test",
                "files": {"pkg/mod.py": sha(file)},
            }
            (root / "integrity.json").write_text(json.dumps(manifest))
            self.assertTrue(check(root)[0])
            file.write_text("x = 2\n")
            ok, message = check(root)
            self.assertFalse(ok)
            self.assertIn("pkg/mod.py", message)
            file.write_text("x = 1\n")
            (root / "pkg" / "evil.py").write_text("bad\n")
            ok, message = check(root)
            self.assertFalse(ok)
            self.assertIn("лишний", message)

    def test_missing_manifest_is_development(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok, message = check(tmp)
            self.assertTrue(ok)
            self.assertIn("разработки", message)
