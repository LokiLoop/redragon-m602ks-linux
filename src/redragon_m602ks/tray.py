# SPDX-License-Identifier: GPL-3.0-or-later
"""Трей-иконка Redragon M602-KS (отдельный GTK3-процесс).

Основное приложение использует GTK4, а AppIndicator работает только с
GTK3-меню. Поэтому трей живёт в отдельном процессе и общается с
приложением строками JSON: stdin — статус, stdout — команды.
"""

from __future__ import annotations

import json
import sys
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("AyatanaAppIndicator3", "0.1")
from gi.repository import GLib, Gtk  # noqa: E402
from gi.repository import AyatanaAppIndicator3 as AppIndicator  # noqa: E402

APP_TITLE = "Redragon M602-KS"


def _tray_icon() -> str:
    """Иконка мыши в трее (заряд показывается подписью рядом)."""
    theme = Gtk.IconTheme.get_default()
    if theme is not None and theme.has_icon("ru.redragon.M602KS"):
        return "ru.redragon.M602KS"
    return "input-mouse-symbolic"


class Tray:
    def __init__(self) -> None:
        self.status: dict = {}
        self._dpi_signature: tuple | None = None
        self._dpi_buttons: list[Gtk.RadioMenuItem] = []
        self._ignore_dpi_until = 0.0
        self._send_lock = threading.Lock()

        self.indicator = AppIndicator.Indicator.new(
            "redragon-m602ks",
            _tray_icon(),
            AppIndicator.IndicatorCategory.HARDWARE,
        )
        self.indicator.set_title(APP_TITLE)
        self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)

        self.menu = Gtk.Menu()
        self.info_item = Gtk.MenuItem(label=APP_TITLE)
        self.info_item.set_sensitive(False)
        self.menu.append(self.info_item)

        self.battery_item = Gtk.MenuItem(label="Заряд: —")
        self.battery_item.set_sensitive(False)
        self.menu.append(self.battery_item)
        self.menu.append(Gtk.SeparatorMenuItem())

        self.slider_item = Gtk.MenuItem(label="Ползунок DPI…")
        self.slider_item.connect("activate", lambda *_: self.send(
            {"cmd": "slider"}))
        self.menu.append(self.slider_item)

        self.dpi_item = Gtk.MenuItem(label="Уровень DPI")
        self.dpi_menu = Gtk.Menu()
        self.dpi_item.set_submenu(self.dpi_menu)
        self.menu.append(self.dpi_item)
        self.menu.append(Gtk.SeparatorMenuItem())

        self.show_item = Gtk.MenuItem(label="Показать окно")
        self.show_item.connect("activate", lambda *_: self.send(
            {"cmd": "show"}))
        self.menu.append(self.show_item)

        self.quit_item = Gtk.MenuItem(label="Выход")
        self.quit_item.connect("activate", lambda *_: self.send(
            {"cmd": "quit"}))
        self.menu.append(self.quit_item)

        self.menu.show_all()
        self.indicator.set_menu(self.menu)
        self.indicator.set_label("—", "100%")

        self._apply_status({})
        print(json.dumps({"type": "ready"}), flush=True)

    # ------------------------------------------------------------------
    def send(self, message: dict) -> None:
        with self._send_lock:
            try:
                sys.stdout.write(json.dumps(message) + "\n")
                sys.stdout.flush()
            except OSError:
                pass

    def _apply_status(self, status: dict) -> None:
        self.status = status or {}
        connected = bool(self.status.get("connected"))
        percent = self.status.get("battery")
        charging = bool(self.status.get("charging"))
        dpi_available = bool(
            self.status.get("dpi_available")
            and not self.status.get("busy"))

        if connected and isinstance(percent, int) and 0 < percent <= 100:
            battery_text = f"Заряд: {percent}%"
            if charging:
                battery_text += " (заряжается)"
            label = f"{percent}%"
            description = f"{APP_TITLE} · заряд {percent}%"
        elif connected:
            battery_text = "Заряд: нет данных"
            label = "—"
            description = f"{APP_TITLE} · заряд неизвестен"
        else:
            battery_text = "Мышь не подключена"
            label = "—"
            description = f"{APP_TITLE} · мышь не подключена"

        self.battery_item.set_label(battery_text)
        self.indicator.set_icon_full(_tray_icon(), description)
        self.indicator.set_label(label, "100%")
        try:
            self.indicator.set_title(description)
        except Exception:
            pass

        levels = [int(v) for v in self.status.get("levels") or []]
        active = int(self.status.get("active") or 0)
        signature = tuple(levels)
        if signature != self._dpi_signature:
            self._rebuild_dpi_menu(levels, active, dpi_available)
            self._dpi_signature = signature
        else:
            # Не пересобираем меню при смене busy/active — иначе DBusMenu
            # меняет id пунктов, и клик может попасть не туда.
            self._ignore_dpi_until = time.monotonic() + 0.2
            for pos, item in enumerate(self._dpi_buttons):
                item.set_sensitive(dpi_available)
                if item.get_active() != (pos == active):
                    item.set_active(pos == active)

        self.dpi_item.set_sensitive(bool(levels) and dpi_available)
        self.slider_item.set_sensitive(bool(levels) and dpi_available)
        return False

    def _rebuild_dpi_menu(self, levels: list[int], active: int,
                          enabled: bool) -> None:
        for child in self.dpi_menu.get_children():
            self.dpi_menu.remove(child)
        self._dpi_buttons = []
        group: Gtk.RadioMenuItem | None = None
        for pos, dpi in enumerate(levels):
            item = Gtk.RadioMenuItem.new_with_label_from_widget(
                group, f"{dpi} DPI")
            if group is None:
                group = item
            item.set_active(pos == active)
            item.set_sensitive(enabled)
            self.dpi_menu.append(item)
            self._dpi_buttons.append(item)
        if not levels:
            empty = Gtk.MenuItem(label="Нет данных")
            empty.set_sensitive(False)
            self.dpi_menu.append(empty)
        self.dpi_menu.show_all()
        # Сигналы подключаем после show_all: GTK при первичном показе
        # может активировать первый radio-пункт.
        self._ignore_dpi_until = time.monotonic() + 0.7
        for pos, item in enumerate(self._dpi_buttons):
            item.connect("activate", self._dpi_clicked, pos)

    def _dpi_clicked(self, _item: Gtk.RadioMenuItem, pos: int) -> None:
        if time.monotonic() < self._ignore_dpi_until:
            return
        # Программная установка активного пункта тоже шлёт activate —
        # не считаем её действием пользователя.
        if pos == int(self.status.get("active", -1)):
            return
        self.send({"cmd": "dpi", "pos": pos})

    # ------------------------------------------------------------------
    def read_stdin(self) -> None:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            GLib.idle_add(self._apply_status, message)
        GLib.idle_add(Gtk.main_quit)


def main() -> int:
    tray = Tray()
    threading.Thread(target=tray.read_stdin, daemon=True).start()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
