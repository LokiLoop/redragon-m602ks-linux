# SPDX-License-Identifier: GPL-3.0-or-later
"""Вкладка «Подсветка»: десять эффектов, скорость, яркость, цвета."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..constants import (  # noqa: E402
    LED_BY_ID,
    LED_DEFAULT_COLORS,
    LED_EDITABLE_COLOR_COUNTS,
    LED_EFFECTS,
)
from ..protocol import GeneralConfig, ProfileConfig  # noqa: E402
from ..ui_utils import ClearablePage, color_button, scale  # noqa: E402
from ..visuals import draw_led_glow, find_mouse_image  # noqa: E402

PRESETS = (
    (255, 0, 0), (255, 64, 0), (255, 128, 0), (255, 255, 0),
    (0, 255, 0), (0, 255, 128), (0, 255, 255), (0, 128, 255),
    (0, 0, 255), (128, 0, 255), (255, 0, 255), (255, 255, 255),
)


class LightingPage(ClearablePage):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.title = "Подсветка"
        self.icon_name = "preferences-desktop-display-symbolic"
        self.profile: ProfileConfig | None = None
        self._rebuilding = False
        self._preview_glow: Gtk.DrawingArea | None = None
        self._animation_started = False

    def load(self, profile: ProfileConfig):
        self.profile = profile
        self._rebuilding = True
        self.clear()
        self._build()
        self._rebuilding = False
        if not self._animation_started:
            self._animation_started = True
            GLib.timeout_add(80, self._animate_preview)

    def _build(self):
        assert self.profile is not None
        general = self.profile.general
        if general is None:
            group = Adw.PreferencesGroup()
            group.add(Adw.ActionRow(title="Нет конфигурации"))
            self.add(group)
            return
        led = general.led
        self._build_preview(general)

        effects = Adw.PreferencesGroup(
            title="Эффект подсветки",
            description="Выберите один из десяти режимов, как в официальной "
                        "программе Redragon.",
        )
        first: Gtk.CheckButton | None = None
        for eff in LED_EFFECTS:
            row = Adw.ActionRow(title=eff["name"], subtitle=eff["hint"])
            cb = Gtk.CheckButton(valign=Gtk.Align.CENTER)
            if first is None:
                first = cb
            else:
                cb.set_group(first)
            cb.set_active(eff["id"] == led.effect)
            cb.connect("toggled", self._effect_toggled, eff["id"])
            row.add_suffix(cb)
            row.set_activatable(True)
            row.connect("activated", lambda _r, eid=eff["id"]: self._select_effect(eid))
            effects.add(row)
        self.add(effects)

        self._build_params(general)

    # ------------------------------------------------------------------
    def _select_effect(self, effect: int):
        if self.profile is None or self.profile.general is None:
            return
        if self.profile.general.led.effect == effect:
            return
        self.profile.general.led.effect = effect
        self.profile.mark_general()
        self.window.note_general_changed()
        self.window.main_page.refresh_mouse_visual()
        self.load(self.profile)

    def _effect_toggled(self, cb: Gtk.CheckButton, effect: int):
        if self._rebuilding or not cb.get_active():
            return
        self._select_effect(effect)

    # ------------------------------------------------------------------
    def _build_params(self, general: GeneralConfig):
        led = general.led
        eff = led.effect
        meta = LED_BY_ID.get(eff, LED_BY_ID[1])
        group = Adw.PreferencesGroup(
            title=f"Параметры: {meta['name']}",
            description=meta["hint"],
        )

        speed, brightness = led.mode(eff)

        if eff not in (4, 10):
            group.add(self._slider_row(
                "Яркость", "0 — выключено, 4 — максимум",
                1, 4, max(1, min(4, brightness)),
                lambda v: self._set_mode(
                    general, eff, speed=general.led.mode(eff)[0],
                    brightness=int(round(v))),
                f"{max(1, min(4, brightness))}/4"))

        if eff not in (10,):
            group.add(self._slider_row(
                "Скорость", "Меньше — быстрее, как в Cfg.ini",
                1, 3, max(1, min(3, speed)),
                lambda v: self._set_mode(
                    general, eff, speed=int(round(v)),
                    brightness=general.led.mode(eff)[1]),
                f"{max(1, min(3, speed))}/3"))

        if eff == 1:
            row = Adw.SwitchRow(title="Случайные цвета",
                                subtitle="Поток меняет цвета случайным образом")
            row.set_active(led.random)
            row.connect("notify::active",
                        lambda r, _p: self._set_random(general, r.get_active()))
            group.add(row)

        colors = led.color_list(eff)
        if meta.get("colors", 0):
            wanted = LED_EDITABLE_COLOR_COUNTS.get(
                eff, int(meta.get("colors", 0)))
            if eff == 3:
                wanted = max(1, min(7, len(colors) or 7))
                count_row = Adw.ComboRow(
                    title="Количество цветов",
                    subtitle="В эффекте «Дыхание» можно задать 1–7 цветов")
                count_row.set_model(Gtk.StringList.new(
                    [str(i) for i in range(1, 8)]))
                count_row.set_selected(wanted - 1)
                count_row.connect(
                    "notify::selected",
                    lambda row, _p: self._set_color_count(
                        general, eff, row.get_selected() + 1),
                )
                group.add(count_row)

            colors_row = Adw.PreferencesRow()
            colors_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            colors_row.set_child(colors_box)
            colors_box.set_margin_top(10)
            colors_box.set_margin_bottom(12)
            colors_box.set_margin_start(12)
            colors_box.set_margin_end(12)
            head = Gtk.Label(label=f"Цвета ({wanted})", xalign=0)
            head.add_css_class("heading")
            colors_box.append(head)
            hint = Gtk.Label(
                label="Нажмите на круг, чтобы изменить конкретный цвет",
                xalign=0)
            hint.add_css_class("caption")
            hint.add_css_class("dim-label")
            colors_box.append(hint)
            flow = Gtk.FlowBox()
            flow.set_selection_mode(Gtk.SelectionMode.NONE)
            flow.set_column_spacing(14)
            flow.set_row_spacing(10)
            flow.set_max_children_per_line(7)
            colors = (colors + [colors[-1] if colors else (255, 255, 255)] * wanted)[:wanted]
            for i in range(wanted):
                box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                box.set_halign(Gtk.Align.CENTER)
                lab = Gtk.Label(label=f"Цвет {i + 1}")
                lab.add_css_class("caption")
                lab.add_css_class("dim-label")
                btn = color_button(colors[i],
                                   lambda rgb, idx=i: self._set_color(general, eff, idx, rgb))
                btn.set_halign(Gtk.Align.CENTER)
                box.append(btn)
                box.append(lab)
                flow.append(box)
            colors_box.append(flow)
            group.add(colors_row)

        if eff in LED_DEFAULT_COLORS:
            presets = Adw.PreferencesRow()
            preset_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            presets.set_child(preset_box)
            preset_box.set_margin_top(10)
            preset_box.set_margin_bottom(12)
            preset_box.set_margin_start(12)
            preset_box.set_margin_end(12)
            phead = Gtk.Label(label="Неоновые цвета", xalign=0)
            phead.add_css_class("heading")
            preset_box.append(phead)
            phint = Gtk.Label(
                label="Выберите цвет для всех слотов этого эффекта",
                xalign=0)
            phint.add_css_class("caption")
            phint.add_css_class("dim-label")
            preset_box.append(phint)
            pbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            pbox.set_halign(Gtk.Align.START)
            for c in PRESETS:
                btn = Gtk.Button()
                btn.set_size_request(30, 30)
                btn.add_css_class("circular")
                btn.add_css_class("neon-color-swatch")
                btn.set_tooltip_text(f"RGB {c[0]}, {c[1]}, {c[2]}")
                from ..ui_utils import set_bg_color
                set_bg_color(btn, c, glow=True)
                btn.connect("clicked", lambda _b, col=c: self._set_all_colors(
                    general, eff, col))
                pbox.append(btn)
            preset_box.append(pbox)
            group.add(presets)

        self.add(group)

    def _slider_row(self, title: str, subtitle: str, minimum: int,
                    maximum: int, value: int, on_change, value_text: str):
        row = Adw.PreferencesRow()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_margin_top(8)
        box.set_margin_bottom(10)
        box.set_margin_start(12)
        box.set_margin_end(12)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        t = Gtk.Label(label=title, xalign=0)
        t.add_css_class("heading")
        head.append(t)
        v = Gtk.Label(label=value_text, xalign=1)
        v.add_css_class("monospace")
        v.set_hexpand(True)
        head.append(v)
        box.append(head)
        if subtitle:
            sub = Gtk.Label(label=subtitle, xalign=0)
            sub.add_css_class("caption")
            sub.add_css_class("dim-label")
            box.append(sub)

        def changed(widget: Gtk.Scale):
            val = int(round(widget.get_value()))
            v.set_text(f"{val}/{maximum}")
            on_change(val)

        s = scale(minimum, maximum, 1, value, lambda _v: None)
        s.connect("value-changed", changed)
        box.append(s)
        row.set_child(box)
        return row

    def _set_mode(self, general: GeneralConfig, eff: int,
                  speed: int, brightness: int):
        if self._rebuilding or self.profile is None:
            return
        general.led.modes[eff] = (max(0, min(3, speed)),
                                  max(0, min(4, brightness)))
        self.profile.mark_general()
        self.window.note_general_changed()
        self.window.main_page.refresh_mouse_visual()

    def _set_random(self, general: GeneralConfig, value: bool):
        if self._rebuilding:
            return
        general.led.random = value
        if self.profile:
            self.profile.mark_general()
            self.window.note_general_changed()
        self.window.main_page.refresh_mouse_visual()

    def _set_color(self, general: GeneralConfig, eff: int, idx: int, rgb):
        if self._rebuilding or self.profile is None:
            return
        colors = list(general.led.color_list(eff))
        wanted = (max(1, len(colors)) if eff == 3 else
                  LED_EDITABLE_COLOR_COUNTS.get(eff, 0))
        while len(colors) < max(wanted, idx + 1):
            colors.append(colors[-1] if colors else (255, 255, 255))
        colors[idx] = rgb
        general.led.colors[eff] = colors
        self.profile.mark_general()
        self.window.note_general_changed()
        # Обновляем предпросмотр без полной перестройки страницы.
        self._refresh_preview(general)
        self.window.main_page.refresh_mouse_visual()

    def _set_all_colors(self, general: GeneralConfig, eff: int, rgb):
        if self._rebuilding or self.profile is None:
            return
        count = (max(1, len(general.led.color_list(eff))) if eff == 3 else
                 LED_EDITABLE_COLOR_COUNTS.get(eff, 1))
        general.led.colors[eff] = [rgb] * count
        self.profile.mark_general()
        self.window.note_general_changed()
        self.window.main_page.refresh_mouse_visual()
        self._reload()

    def _set_color_count(self, general: GeneralConfig, eff: int, count: int):
        if self._rebuilding or self.profile is None or eff != 3:
            return
        colors = list(general.led.color_list(eff))
        colors = (colors + [(255, 255, 255)] * count)[:count]
        general.led.colors[eff] = colors
        self.profile.mark_general()
        self.window.note_general_changed()
        self.window.main_page.refresh_mouse_visual()
        self._reload()

    def _reload(self):
        """Перестроить страницу, сохранив позицию прокрутки."""
        if self.profile is None:
            return
        scrolled = self.get_first_child()
        position = None
        if isinstance(scrolled, Gtk.ScrolledWindow):
            position = scrolled.get_vadjustment().get_value()
        self.load(self.profile)
        if position is None:
            return

        def restore():
            current = self.get_first_child()
            if isinstance(current, Gtk.ScrolledWindow):
                adjustment = current.get_vadjustment()
                top = max(0.0, adjustment.get_upper()
                          - adjustment.get_page_size())
                adjustment.set_value(min(position, top))
            return False

        # Ждём, пока новая раскладка пересчитает высоту страницы.
        GLib.timeout_add(80, restore)

    # ------------------------------------------------------------------
    def _build_preview(self, general: GeneralConfig):
        meta = LED_BY_ID.get(general.led.effect, LED_BY_ID[1])
        group = Adw.PreferencesGroup(
            title="Предпросмотр на мыши",
            description=meta["hint"],
        )
        row = Adw.PreferencesRow()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_halign(Gtk.Align.CENTER)
        box.set_margin_top(8)
        box.set_margin_bottom(10)
        title = Gtk.Label(label=meta["name"])
        title.add_css_class("heading")
        box.append(title)

        image_path = find_mouse_image()
        if image_path is not None:
            overlay = Gtk.Overlay()
            overlay.set_size_request(376, 259)
            picture = Gtk.Picture.new_for_filename(str(image_path))
            picture.set_content_fit(Gtk.ContentFit.CONTAIN)
            picture.set_can_shrink(False)
            picture.set_size_request(376, 259)
            overlay.set_child(picture)
            self._preview_glow = Gtk.DrawingArea()
            self._preview_glow.set_content_width(376)
            self._preview_glow.set_content_height(259)
            self._preview_glow.set_size_request(376, 259)
            self._preview_glow.set_can_target(False)
            self._preview_glow.set_draw_func(
                lambda _a, cr, w, h: draw_led_glow(cr, w, h, general))
            overlay.add_overlay(self._preview_glow)
            box.append(overlay)

        self._preview_box = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self._preview_box.set_homogeneous(True)
        self._preview_box.set_size_request(300, 22)
        box.append(self._preview_box)
        row.set_child(box)
        group.add(row)
        self.add(group)
        self._refresh_preview(general)

    def _animate_preview(self):
        if self._preview_glow is not None and self._preview_glow.get_visible():
            self._preview_glow.queue_draw()
        return True

    def _refresh_preview(self, general: GeneralConfig):
        if not hasattr(self, "_preview_box"):
            return
        while (c := self._preview_box.get_first_child()) is not None:
            self._preview_box.remove(c)
        led = general.led
        colors = led.color_list(led.effect)
        if led.effect == 10:
            colors = [(42, 44, 48)]
        elif led.effect in (1, 4, 5, 8, 9):
            # Для переливов и волн показываем спектр даже если эффект
            # выбирает цвета сам и пользовательская палитра не задаётся.
            colors = list(PRESETS[:8])
        elif led.effect in LED_EDITABLE_COLOR_COUNTS:
            count = (max(1, len(colors)) if led.effect == 3 else
                     LED_EDITABLE_COLOR_COUNTS[led.effect])
            colors = (colors + [colors[-1] if colors else (255, 255, 255)] * count)[:count]
        elif not colors:
            colors = [(120, 120, 120)]
        count = max(1, len(colors))
        colors = (colors * ((count // len(colors)) + 1))[:count]
        from ..ui_utils import set_bg_color
        for c in colors:
            area = Gtk.Box()
            area.set_hexpand(True)
            set_bg_color(area, c)
            self._preview_box.append(area)
        if self._preview_glow is not None:
            self._preview_glow.queue_draw()
