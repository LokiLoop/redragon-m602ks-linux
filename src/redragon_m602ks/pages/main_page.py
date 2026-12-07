# SPDX-License-Identifier: GPL-3.0-or-later
"""Вкладка «Основные»: DPI, частота опроса, назначение кнопок."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..constants import (  # noqa: E402
    BUTTON_LABELS,
    BUTTON_HOTSPOTS,
    DPI_LADDER,
    MAX_DPI_LEVELS,
    REPORT_RATES,
)
from ..dialogs import ButtonActionDialog  # noqa: E402
from ..protocol import (  # noqa: E402
    ButtonAction,
    DpiLevel,
    GeneralConfig,
    Macro,
    MacroEvent,
    ProfileConfig,
)
from ..ui_utils import (  # noqa: E402
    ClearablePage,
    color_button,
    linked_toggle_group,
    make_suffix_box,
    scale,
)
from ..visuals import draw_led_glow, find_mouse_image  # noqa: E402


class MainPage(ClearablePage):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.title = "Основные"
        self.icon_name = "input-mouse-symbolic"
        self.profile: ProfileConfig | None = None
        self._levels_box: Gtk.Box | None = None
        self._active_combo: Adw.ComboRow | None = None
        self._dpi_rows: list[Adw.ExpanderRow] = []
        self._button_rows: list[Adw.ActionRow] = []
        self._mouse_markers: list[Gtk.Button] = []
        self._mouse_map_status: Gtk.Label | None = None
        self._rebuilding = False
        self._syncing_combo = False
        self._mouse_glow: Gtk.DrawingArea | None = None
        self._mouse_picture: Gtk.Picture | None = None
        self._animation_started = False

    # ------------------------------------------------------------------
    def load(self, profile: ProfileConfig):
        self.profile = profile
        self._rebuilding = True
        self.clear()
        self._build()
        self._rebuilding = False
        if not self._animation_started:
            self._animation_started = True
            GLib.timeout_add(80, self._animate_mouse_glow)

    def _build(self):
        assert self.profile is not None
        general = self.profile.general
        if general is None:
            group = Adw.PreferencesGroup()
            group.add(Adw.ActionRow(title="Нет конфигурации",
                                    subtitle="Устройство не отвечает"))
            self.add(group)
            return

        if not self.profile.available:
            warn = Adw.PreferencesGroup()
            row = Adw.ActionRow(
                title="Этот профиль сейчас недоступен",
                subtitle="Прошивка не вернула его настройки. Чтобы избежать "
                         "перезаписи активного профиля, редактирование и "
                         "сохранение отключены. Подключите мышь в режиме, "
                         "где этот профиль доступен.")
            row.set_activatable(False)
            row.add_prefix(Gtk.Image.new_from_icon_name(
                "dialog-warning-symbolic"))
            warn.add(row)
            self.add(warn)
        else:
            if not self.profile.general_readable:
                info = Adw.PreferencesGroup()
                row = Adw.ActionRow(
                    title="DPI и подсветка не прочитаны",
                    subtitle="Прошивка не вернула данные — показаны "
                             "значения по умолчанию.")
                row.set_activatable(False)
                row.add_prefix(Gtk.Image.new_from_icon_name(
                    "dialog-information-symbolic"))
                info.add(row)
                self.add(info)

            if not self.profile.buttons_readable:
                info = Adw.PreferencesGroup()
                if self.profile.buttons_source == "local":
                    title = "Назначения кнопок из локальной копии"
                    subtitle = (
                        "Показаны назначения из локальной копии; изменения "
                        "в Windows могут отличаться."
                    )
                else:
                    title = "Матрицу кнопок нельзя прочитать"
                    subtitle = (
                        "Ограничение прошивки, а не ошибка. Показан шаблон "
                        "Cfg.ini; перед записью будет подтверждение."
                    )
                row = Adw.ActionRow(title=title, subtitle=subtitle)
                row.set_activatable(False)
                row.add_prefix(Gtk.Image.new_from_icon_name(
                    "dialog-information-symbolic"))
                info.add(row)
                self.add(info)

        # Сначала показываем саму мышь и назначения: это самая понятная
        # отправная точка для нового пользователя. DPI и polling ниже.
        self._build_buttons()
        self._build_dpi(general)
        self._build_rate(general)

    # ------------------------------------------------------------------
    def _build_dpi(self, general: GeneralConfig):
        group = Adw.PreferencesGroup(
            title="Чувствительность (DPI)",
            description="Выберите уровни, которыми можно переключаться кнопкой "
                        "DPI. Нажмите строку уровня, чтобы изменить значение "
                        "или цвет. Настройки сохраняются в мышь.",
        )
        self._active_combo = Adw.ComboRow(title="Активный уровень DPI")
        self._active_combo.connect("notify::selected", self._active_changed)
        group.add(self._active_combo)

        self._dpi_group = group
        self._dpi_rows = []
        for i, level in enumerate(general.levels):
            self._add_level_row(general, i, level)

        add_btn = Adw.ButtonRow(title="Добавить уровень DPI")
        add_btn.set_end_icon_name("list-add-symbolic")
        add_btn.connect("activated", self._add_level)
        group.add(add_btn)
        self._update_active_combo(general)
        self.add(group)

    def _add_level_row(self, general: GeneralConfig, index: int,
                       level: DpiLevel):
        row = Adw.ExpanderRow(title=f"Уровень {index + 1}")
        row.set_subtitle(f"{level.dpi} DPI · {'включён' if level.enabled else 'выключен'}")
        row.set_expanded(index == general.active_level)
        switch = Gtk.Switch(active=level.enabled, valign=Gtk.Align.CENTER)
        col = color_button(level.color,
                           lambda rgb, lv=level, r=row: self._level_color(lv, r, rgb))
        row.add_suffix(make_suffix_box(col, switch))
        row._switch = switch  # type: ignore[attr-defined]
        row._level = level  # type: ignore[attr-defined]
        row._index = index  # type: ignore[attr-defined]

        switch.connect("state-set", self._level_switch, row, general)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        content.set_margin_top(6)
        content.set_margin_bottom(10)
        content.set_margin_start(12)
        content.set_margin_end(12)

        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.append(Gtk.Label(label="DPI", xalign=0))
        val_lbl = Gtk.Label(label=f"{level.dpi}", xalign=1)
        val_lbl.add_css_class("monospace")
        val_lbl.set_hexpand(True)
        head.append(val_lbl)
        content.append(head)
        from ..constants import nearest_dpi_index
        s = scale(0, len(DPI_LADDER) - 1, 1,
                  nearest_dpi_index(level.dpi),
                  lambda v, lv=level, lbl=val_lbl, r=row: self._level_dpi(
                      lv, lbl, r, int(round(v))))
        content.append(s)
        marks = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        marks.append(Gtk.Label(label=f"{DPI_LADDER[0]}", xalign=0))
        mid = Gtk.Label(label=f"{DPI_LADDER[len(DPI_LADDER)//2]}", xalign=0.5)
        mid.set_hexpand(True)
        marks.append(mid)
        marks.append(Gtk.Label(label=f"{DPI_LADDER[-1]}", xalign=1))
        marks.add_css_class("caption")
        marks.add_css_class("dim-label")
        content.append(marks)

        if general.y_axis:
            yhead = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            yhead.append(Gtk.Label(label="Ось Y", xalign=0))
            yval = Gtk.Label(label=f"{level.dpi_y or level.dpi}", xalign=1)
            yval.add_css_class("monospace")
            yval.set_hexpand(True)
            yhead.append(yval)
            content.append(yhead)
            ys = scale(0, len(DPI_LADDER) - 1, 1,
                       nearest_dpi_index(level.dpi_y or level.dpi),
                       lambda v, lv=level, lbl=yval: self._level_dpi_y(
                           lv, lbl, int(round(v))))
            content.append(ys)

        row.add_row(content)
        self._dpi_group.add(row)
        self._dpi_rows.append(row)

    def _update_active_combo(self, general: GeneralConfig):
        if self._active_combo is None:
            return
        enabled = [(i, lv) for i, lv in enumerate(general.levels) if lv.enabled]
        labels = [f"{i + 1}: {lv.dpi} DPI" for i, lv in enabled]
        sel = 0
        for pos, (i, _lv) in enumerate(enabled):
            if i == general.active_level:
                sel = pos
                break
        self._syncing_combo = True
        try:
            self._active_combo.set_model(Gtk.StringList.new(labels or ["—"]))
            self._active_combo.set_selected(sel)
        finally:
            self._syncing_combo = False

    def _active_changed(self, combo: Adw.ComboRow, _pspec):
        if (self._rebuilding or self._syncing_combo
                or self.profile is None or self.profile.general is None):
            return
        general = self.profile.general
        enabled = [i for i, lv in enumerate(general.levels) if lv.enabled]
        sel = combo.get_selected()
        if 0 <= sel < len(enabled):
            general.active_level = enabled[sel]
            self.profile.mark_general()
            self.window.note_general_changed()

    def _level_switch(self, switch: Gtk.Switch, state: bool, row, general):
        if self._rebuilding:
            return False
        level: DpiLevel = row._level
        if not state:
            enabled = sum(1 for lv in general.levels if lv.enabled)
            if enabled <= 1:
                self.window.toast("Нельзя отключить все уровни DPI")
                return True
        level.enabled = state
        if not state and general.active_level == row._index:
            general.active_level = next(
                (i for i, lv in enumerate(general.levels) if lv.enabled), 0)
        self._update_active_combo(general)
        row.set_subtitle(f"{level.dpi} DPI · "
                         f"{'включён' if level.enabled else 'выключен'}")
        self.profile.mark_general()
        self.window.note_general_changed()
        return False

    def _level_dpi(self, level: DpiLevel, label: Gtk.Label,
                   row: Adw.ExpanderRow, idx: int):
        if self._rebuilding or self.profile is None or self.profile.general is None:
            return
        level.dpi = DPI_LADDER[max(0, min(len(DPI_LADDER) - 1, idx))]
        label.set_text(str(level.dpi))
        row.set_subtitle(f"{level.dpi} DPI · "
                         f"{'включён' if level.enabled else 'выключен'}")
        self._update_active_combo(self.profile.general)
        self.profile.mark_general()
        self.window.note_general_changed()

    def _level_dpi_y(self, level: DpiLevel, label: Gtk.Label, idx: int):
        if self._rebuilding:
            return
        level.dpi_y = DPI_LADDER[max(0, min(len(DPI_LADDER) - 1, idx))]
        label.set_text(str(level.dpi_y))
        if self.profile:
            self.profile.mark_general()
            self.window.note_general_changed()

    def _level_color(self, level: DpiLevel, row: Adw.ExpanderRow, rgb):
        if self._rebuilding:
            return
        level.color = rgb
        if self.profile:
            self.profile.mark_general()
            self.window.note_general_changed()

    def _add_level(self, _btn):
        if self.profile is None or self.profile.general is None:
            return
        general = self.profile.general
        if len(general.levels) >= MAX_DPI_LEVELS:
            self.window.toast(f"Максимум {MAX_DPI_LEVELS} уровней DPI")
            return
        general.levels.append(DpiLevel(True, 1000, None, (255, 255, 255)))
        self.profile.mark_general()
        self.window.note_general_changed()
        self.load(self.profile)

    # ------------------------------------------------------------------
    def _build_rate(self, general: GeneralConfig):
        group = Adw.PreferencesGroup(title="Опрос USB")
        row = Adw.ActionRow(
            title="Частота опроса",
            subtitle="Частота обмена мыши с компьютером. 500 Гц — хороший "
                     "баланс; 1000 Гц — минимальная задержка.",
        )
        current = REPORT_RATES.index(general.rate) if general.rate in REPORT_RATES else 2
        group_btn = linked_toggle_group(
            [f"{r} Гц" for r in REPORT_RATES], current,
            lambda idx: self._set_rate(general, REPORT_RATES[idx]))
        row.add_suffix(group_btn)
        group.add(row)
        self.add(group)

    def _set_rate(self, general: GeneralConfig, rate: int):
        if self._rebuilding or self.profile is None:
            return
        general.rate = rate
        self.profile.mark_general()
        self.window.note_general_changed()

    # ------------------------------------------------------------------
    def _build_buttons(self):
        assert self.profile is not None
        self._mouse_markers = []
        self._button_rows = []
        group = Adw.PreferencesGroup(
            title="Назначение кнопок",
            description="Нажмите номер на рисунке или действие в списке.",
        )
        test = Adw.ActionRow(
            title="Проверить кнопки",
            subtitle="Без записи: проверка увидит, на какие нажатия отвечает мышь")
        test_button = Gtk.Button(
            label="Проверить", valign=Gtk.Align.CENTER)
        test_button.connect("clicked", self._test_buttons)
        test.add_suffix(test_button)
        group.add(test)

        picture_row = Adw.PreferencesRow()
        picture_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=6)
        picture_box.set_margin_top(10)
        picture_box.set_margin_bottom(8)
        picture_box.set_margin_start(8)
        picture_box.set_margin_end(8)
        picture_box.set_halign(Gtk.Align.CENTER)
        map_widget = self._build_mouse_map()
        picture_box.append(map_widget)
        self._button_summary = Gtk.Label(
            label="Выберите кнопку на рисунке",
            xalign=0.5,
            wrap=True,
        )
        self._button_summary.add_css_class("dim-label")
        self._mouse_map_status = self._button_summary
        picture_box.append(self._button_summary)
        picture_row.set_child(picture_box)
        group.add(picture_row)

        physical = Adw.ExpanderRow(
            title="Показать назначения",
            subtitle="7 физических кнопок",
        )
        physical.set_expanded(False)
        self._button_rows = []
        for i, action in enumerate(self.profile.buttons):
            if i >= 7:
                continue
            label = BUTTON_LABELS[i]
            row = Adw.ActionRow(title=label, subtitle=action.display())
            btn = Gtk.Button(label="Изменить", valign=Gtk.Align.CENTER)
            btn.add_css_class("flat")
            btn.connect("clicked", self._choose_action, i)
            row.add_suffix(btn)
            physical.add_row(row)
            self._button_rows.append(row)
        group.add(physical)

        if len(self.profile.buttons) > 7:
            extra = Adw.ExpanderRow(
                title="Дополнительные слоты",
                subtitle="Ещё 3 программируемых назначения",
            )
            for i in range(7, min(10, len(self.profile.buttons))):
                row = Adw.ActionRow(
                    title=BUTTON_LABELS[i],
                    subtitle=self.profile.buttons[i].display())
                btn = Gtk.Button(label="Изменить", valign=Gtk.Align.CENTER)
                btn.add_css_class("flat")
                btn.connect("clicked", self._choose_action, i)
                row.add_suffix(btn)
                extra.add_row(row)
                self._button_rows.append(row)
            group.add(extra)
        self.add(group)
        self._update_mouse_glow()

    def _find_mouse_image(self) -> Path | None:
        return find_mouse_image()

    def _build_mouse_map(self) -> Gtk.Widget:
        image_path = self._find_mouse_image()
        if image_path is None:
            fallback = Gtk.Image.new_from_icon_name("input-mouse-symbolic")
            fallback.set_pixel_size(160)
            fallback.set_tooltip_text("Рендер мыши не найден")
            return fallback

        overlay = Gtk.Overlay()
        overlay.set_size_request(376, 259)
        picture = Gtk.Picture.new_for_filename(str(image_path))
        picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        picture.set_can_shrink(False)
        picture.set_size_request(376, 259)
        self._mouse_picture = picture
        overlay.set_child(picture)

        fixed = Gtk.Fixed()
        fixed.set_size_request(376, 259)
        fixed.set_halign(Gtk.Align.CENTER)
        fixed.set_valign(Gtk.Align.CENTER)
        overlay.add_overlay(fixed)

        self._mouse_glow = Gtk.DrawingArea()
        self._mouse_glow.set_content_width(376)
        self._mouse_glow.set_content_height(259)
        self._mouse_glow.set_size_request(376, 259)
        self._mouse_glow.set_draw_func(self._draw_mouse_glow)
        self._mouse_glow.set_can_target(False)
        fixed.put(self._mouse_glow, 0, 0)

        for index, (x, y, width, height) in enumerate(BUTTON_HOTSPOTS):
            if index >= min(7, len(self.profile.buttons)):
                break
            marker = Gtk.Button(label=str(index + 1))
            marker.add_css_class("circular")
            marker.add_css_class("mouse-hotspot")
            marker.set_size_request(width + 7, height + 7)
            marker.set_tooltip_text(
                f"{BUTTON_LABELS[index]}: "
                f"{self.profile.buttons[index].display()}")
            marker.connect("clicked", self._choose_action, index)
            fixed.put(marker, x - 4, y - 4)
            self._mouse_markers.append(marker)

        return overlay

    def _update_mouse_glow(self):
        if self._mouse_glow is None or self.profile is None:
            return
        general = self.profile.general
        visible = bool(general is not None and general.led.effect != 10)
        self._mouse_glow.set_visible(visible)
        self._mouse_glow.queue_draw()

    def _animate_mouse_glow(self):
        if self._mouse_glow is not None and self._mouse_glow.get_visible():
            self._mouse_glow.queue_draw()
        return True

    def _draw_mouse_glow(self, _area, cr, width, height):
        general = self.profile.general if self.profile else None
        draw_led_glow(cr, width, height, general)

    def refresh_mouse_visual(self):
        self._update_mouse_glow()

    def _test_buttons(self, _row):
        self.window.test_button_outputs()

    def _choose_action(self, _btn, index: int):
        if self.profile is None:
            return
        if self._mouse_map_status is not None and index < len(self.profile.buttons):
            self._mouse_map_status.set_text(
                f"{BUTTON_LABELS[index]} — "
                f"{self.profile.buttons[index].display()}")
        if index < len(self._mouse_markers):
            for marker in self._mouse_markers:
                marker.remove_css_class("mouse-hotspot-selected")
            self._mouse_markers[index].add_css_class(
                "mouse-hotspot-selected")
        dialog = ButtonActionDialog(
            self.profile,
            lambda action: self._set_action(index, action))
        dialog.present(self.window)

    def _set_action(self, index: int, action: ButtonAction):
        if self.profile is None:
            return
        if action.kind == "clicks":
            macro_index = self._ensure_click_macro(
                int(action.value), int(action.media_byte or 1))
            action = ButtonAction(
                "macro", macro_index=macro_index, macro_mode=1,
                macro_option=1, label=action.label)
        self.profile.buttons[index] = action
        self.profile.mark_buttons()
        self.window.note_buttons_changed()
        if index < len(self._button_rows):
            self._button_rows[index].set_subtitle(action.display())
        if index < len(self._mouse_markers):
            self._mouse_markers[index].set_tooltip_text(
                f"{BUTTON_LABELS[index]}: {action.display()}")
        if self._mouse_map_status is not None:
            self._mouse_map_status.set_text(
                f"{BUTTON_LABELS[index]} — {action.display()}")
        self.window.refresh_macros_page()

    def _ensure_click_macro(self, count: int, button: int) -> int:
        assert self.profile is not None
        name = {2: "Двойной клик", 3: "Тройной клик"}.get(count, "Клики")
        if button == 2:
            name = "Двойной правый клик"
        for idx, m in self.profile.macros.items():
            if m.name == name:
                return idx
        base = (self.profile.index * 60) + 1
        used = set(self.profile.macros)
        idx = next((i for i in range(base, base + 60) if i not in used),
                   base)
        events: list[MacroEvent] = []
        btn_name = "right" if button == 2 else "left"
        for _ in range(count):
            events.append(MacroEvent("button_down", btn_name, 5))
            events.append(MacroEvent("button_up", btn_name, 5))
        macro = Macro(name=name, index=idx, mode=1, option=1, events=events)
        self.profile.macros[idx] = macro
        self.profile.mark_macro(idx)
        return idx
