# SPDX-License-Identifier: GPL-3.0-or-later
"""Диалоги выбора действий, клавиш и макросов."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from .constants import (
    DPI_ACTIONS,
    HID_USAGE,
    MEDIA_ACTIONS,
    MOUSE_ACTIONS,
    SPECIAL_ACTIONS,
    WEB_ACTIONS,
    key_display,
)
from .protocol import ButtonAction, Macro  # noqa: E402


def _row(title: str, subtitle: str = "", action: ButtonAction | str | None = None):
    row = Adw.ActionRow(title=title, subtitle=subtitle or None)
    row.set_activatable(True)
    row._search_text = f"{title} {subtitle}".lower()  # type: ignore[attr-defined]
    row._action = action  # type: ignore[attr-defined]
    return row


class ButtonActionDialog(Adw.Dialog):
    def __init__(self, profile, on_selected: Callable[[ButtonAction], None]):
        super().__init__(title="Действие кнопки", content_width=560,
                         content_height=680)
        self.profile = profile
        self.on_selected = on_selected

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(True)
        toolbar.add_top_bar(header)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)

        self.search = Gtk.SearchEntry(placeholder_text="Найти действие…")
        self.search.connect("search-changed", lambda *_: self.listbox.invalidate_filter())
        box.append(self.search)

        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.add_css_class("boxed-list")
        self.listbox.set_filter_func(self._filter)
        self.listbox.connect("row-activated", self._activated)
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(self.listbox)
        box.append(scrolled)
        toolbar.set_content(box)
        self.set_child(toolbar)

        self._populate()

    def _filter(self, row: Gtk.ListBoxRow) -> bool:
        text = self.search.get_text().strip().lower()
        if not text:
            return True
        return text in getattr(row, "_search_text", "")

    def _add(self, title: str, subtitle: str, action: ButtonAction | str):
        row = _row(title, subtitle, action)
        self.listbox.append(row)
        return row

    def _populate(self):
        last = None

        def group(title: str):
            nonlocal last
            if last is not None:
                last.set_margin_bottom(12)
            last = Gtk.Label(label=title, xalign=0)
            last.add_css_class("heading")
            last.set_margin_top(12)
            last.set_margin_start(6)
            last.set_margin_bottom(4)
            self.listbox.append(last)

        group("Мышь")
        for key, name in MOUSE_ACTIONS:
            if key == "scrollup":
                a = ButtonAction("wheel", value=1)
            elif key == "scrolldown":
                a = ButtonAction("wheel", value=0xFF)
            elif key in ("dblclick", "rdblclick", "threeclick"):
                # Надёжнее реализовать это штатным макросом из двух/трёх
                # кликов: прошивка гарантированно умеет проигрывать макросы.
                a = ButtonAction("clicks", value={
                    "dblclick": 2, "rdblclick": 2,
                    "threeclick": 3}[key], label=name,
                    media_byte=2 if key == "rdblclick" else 1)
            else:
                from .constants import MOUSE_BIT
                a = ButtonAction("mouse", value=MOUSE_BIT[key])
            self._add(name, "", a)
        self._add("Отключить кнопку", "Кнопка не будет ничего делать",
                  ButtonAction("none"))

        group("Мультимедиа")
        for byte, bit, name in MEDIA_ACTIONS:
            self._add(name, "", ButtonAction("media", media_byte=byte,
                                             media_bit=bit))

        group("Интернет")
        for byte, bit, name in WEB_ACTIONS:
            self._add(name, "", ButtonAction("media", media_byte=byte,
                                             media_bit=bit))

        group("DPI")
        for _t, value, name in DPI_ACTIONS:
            self._add(name, "", ButtonAction("dpi", value=value))
        for dpi in (400, 800, 1200, 1600, 2000, 3200, 4000):
            self._add(f"Зафиксировать DPI {dpi}", "Кнопка-снайпер",
                      ButtonAction("dpi_lock", value=max(1, dpi // 100)))

        group("Профиль и подсветка")
        for _t, value, name in SPECIAL_ACTIONS:
            self._add(name, "", ButtonAction("special", value=value))

        group("Клавиатура и макросы")
        self._add("Комбинация клавиш…", "Назначить клавишу или сочетание",
                  "keyboard")
        self._add("Автоповтор (огонь)", "Повторять левый клик, пока нажата",
                  ButtonAction("repeat", value=1, repeat_delay=5,
                               repeat_count=0))
        if self.profile.macros:
            for idx in sorted(self.profile.macros):
                macro = self.profile.macros[idx]
                self._add(f"Макрос: {macro.name}", f"№{idx}",
                          ButtonAction("macro", macro_index=idx,
                                       macro_mode=macro.mode,
                                       macro_option=macro.option))
        else:
            self._add("Макрос…", "Сначала создайте макрос на вкладке «Макросы»",
                      "macro_empty")

    def _activated(self, _listbox, row):
        action = getattr(row, "_action", None)
        if action is None:
            return
        if action == "keyboard":
            KeyCaptureDialog(self, self._chosen_key)
            return
        if action == "macro_empty":
            return
        if isinstance(action, ButtonAction):
            self.on_selected(action)
            self.close()

    def _chosen_key(self, modifiers: int, usage: int, name: str):
        self.on_selected(ButtonAction("key", value=usage,
                                      modifiers=modifiers))
        self.close()


class KeyCaptureDialog(Adw.Dialog):
    """Захват одной клавиши или комбинации. Работает в фокусе диалога."""

    def __init__(self, parent: Gtk.Widget | None,
                 on_selected: Callable[[int, int, str], None]):
        super().__init__(title="Комбинация клавиш", content_width=460,
                         content_height=300)
        self.on_selected = on_selected
        self.modifiers = 0

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        toolbar.add_top_bar(header)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        box.set_margin_top(30)
        box.set_margin_bottom(24)
        box.set_margin_start(24)
        box.set_margin_end(24)
        box.set_valign(Gtk.Align.CENTER)

        icon = Gtk.Image.new_from_icon_name("input-keyboard-symbolic")
        icon.set_pixel_size(56)
        icon.add_css_class("dim-label")
        box.append(icon)
        self.label = Gtk.Label(label="Нажмите клавишу или комбинацию…",
                               wrap=True, justify=Gtk.Justification.CENTER)
        self.label.add_css_class("title-3")
        box.append(self.label)
        self.hint = Gtk.Label(label="Например: Ctrl + Shift + A\n"
                                    "Escape — отмена",
                              justify=Gtk.Justification.CENTER)
        self.hint.add_css_class("dim-label")
        box.append(self.hint)
        cancel = Gtk.Button(label="Отмена")
        cancel.set_halign(Gtk.Align.CENTER)
        cancel.connect("clicked", lambda *_: self.close())
        box.append(cancel)
        toolbar.set_content(box)
        self.set_child(toolbar)

        controller = Gtk.EventControllerKey()
        controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        controller.connect("key-pressed", self._pressed)
        self.add_controller(controller)
        GLib.idle_add(self.grab_focus)

    def _pressed(self, _c, keyval, _keycode, state):
        name = Gdk.keyval_name(keyval)
        if name == "Escape":
            self.close()
            return True
        if name in ("Control_L", "Control_R", "Shift_L", "Shift_R",
                    "Alt_L", "Alt_R", "Super_L", "Super_R",
                    "Meta_L", "Meta_R"):
            self.modifiers = 0
            if state & Gdk.ModifierType.CONTROL_MASK:
                self.modifiers |= 0x01
            if state & Gdk.ModifierType.SHIFT_MASK:
                self.modifiers |= 0x02
            if state & Gdk.ModifierType.ALT_MASK:
                self.modifiers |= 0x04
            if state & Gdk.ModifierType.SUPER_MASK:
                self.modifiers |= 0x08
            self.label.set_text(f"{key_display(name)}…")
            return True
        usage = HID_USAGE.get(name)
        if usage is None:
            # Попробуем нижний регистр для букв.
            usage = HID_USAGE.get(name.lower())
        if usage is None:
            self.label.set_text(f"Клавиша {name} не поддерживается")
            return True
        mods = 0
        if state & Gdk.ModifierType.CONTROL_MASK:
            mods |= 0x01
        if state & Gdk.ModifierType.SHIFT_MASK:
            mods |= 0x02
        if state & Gdk.ModifierType.ALT_MASK:
            mods |= 0x04
        if state & Gdk.ModifierType.SUPER_MASK:
            mods |= 0x08
        self.on_selected(mods, usage, name)
        self.close()
        return True


class MacroPickerDialog(Adw.Dialog):
    def __init__(self, macros: dict[int, Macro],
                 on_selected: Callable[[Macro], None]):
        super().__init__(title="Выберите макрос", content_width=420,
                         content_height=420)
        self.on_selected = on_selected
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)
        lbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        lbox.add_css_class("boxed-list")
        for idx in sorted(macros):
            m = macros[idx]
            row = Adw.ActionRow(title=m.name, subtitle=f"№{idx} · "
                                                       f"{len(m.events)} событий")
            row.set_activatable(True)
            row._macro = m  # type: ignore[attr-defined]
            lbox.append(row)
        lbox.connect("row-activated", self._activated)
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(lbox)
        box.append(scrolled)
        toolbar.set_content(box)
        self.set_child(toolbar)

    def _activated(self, _l, row):
        m = getattr(row, "_macro", None)
        if m is not None:
            self.on_selected(m)
            self.close()
