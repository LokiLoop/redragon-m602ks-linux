# SPDX-License-Identifier: GPL-3.0-or-later
"""Вкладка «Дополнительно»: устройство, копии, сброс, настройки GNOME."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from ..device import (  # noqa: E402
    Device,
    export_preset,
    import_preset,
    list_backups,
    load_backup,
)
from ..protocol import ButtonAction, ProfileConfig, default_buttons  # noqa: E402
from ..system_settings import PointerSettings  # noqa: E402
from ..ui_utils import (  # noqa: E402
    ClearablePage,
    choose_open_file,
    choose_save_file,
    confirm,
    error_dialog,
    run_async,
    scale,
    toast,
)


def _action_row(title: str, subtitle: str = "") -> Adw.ActionRow:
    row = Adw.ActionRow(title=title)
    if subtitle:
        row.set_subtitle(subtitle)
    row.set_activatable(False)
    return row


def _button_row(title: str, subtitle: str, label: str, cb) -> Adw.ActionRow:
    row = _action_row(title, subtitle)
    btn = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
    btn.connect("clicked", lambda *_: cb())
    row.add_suffix(btn)
    return row


class AdvancedPage(ClearablePage):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.title = "Система"
        self.icon_name = "emblem-system-symbolic"
        self.profile: ProfileConfig | None = None
        self.pointer = PointerSettings.load()

    def load(self, profile: ProfileConfig):
        self.profile = profile
        self.pointer = PointerSettings.load()
        self.clear()
        self._build()

    # ------------------------------------------------------------------
    def _build(self):
        self._build_device()
        self._build_backups()
        self._build_reset()
        self._build_pointer()
        self._build_about()

    def _build_device(self):
        group = Adw.PreferencesGroup(title="Устройство")
        dev = self.window.state
        if dev is None:
            group.add(_action_row("Мышь не найдена",
                                  "Подключите M602-KS по USB или вставьте "
                                  "ресивер 2,4 ГГц и нажмите «Обновить»."))
            row = _button_row("Подключение", "Повторить поиск", "Обновить",
                              self.window.reconnect)
            group.add(row)
        else:
            info = dev.device_info
            group.add(_action_row("Модель", info.model))
            group.add(_action_row("Подключение", info.connection))
            group.add(_action_row("Прошивка", info.firmware or "—"))
            group.add(_action_row("Активный профиль",
                                  f"Профиль {info.active_profile + 1}"))
            bat = getattr(self.window, "battery", None)
            bat_row = _action_row("Заряд аккумулятора",
                                  bat.text() if bat else "—")
            refresh = Gtk.Button(icon_name="view-refresh-symbolic",
                                 valign=Gtk.Align.CENTER)
            refresh.add_css_class("flat")
            refresh.set_tooltip_text("Обновить заряд")
            refresh.connect("clicked", lambda *_: self.window.refresh_battery())
            bat_row.add_suffix(refresh)
            group.add(bat_row)
            if getattr(info, "pid", 0) == 0x002E:
                group.add(_action_row(
                    "Проводное подключение",
                    "Мышь заряжается; уровень заряда обновляется с задержкой."))
        self.add(group)

    def _build_backups(self):
        group = Adw.PreferencesGroup(
            title="Резервные копии",
            description="Перед записью сохраняются доступные настройки. "
                        "Кнопки и макросы попадают в копию после того, как "
                        "вы сохраните их в Linux.",
        )
        group.add(_button_row(
            "Создать копию сейчас",
            "Сохранить текущие настройки мыши в файл",
            "Создать", self._backup))
        group.add(_button_row(
            "Восстановить из копии",
            "Вернуть настройки из автоматической или ручной копии",
            "Выбрать…", self._restore_dialog))
        group.add(_button_row(
            "Экспорт профиля",
            "Сохранить текущий профиль для обмена",
            "Экспорт…", self._export_profile))
        group.add(_button_row(
            "Импорт профиля",
            "Загрузить профиль из файла",
            "Импорт…", self._import_profile))
        self.add(group)

    def _build_reset(self):
        group = Adw.PreferencesGroup(title="Сброс")
        group.add(_button_row(
            "Сбросить настройки профиля",
            "Вернуть DPI, подсветку и кнопки к значениям Cfg.ini. "
            "Макросы останутся.",
            "Сбросить…", self._reset_profile))
        self.add(group)

    def _build_pointer(self):
        group = Adw.PreferencesGroup(
            title="Указатель GNOME",
            description="Это системные настройки, они не записываются в мышь.",
        )
        # Чувствительность
        row = Adw.PreferencesRow()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_margin_top(8)
        box.set_margin_bottom(10)
        box.set_margin_start(12)
        box.set_margin_end(12)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        t = Gtk.Label(label="Чувствительность", xalign=0)
        t.add_css_class("heading")
        head.append(t)
        val = Gtk.Label(label=f"{self.pointer.sensitivity:+.2f}", xalign=1)
        val.add_css_class("monospace")
        val.set_hexpand(True)
        head.append(val)
        box.append(head)
        s = scale(-1, 1, 0.01, self.pointer.sensitivity,
                  lambda _v: None)
        s.connect("value-changed", lambda w: self._set_sensitivity(w, val))
        box.append(s)
        row.set_child(box)
        group.add(row)

        accel = Adw.ComboRow(title="Ускорение указателя")
        accel_values = ("default", "flat", "adaptive", "custom")
        accel.set_model(Gtk.StringList.new([
            "Системное (по умолчанию)",
            "Плоское (1:1)",
            "Адаптивное",
            "Пользовательское",
        ]))
        accel.set_selected(
            accel_values.index(self.pointer.accel_profile)
            if self.pointer.accel_profile in accel_values else 0)
        self._accel_values = accel_values
        accel.connect("notify::selected", self._set_accel)
        group.add(accel)

        dc = Adw.SpinRow.new_with_range(100, 900, 50)
        dc.set_title("Скорость двойного клика")
        dc.set_subtitle("Максимальная пауза между кликами, мс")
        dc.set_value(self.pointer.double_click)
        dc.connect("notify::value", self._set_double_click)
        group.add(dc)

        ns = Adw.SwitchRow(title="Естественная прокрутка",
                           subtitle="Прокрутка «как на сенсорном экране»")
        ns.set_active(self.pointer.natural_scroll)
        ns.connect("notify::active", self._set_natural)
        group.add(ns)

        handed = Adw.SwitchRow(
            title="Режим для левши",
            subtitle="Поменять местами левую и правую кнопки в GNOME")
        handed.set_active(self.pointer.left_handed)
        handed.connect("notify::active", self._set_left_handed)
        group.add(handed)

        middle = Adw.SwitchRow(
            title="Эмуляция средней кнопки",
            subtitle="Нажать левую и правую кнопки одновременно")
        middle.set_active(self.pointer.middle_click_emulation)
        middle.connect("notify::active", self._set_middle_emulation)
        group.add(middle)

        scroll_buttons = (0, 1, 2, 3)
        scroll = Adw.ComboRow(title="Кнопка эмуляции прокрутки")
        scroll.set_subtitle("Зажмите выбранную кнопку и двигайте мышь")
        scroll.set_model(Gtk.StringList.new([
            "Выключена", "Левая кнопка", "Средняя кнопка", "Правая кнопка"
        ]))
        scroll.set_selected(
            scroll_buttons.index(self.pointer.scroll_emulation_button)
            if self.pointer.scroll_emulation_button in scroll_buttons else 0)
        scroll.connect("notify::selected", self._set_scroll_emulation)
        group.add(scroll)

        scroll_lock = Adw.SwitchRow(
            title="Фиксация прокрутки",
            subtitle="Нажмите кнопку один раз для начала и ещё раз для остановки")
        scroll_lock.set_active(self.pointer.scroll_emulation_lock)
        scroll_lock.set_sensitive(self.pointer.scroll_emulation_button != 0)
        scroll_lock.connect("notify::active", self._set_scroll_lock)
        self._scroll_lock_row = scroll_lock
        group.add(scroll_lock)

        group.add(_action_row(
            "Скорость прокрутки",
            "Отдельной системной настройки скорости колеса нет; колесо "
            "использует стандартное поведение GNOME."))
        group.add(_button_row(
            "Другие параметры мыши GNOME",
            "Открыть системные «Настройки → Мышь и сенсорная панель»",
            "Открыть", self._open_gnome_settings))
        group.add(_button_row("Сбросить настройки указателя",
                              "Вернуть значения GNOME по умолчанию",
                              "Сбросить", self._reset_pointer))
        self.add(group)

    def _build_about(self):
        group = Adw.PreferencesGroup(title="О программе")
        group.add(_action_row(
            "Redragon M602-KS для Linux",
            "Нативная программа управления. Настройки хранятся в памяти "
            "мыши и работают без запущенного приложения."))
        group.add(_action_row(
            "Безопасность",
            "Запись выполняется теми же пакетами, что у официального "
            "драйвера. Перед изменением создаётся резервная копия. "
            "Команда прошивки DFU никогда не отправляется."))
        self.add(group)

    # ------------------------------------------------------------------
    def _set_sensitivity(self, w: Gtk.Scale, label: Gtk.Label):
        self.pointer.sensitivity = round(w.get_value(), 2)
        label.set_text(f"{self.pointer.sensitivity:+.2f}")
        self.pointer.save()

    def _set_accel(self, row: Adw.ComboRow, _p):
        self.pointer.accel_profile = self._accel_values[
            min(len(self._accel_values) - 1, row.get_selected())]
        self.pointer.save()

    def _set_double_click(self, row: Adw.SpinRow, _p):
        self.pointer.double_click = int(row.get_value())
        self.pointer.save()

    def _set_natural(self, row: Adw.SwitchRow, _p):
        self.pointer.natural_scroll = row.get_active()
        self.pointer.save()

    def _set_left_handed(self, row: Adw.SwitchRow, _p):
        self.pointer.left_handed = row.get_active()
        self.pointer.save()

    def _set_middle_emulation(self, row: Adw.SwitchRow, _p):
        self.pointer.middle_click_emulation = row.get_active()
        self.pointer.save()

    def _set_scroll_emulation(self, row: Adw.ComboRow, _p):
        self.pointer.scroll_emulation_button = (0, 1, 2, 3)[
            min(3, row.get_selected())]
        self._scroll_lock_row.set_sensitive(
            self.pointer.scroll_emulation_button != 0)
        self.pointer.save()

    def _set_scroll_lock(self, row: Adw.SwitchRow, _p):
        self.pointer.scroll_emulation_lock = row.get_active()
        self.pointer.save()

    def _open_gnome_settings(self):
        try:
            subprocess.Popen(
                ["gnome-control-center", "mouse"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            error_dialog(
                self.window, "Не удалось открыть настройки GNOME",
                f"Запустите вручную: gnome-control-center mouse\n\n{exc}")

    def _reset_pointer(self):
        self.pointer.reset()
        if self.profile is not None:
            self.load(self.profile)
        toast(self.window, "Настройки указателя сброшены")

    # ------------------------------------------------------------------
    def _backup(self):
        dev: Device | None = self.window.state
        if dev is None:
            toast(self.window, "Мышь не подключена")
            return

        def done(path):
            toast(self.window, f"Копия сохранена: {Path(path).name}")

        def fail(exc):
            error_dialog(self.window, "Не удалось создать копию", str(exc))

        run_async(lambda: dev.backup("manual"), done, fail)

    def _restore_dialog(self):
        backups = list_backups()
        dialog = Adw.Dialog(title="Восстановить из копии", content_width=560,
                            content_height=620)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(8)
        box.set_margin_bottom(8)
        box.set_margin_start(8)
        box.set_margin_end(8)
        lbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        lbox.add_css_class("boxed-list")
        if not backups:
            lbox.append(Adw.ActionRow(
                title="Копий пока нет",
                subtitle="Нажмите «Создать», чтобы сделать первую копию."))
        for path in backups:
            try:
                data = read_json_file(path)
                created = data.get("created", path.stem)
                reason = data.get("reason", "")
            except Exception:  # noqa: BLE001
                created, reason = path.stem, ""
            row = Adw.ActionRow(
                title=created.replace("T", " "),
                subtitle=f"{reason} · {path.name}")
            row.set_activatable(True)
            row._path = path  # type: ignore[attr-defined]
            lbox.append(row)
        lbox.connect("row-activated",
                     lambda _l, row: self._restore_confirm(
                         getattr(row, "_path", None), dialog))
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(lbox)
        box.append(scrolled)
        toolbar.set_content(box)
        dialog.set_child(toolbar)
        dialog.present(self.window)

    def _restore_confirm(self, path: Path | None, dialog: Adw.Dialog):
        if path is None:
            return
        dialog.close()
        confirm(self.window, "Восстановить настройки?",
                f"Доступные данные профилей будут восстановлены из {path.name}. "
                "Текущие настройки сначала будут сохранены в новую копию.",
                "Восстановить", lambda: self._do_restore(path))

    def _do_restore(self, path: Path):
        dev: Device | None = self.window.state
        if dev is None:
            toast(self.window, "Мышь не подключена")
            return

        def work():
            dev.backup("before-restore")
            snaps = load_backup(path)
            for idx in sorted(snaps):
                snap = snaps[idx]
                if (snap.general_blob is None and snap.button_blob is None
                        and not snap.local_state):
                    continue
                dev.restore_snapshot(snap)
            return True

        def done(_):
            toast(self.window, "Настройки восстановлены")
            self.window.reload_all()

        def fail(exc):
            error_dialog(self.window, "Ошибка восстановления", str(exc))

        run_async(work, done, fail)

    def _export_profile(self):
        if self.profile is None:
            return
        choose_save_file(
            self.window, "Экспорт профиля",
            f"redragon-m602ks-profile-{self.profile.index + 1}.json",
            self._do_export)

    def _do_export(self, path: str):
        try:
            export_preset(path, self.profile)
            toast(self.window, "Профиль экспортирован")
        except Exception as exc:  # noqa: BLE001
            error_dialog(self.window, "Ошибка экспорта", str(exc))

    def _import_profile(self):
        choose_open_file(self.window, "Импорт профиля", self._do_import,
                         patterns=["*.json"])

    def _do_import(self, path: str):
        if self.profile is None:
            return
        try:
            general, buttons, macros = import_preset(path)
        except Exception as exc:  # noqa: BLE001
            error_dialog(self.window, "Ошибка импорта", str(exc))
            return
        confirm(self.window, "Заменить профиль?",
                "Текущие DPI, подсветка, кнопки и макросы профиля будут "
                "заменены данными из файла. Изменения попадут в мышь "
                "только после нажатия «Применить».",
                "Импортировать", lambda: self._apply_import(
                    general, buttons, macros))

    def _apply_import(self, general, buttons, macros):
        self.profile.general = general
        self.profile.buttons = buttons
        self.profile.macros.update(macros)
        self.profile.mark_general()
        self.profile.mark_buttons()
        for idx in macros:
            self.profile.mark_macro(idx)
        self.window.reload_pages()
        self.window.note_general_changed()
        self.window.note_buttons_changed()
        toast(self.window, "Профиль импортирован — нажмите «Применить»")

    # ------------------------------------------------------------------
    def _reset_profile(self):
        if self.profile is None:
            return

        def do_reset():
            if self.profile is None or self.profile.general is None:
                return
            self.profile.general.set_defaults()
            self.profile.buttons = default_buttons()
            self.profile.button_tail = []
            self.profile.mark_general()
            self.profile.mark_buttons()
            self.window.reload_pages()
            self.window.note_general_changed()
            self.window.note_buttons_changed()
            toast(self.window, "Настройки профиля сброшены — нажмите «Применить»")

        confirm(self.window, "Сбросить профиль?",
                "DPI, частота опроса, подсветка и кнопки вернутся к значениям "
                "из Cfg.ini. Незнакомые поля прошивки сохранятся.",
                "Сбросить", do_reset)
