# SPDX-License-Identifier: GPL-3.0-or-later
"""Менеджер локальных профилей-наборов настроек."""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from ..device import PRESET_DIR, export_preset, read_json_file  # noqa: E402
from ..protocol import GeneralConfig, ProfileConfig, default_buttons  # noqa: E402
from ..ui_utils import ClearablePage, confirm, error_dialog, toast  # noqa: E402


class ProfilesPage(ClearablePage):
    """Пользовательские наборы сохраняются на Linux и загружаются
    в доступный сейчас аппаратный профиль только после явного применения.
    """

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.title = "Мои профили"
        self.icon_name = "user-bookmarks-symbolic"
        self.profile: ProfileConfig | None = None

    def load(self, profile: ProfileConfig):
        self.profile = profile
        self.clear()
        self._build()

    def _build(self):
        if self.profile is None:
            return

        device_group = Adw.PreferencesGroup(
            title="Профиль мыши",
            description="Это слот профиля, который сейчас отвечает по USB. "
                        "На прошивке M602-KS некоторые слоты могут быть "
                        "недоступны.",
        )
        availability = (
            "доступен для сохранения"
            if self.profile.available
            else "только просмотр — запись отключена"
        )
        mode = (self.window.state.device_info.connection
                if self.window.state is not None else "демо-режим")
        device_group.add(Adw.ActionRow(
            title="Текущая конфигурация мыши",
            subtitle=f"Подключение: {mode} · {availability}",
        ))
        self.add(device_group)

        if (not self.profile.buttons_readable
                and self.profile.buttons_source != "local"):
            warning = Adw.PreferencesGroup()
            warning.add(Adw.ActionRow(
                title="Назначения кнопок не прочитаны из мыши",
                subtitle="Если сохранить текущий экран как профиль, кнопки "
                         "будут взяты из шаблона. Сначала проверьте их на "
                         "вкладке «Настройки» или переназначьте вручную."))
            self.add(warning)

        group = Adw.PreferencesGroup(
            title="Мои профили на этом компьютере",
            description="Создайте несколько наборов DPI, кнопок, подсветки и "
                        "макросов. Они хранятся в Linux; «Загрузить» переносит "
                        "набор в текущий профиль мыши.",
        )
        create = Adw.ActionRow(
            title="Сохранить текущие настройки как профиль",
            subtitle="Создать именованную копию настроек на этом компьютере")
        create_button = Gtk.Button(
            label="Сохранить как…", valign=Gtk.Align.CENTER)
        create_button.connect("clicked", self._create_from_current)
        create.add_suffix(create_button)
        group.add(create)

        create_default = Adw.ActionRow(
            title="Создать профиль по умолчанию",
            subtitle="Заводские DPI и действия кнопок")
        default_button = Gtk.Button(
            label="Создать…", valign=Gtk.Align.CENTER)
        default_button.connect("clicked", self._create_default)
        create_default.add_suffix(default_button)
        group.add(create_default)

        for path, name, updated in self._presets():
            row = Adw.ActionRow(
                title=name,
                subtitle=f"Сохранён {updated} · только на этом компьютере",
            )
            load = Gtk.Button(label="Загрузить", valign=Gtk.Align.CENTER)
            load.add_css_class("suggested-action")
            load.connect("clicked", self._load_preset, path, name)
            row.add_suffix(load)
            delete = Gtk.Button(
                icon_name="user-trash-symbolic", valign=Gtk.Align.CENTER)
            delete.add_css_class("flat")
            delete.set_tooltip_text("Удалить локальный профиль")
            delete.connect("clicked", self._delete_preset, path, name)
            row.add_suffix(delete)
            group.add(row)

        if not self._presets():
            group.add(Adw.ActionRow(
                title="Пока нет сохранённых профилей",
                subtitle="Создайте профиль, чтобы хранить разные наборы настроек." ))
        self.add(group)

        info = Adw.PreferencesGroup(title="Чем локальный профиль отличается")
        info.add(Adw.ActionRow(
            title="Профиль хранится в файле Linux",
            subtitle="Он не занимает аппаратный слот и не переключается "
                     "кнопкой мыши. Загрузите набор, затем нажмите «Сохранить» "
                     "вверху, чтобы применить его к мыши.",
        ))
        info.add(Adw.ActionRow(
            title="Переключение между сохранёнными наборами",
            subtitle="Нажмите «Загрузить» рядом с нужным профилем. Текущие "
                     "изменения не будут записаны в мышь, пока вы не нажмёте "
                     "«Сохранить».",
        ))
        self.add(info)

    def _presets(self) -> list[tuple[Path, str, str]]:
        PRESET_DIR.mkdir(parents=True, exist_ok=True)
        result = []
        for path in sorted(PRESET_DIR.glob("*.json")):
            try:
                data = read_json_file(path)
            except (OSError, ValueError):
                continue
            if data.get("format") != "redragon-m602ks-profile":
                continue
            result.append((
                path,
                str(data.get("name") or path.stem),
                str(data.get("created", "")).replace("T", " ")[:16]
                or "дата неизвестна",
            ))
        return result

    def _ask_name(self, heading: str, body: str, callback):
        entry = Gtk.Entry(placeholder_text="Например: Работа, Игра, Ноутбук")
        entry.set_activates_default(True)
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", "Отмена")
        dialog.add_response("save", "Сохранить")
        dialog.set_default_response("save")
        dialog.set_close_response("cancel")

        def responded(_dialog, response):
            if response != "save":
                return
            name = entry.get_text().strip()
            if not name:
                toast(self.window, "Введите название профиля")
                return
            callback(name)

        dialog.connect("response", responded)
        dialog.present(self.window)
        entry.grab_focus()

    def _path_for(self, name: str) -> Path:
        slug = re.sub(r"[^A-Za-zА-Яа-яЁё0-9_-]+", "-", name).strip("-")
        slug = (slug[:40] or "profile").lower()
        PRESET_DIR.mkdir(parents=True, exist_ok=True)
        return PRESET_DIR / f"{slug}-{uuid.uuid4().hex[:8]}.json"

    def _create_from_current(self, *_args):
        if self.profile is None:
            return
        if not self.profile.available:
            toast(self.window, "Текущий слот мыши недоступен")
            return

        def save(name: str):
            path = self._path_for(name)
            old_name = self.profile.name
            self.profile.name = name
            try:
                export_preset(path, self.profile)
            except Exception as exc:  # noqa: BLE001
                self.profile.name = old_name
                error_dialog(self.window, "Не удалось сохранить профиль", str(exc))
                return
            self.profile.name = old_name
            self.window.refresh_profile_selector()
            self.load(self.profile)
            toast(self.window, f"Профиль «{name}» сохранён на компьютере")

        self._ask_name(
            "Сохранить профиль",
            "Будут сохранены текущие значения на экране. Если есть "
            "несохранённые изменения, они тоже попадут в файл.",
            save,
        )

    def _create_default(self, *_args):
        if self.profile is None or not self.profile.available:
            toast(self.window, "Текущий слот мыши недоступен")
            return

        def save(name: str):
            preset = ProfileConfig(
                index=self.profile.index,
                name=name,
                general=GeneralConfig.make_default(),
                buttons=default_buttons(),
            )
            path = self._path_for(name)
            try:
                export_preset(path, preset)
            except Exception as exc:  # noqa: BLE001
                error_dialog(self.window, "Не удалось создать профиль", str(exc))
                return
            self.window.refresh_profile_selector()
            self.load(self.profile)
            toast(self.window, f"Создан профиль «{name}»")

        self._ask_name(
            "Новый профиль по умолчанию",
            "Будут созданы стандартные DPI, подсветка и назначения кнопок. "
            "Настройки мыши изменятся только после загрузки профиля и "
            "нажатия «Сохранить».",
            save,
        )

    def _load_preset(self, _button, path: Path, name: str):
        self.window.select_local_preset(path, name)

    def _delete_preset(self, _button, path: Path, name: str):
        def remove():
            try:
                path.unlink(missing_ok=True)
            except OSError as exc:
                error_dialog(self.window, "Не удалось удалить профиль", str(exc))
                return
            self.window.refresh_profile_selector()
            current = self.window.current_profile()
            if current:
                self.load(current)
            toast(self.window, f"Профиль «{name}» удалён")

        confirm(
            self.window,
            f"Удалить профиль «{name}»?",
            "Файл будет удалён с этого компьютера. Настройки мыши не изменятся.",
            "Удалить",
            remove,
        )
