# SPDX-License-Identifier: GPL-3.0-or-later
"""Мелкие помощники для GTK4 / libadwaita."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

RGB = tuple[int, int, int]


class ClearablePage(Adw.PreferencesPage):
    """PreferencesPage, который умеет удалять все добавленные группы."""

    def __init__(self):
        super().__init__()
        self._added: list[Gtk.Widget] = []

    def add(self, child: Gtk.Widget):
        super().add(child)
        self._added.append(child)

    def clear(self):
        for child in self._added:
            try:
                super().remove(child)
            except Exception:
                pass
        self._added.clear()


_PALETTE: tuple[RGB, ...] | None = None


def neon_palette() -> tuple[RGB, ...]:
    """12 основных цветов, которые LED мыши показывает ярко и различимо.

    Любой другой оттенок можно задать ползунками R/G/B — мышь принимает
    полноценный RGB (в официальной программе тоже спектр, а не палитра).
    """
    global _PALETTE
    if _PALETTE is None:
        _PALETTE = (
            (255, 0, 0),      # красный
            (255, 96, 0),     # оранжевый
            (255, 220, 0),    # жёлтый
            (128, 255, 0),    # лайм
            (0, 255, 64),     # зелёный
            (0, 255, 200),    # бирюзовый
            (0, 200, 255),    # голубой
            (0, 96, 255),     # синий
            (96, 0, 255),     # фиолетовый
            (220, 0, 255),    # пурпурный
            (255, 0, 128),    # розовый
            (255, 255, 255),  # белый
        )
    return _PALETTE


def _rgb_text(rgb: RGB) -> str:
    return f"RGB {rgb[0]}, {rgb[1]}, {rgb[2]}"


def _build_color_popover(initial: RGB,
                         apply_color: Callable[..., None]) -> Gtk.Popover:
    pop = Gtk.Popover()
    pop.set_has_arrow(True)
    pop.set_position(Gtk.PositionType.BOTTOM)
    pop.set_autohide(True)

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.set_margin_top(10)
    box.set_margin_bottom(10)
    box.set_margin_start(10)
    box.set_margin_end(10)

    title = Gtk.Label(label="Основные цвета", xalign=0)
    title.add_css_class("heading")
    box.append(title)

    grid = Gtk.Grid(column_spacing=4, row_spacing=4)
    grid.set_halign(Gtk.Align.CENTER)
    for i, color in enumerate(neon_palette()):
        dot = Gtk.Button()
        dot.set_size_request(24, 24)
        dot.add_css_class("circular")
        dot.add_css_class("color-dot")
        dot.set_tooltip_text(_rgb_text(color))
        dot.update_property(
            [Gtk.AccessibleProperty.LABEL], [f"Цвет {_rgb_text(color)}"])
        set_bg_color(dot, color)
        dot.connect(
            "clicked", lambda _b, col=color: apply_color(col, close=True))
        grid.attach(dot, i % 6, i // 6, 1, 1)
    box.append(grid)

    box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

    head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    label = Gtk.Label(label="Свой цвет", xalign=0)
    label.add_css_class("heading")
    head.append(label)
    preview = Gtk.Box()
    preview.set_size_request(24, 24)
    preview.add_css_class("circular")
    preview.add_css_class("color-dot")
    preview.set_hexpand(True)
    preview.set_halign(Gtk.Align.END)
    head.append(preview)
    hex_label = Gtk.Label(label="#000000")
    hex_label.add_css_class("monospace")
    hex_label.add_css_class("caption")
    head.append(hex_label)
    box.append(head)

    current = list(initial)
    scales: list[Gtk.Scale] = []
    values: list[Gtk.Label] = []

    def refresh(*_args):
        color = (round(scales[0].get_value()),
                 round(scales[1].get_value()),
                 round(scales[2].get_value()))
        set_bg_color(preview, color)
        hex_label.set_text(f"#{color[0]:02X}{color[1]:02X}{color[2]:02X}")
        for scale, value_label in zip(scales, values):
            value_label.set_text(str(round(scale.get_value())))
        apply_color(color)

    for name, index in (("R", 0), ("G", 1), ("B", 2)):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        letter = Gtk.Label(label=name, xalign=0)
        letter.set_width_chars(1)
        letter.add_css_class("dim-label")
        row.append(letter)
        scale = Gtk.Scale.new_with_range(
            Gtk.Orientation.HORIZONTAL, 0, 255, 1)
        scale.set_value(current[index])
        scale.set_hexpand(True)
        scale.set_draw_value(False)
        scale.set_round_digits(0)
        scale.add_css_class("color-scale")
        row.append(scale)
        value_label = Gtk.Label(label=str(current[index]))
        value_label.set_width_chars(3)
        value_label.set_xalign(1)
        value_label.add_css_class("monospace")
        value_label.add_css_class("caption")
        row.append(value_label)
        box.append(row)
        scales.append(scale)
        values.append(value_label)

    set_bg_color(preview, initial)
    hex_label.set_text(f"#{initial[0]:02X}{initial[1]:02X}{initial[2]:02X}")

    for scale in scales:
        scale.connect("value-changed", refresh)

    done = Gtk.Button(label="Готово")
    done.add_css_class("suggested-action")
    done.set_halign(Gtk.Align.END)
    done.connect("clicked", lambda _b: pop.popdown())
    box.append(done)

    pop.set_child(box)
    return pop


def color_button(rgb: RGB, on_change: Callable[[RGB], None]) -> Gtk.Button:
    btn = Gtk.Button()
    btn.set_valign(Gtk.Align.CENTER)
    btn.set_size_request(38, 38)
    btn.add_css_class("circular")
    btn.add_css_class("neon-color-swatch")
    btn.update_property(
        [Gtk.AccessibleProperty.LABEL], ["Изменить цвет"])
    btn._rgb = rgb  # type: ignore[attr-defined]
    btn.set_tooltip_text(f"{_rgb_text(rgb)} — нажмите, чтобы изменить")
    set_bg_color(btn, rgb, glow=True)

    popover: dict[str, Gtk.Popover | None] = {"pop": None}

    def apply_color(color: RGB, close: bool = False):
        btn._rgb = color  # type: ignore[attr-defined]
        btn.set_tooltip_text(f"{_rgb_text(color)} — нажмите, чтобы изменить")
        set_bg_color(btn, color, glow=True)
        on_change(color)
        if close and popover["pop"] is not None:
            popover["pop"].popdown()

    def closed(p: Gtk.Popover):
        p.unparent()
        if popover["pop"] is p:
            popover["pop"] = None

    def clicked(_button: Gtk.Button):
        existing = popover["pop"]
        if existing is not None:
            existing.popdown()
            return
        pop = _build_color_popover(btn._rgb, apply_color)  # type: ignore[attr-defined]
        pop.set_parent(btn)
        pop.connect("closed", closed)
        popover["pop"] = pop
        pop.popup()

    btn.connect("clicked", clicked)
    return btn


def linked_toggle_group(labels: list[str], active: int,
                        on_change: Callable[[int], None]) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    box.add_css_class("linked")
    group: list[Gtk.ToggleButton] = []
    for i, label in enumerate(labels):
        b = Gtk.ToggleButton(label=label)
        b.set_active(i == active)
        group.append(b)
        box.append(b)

    def toggled(btn: Gtk.ToggleButton, idx: int):
        if not btn.get_active():
            # Не даём выключить выбранный пункт.
            btn.set_active(True)
            return
        for j, other in enumerate(group):
            if j != idx:
                other.set_active(False)
        on_change(idx)

    for i, b in enumerate(group):
        b.connect("toggled", toggled, i)
    return box


def scale(minimum: float, maximum: float, step: float, value: float,
          on_change: Callable[[float], None]) -> Gtk.Scale:
    s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimum, maximum,
                                 step)
    s.set_value(value)
    s.set_hexpand(True)
    s.set_draw_value(False)
    s.set_round_digits(0)

    def changed(widget: Gtk.Scale):
        on_change(widget.get_value())

    s.connect("value-changed", changed)
    return s


def size_group(child: Gtk.Widget, width: int = 54) -> Gtk.Widget:
    child.set_size_request(width, -1)
    return child


def run_async(fn: Callable[[], Any],
              on_done: Callable[[Any], None],
              on_error: Callable[[Exception], None] | None = None) -> None:
    def worker():
        try:
            result = fn()
        except Exception as exc:  # noqa: BLE001
            if on_error is not None:
                GLib.idle_add(on_error, exc)
            return
        GLib.idle_add(on_done, result)

    threading.Thread(target=worker, daemon=True).start()


def toast(window: Adw.ApplicationWindow, text: str) -> None:
    overlay = getattr(window, "toast_overlay", None)
    if overlay is not None:
        overlay.add_toast(Adw.Toast(title=text, timeout=3))


def error_dialog(parent: Gtk.Widget | None, title: str, text: str) -> None:
    dialog = Adw.AlertDialog(heading=title, body=text)
    dialog.add_response("ok", "Понятно")
    dialog.set_default_response("ok")
    dialog.set_close_response("ok")
    dialog.present(parent)


def confirm(parent: Gtk.Widget | None, title: str, text: str,
            ok_label: str, callback: Callable[[], None]) -> None:
    dialog = Adw.AlertDialog(heading=title, body=text)
    dialog.add_response("cancel", "Отмена")
    dialog.add_response("ok", ok_label)
    dialog.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
    dialog.set_default_response("cancel")
    dialog.set_close_response("cancel")

    def responded(_d, response: str):
        if response == "ok":
            callback()

    dialog.connect("response", responded)
    dialog.present(parent)


def choose_save_file(parent: Gtk.Window, title: str, initial_name: str,
                     on_path: Callable[[str], None]) -> None:
    dialog = Gtk.FileDialog(title=title, initial_name=initial_name)

    def done(d: Gtk.FileDialog, result):
        try:
            gfile = d.save_finish(result)
        except GLib.Error:
            return
        path = gfile.get_path()
        if path:
            on_path(path)

    dialog.save(parent, None, done)


def choose_open_file(parent: Gtk.Window, title: str,
                     on_path: Callable[[str], None],
                     patterns: list[str] | None = None) -> None:
    dialog = Gtk.FileDialog(title=title)
    if patterns:
        filters = Gio.ListStore.new(Gtk.FileFilter)
        for pat in patterns:
            f = Gtk.FileFilter()
            f.set_name(pat)
            f.add_pattern(pat)
            filters.append(f)
        dialog.set_filters(filters)

    def done(d: Gtk.FileDialog, result):
        try:
            gfile = d.open_finish(result)
        except GLib.Error:
            return
        path = gfile.get_path()
        if path:
            on_path(path)

    dialog.open(parent, None, done)


def set_bg_color(widget: Gtk.Widget, rgb: RGB, glow: bool = False) -> None:
    provider = getattr(widget, "_redragon_color_provider", None)
    if provider is None:
        provider = Gtk.CssProvider()
        widget.get_style_context().add_provider(
            provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        widget._redragon_color_provider = provider
    if glow:
        css = (
            "* { "
            f"background-color: rgb({rgb[0]},{rgb[1]},{rgb[2]}); "
            "border: 2px solid alpha(white, 0.9); "
            "border-radius: 999px; padding: 0; "
            f"box-shadow: 0 0 14px 3px alpha(rgb({rgb[0]},{rgb[1]},{rgb[2]}), 0.88); }}"
        )
    else:
        css = (
            "* { "
            f"background-color: rgb({rgb[0]},{rgb[1]},{rgb[2]}); }}"
        )
    try:
        provider.load_from_string(css)
    except AttributeError:  # GTK < 4.12
        provider.load_from_data(css.encode(), -1)


def make_suffix_box(*widgets: Gtk.Widget) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    box.set_valign(Gtk.Align.CENTER)
    for w in widgets:
        box.append(w)
    return box
