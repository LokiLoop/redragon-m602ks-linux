# SPDX-License-Identifier: GPL-3.0-or-later
"""Командный интерфейс: диагностика, батарея, копии."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .constants import APP_VERSION, LED_BY_ID
from .device import Device, list_backups, load_backup
from .protocol import (
    GeneralConfig,
    Macro,
    MacroEvent,
    ProfileConfig,
    default_buttons,
    pack_buttons,
    parse_buttons,
)


def selftest() -> int:
    g = GeneralConfig.make_default()
    payload = g.to_payload()
    assert len(payload) == 0x92
    parsed = GeneralConfig.from_payload(payload)
    assert [lv.dpi for lv in parsed.levels if lv.enabled] == [500, 1000, 2000, 3000, 4000]
    assert parsed.rate == 500
    assert parsed.led.effect == 1
    buttons = default_buttons()
    raw = pack_buttons(buttons)
    assert len(raw) == 0x50
    parsed_b = parse_buttons(b"\x08\x12" + b"\x00" * 6 + raw + b"\x00" * 432, 20)
    assert parsed_b[0].kind == "mouse" and parsed_b[0].value == 1
    macro = Macro(name="test", index=3, events=[
        MacroEvent("key_down", "a", 10),
        MacroEvent("key_up", "a", 20),
        MacroEvent("delay", "", 50),
        MacroEvent("key_down", "b", 5),
        MacroEvent("key_up", "b", 5),
    ])
    rep = macro.to_report()
    assert len(rep) == 520
    assert rep[1] == 0x30 and rep[8] == 3 and rep[10] == 4
    print("selftest: OK")
    return 0


def info(args) -> int:
    dev = Device.open()
    try:
        bat = dev.read_battery()
        data = {
            "model": "Redragon M602-KS",
            "path": dev.info.path,
            "vid": f"0x{dev.info.vid:04x}",
            "pid": f"0x{dev.info.pid:04x}",
            "connection": dev.device_info.connection,
            "firmware": dev.firmware,
            "active_profile": dev.active_profile + 1,
            "battery": {
                "percent": bat.percent,
                "charging": bat.charging,
                "wireless": bat.wireless,
                "valid": bat.valid,
            },
            "profiles": {},
        }
        for i in range(3):
            p = dev.read_profile(i, light=(i != dev.active_profile))
            g = p.general
            data["profiles"][str(i + 1)] = {
                "readable": dev.is_readable(i),
                "rate": g.rate if g else None,
                "dpi": [lv.dpi for lv in g.levels if lv.enabled] if g else [],
                "active_dpi": g.active_level + 1 if g else None,
                "led_effect": g.led.effect if g else None,
                "led_name": LED_BY_ID.get(g.led.effect, {}).get("name")
                if g else None,
                "buttons": [a.display() for a in p.buttons],
                "buttons_readable": p.buttons_readable,
                "available": p.available,
                "notes": p.notes,
            }
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print(f"Redragon M602-KS ({data['connection']})")
            print(f"  узел:      {data['path']}")
            print(f"  прошивка:  {data['firmware']}")
            print(f"  профиль:   {data['active_profile']} из 3")
            print(f"  заряд:     {bat.text()}")
            for num, pr in data["profiles"].items():
                print(f"  профиль {num}: "
                      f"{'читается' if pr['readable'] else 'не читается'}")
                if pr["dpi"]:
                    print(f"    DPI:      {pr['dpi']}")
                    print(f"    опрос:    {pr['rate']} Гц")
                    print(f"    подсветка:{pr['led_name']}")
                if not pr["buttons_readable"]:
                    print("    кнопки: прошивка не отдаёт текущую матрицу; "
                          "показаны значения Cfg.ini")
                for n, b in enumerate(pr["buttons"], 1):
                    print(f"    кнопка {n}: {b}")
        return 0
    finally:
        dev.close()


def battery(_args) -> int:
    dev = Device.open()
    try:
        bat = dev.read_battery(retries=5)
        print(f"{bat.text()} (link=0x{bat.link_code:02x})")
        return 0 if bat.valid else 2
    finally:
        dev.close()


def backup(args) -> int:
    dev = Device.open()
    try:
        path = dev.backup("cli")
        print(path)
        return 0
    finally:
        dev.close()


def restore(args) -> int:
    path = Path(args.restore)
    if not path.exists():
        print(f"Файл не найден: {path}", file=sys.stderr)
        return 2
    dev = Device.open()
    try:
        dev.backup("before-cli-restore")
        snaps = load_backup(path)
        for idx in sorted(snaps):
            snap = snaps[idx]
            if snap.general_blob is None and snap.button_blob is None:
                continue
            dev.restore_snapshot(snap)
            print(f"профиль {idx + 1}: восстановлен")
        return 0
    finally:
        dev.close()


def list_cmd(_args) -> int:
    for p in list_backups():
        print(p)
    return 0


def dump_cmd(args) -> int:
    import base64
    from datetime import datetime
    dev = Device.open()
    try:
        data = {
            "format": "redragon-m602ks-dump",
            "created": datetime.now().isoformat(timespec="seconds"),
            "device": {
                "path": dev.info.path,
                "vid": f"0x{dev.info.vid:04x}",
                "pid": f"0x{dev.info.pid:04x}",
                "firmware": dev.firmware,
                "active_profile": dev.active_profile + 1,
            },
            "profiles": {},
        }
        for i in range(3):
            p = dev.read_profile(i, light=(i != dev.active_profile))
            data["profiles"][str(i)] = {
                "available": p.available,
                "general_readable": p.general_readable,
                "buttons_readable": p.buttons_readable,
                "general_blob": base64.b64encode(p.raw_general_blob).decode()
                if p.raw_general_blob else None,
                "button_blob": base64.b64encode(p.raw_button_blob).decode()
                if p.raw_button_blob else None,
                "notes": p.notes,
            }
        Path(args.dump).write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                   "utf-8")
        print(f"Дамп сохранён: {args.dump}")
        return 0
    finally:
        dev.close()


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="redragon-m602ks",
        description="Redragon M602-KS — управление из Linux")
    p.add_argument("--version", action="version",
                   version=f"%(prog)s {APP_VERSION}")
    p.add_argument("--selftest", action="store_true",
                   help="проверить упаковку протокола без мыши")
    p.add_argument("--info", action="store_true",
                   help="показать состояние мыши")
    p.add_argument("--json", action="store_true",
                   help="выводить JSON (с --info)")
    p.add_argument("--battery", action="store_true",
                   help="прочитать заряд")
    p.add_argument("--backup", action="store_true",
                   help="создать резервную копию всех профилей")
    p.add_argument("--restore", metavar="FILE",
                   help="восстановить копию")
    p.add_argument("--list-backups", action="store_true",
                   help="список резервных копий")
    p.add_argument("--dump", metavar="FILE",
                   help="сохранить сырые ответы конфигурации в JSON (для диагностики)")
    p.add_argument("--demo", action="store_true",
                   help="запустить GUI в демонстрационном режиме без мыши")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.selftest:
        return selftest()
    if args.demo:
        import os
        os.environ["REDRAGON_DEMO"] = "1"
        return -1
    try:
        if args.info:
            return info(args)
        if args.battery:
            return battery(args)
        if args.backup:
            return backup(args)
        if args.restore:
            return restore(args)
        if args.list_backups:
            return list_cmd(args)
        if args.dump:
            return dump_cmd(args)
    except Exception as exc:  # noqa: BLE001
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
    return -1  # сигнал: запускать GUI


if __name__ == "__main__":
    raise SystemExit(main())
