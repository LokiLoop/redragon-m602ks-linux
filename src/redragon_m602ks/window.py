# SPDX-License-Identifier: GPL-3.0-or-later
"""Главное окно приложения."""

from __future__ import annotations

import os
import json
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .constants import APP_ID, APP_NAME, APP_VERSION  # noqa: E402
from .device import (  # noqa: E402
    PRESET_DIR,
    BatteryStatus,
    Device,
    export_preset,
    import_preset,
    read_json_file,
)
from .pages.advanced_page import AdvancedPage  # noqa: E402
from .pages.lighting_page import LightingPage  # noqa: E402
from .pages.macros_page import MacrosPage  # noqa: E402
from .pages.main_page import MainPage  # noqa: E402
from .pages.profiles_page import ProfilesPage  # noqa: E402
from .protocol import (  # noqa: E402
    ButtonAction,
    GeneralConfig,
    ProfileConfig,
    default_buttons,
)
from .dpi_popup import DpiPopup  # noqa: E402
from .tray_bridge import TrayBridge  # noqa: E402
from .ui_utils import error_dialog, run_async, toast  # noqa: E402


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application):
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(800, 600)
        self.set_size_request(600, 480)
        self.set_icon_name(APP_ID)

        self.state: Device | None = None
        self.profiles: dict[int, ProfileConfig] = {}
        self.active_profile = 0
        self.selected_profile_key = "device:0"
        self.selected_local_path: Path | None = None
        self.selected_local_profile: ProfileConfig | None = None
        self._profile_choices: list[tuple[str, str, Path | None]] = []
        self._updating_profile_selector = False
        self.battery = BatteryStatus()
        self.busy = False
        self.offline = False
        self._last_backup = None
        self.tray = TrayBridge(self)
        self._battery_timer = 0
        self._battery_polling = False
        self._dpi_timer = 0
        self._dpi_quiet = False
        self._dpi_window: DpiPopup | None = None
        self._hidden_notice_shown = False

        self._build_ui()
        self._install_shortcuts()
        self._force_close = False
        self.connect("close-request", self._on_close_request)
        self.connect("destroy", self._on_destroy)
        self.connect("map", lambda *_: self._round_header_buttons())
        GLib.idle_add(self._start_tray)
        GLib.idle_add(self._round_header_buttons)
        GLib.timeout_add(300, self._round_header_buttons)
        GLib.timeout_add(900, self._round_header_buttons)
        if os.environ.get("REDRAGON_DEMO") == "1":
            self.offline = True
            GLib.idle_add(self._demo_ready)
        else:
            GLib.idle_add(self._connect_device)

    def _demo_ready(self):
        self._make_offline_profiles()
        self._show_profile()
        self._update_status()

    # ------------------------------------------------------------------
    def _build_ui(self):
        self.toolbar = Adw.ToolbarView()
        self.header = Adw.HeaderBar()

        # Выбор профиля
        self.profile_names = Gtk.StringList.new(
            ["Профиль 1", "Профиль 2", "Профиль 3"])
        self.profile_dd = Gtk.DropDown(model=self.profile_names)
        self.profile_dd.add_css_class("profile-select")
        self.profile_dd.set_tooltip_text("Выбор доступного профиля мыши")
        self.profile_dd.connect("notify::selected", self._profile_selected)
        self.header.pack_start(self.profile_dd)

        self.stack = Adw.ViewStack()
        self.switcher = Adw.ViewSwitcher(stack=self.stack,
                                         policy=Adw.ViewSwitcherPolicy.WIDE)
        self.header.set_title_widget(self.switcher)
        # На узком окне вкладки целиком переезжают в нижнюю панель, чтобы
        # подписи не обрезались.
        self.switcher_bar = Adw.ViewSwitcherBar(stack=self.stack)
        self.switcher_bar.set_reveal(False)

        self.apply_btn = Gtk.Button(label="Сохранить")
        self.apply_btn.add_css_class("suggested-action")
        self.apply_btn.set_tooltip_text(
            "Сохранить изменённые настройки во встроенную память мыши")
        self.apply_btn.set_sensitive(False)
        self.apply_btn.connect("clicked", lambda *_: self.apply())
        self.header.pack_end(self.apply_btn)

        menu = Gio.Menu()
        menu.append("Обновить данные", "win.reload")
        menu.append("Отменить изменения", "win.revert")
        menu.append("Свернуть в трей", "win.hide")
        menu.append("Подключить мышь", "win.reconnect")
        menu.append("Резервные копии", "win.backups")
        menu.append("О программе", "win.about")
        menu.append("Выход", "win.quit")
        self.menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic",
                                       menu_model=menu)
        self.menu_btn.set_tooltip_text("Меню")
        self.header.pack_end(self.menu_btn)

        self.toolbar.add_top_bar(self.header)

        # Страницы
        self.main_page = MainPage(self)
        self.lighting_page = LightingPage(self)
        self.macros_page = MacrosPage(self)
        self.profiles_page = ProfilesPage(self)
        self.advanced_page = AdvancedPage(self)
        self.stack.add_titled_with_icon(self.main_page, "main", "Настройки",
                                        "input-mouse-symbolic")
        self.stack.add_titled_with_icon(self.lighting_page, "lighting",
                                        "Подсветка",
                                        "preferences-desktop-display-symbolic")
        self.stack.add_titled_with_icon(self.macros_page, "macros", "Макросы",
                                        "utilities-terminal-symbolic")
        self.stack.add_titled_with_icon(self.profiles_page, "profiles",
                                        "Профили",
                                        "user-bookmarks-symbolic")
        self.stack.add_titled_with_icon(self.advanced_page, "advanced",
                                        "Система",
                                        "emblem-system-symbolic")
        self.stack.set_visible_child_name("main")
        self.toolbar.set_content(self.stack)

        # Нижняя строка состояния
        status = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        status.add_css_class("app-status")
        status.set_margin_top(4)
        status.set_margin_bottom(4)
        status.set_margin_start(10)
        status.set_margin_end(10)
        self.spinner = Gtk.Spinner()
        self.spinner.set_visible(False)
        status.append(self.spinner)
        self.status_label = Gtk.Label(label="Поиск мыши…", xalign=0)
        self.status_label.add_css_class("caption")
        self.status_label.set_hexpand(True)
        self.status_label.set_wrap(True)
        status.append(self.status_label)
        self.battery_label = Gtk.Label(label="", xalign=1)
        self.battery_label.set_hexpand(False)
        self.battery_label.set_tooltip_text("Заряд батареи мыши")
        self.battery_label.add_css_class("caption")
        self.battery_label.add_css_class("dim-label")
        status.append(self.battery_label)
        self.toolbar.add_bottom_bar(self.switcher_bar)
        self.toolbar.add_bottom_bar(status)

        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_child(self.toolbar)
        self.set_content(self.toast_overlay)

        # Пока вкладки не помещаются в шапку целиком, показываем их
        # отдельной нижней панелью — подписи всегда читаются полностью.
        narrow = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 1100px"))
        narrow.add_setter(self.switcher, "visible", False)
        narrow.add_setter(self.switcher_bar, "reveal", True)
        self.add_breakpoint(narrow)

        # Действия приложения
        for name, cb in (("reload", self.reload_all),
                         ("revert", self.revert),
                         ("hide", self.hide_to_tray),
                         ("reconnect", self.reconnect),
                         ("backups", self._show_backups),
                         ("about", self._about),
                         ("quit", self.request_quit)):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", lambda _a, _p, f=cb: f())
            self.add_action(act)
            if name == "revert":
                act.set_enabled(False)
                self.revert_action = act

    def _install_shortcuts(self):
        ctrl = Gtk.EventControllerKey()
        ctrl.connect("key-pressed", self._shortcut)
        self.add_controller(ctrl)

    def _shortcut(self, _c, keyval, _kc, state):
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if not ctrl:
            return False
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.apply()
            return True
        if keyval == Gdk.KEY_r:
            self.reload_all()
            return True
        if keyval == Gdk.KEY_q:
            self.request_quit()
            return True
        return False

    def _has_unsaved(self) -> bool:
        dirty = any(
            p.general_dirty or p.buttons_dirty or p.macros_dirty
            for p in self.profiles.values())
        current = self.current_profile()
        return dirty or bool(current and (
            current.general_dirty or current.buttons_dirty
            or current.macros_dirty))

    def _on_close_request(self, *_args):
        if os.environ.get("REDRAGON_TRAY_DEBUG") == "1":
            print("close-request force", self._force_close,
                  "tray", self.tray.active, flush=True)
        if self._force_close:
            return False
        # Если трей работает — закрытие прячет окно, а приложение
        # продолжает жить в фоне.
        if self.tray.active:
            self.set_visible(False)
            self._notify_hidden()
            return True
        if not self._has_unsaved():
            return False
        from .ui_utils import confirm

        def close_now():
            self._force_close = True
            self.destroy()

        confirm(
            self, "Выйти без сохранения?",
            "Есть несохранённые изменения. Они будут потеряны, если выйти "
            "сейчас. Настройки, уже записанные в мышь, останутся.",
            "Выйти без сохранения", close_now)
        return True

    def request_quit(self):
        """Выход из меню или трея — с проверкой несохранённых изменений."""
        if os.environ.get("REDRAGON_TRAY_DEBUG") == "1":
            print("request_quit unsaved", self._has_unsaved(), flush=True)
        self.present_window()
        if not self._has_unsaved():
            self._force_quit()
            return
        from .ui_utils import confirm

        confirm(
            self, "Выйти без сохранения?",
            "Есть несохранённые изменения. Они будут потеряны, если выйти "
            "сейчас. Настройки, уже записанные в мышь, останутся.",
            "Выйти без сохранения", self._force_quit)

    def _force_quit(self):
        if os.environ.get("REDRAGON_TRAY_DEBUG") == "1":
            print("force quit", flush=True)
        self._force_close = True
        self.tray.stop()
        app = self.get_application()
        if app is not None:
            app.quit()
        else:
            self.destroy()

    def hide_to_tray(self):
        if not self.tray.active:
            toast(self, "Трей недоступен: нужна поддержка AppIndicator")
            return
        self.set_visible(False)
        self._notify_hidden()

    def present_window(self):
        self.set_visible(True)
        try:
            self.unminimize()
        except Exception:
            pass
        self.present()

    def _notify_hidden(self):
        if self._hidden_notice_shown:
            return
        self._hidden_notice_shown = True
        app = self.get_application()
        if app is None:
            return
        from gi.repository import Gio

        body = "Приложение свёрнуто в трей."
        if self.battery.valid and self.battery.percent:
            body += f" Заряд мыши: {self.battery.percent}%."
        notice = Gio.Notification.new("Redragon M602-KS")
        notice.set_body(body)
        notice.set_icon(Gio.ThemedIcon.new(APP_ID))
        app.send_notification("tray-hidden", notice)

    # ------------------------------------------------------------------
    def _round_header_buttons(self):
        """Сделать кнопки меню и управления окном одинаковыми кружками."""
        self.menu_btn.set_size_request(24, 24)
        self.menu_btn.set_valign(Gtk.Align.CENTER)
        self.menu_btn.add_css_class("round-menu")

        def buttons(widget):
            if isinstance(widget, Gtk.Popover):
                return
            if widget is self.profile_dd:
                return
            if isinstance(widget, Gtk.Button):
                yield widget
            child = widget.get_first_child()
            while child is not None:
                yield from buttons(child)
                child = child.get_next_sibling()

        window_controls = {"minimize", "maximize", "close", "restore"}
        for button in buttons(self.header):
            classes = set(button.get_css_classes())
            if classes & window_controls:
                button.set_size_request(34, 34)
                button.set_valign(Gtk.Align.CENTER)
                button.set_halign(Gtk.Align.CENTER)
                button.add_css_class("round-button")
        return False

    def _start_tray(self):
        self.tray.start()
        return False

    def _on_destroy(self, *_args):
        if os.environ.get("REDRAGON_TRAY_DEBUG") == "1":
            print("destroyed", flush=True)
        self.tray.stop()
        for attr in ("_battery_timer", "_dpi_timer"):
            timer = getattr(self, attr, 0)
            if timer:
                GLib.source_remove(timer)
                setattr(self, attr, 0)

    def on_tray_ready(self):
        self._update_status()
        if self.state is not None:
            self._start_battery_timer()

    def _start_battery_timer(self):
        if self._battery_timer:
            return
        self._battery_timer = GLib.timeout_add_seconds(90, self._poll_battery)

    def _poll_battery(self):
        if (self.state is None or self.busy or self._battery_polling):
            return True
        self._battery_polling = True

        def done(status):
            self._battery_polling = False
            self.battery = status
            self._update_status()

        def fail(_exc):
            self._battery_polling = False

        run_async(lambda: self.state.read_battery(retries=1), done, fail)
        return True

    # ------------------------------------------------------------------
    # Трей и быстрое переключение DPI
    def _tray_profile(self) -> ProfileConfig | None:
        if self.state is None:
            return None
        if self.selected_local_profile is not None:
            return None
        profile = self.profiles.get(self.active_profile)
        if (profile is None or not profile.available
                or not profile.general_readable):
            return None
        return profile

    @staticmethod
    def _enabled_levels(profile: ProfileConfig) -> list[int]:
        if profile.general is None:
            return []
        return [
            index for index, level in enumerate(profile.general.levels)
            if level.enabled
        ]

    def tray_payload(self) -> dict:
        profile = self._tray_profile()
        levels: list[int] = []
        active = 0
        dpi = None
        if profile is not None and profile.general is not None:
            enabled = self._enabled_levels(profile)
            levels = [profile.general.levels[i].dpi for i in enabled]
            for pos, index in enumerate(enabled):
                if index == profile.general.active_level:
                    active = pos
            if levels:
                dpi = levels[active]
        return {
            "type": "status",
            "connected": self.state is not None,
            "battery": (self.battery.percent
                        if self.battery.valid else None),
            "charging": self.battery.charging,
            "levels": levels,
            "active": active,
            "dpi": dpi,
            "dpi_available": (profile is not None and not self.busy),
            "busy": self.busy,
        }

    def tray_set_dpi(self, pos: int, debounce: bool = False,
                     quiet: bool = False) -> None:
        profile = self._tray_profile()
        if os.environ.get("REDRAGON_TRAY_DEBUG") == "1":
            print("tray_set_dpi", pos, "profile", profile is not None,
                  "readable", getattr(profile, "general_readable", None),
                  "busy", self.busy, flush=True)
        if (profile is None or profile.general is None or self.busy):
            return
        enabled = self._enabled_levels(profile)
        if not enabled:
            return
        pos = max(0, min(len(enabled) - 1, int(pos)))
        if profile.general.active_level == enabled[pos]:
            return
        self._dpi_previous = profile.general.active_level
        profile.general.active_level = enabled[pos]
        if os.environ.get("REDRAGON_TRAY_DEBUG") == "1":
            print("active now", profile.general.active_level,
                  "enabled", enabled, flush=True)
        profile.mark_general()
        if self.current_profile() is profile:
            self.main_page._update_active_combo(profile.general)
        self.tray.update()
        self._schedule_dpi(250 if debounce else 0, quiet)

    def tray_step_dpi(self, step: int) -> None:
        if not step:
            return
        profile = self._tray_profile()
        if profile is None or profile.general is None:
            return
        enabled = self._enabled_levels(profile)
        if not enabled:
            return
        current = 0
        for pos, index in enumerate(enabled):
            if index == profile.general.active_level:
                current = pos
        self.tray_set_dpi(current + (1 if step > 0 else -1),
                          debounce=True, quiet=True)

    def _schedule_dpi(self, delay_ms: int, quiet: bool) -> None:
        if self._dpi_timer:
            GLib.source_remove(self._dpi_timer)
            self._dpi_timer = 0
        self._dpi_quiet = quiet
        if delay_ms > 0:
            self._dpi_timer = GLib.timeout_add(
                delay_ms, self._apply_pending_dpi)
        else:
            self._apply_pending_dpi()

    def _apply_pending_dpi(self) -> bool:
        self._dpi_timer = 0
        profile = self._tray_profile()
        if (profile is None or profile.general is None
                or self.state is None or self.busy):
            return False
        self._set_busy("Переключение DPI…")
        quiet = self._dpi_quiet

        def done(index):
            self._set_busy(None)
            self._update_status()
            self._update_apply_state()
            if self._dpi_window is not None:
                self._dpi_window.refresh()
            if not quiet:
                level = profile.general.levels[index]
                toast(self, f"DPI: {level.dpi}")

        def fail(exc):
            previous = getattr(self, "_dpi_previous", None)
            if previous is not None:
                profile.general.active_level = previous
                if self.current_profile() is profile:
                    self.main_page._update_active_combo(profile.general)
            self._set_busy(None)
            self._update_status()
            toast(self, f"Не удалось переключить DPI: {exc}")

        def work():
            self.state.apply_general(profile)
            return profile.general.active_level

        run_async(work, done, fail)
        return False

    # ------------------------------------------------------------------
    def _dpi_popup_levels(self) -> tuple[list[int], int]:
        profile = self._tray_profile()
        if profile is None or profile.general is None:
            return [], 0
        enabled = self._enabled_levels(profile)
        levels = [profile.general.levels[i].dpi for i in enabled]
        active = 0
        for pos, index in enumerate(enabled):
            if index == profile.general.active_level:
                active = pos
        return levels, active

    def _dpi_slider_changed(self, pos: int) -> None:
        self.tray_set_dpi(pos, debounce=True, quiet=True)

    def _on_dpi_popup_destroyed(self, *_args) -> None:
        self._dpi_window = None

    def _on_dpi_popup_closed(self, _window) -> bool:
        self._dpi_window = None
        return False

    def show_dpi_slider(self) -> None:
        if self._tray_profile() is None:
            toast(self, "Ползунок DPI доступен для профиля подключённой мыши")
            self.present_window()
            return
        if self._dpi_window is not None:
            # Окно могло быть уже закрыто пользователем — GTK мог его
            # уничтожить, не прислав destroy.
            if self._dpi_window.get_realized():
                self._dpi_window.refresh()
                self._dpi_window.present()
                return
            self._dpi_window = None
        parent = self if self.get_visible() else None
        self._dpi_window = DpiPopup(
            parent, self._dpi_popup_levels, self._dpi_slider_changed)
        self._dpi_window.connect("close-request", self._on_dpi_popup_closed)
        self._dpi_window.connect("destroy", self._on_dpi_popup_destroyed)
        self._dpi_window.present()

    # ------------------------------------------------------------------
    def _set_busy(self, text: str | None):
        self.busy = text is not None
        self.spinner.set_visible(bool(text))
        if text:
            self.spinner.start()
            self.status_label.set_text(text)
        else:
            self.spinner.stop()
        if hasattr(self, "apply_btn"):
            self._update_apply_state()
        if getattr(self, "tray", None) is not None:
            self.tray.update()

    def _connect_device(self):
        self._set_busy("Поиск мыши Redragon M602-KS…")
        run_async(self._load_worker, self._device_loaded, self._device_error)

    def _load_worker(self):
        dev = Device.open()
        active = dev.active_profile
        profiles: dict[int, ProfileConfig] = {}
        order = [active] + [i for i in range(3) if i != active]
        for i in order:
            profiles[i] = dev.read_profile(i, light=(i != active))
        battery = dev.read_battery()
        return dev, profiles, battery

    def _device_loaded(self, result):
        dev, profiles, battery = result
        self.state = dev
        self.offline = False
        self.profiles = profiles
        self.active_profile = dev.active_profile
        self.selected_profile_key = f"device:{self.active_profile}"
        self.selected_local_path = None
        self.selected_local_profile = None
        self.battery = battery
        self._last_backup = None
        self._start_battery_timer()
        self._set_busy(None)
        self.refresh_profile_selector(
            select_key=f"device:{self.active_profile}")
        self._update_status()
        self._show_profile()
        toast(self, f"Подключено: {dev.device_info.connection}, "
                   f"прошивка {dev.firmware}")

    def _device_error(self, exc: Exception):
        self._set_busy(None)
        self.state = None
        self.offline = True
        self._make_offline_profiles()
        self._update_status(f"Нет связи с мышью: {exc}")
        self._show_profile()
        msg = str(exc)
        if "Нет доступа" in msg or "permission" in msg.lower() or "udev" in msg:
            error_dialog(
                self, "Нет доступа к мыши",
                "Linux не разрешает программе открыть HID-интерфейс.\n\n"
                "Запустите install.sh — он установит правило udev:\n"
                "  ./install.sh\n\n"
                "Затем переподключите мышь или выйдите и войдите в систему.")
        else:
            error_dialog(
                self, "Мышь не найдена",
                "Подключите Redragon M602-KS по USB-кабелю или вставьте "
                "ресивер 2,4 ГГц.\n\n"
                "Можно продолжать настраивать профиль в демонстрационном "
                "режиме: изменения сохранятся в файл, но не в мышь.")

    def _make_offline_profiles(self):
        self.profiles = {}
        for i in range(3):
            general = GeneralConfig.make_default()
            p = ProfileConfig(index=i, general=general,
                              buttons=default_buttons())
            p.notes.append("Демонстрационный режим: мышь не подключена.")
            self.profiles[i] = p
        self.active_profile = 0
        self.battery = BatteryStatus()

    def _update_status(self, extra: str | None = None):
        if extra:
            self.status_label.set_text(extra)
        elif self.state is None:
            self.status_label.set_text("Демо-режим — мышь не подключена")
        else:
            info = self.state.device_info
            parts = [info.connection,
                     f"прошивка {info.firmware or '—'}"]
            p = self.current_profile()
            if p is not None and not p.available:
                parts.append("профиль недоступен")
            if self.selected_local_profile is not None:
                parts.append(f"набор «{self.selected_local_profile.name}»")
                if (self.selected_local_profile.general_dirty
                        or self.selected_local_profile.buttons_dirty
                        or self.selected_local_profile.macros_dirty):
                    parts.append("не сохранён")
            self.status_label.set_text(" · ".join(parts))
        if self.battery.valid:
            self.battery_label.set_text(self.battery.text())
        else:
            self.battery_label.set_text("—")
        self._update_apply_state()
        self.tray.update()

    def _update_apply_state(self):
        current = self.current_profile()
        dirty = bool(current and (
            current.general_dirty or current.buttons_dirty
            or current.macros_dirty))
        enabled = (dirty and not self.busy and self.state is not None
                   and current is not None and current.available)
        self.apply_btn.set_sensitive(enabled)
        if enabled:
            self.apply_btn.add_css_class("suggested-action")
        else:
            self.apply_btn.remove_css_class("suggested-action")
        self.revert_action.set_enabled(dirty and not self.busy)
        if self.busy:
            self.apply_btn.set_label("Сохранение…")
        else:
            self.apply_btn.set_label("Сохранить")

    # ------------------------------------------------------------------
    def current_profile(self) -> ProfileConfig | None:
        if self.selected_local_profile is not None:
            return self.selected_local_profile
        return self.profiles.get(self.active_profile)

    def _profile_files(self) -> list[tuple[str, str, Path | None]]:
        choices: list[tuple[str, str, Path | None]] = []
        available = [
            idx for idx, profile in sorted(self.profiles.items())
            if profile.available
        ]
        for idx in available:
            if self.profiles[idx].available:
                if len(available) == 1:
                    mode = (self.state.device_info.connection
                            if self.state is not None else "мышь")
                    label = f"В мыши · {mode}"
                else:
                    label = f"В мыши · профиль {idx + 1}"
                choices.append((
                    f"device:{idx}",
                    label,
                    None,
                ))
        PRESET_DIR.mkdir(parents=True, exist_ok=True)
        for path in sorted(PRESET_DIR.glob("*.json")):
            try:
                data = read_json_file(path)
            except (OSError, ValueError):
                continue
            if data.get("format") != "redragon-m602ks-profile":
                continue
            name = str(data.get("name") or path.stem)
            choices.append((f"local:{path.name}", name, path))
        return choices

    def refresh_profile_selector(self, select_key: str | None = None):
        choices = self._profile_files()
        if not choices:
            choices = [(f"device:{self.active_profile}",
                        "Текущий профиль мыши",
                        None)]
        self._profile_choices = choices
        if select_key is not None:
            self.selected_profile_key = select_key
        if not any(key == self.selected_profile_key
                   for key, _label, _path in choices):
            self.selected_profile_key = f"device:{self.active_profile}"
            self.selected_local_path = None
            self.selected_local_profile = None
        self._updating_profile_selector = True
        self.profile_names.splice(
            0,
            self.profile_names.get_n_items(),
            [label for _key, label, _path in choices],
        )
        selected = next(
            (i for i, item in enumerate(choices)
             if item[0] == self.selected_profile_key),
            0,
        )
        self.profile_dd.set_selected(selected)
        self.profile_dd.set_sensitive(len(choices) > 1)
        self.profile_dd.set_tooltip_text(
            "Выберите сохранённый набор. Настройки попадут в мышь "
            "только после нажатия «Сохранить»."
            if len(choices) > 1
            else "Один доступный аппаратный профиль")
        self._updating_profile_selector = False

    def select_local_preset(self, path: Path, name: str | None = None):
        """Загрузить компьютерный профиль как черновик в текущий слот мыши."""
        key = f"local:{path.name}"
        self.refresh_profile_selector()
        choice = next(
            (item for item in self._profile_choices if item[0] == key),
            (key, name or path.stem, path),
        )
        self._request_profile_choice(choice)

    def _activate_profile_choice(self, choice: tuple[str, str, Path | None],
                                 mark_dirty: bool = True):
        key, name, path = choice
        if path is not None:
            base = self.profiles.get(self.active_profile)
            if base is None or not base.available:
                toast(self, "Нет доступного аппаратного профиля мыши")
                self.refresh_profile_selector()
                return
            try:
                general, buttons, macros = import_preset(path)
            except Exception as exc:  # noqa: BLE001
                error_dialog(self, "Не удалось загрузить профиль", str(exc))
                self.refresh_profile_selector()
                return
            draft = ProfileConfig(
                index=self.active_profile,
                name=name,
                general=general,
                buttons=buttons,
                button_tail=[],
                macros=macros,
                buttons_source="local",
                raw_general_blob=base.raw_general_blob,
                raw_button_blob=base.raw_button_blob,
                general_readable=base.general_readable,
                buttons_readable=base.buttons_readable,
                available=base.available,
                notes=list(base.notes),
            )
            # Switching a named profile prepares a draft only; never write
            # to the mouse just because the user selected it in the menu.
            if mark_dirty:
                draft.mark_general()
                draft.mark_buttons()
                for macro_index in macros:
                    draft.mark_macro(macro_index)
            self.selected_profile_key = key
            self.selected_local_path = path
            self.selected_local_profile = draft
            self.refresh_profile_selector(select_key=key)
            self._show_profile()
            self._update_status()
            toast(self, f"«{name}» загружен в черновик. Нажмите «Сохранить».")
            return

        try:
            index = int(key.split(":", 1)[1])
        except (IndexError, ValueError):
            index = self.active_profile
        profile = self.profiles.get(index)
        if profile is None or not profile.available:
            toast(self, "Этот аппаратный профиль сейчас недоступен")
            self.refresh_profile_selector()
            return

        def show_device_profile():
            self.selected_profile_key = key
            self.selected_local_path = None
            self.selected_local_profile = None
            self.active_profile = index
            self.refresh_profile_selector(select_key=key)
            self._show_profile()
            self._update_status()

        if (self.state is not None and index != self.state.active_profile):
            def done(_):
                self.active_profile = index
                show_device_profile()
                toast(self, f"Переключён аппаратный профиль {index + 1}")

            def fail(exc):
                self.refresh_profile_selector()
                toast(self, f"Мышь не переключила профиль: {exc}")

            run_async(lambda: self.state.set_active_profile(index), done, fail)
        else:
            show_device_profile()

    # ------------------------------------------------------------------
    def _show_profile(self):
        p = self.current_profile()
        if p is None:
            return
        self.main_page.load(p)
        self.lighting_page.load(p)
        self.macros_page.load(p)
        self.profiles_page.load(p)
        self.advanced_page.load(p)
        self._update_apply_state()

    def _profile_selected(self, dd: Gtk.DropDown, _p):
        if self._updating_profile_selector:
            return
        selected = int(dd.get_selected())
        if not 0 <= selected < len(self._profile_choices):
            return
        choice = self._profile_choices[selected]
        if choice[0] == self.selected_profile_key:
            return
        self._request_profile_choice(choice)

    def _request_profile_choice(self, choice):
        current = self.current_profile()
        dirty = bool(current and (
            current.general_dirty or current.buttons_dirty
            or current.macros_dirty))
        if dirty:
            from .ui_utils import confirm
            confirm(
                self,
                "Заменить текущий черновик?",
                "Несохранённые изменения будут потеряны. Уже сохранённые "
                "настройки мыши останутся без изменений.",
                "Переключить профиль",
                lambda: self._discard_and_activate(choice),
            )
            self.refresh_profile_selector(select_key=self.selected_profile_key)
            return
        self._activate_profile_choice(choice)

    def _discard_and_activate(self, choice):
        if self.selected_local_path is not None:
            previous = (
                self.selected_profile_key,
                self.selected_local_profile.name
                if self.selected_local_profile else self.selected_local_path.stem,
                self.selected_local_path,
            )
            self._activate_profile_choice(previous, mark_dirty=False)
            self._activate_profile_choice(choice)
            return

        if self.state is None:
            self._make_offline_profiles()
            self.refresh_profile_selector(select_key="device:0")
            self._activate_profile_choice(choice)
            return

        self._set_busy("Перечитываю текущие настройки перед переключением…")

        def work():
            return self.state.read_profile(self.active_profile)

        def done(profile):
            self.profiles[self.active_profile] = profile
            self._set_busy(None)
            self._activate_profile_choice(choice)

        def fail(exc):
            self._set_busy(None)
            toast(self, f"Не удалось перечитать профиль: {exc}")

        run_async(work, done, fail)

    # ------------------------------------------------------------------
    def note_general_changed(self):
        p = self.current_profile()
        if p:
            p.mark_general()
        self._update_apply_state()

    def note_buttons_changed(self):
        p = self.current_profile()
        if p:
            p.mark_buttons()
        self._update_apply_state()

    def note_macro_changed(self):
        self._update_apply_state()

    def refresh_main_page(self):
        p = self.current_profile()
        if p:
            self.main_page.load(p)

    def refresh_macros_page(self):
        p = self.current_profile()
        if p:
            self.macros_page.refresh()

    def reload_pages(self):
        p = self.current_profile()
        if p:
            self.main_page.load(p)
            self.lighting_page.load(p)
            self.macros_page.load(p)
            self.profiles_page.load(p)
            self.advanced_page.load(p)
            self._update_apply_state()

    # ------------------------------------------------------------------
    def apply(self):
        p = self.current_profile()
        if p is None or self.busy:
            return
        if not (p.general_dirty or p.buttons_dirty or p.macros_dirty):
            toast(self, "Нет изменений для применения")
            return
        if self.state is None:
            toast(self, "Мышь не подключена — изменения некуда записать")
            return
        if not p.available:
            toast(self, "Этот профиль не поддерживается прошивкой мыши — "
                        "запись отключена")
            return
        need_confirm = ((p.general_dirty and not p.general_readable) or
                        (p.buttons_dirty and not p.buttons_readable))
        if need_confirm:
            from .ui_utils import confirm
            confirm(
                self, "Профиль прочитан не полностью",
                "Мышь не отдала текущие настройки этого профиля (возможно, "
                "он неактивен на ресивере). Запись заменит неизвестные "
                "значения показанными на экране.\n\n"
                "Рекомендуется сначала переключить мышь на этот профиль "
                "или подключить её кабелем.",
                "Записать всё равно",
                lambda: self._do_apply(allow_unread=True))
            return
        self._do_apply(allow_unread=False)

    def _do_apply(self, allow_unread: bool):
        p = self.current_profile()
        if p is None or self.busy:
            return
        self._set_busy("Запись настроек в мышь…")
        self.apply_btn.set_sensitive(False)

        def progress(text: str):
            GLib.idle_add(self.status_label.set_text, text)

        def work():
            return self.state.apply_profile(p, progress,
                                            allow_unread=allow_unread)

        def done(path):
            self._last_backup = path
            if (self.selected_local_path is not None
                    and self.selected_local_profile is p):
                try:
                    export_preset(self.selected_local_path, p)
                except OSError as exc:
                    toast(self, f"В мышь записано, но профиль не обновлён: {exc}")
            self._set_busy(None)
            self._update_apply_state()
            self._update_status()
            if path is None:
                toast(self, "Записано, но резервную копию создать не удалось")
            else:
                toast(self, "Настройки записаны в память мыши")
            # Перечитываем профиль, чтобы показать фактическое состояние.
            GLib.timeout_add(400, self.reload_all)

        def fail(exc):
            self._set_busy(None)
            self._update_apply_state()
            error_dialog(
                self, "Ошибка записи",
                f"{exc}\n\nПеред записью была создана резервная копия. "
                "Откройте «Дополнительно → Восстановить из копии», если "
                "настройки мыши выглядят неправильно.")

        run_async(work, done, fail)

    def revert(self):
        p = self.current_profile()
        if p is None:
            return

        def do():
            if self.selected_local_path is not None:
                self._activate_profile_choice((
                    self.selected_profile_key,
                    p.name or self.selected_local_path.stem,
                    self.selected_local_path,
                ), mark_dirty=False)
                toast(self, "Черновик локального профиля перезагружен")
                return
            if self.state is not None:
                self._set_busy("Чтение настроек из мыши…")

                def work():
                    return self.state.read_profile(self.active_profile)

                def done(newp):
                    self.profiles[self.active_profile] = newp
                    self._set_busy(None)
                    self._show_profile()
                    self._update_status()
                    toast(self, "Изменения отменены")

                def fail(exc):
                    self._set_busy(None)
                    toast(self, f"Не удалось перечитать: {exc}")

                run_async(work, done, fail)
            else:
                self._make_offline_profiles()
                self._show_profile()
                toast(self, f"Изменения отменены")

        from .ui_utils import confirm
        confirm(self, "Отменить изменения?",
                "Несохранённые изменения текущего профиля будут потеряны.",
                "Отменить изменения", do)

    def reload_all(self):
        if self.state is None:
            self.reconnect()
            return
        self._set_busy("Обновление данных…")

        def work():
            dev = self.state
            active = dev.active_profile
            profiles = {i: dev.read_profile(i, light=(i != active))
                        for i in range(3)}
            battery = dev.read_battery()
            return dev, profiles, battery

        def done(result):
            dev, profiles, battery = result
            self.state = dev
            self.profiles = profiles
            self.battery = battery
            self._set_busy(None)
            self._show_profile()
            self._update_status()
            toast(self, "Данные обновлены")

        def fail(exc):
            self._set_busy(None)
            toast(self, f"Ошибка обновления: {exc}")

        run_async(work, done, fail)

    def reconnect(self):
        self.state = None
        self._connect_device()

    def refresh_battery(self):
        if self.state is None:
            return

        def done(st):
            self.battery = st
            self._update_status()
            toast(self, f"Заряд: {st.text()}")
            p = self.current_profile()
            if p:
                self.advanced_page.load(p)

        def fail(exc):
            toast(self, f"Не удалось прочитать заряд: {exc}")

        run_async(lambda: self.state.read_battery(retries=4), done, fail)

    def test_button_outputs(self):
        if self.state is None:
            toast(self, "Сначала подключите мышь")
            return

        def start():
            self._set_busy("Слушаю отчёты мыши — нажимайте кнопки…")

            def done(result):
                self._set_busy(None)
                names = (
                    (0x01, "левая"),
                    (0x02, "правая"),
                    (0x04, "средняя"),
                    (0x08, "боковая 1"),
                    (0x10, "боковая 2"),
                )
                found = [
                    f"{name}: {'есть отклик' if result['counts'][bit] else 'нет отклика'}"
                    for bit, name in names
                ]
                try:
                    from .system_settings import PointerSettings
                    left_handed = PointerSettings.load().left_handed
                except Exception:
                    left_handed = False
                note = (
                    "\n\nВключён левосторонний режим GNOME: система меняет "
                    "местами левую и правую кнопки."
                    if left_handed else ""
                )
                error_dialog(
                    self,
                    "Отклик кнопок мыши",
                    "Проверка только слушала стандартные HID-отчёты; "
                    "настройки мыши не изменялись.\n\n"
                    + "\n".join(found)
                    + f"\n\nПрочитано отчётов: {result['reports']}."
                    + note
                    + "\n\nЭтот тест подтверждает результат работы кнопок, "
                    "но не может прочитать их скрытые назначения из памяти "
                    "мыши.",
                )

            def fail(exc):
                self._set_busy(None)
                error_dialog(self, "Не удалось проверить кнопки", str(exc))

            run_async(
                lambda: self.state.observe_button_outputs(duration=12),
                done,
                fail,
            )

        from .ui_utils import confirm
        confirm(
            self,
            "Проверить отклик кнопок?",
            "В течение 12 секунд нажмите левую, правую, среднюю и боковые "
            "кнопки. Проверка только читает входные HID-отчёты и ничего "
            "не записывает в мышь.",
            "Начать проверку",
            start,
        )

    # ------------------------------------------------------------------
    def _show_backups(self):
        self.stack.set_visible_child_name("advanced")
        p = self.current_profile()
        if p:
            self.advanced_page.load(p)

    def _about(self):
        dlg = Adw.AboutDialog(
            application_name="Redragon M602-KS для Linux",
            application_icon=APP_ID,
            developer_name="LokiLoop",
            version=APP_VERSION,
            comments="Нативная программа управления мышью Redragon M602-KS "
                     "для GNOME. Настройки DPI, подсветки, кнопок и макросов "
                     "записываются в память мыши по протоколу SinoWealth.",
            license_type=Gtk.License.GPL_3_0,
            website="https://github.com/LokiLoop/redragon-m602ks-linux",
            issue_url="https://github.com/LokiLoop/redragon-m602ks-linux/issues",
        )
        dlg.add_credit_section(
            "Протокол и исследования",
            ["SinoWealth BY24G", "libratbag", "redragon-m910ks"])
        dlg.present(self)
