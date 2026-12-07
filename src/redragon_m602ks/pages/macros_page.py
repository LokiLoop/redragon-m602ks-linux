# SPDX-License-Identifier: GPL-3.0-or-later
"""Вкладка «Макросы»: запись, редактирование и назначение на кнопки."""

from __future__ import annotations

import json
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from ..constants import BUTTON_LABELS, key_display  # noqa: E402
from ..device import read_json_file  # noqa: E402
from ..protocol import (  # noqa: E402
    ButtonAction,
    Macro,
    MacroEvent,
    ProfileConfig,
)
from ..ui_utils import (  # noqa: E402
    choose_open_file,
    choose_save_file,
    confirm,
    toast,
)


class MacroRecordDialog(Adw.Dialog):
    """Захват клавиш в фокусе диалога. Работает без доступа к /dev/input."""

    def __init__(self, parent: Gtk.Widget, on_done):
        super().__init__(title="Запись макроса", content_width=520,
                         content_height=560)
        self.on_done = on_done
        self.events: list[MacroEvent] = []
        self.last_ns = time.monotonic_ns()
        self.down: set[str] = set()
        self.set_can_close(False)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        stop = Gtk.Button(label="Остановить")
        stop.add_css_class("suggested-action")
        stop.connect("clicked", self._stop)
        header.pack_end(stop)
        cancel = Gtk.Button(label="Отмена")
        cancel.add_css_class("flat")
        cancel.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel)
        toolbar.add_top_bar(header)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(10)
        box.set_margin_bottom(10)
        box.set_margin_start(10)
        box.set_margin_end(10)
        info = Gtk.Label(
            label="Нажимайте клавиши или кнопки мыши. Паузы записываются "
                  "автоматически. Нажмите «Остановить», когда закончите.",
            wrap=True, xalign=0)
        info.add_css_class("dim-label")
        box.append(info)
        self.count = Gtk.Label(label="Событий: 0", xalign=0)
        self.count.add_css_class("heading")
        box.append(self.count)
        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.add_css_class("boxed-list")
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(self.listbox)
        box.append(scrolled)
        toolbar.set_content(box)
        self.set_child(toolbar)

        controller = Gtk.EventControllerKey()
        controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        controller.connect("key-pressed", self._key_down)
        controller.connect("key-released", self._key_up)
        # Контроллер на самом диалоге ловит клавиши с любого дочернего
        # виджета (кнопка «Остановить», список событий и т.п.).
        self.add_controller(controller)
        GLib.idle_add(self.grab_focus)

    def _append(self, kind: str, name: str):
        if len(self.events) >= 168:
            return
        now = time.monotonic_ns()
        delay = max(1, min(255, (now - self.last_ns) // 1_000_000))
        self.last_ns = now
        ev = MacroEvent(kind, name, delay)
        self.events.append(ev)
        row = Adw.ActionRow(title=ev.display(), subtitle=f"задержка {delay} мс")
        self.listbox.append(row)
        self.count.set_text(f"Событий: {len(self.events)}")
        if len(self.events) >= 168:
            self.count.set_text("Событий: 168 (максимум)")

    def _key_down(self, _c, keyval, _keycode, state):
        name = Gdk.keyval_name(keyval)
        if name in self.down:
            return True
        self.down.add(name)
        self._append("key_down", name)
        return True

    def _key_up(self, _c, keyval, _keycode, state):
        name = Gdk.keyval_name(keyval)
        if name in self.down:
            self.down.discard(name)
            self._append("key_up", name)
        return True

    def _stop(self, _b):
        self.on_done(self.events)
        self.close()


class MacrosPage(Gtk.Box):
    def __init__(self, window):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.window = window
        self.profile: ProfileConfig | None = None
        self.selected: int | None = None

        self.paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        self.paned.set_position(310)
        self.paned.set_shrink_start_child(False)
        self.paned.set_resize_start_child(False)
        self.append(self.paned)

        # ---- левая панель
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        left.set_size_request(280, -1)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        head.set_margin_top(12)
        head.set_margin_bottom(6)
        head.set_margin_start(12)
        head.set_margin_end(12)
        title = Gtk.Label(label="Макросы", xalign=0)
        title.add_css_class("title-4")
        title.set_hexpand(True)
        head.append(title)
        add = Gtk.Button(icon_name="list-add-symbolic")
        add.add_css_class("flat")
        add.set_tooltip_text("Новый макрос")
        add.connect("clicked", self._add)
        head.append(add)
        imp = Gtk.Button(icon_name="document-open-symbolic")
        imp.add_css_class("flat")
        imp.set_tooltip_text("Импорт макроса")
        imp.connect("clicked", self._import)
        head.append(imp)
        left.append(head)

        self.listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.listbox.add_css_class("navigation-sidebar")
        self.listbox.connect("row-selected", self._row_selected)
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(self.listbox)
        left.append(scrolled)

        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bottom.set_margin_top(6)
        bottom.set_margin_bottom(12)
        bottom.set_margin_start(12)
        bottom.set_margin_end(12)
        dup = Gtk.Button(label="Дублировать")
        dup.add_css_class("flat")
        dup.connect("clicked", self._duplicate)
        bottom.append(dup)
        dele = Gtk.Button(label="Удалить")
        dele.add_css_class("flat")
        dele.add_css_class("destructive-action")
        dele.connect("clicked", self._delete)
        bottom.append(dele)
        left.append(bottom)
        self.paned.set_start_child(left)

        # ---- правая панель
        self.editor_host = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.paned.set_end_child(self.editor_host)
        self._show_empty()

    # ------------------------------------------------------------------
    def load(self, profile: ProfileConfig):
        self.profile = profile
        self._ensure_placeholders()
        self._rebuild_list()
        if self.profile.macros:
            if self.selected not in self.profile.macros:
                self.selected = sorted(self.profile.macros)[0]
            self._select(self.selected)
        else:
            self.selected = None
            self._show_empty()

    def refresh(self):
        if self.profile is not None:
            self.load(self.profile)

    def _ensure_placeholders(self):
        assert self.profile is not None
        for action in self.profile.buttons:
            if action.kind == "macro" and action.macro_index not in self.profile.macros:
                self.profile.macros[action.macro_index] = Macro(
                    name=f"Макрос №{action.macro_index}",
                    index=action.macro_index,
                    mode=max(1, action.macro_mode),
                    option=max(1, action.macro_option),
                    unknown=True,
                )

    def _rebuild_list(self):
        while (c := self.listbox.get_first_child()) is not None:
            self.listbox.remove(c)
        self._list_rows: dict[int, Adw.ActionRow] = {}
        if self.profile is None:
            return
        for idx in sorted(self.profile.macros):
            m = self.profile.macros[idx]
            subtitle = ("содержимое записано в Windows и недоступно для чтения"
                        if m.unknown else f"{len(m.events)} событий")
            row = Adw.ActionRow(title=m.name, subtitle=subtitle)
            row._idx = idx  # type: ignore[attr-defined]
            self.listbox.append(row)
            self._list_rows[idx] = row
            if idx == self.selected:
                self.listbox.select_row(row)

    def _row_selected(self, _l, row):
        if row is None:
            return
        self.selected = getattr(row, "_idx", None)
        if self.selected is not None:
            self._select(self.selected)

    def _select(self, idx: int):
        assert self.profile is not None
        self.selected = idx
        macro = self.profile.macros.get(idx)
        if macro is None:
            self._show_empty()
            return
        self._build_editor(macro)

    def _show_empty(self):
        while (c := self.editor_host.get_first_child()) is not None:
            self.editor_host.remove(c)
        page = Adw.StatusPage(
            icon_name="input-keyboard-symbolic",
            title="Нет макросов",
            description="Создайте макрос, запишите последовательность клавиш "
                        "и назначьте его на любую кнопку мыши.",
        )
        btn = Gtk.Button(label="Создать макрос")
        btn.add_css_class("suggested-action")
        btn.set_halign(Gtk.Align.CENTER)
        btn.connect("clicked", self._add)
        page.set_child(btn)
        self.editor_host.append(page)

    # ------------------------------------------------------------------
    def _free_index(self) -> int | None:
        assert self.profile is not None
        base = self.profile.index * 60 + 1
        used = set(self.profile.macros)
        for i in range(base, base + 60):
            if i not in used:
                return i
        for i in range(1, 256):
            if i not in used:
                return i
        return None

    def _add(self, _b=None):
        if self.profile is None:
            return
        idx = self._free_index()
        if idx is None:
            toast(self.window, "Свободных номеров макросов больше нет")
            return
        name = f"Макрос {len(self.profile.macros) + 1}"
        m = Macro(name=name, index=idx)
        self.profile.macros[idx] = m
        self.profile.mark_macro(idx)
        self.selected = idx
        self._rebuild_list()
        self._select(idx)
        self.window.note_macro_changed()

    def _duplicate(self, _b=None):
        if self.profile is None or self.selected is None:
            return
        src = self.profile.macros.get(self.selected)
        if src is None:
            return
        idx = self._free_index()
        if idx is None:
            return
        import copy
        m = copy.deepcopy(src)
        m.index = idx
        m.name = f"{src.name} (копия)"
        m.unknown = False
        self.profile.macros[idx] = m
        self.profile.mark_macro(idx)
        self.selected = idx
        self._rebuild_list()
        self._select(idx)
        self.window.note_macro_changed()

    def _delete(self, _b=None):
        if self.profile is None or self.selected is None:
            return
        idx = self.selected
        macro = self.profile.macros.get(idx)
        if macro is None:
            return

        def do_delete():
            self.profile.macros.pop(idx, None)
            self.profile.macros_dirty.discard(idx)
            for i, a in enumerate(self.profile.buttons):
                if a.kind == "macro" and a.macro_index == idx:
                    self.profile.buttons[i] = ButtonAction("none")
            self.profile.mark_buttons()
            self.window.note_buttons_changed()
            self.selected = None
            self.load(self.profile)
            self.window.note_macro_changed()

        confirm(self.window, "Удалить макрос?",
                f"«{macro.name}» будет удалён из профиля. Если он назначен "
                "на кнопку, кнопка будет отключена.",
                "Удалить", do_delete)

    # ------------------------------------------------------------------
    def _build_editor(self, macro: Macro):
        while (c := self.editor_host.get_first_child()) is not None:
            self.editor_host.remove(c)
        page = Adw.PreferencesPage()
        page.set_margin_top(0)

        if macro.unknown:
            warn = Adw.PreferencesGroup()
            warn_row = Adw.ActionRow(
                title="Содержимое не прочитано",
                subtitle="Этот макрос записан в Windows. Мышь не отдаёт "
                         "содержимое макросов, поэтому при сохранении он "
                         "будет перезаписан новыми событиями.")
            warn_row.set_activatable(False)
            warn_row.add_prefix(Gtk.Image.new_from_icon_name(
                "dialog-warning-symbolic"))
            warn.add(warn_row)
            page.add(warn)

        group = Adw.PreferencesGroup(title="Макрос")
        name_row = Adw.EntryRow(title="Название")
        name_row.set_show_apply_button(False)
        name_row.set_text(macro.name)

        def name_changed(row: Adw.EntryRow):
            macro.name = row.get_text() or "Макрос"
            self.profile.mark_macro(macro.index)
            self.window.note_macro_changed()
            list_row = getattr(self, "_list_rows", {}).get(macro.index)
            if list_row is not None:
                list_row.set_title(macro.name)

        name_row.connect("changed", name_changed)
        group.add(name_row)

        mode_row = Adw.ComboRow(title="Поведение")
        mode_row.set_model(Gtk.StringList.new([
            "Повторить N раз",
            "До нажатия клавиши",
            "Пока кнопка нажата",
        ]))
        mode_map = [1, 2, 4]
        mode_row.set_selected(mode_map.index(macro.mode) if macro.mode in mode_map else 0)

        option_row = Adw.SpinRow.new_with_range(1, 255, 1)
        option_row.set_title("Количество повторов")
        option_row.set_value(max(1, macro.option))
        option_row.set_visible(macro.mode == 1)

        def mode_changed(row: Adw.ComboRow, _p):
            idx = row.get_selected()
            macro.mode = mode_map[idx] if 0 <= idx < len(mode_map) else 1
            option_row.set_visible(macro.mode == 1)
            self._sync_macro_to_buttons(macro)
            self.profile.mark_macro(macro.index)
            self.window.note_macro_changed()

        mode_row.connect("notify::selected", mode_changed)
        group.add(mode_row)

        def option_changed(row: Adw.SpinRow, _p):
            macro.option = int(row.get_value())
            self._sync_macro_to_buttons(macro)
            self.profile.mark_macro(macro.index)
            self.window.note_macro_changed()

        option_row.connect("notify::value", option_changed)
        group.add(option_row)
        page.add(group)

        events_group = Adw.PreferencesGroup(
            title="События",
            description="Задержка указана в миллисекундах перед событием. "
                        "Максимум — 168 событий.",
        )
        self._event_rows = []
        for i, ev in enumerate(macro.events):
            row = Adw.ActionRow(title=ev.display(),
                                subtitle=f"задержка {ev.delay} мс")
            spin = Gtk.SpinButton.new_with_range(1, 255, 1)
            spin.set_value(max(1, ev.delay))
            spin.set_valign(Gtk.Align.CENTER)
            spin.set_tooltip_text("Задержка, мс")
            spin.connect("value-changed", self._delay_changed, ev, row)
            row.add_suffix(spin)
            dele = Gtk.Button(icon_name="user-trash-symbolic")
            dele.add_css_class("flat")
            dele.set_valign(Gtk.Align.CENTER)
            dele.connect("clicked", self._delete_event, macro, i)
            row.add_suffix(dele)
            events_group.add(row)
            self._event_rows.append(row)
        if not macro.events:
            hint = Adw.ActionRow(
                title="Пока нет событий",
                subtitle="Нажмите «Записать» или добавьте паузу.",
            )
            hint.set_activatable(False)
            events_group.add(hint)
        page.add(events_group)

        actions = Adw.PreferencesGroup(title="Действия")
        rec = Adw.ButtonRow(title="Записать макрос")
        rec.set_end_icon_name("media-record-symbolic")
        rec.connect("activated", self._record, macro)
        actions.add(rec)
        pause = Adw.ButtonRow(title="Добавить паузу")
        pause.set_end_icon_name("appointment-new-symbolic")
        pause.connect("activated", self._add_pause, macro)
        actions.add(pause)
        clear = Adw.ButtonRow(title="Очистить события")
        clear.set_end_icon_name("edit-clear-symbolic")
        clear.connect("activated", self._clear, macro)
        actions.add(clear)
        assign = Adw.ButtonRow(title="Назначить на кнопку мыши")
        assign.set_end_icon_name("input-mouse-symbolic")
        assign.connect("activated", self._assign, macro)
        actions.add(assign)
        export = Adw.ButtonRow(title="Экспортировать макрос…")
        export.set_end_icon_name("document-save-symbolic")
        export.connect("activated", self._export, macro)
        actions.add(export)
        page.add(actions)

        self.editor_host.append(page)

    def _delay_changed(self, spin: Gtk.SpinButton, ev: MacroEvent, row):
        ev.delay = int(spin.get_value())
        row.set_subtitle(f"задержка {ev.delay} мс")
        if self.profile and self.selected is not None:
            self.profile.mark_macro(self.selected)
            self.window.note_macro_changed()

    def _delete_event(self, _b, macro: Macro, index: int):
        if 0 <= index < len(macro.events):
            macro.events.pop(index)
            self.profile.mark_macro(macro.index)
            self.window.note_macro_changed()
            self._build_editor(macro)

    def _record(self, _row, macro: Macro):
        dialog = MacroRecordDialog(self.window, lambda evs: self._recorded(macro, evs))
        dialog.present(self.window)

    def _recorded(self, macro: Macro, events: list[MacroEvent]):
        macro.events = events
        macro.unknown = False
        if self.profile:
            self.profile.mark_macro(macro.index)
            self.window.note_macro_changed()
        self._build_editor(macro)
        self._rebuild_list()

    def _add_pause(self, _row, macro: Macro):
        dialog = Adw.AlertDialog(heading="Добавить паузу",
                                 body="Введите задержку в миллисекундах.")
        spin = Gtk.SpinButton.new_with_range(1, 255, 1)
        spin.set_value(100)
        spin.set_halign(Gtk.Align.CENTER)
        dialog.set_extra_child(spin)
        dialog.add_response("cancel", "Отмена")
        dialog.add_response("ok", "Добавить")
        dialog.set_default_response("ok")

        def responded(_d, response):
            if response == "ok":
                macro.events.append(MacroEvent("delay", "", int(spin.get_value())))
                self.profile.mark_macro(macro.index)
                self.window.note_macro_changed()
                self._build_editor(macro)
                self._rebuild_list()

        dialog.connect("response", responded)
        dialog.present(self.window)

    def _clear(self, _row, macro: Macro):
        confirm(self.window, "Очистить макрос?",
                "Все события будут удалены.", "Очистить",
                lambda: self._do_clear(macro))

    def _do_clear(self, macro: Macro):
        macro.events.clear()
        self.profile.mark_macro(macro.index)
        self.window.note_macro_changed()
        self._build_editor(macro)
        self._rebuild_list()

    def _assign(self, _row, macro: Macro):
        dialog = Adw.Dialog(title="На какую кнопку назначить?",
                            content_width=420, content_height=560)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)
        lbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        lbox.add_css_class("boxed-list")
        for i, label in enumerate(BUTTON_LABELS):
            row = Adw.ActionRow(title=label,
                                subtitle=self.profile.buttons[i].display())
            row.set_activatable(True)
            row._btn_index = i  # type: ignore[attr-defined]
            lbox.append(row)
        lbox.connect("row-activated", lambda _l, row: self._assign_to(
            macro, getattr(row, "_btn_index"), dialog))
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(lbox)
        box.append(scrolled)
        toolbar.set_content(box)
        dialog.set_child(toolbar)
        dialog.present(self.window)

    def _assign_to(self, macro: Macro, index: int, dialog: Adw.Dialog):
        self.profile.buttons[index] = ButtonAction(
            "macro", macro_index=macro.index, macro_mode=macro.mode,
            macro_option=macro.option)
        self.profile.mark_buttons()
        self.profile.mark_macro(macro.index)
        self.window.note_buttons_changed()
        self.window.note_macro_changed()
        self.window.refresh_main_page()
        dialog.close()
        toast(self.window, f"Макрос назначен: {BUTTON_LABELS[index]}")

    def _sync_macro_to_buttons(self, macro: Macro):
        if self.profile is None:
            return
        changed = False
        for i, a in enumerate(self.profile.buttons):
            if a.kind == "macro" and a.macro_index == macro.index:
                a.macro_mode = macro.mode
                a.macro_option = macro.option
                changed = True
        if changed:
            self.profile.mark_buttons()
            self.window.note_buttons_changed()

    # ------------------------------------------------------------------
    def _export(self, _row, macro: Macro):
        choose_save_file(self.window, "Экспорт макроса",
                         f"{macro.name}.m602macro.json",
                         lambda path: self._do_export(macro, path),
                         )
    def _do_export(self, macro: Macro, path: str):
        data = {
            "format": "redragon-m602ks-macro",
            "version": 1,
            "name": macro.name,
            "mode": macro.mode,
            "option": macro.option,
            "events": [{"kind": e.kind, "code": e.code, "delay": e.delay}
                       for e in macro.events],
        }
        try:
            Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2),
                                  "utf-8")
            toast(self.window, "Макрос экспортирован")
        except OSError as exc:
            toast(self.window, f"Ошибка экспорта: {exc}")

    def _import(self, _b=None):
        choose_open_file(self.window, "Импорт макроса",
                         self._do_import,
                         patterns=["*.json", "*.m602macro.json"])

    def _do_import(self, path: str):
        if self.profile is None:
            return
        try:
            data = read_json_file(path)
            if data.get("format") != "redragon-m602ks-macro":
                raise ValueError("неверный формат")
            idx = self._free_index()
            if idx is None:
                raise ValueError("нет свободного номера макроса")
            evs = [MacroEvent(e.get("kind", "key_down"), e.get("code", ""),
                              max(1, min(255, int(e.get("delay", 1)))))
                   for e in data.get("events", [])]
            mname = str(data.get("name") or "Импортированный макрос")
            macro = Macro(name=mname, index=idx,
                          mode=int(data.get("mode", 1)),
                          option=max(1, min(255, int(data.get("option", 1)))),
                          events=evs[:168])
            self.profile.macros[idx] = macro
            self.profile.mark_macro(idx)
            self.selected = idx
            self._rebuild_list()
            self._select(idx)
            self.window.note_macro_changed()
            toast(self.window, "Макрос импортирован")
        except Exception as exc:  # noqa: BLE001
            toast(self.window, f"Не удалось импортировать: {exc}")
