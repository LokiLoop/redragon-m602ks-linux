# SPDX-License-Identifier: GPL-3.0-or-later
"""Тесты упаковки протокола — без мыши и без root."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from redragon_m602ks.protocol import (  # noqa: E402
    CONFIG_REPORT_SIZE,
    GeneralConfig,
    HidrawDevice,
    Macro,
    MacroEvent,
    ButtonAction,
    default_buttons,
    pack_buttons,
    parse_buttons,
)


class FakeHid(HidrawDevice):
    def __init__(self):
        self.packets = []

    def set_feature(self, report_id, data, size=None):
        self.packets.append((report_id, bytes(data)))


class TestGeneral(unittest.TestCase):
    def test_default_roundtrip(self):
        g = GeneralConfig.make_default()
        payload = g.to_payload()
        self.assertEqual(len(payload), 0x92)
        self.assertEqual(payload[0], 0x64)
        self.assertEqual(payload[0x90], 0xA5)
        p = GeneralConfig.from_payload(payload)
        self.assertEqual([lv.dpi for lv in p.levels if lv.enabled],
                         [500, 1000, 2000, 3000, 4000])
        self.assertEqual(p.rate, 500)
        self.assertEqual(p.led.effect, 1)
        self.assertEqual(len(p.led.color_list(3)), 7)

    def test_dpi_wire_values_from_official_capture(self):
        g = GeneralConfig.make_default()
        payload = g.to_payload()
        # Cfg.ini: 500 -> индекс 1 -> wire 2; 1000 -> 3 -> 4; 2000 -> 7 -> 8;
        # 3000 -> 11 -> 12; 4000 -> 15 -> 16.
        import struct
        vals = [struct.unpack_from("<H", payload, 5 + 2 * i)[0] for i in range(5)]
        self.assertEqual(vals, [2, 4, 8, 12, 16])

    def test_led_offsets(self):
        g = GeneralConfig.make_default()
        payload = g.to_payload()
        # raw 0x3d = эффект 1; raw 0x3e = mode1 (brightness/speed);
        # raw 0x44 = mode3; raw 0x45 = число цветов; raw 0x46 = первый цвет.
        self.assertEqual(payload[0x3D], 1)
        self.assertEqual(payload[0x45], 7)
        self.assertEqual(tuple(payload[0x46:0x49]), (255, 0, 0))
        self.assertEqual(payload[0x90], 0xA5)

    def test_all_breathing_colors_roundtrip(self):
        colors = [
            (255, 0, 0), (255, 128, 0), (255, 255, 0), (0, 255, 0),
            (0, 255, 255), (0, 0, 255), (180, 0, 255),
        ]
        g = GeneralConfig.make_default()
        g.led.effect = 3
        g.led.colors[3] = colors
        payload = g.to_payload()
        self.assertEqual(payload[0x45], 7)
        parsed = GeneralConfig.from_payload(payload)
        self.assertEqual(parsed.led.color_list(3), colors)

    def test_static_effect_writes_all_five_user_colors(self):
        colors = [
            (255, 0, 0), (0, 255, 0), (0, 0, 255),
            (255, 0, 255), (255, 255, 0),
        ]
        g = GeneralConfig.make_default()
        g.led.effect = 6
        g.led.colors[6] = colors
        payload = g.to_payload()
        self.assertEqual(
            [tuple(payload[0x5E + 3*i:0x61 + 3*i]) for i in range(6)],
            colors + [colors[-1]],
        )
        parsed = GeneralConfig.from_payload(payload)
        self.assertEqual(parsed.led.color_list(6), colors)

    def test_disable_levels(self):
        g = GeneralConfig.make_default()
        g.levels[1].enabled = False
        g.active_level = 0
        payload = g.to_payload()
        p = GeneralConfig.from_payload(payload)
        self.assertEqual([lv.dpi for lv in p.levels if lv.enabled],
                         [500, 2000, 3000, 4000])

    def test_cannot_disable_all(self):
        g = GeneralConfig.make_default()
        for lv in g.levels:
            lv.enabled = False
        with self.assertRaises(Exception):
            g.to_payload()


class TestButtons(unittest.TestCase):
    def test_decode_official_records(self):
        blob = bytearray(520)
        blob[0] = 0x08
        blob[1] = 0x12
        records = [b"\x11\x01\x00\x00", b"\x11\x02\x00\x00",
                   b"\x11\x04\x00\x00", b"\x41\x01\x00\x00",
                   b"\x50\x07\x00\x00"]
        for i, r in enumerate(records):
            blob[8 + 4 * i:12 + 4 * i] = r
        parsed = parse_buttons(bytes(blob), 20)
        self.assertEqual(parsed[0].kind, "mouse")
        self.assertEqual(parsed[0].value, 1)
        self.assertEqual(parsed[1].value, 2)
        self.assertEqual(parsed[2].value, 4)
        self.assertEqual(parsed[3].kind, "dpi")
        self.assertEqual(parsed[4].kind, "special")
        self.assertEqual(parsed[4].value, 7)

    def test_pack_buttons(self):
        actions = default_buttons()
        raw = pack_buttons(actions)
        self.assertEqual(len(raw), 0x50)
        self.assertEqual(raw[:4], b"\x11\x01\x00\x00")
        parsed = parse_buttons(b"\x08\x12" + b"\x00" * 6 + raw + b"\x00" * 432,
                               20)
        self.assertEqual(parsed[0].value, 1)
        self.assertEqual(parsed[5].kind, "dpi")

    def test_m602_matrix_map(self):
        from redragon_m602ks.constants import BUTTON_MATRIX_INDEX
        raw = pack_buttons(default_buttons(),
                           matrix_map=BUTTON_MATRIX_INDEX)
        self.assertEqual(raw[0:4], b"\x11\x01\x00\x00")       # left at 0
        self.assertEqual(raw[4:8], b"\x11\x02\x00\x00")       # right at 1
        self.assertEqual(raw[8:12], b"\x11\x04\x00\x00")      # middle at 2
        self.assertEqual(raw[40:44], b"\x00\x00\x00\x00")     # slot 10 unused
        blob = b"\x08\x12" + b"\x00" * 6 + raw + b"\x00" * 432
        parsed = parse_buttons(blob, 20, matrix_map=BUTTON_MATRIX_INDEX)
        self.assertEqual(parsed[0].value, 1)
        self.assertEqual(parsed[1].value, 2)

    def test_left_click_required(self):
        actions = default_buttons()
        actions[0] = ButtonAction("none")
        with self.assertRaises(Exception):
            pack_buttons(actions)


class TestWritePackets(unittest.TestCase):
    def test_general_write_layout(self):
        g = GeneralConfig.make_default()
        body = g.to_payload()
        hid = FakeHid()
        hid.write_config(0x11, body, 0x92)
        rid, packet = hid.packets[-1]
        self.assertEqual(rid, 0x08)
        self.assertEqual(len(packet), CONFIG_REPORT_SIZE)
        self.assertEqual(packet[0], 0x08)
        self.assertEqual(packet[1], 0x11)
        self.assertEqual(packet[2], 0x00)
        self.assertEqual(packet[3], 0x92)
        self.assertEqual(packet[8:8 + 0x92], body)
        self.assertEqual(packet[8], 0x64)

    def test_button_write_layout(self):
        body = pack_buttons(default_buttons())
        hid = FakeHid()
        hid.write_config(0x12, body, 0x50, terminator_at=0x58)
        _rid, packet = hid.packets[-1]
        self.assertEqual(packet[1], 0x12)
        self.assertEqual(packet[3], 0x50)
        self.assertEqual(packet[8:8 + 0x50], body)
        self.assertEqual(packet[0x58], 0xA5)

    def test_macro_layout(self):
        m = Macro(name="t", index=7, events=[
            MacroEvent("key_down", "a", 10),
            MacroEvent("key_up", "a", 20),
        ])
        rep = m.to_report()
        self.assertEqual(len(rep), CONFIG_REPORT_SIZE)
        self.assertEqual(rep[0], 0x08)
        self.assertEqual(rep[1], 0x30)
        self.assertEqual(rep[2], 0x02)
        self.assertEqual(rep[8], 7)
        self.assertEqual(rep[10], 2)
        self.assertEqual(rep[11], 0x50)  # key down
        self.assertEqual(rep[12], 10)
        self.assertEqual(rep[14], 0xD0)  # key up
        self.assertEqual(rep[16], 0x04)  # HID usage 'a'


if __name__ == "__main__":
    unittest.main()
