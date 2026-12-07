# SPDX-License-Identifier: GPL-3.0-or-later
"""Компактное окно с ползунком DPI для трея."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402


class DpiPopup(Adw.Window):
    def __init__(self, parent: Gtk.Window | None,
                 get_levels: Callable[[], tuple[list[int], int]],
                 on_change: Callable[[int], None]) -> None:
        application = (parent.get_application() if parent is not None
                       else Gtk.Application.get_default())
        super().__init__(
            application=application,
            transient_for=parent if parent is not None else None,
            modal=False,
            title="Уровень DPI",
            resizable=False,
        )
        self.set_default_size(380, 190)
        self._get_levels = get_levels
        self._on_change = on_change
        self._updating = False
        self._levels: list[int] = []

        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(16)
        box.set_margin_bottom(18)
        box.set_margin_start(20)
        box.set_margin_end(20)

        self.value_label = Gtk.Label(label="— DPI")
        self.value_label.add_css_class("title-1")
        box.append(self.value_label)

        self.scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 4, 1)
        self.scale.set_draw_value(False)
        self.scale.set_hexpand(True)
        self.scale.add_css_class("dpi-scale")
        self.scale.connect("value-changed", self._changed)
        box.append(self.scale)

        marks = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.min_label = Gtk.Label(label="", xalign=0)
        self.max_label = Gtk.Label(label="", xalign=1)
        for label in (self.min_label, self.max_label):
            label.add_css_class("caption")
            label.add_css_class("dim-label")
        self.min_label.set_hexpand(True)
        marks.append(self.min_label)
        marks.append(self.max_label)
        box.append(marks)

        hint = Gtk.Label(
            label="Уровень применяется к мыши сразу",
            xalign=0)
        hint.add_css_class("caption")
        hint.add_css_class("dim-label")
        box.append(hint)

        toolbar.set_content(box)
        self.set_content(toolbar)
        self.refresh()

    def refresh(self) -> None:
        levels, active = self._get_levels()
        if not levels:
            self.close()
            return
        self._updating = True
        try:
            self._levels = list(levels)
            self.scale.set_range(0, len(levels) - 1)
            self.scale.set_increments(1, 1)
            self.scale.set_value(max(0, min(len(levels) - 1, active)))
            self.value_label.set_text(f"{levels[active]} DPI")
            self.min_label.set_text(f"{levels[0]} DPI")
            self.max_label.set_text(f"{levels[-1]} DPI")
        finally:
            self._updating = False

    def _changed(self, scale: Gtk.Scale) -> None:
        if self._updating or not self._levels:
            return
        pos = int(round(scale.get_value()))
        pos = max(0, min(len(self._levels) - 1, pos))
        self.value_label.set_text(f"{self._levels[pos]} DPI")
        self._on_change(pos)
