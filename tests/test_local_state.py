# SPDX-License-Identifier: GPL-3.0-or-later
"""Локальная копия назначений кнопок и макросов."""

from __future__ import annotations

import sys
import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from redragon_m602ks import device as device_module  # noqa: E402
from redragon_m602ks.device import Device  # noqa: E402
from redragon_m602ks.device import load_backup  # noqa: E402
from redragon_m602ks.protocol import (  # noqa: E402
    ButtonAction,
    GeneralConfig,
    HidrawInfo,
    Macro,
    MacroEvent,
    ProfileConfig,
    default_buttons,
)


class TestLocalProfileMirror(unittest.TestCase):
    def test_roundtrip_buttons_and_macro(self):
        info = HidrawInfo("/dev/hidraw-test", 0x258A, 0x002E,
                          "SinoWealth", 1)
        dev = Device(info, hid=None)
        dev.firmware = "2880"
        profile = ProfileConfig(
            index=1,
            general=GeneralConfig.make_default(),
            buttons=default_buttons(),
            buttons_source="local",
        )
        profile.buttons[1] = ButtonAction("mouse", value=0x02)
        profile.macros[61] = Macro(
            name="Проверка",
            index=61,
            mode=2,
            option=1,
            events=[
                MacroEvent("key_down", "a", 15),
                MacroEvent("key_up", "a", 20),
            ],
        )

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(device_module, "STATE_HOME", Path(tmp)):
                saved = dev._save_local_profile(profile)
                loaded = dev._load_local_profile(1)
                self.assertTrue(saved.exists())
                self.assertIsNotNone(loaded)
                assert loaded is not None
                self.assertEqual(loaded["buttons"][1]["kind"], "mouse")
                self.assertEqual(loaded["buttons"][1]["value"], 0x02)
                self.assertEqual(loaded["macros"]["61"]["name"], "Проверка")
                self.assertEqual(loaded["macros"]["61"]["events"][0]["code"], "a")
                self.assertEqual(profile.buttons_source, "local")

    def test_different_firmware_does_not_load_local_settings(self):
        info = HidrawInfo("/dev/hidraw-test", 0x258A, 0x002E,
                          "SinoWealth", 1)
        dev = Device(info, hid=None)
        dev.firmware = "2880"
        profile = ProfileConfig(index=0, buttons=default_buttons())

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(device_module, "STATE_HOME", Path(tmp)):
                dev._save_local_profile(profile)
                dev.firmware = "9999"
                self.assertIsNone(dev._load_local_profile(0))

    def test_backup_contains_local_button_mirror(self):
        info = HidrawInfo("/dev/hidraw-test", 0x258A, 0x002E,
                          "SinoWealth", 1)
        dev = Device(info, hid=None)
        dev.firmware = "2880"
        profile = ProfileConfig(
            index=0,
            general=GeneralConfig.make_default(),
            buttons=default_buttons(),
            buttons_source="local",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(device_module, "STATE_HOME", Path(tmp)):
                dev._profiles[0] = profile
                for index in (1, 2):
                    dev._profiles[index] = ProfileConfig(
                        index=index,
                        general=GeneralConfig.make_default(),
                        buttons=default_buttons(),
                        available=False,
                    )
                dev._save_local_profile(profile)
                backup = dev.backup("test")
                data = json.loads(backup.read_text("utf-8"))
                mirror = data["profiles"]["0"]["local_state"]
                self.assertEqual(mirror["format"],
                                 "redragon-m602ks-local-profile")
                self.assertEqual(mirror["buttons"][0]["value"], 1)
                restored = load_backup(backup)[0]
                self.assertEqual(
                    restored.local_state["buttons"][0]["value"], 1)


if __name__ == "__main__":
    unittest.main()
