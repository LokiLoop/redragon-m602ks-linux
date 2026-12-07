# SPDX-License-Identifier: GPL-3.0-or-later
"""Настройки указателя GNOME через GSettings.

Это те же параметры, что открываются в «Настройки → Мышь и сенсорная
панель». Они не хранятся в мыши, но официальная программа тоже показывает
их на вкладке «Дополнительно».
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

SCHEMA = "org.gnome.desktop.peripherals.mouse"


def _run(args: list[str]) -> str | None:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=5)
        if p.returncode == 0:
            return p.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def _get(key: str, default: str = "") -> str:
    out = _run(["gsettings", "get", SCHEMA, key])
    return out if out is not None else default


def _set(key: str, value: str) -> bool:
    try:
        p = subprocess.run(["gsettings", "set", SCHEMA, key, value],
                           capture_output=True, text=True, timeout=5)
        return p.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _parse_double(text: str, default: float) -> float:
    try:
        return float(text.replace(",", "."))
    except (TypeError, ValueError):
        return default


@dataclass
class PointerSettings:
    sensitivity: float = 0.0
    accel_profile: str = "default"      # default | flat | adaptive | custom
    double_click: int = 400
    natural_scroll: bool = False
    left_handed: bool = False
    middle_click_emulation: bool = False
    scroll_emulation_button: int = 0
    scroll_emulation_lock: bool = False

    @classmethod
    def load(cls) -> "PointerSettings":
        return cls(
            sensitivity=_parse_double(_get("speed", "0.0"), 0.0),
            accel_profile=_get("accel-profile", "'default'").strip("'"),
            double_click=int(_parse_double(_get("double-click", "400"), 400)),
            natural_scroll=_get("natural-scroll", "false") == "true",
            left_handed=_get("left-handed", "false") == "true",
            middle_click_emulation=(
                _get("middle-click-emulation", "false") == "true"),
            scroll_emulation_button=int(_parse_double(
                _get("scroll-wheel-emulation-button", "0"), 0)),
            scroll_emulation_lock=(
                _get("scroll-wheel-emulation-button-lock", "false") == "true"),
        )

    def save(self) -> None:
        _set("speed", f"{self.sensitivity:.3f}")
        _set("accel-profile", f"'{self.accel_profile}'")
        _set("double-click", str(int(self.double_click)))
        _set("natural-scroll", "true" if self.natural_scroll else "false")
        _set("left-handed", "true" if self.left_handed else "false")
        _set("middle-click-emulation",
             "true" if self.middle_click_emulation else "false")
        _set("scroll-wheel-emulation-button",
             str(int(self.scroll_emulation_button)))
        _set("scroll-wheel-emulation-button-lock",
             "true" if self.scroll_emulation_lock else "false")

    def reset(self) -> None:
        self.sensitivity = 0.0
        self.accel_profile = "default"
        self.double_click = 400
        self.natural_scroll = False
        self.left_handed = False
        self.middle_click_emulation = False
        self.scroll_emulation_button = 0
        self.scroll_emulation_lock = False
        self.save()
