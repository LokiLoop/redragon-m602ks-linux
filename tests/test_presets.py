# SPDX-License-Identifier: GPL-3.0-or-later
"""Сохранение и загрузка пользовательских профилей Linux."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from redragon_m602ks.device import export_preset, import_preset  # noqa: E402
from redragon_m602ks.protocol import (  # noqa: E402
    GeneralConfig,
    Macro,
    MacroEvent,
    ProfileConfig,
    default_buttons,
)


class TestProfilePresets(unittest.TestCase):
    def test_save_and_load_profile_with_macro(self):
        profile = ProfileConfig(
            index=1,
            name="Игра",
            general=GeneralConfig.make_default(),
            buttons=default_buttons(),
        )
        profile.general.rate = 1000
        profile.buttons[5].value = 2
        profile.macros[61] = Macro(
            name="Прыжок",
            index=61,
            events=[
                MacroEvent("key_down", "space", 10),
                MacroEvent("key_up", "space", 20),
            ],
        )

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game.json"
            export_preset(path, profile)
            general, buttons, macros = import_preset(path)

        self.assertEqual(general.rate, 1000)
        self.assertEqual(buttons[5].value, 2)
        self.assertEqual(macros[61].name, "Прыжок")
        self.assertEqual(macros[61].events[0].code, "space")


if __name__ == "__main__":
    unittest.main()
