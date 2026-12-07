# SPDX-License-Identifier: GPL-3.0-or-later
"""Точка входа GTK-приложения."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from .constants import APP_ID, APP_NAME  # noqa: E402
from .window import MainWindow  # noqa: E402

CSS = """
@define-color accent_bg_color #2f9bff;
@define-color accent_color #7cc4ff;
@define-color accent_fg_color #ffffff;

window.background {
    background-image:
        radial-gradient(circle at 12% 38%, alpha(#2f9bff, 0.16),
                        transparent 42%),
        radial-gradient(circle at 88% 62%, alpha(#7a5cff, 0.13),
                        transparent 45%),
        linear-gradient(180deg, alpha(#2f9bff, 0.16) 0%,
                        transparent 42%),
        radial-gradient(circle at 50% -5%, alpha(#2f9bff, 0.50),
                        transparent 70%),
        radial-gradient(circle at 108% 108%, alpha(#7a5cff, 0.30),
                        transparent 65%),
        linear-gradient(150deg, #05070f 0%, #071224 45%,
                        #0a1730 70%, #080b16 100%);
    color: #eef6ff;
    border-radius: 14px;
}
toolbarview, toolbarview > stack {
    background: transparent;
}
headerbar {
    background-color: alpha(#0a1424, 0.22);
    background-image: linear-gradient(180deg, alpha(white, 0.11),
                                      alpha(white, 0.01));
    border-bottom: 1px solid alpha(white, 0.12);
    border-top-left-radius: 14px;
    border-top-right-radius: 14px;
    box-shadow: inset 0 1px 0 alpha(white, 0.14);
}
viewswitcherbar {
    background-color: alpha(#070c18, 0.45);
    border-top: 1px solid alpha(white, 0.08);
    box-shadow: inset 0 1px 0 alpha(white, 0.06);
}
viewswitcherbar viewswitcher button,
headerbar viewswitcher button {
    border-radius: 12px;
    padding: 4px 12px;
    min-height: 30px;
    color: alpha(#eef6ff, 0.76);
    background: transparent;
    border: 1px solid transparent;
    box-shadow: none;
}
viewswitcherbar viewswitcher button:hover,
headerbar viewswitcher button:hover {
    background-color: alpha(white, 0.06);
    color: #ffffff;
}
viewswitcherbar viewswitcher button.toggle:checked,
headerbar viewswitcher button.toggle:checked {
    background-image: linear-gradient(160deg, alpha(white, 0.28),
                                      alpha(#2f9bff, 0.10));
    border: 1px solid alpha(white, 0.35);
    color: #ffffff;
    box-shadow: inset 0 1px 0 alpha(white, 0.35);
}
viewswitcher button:checked label {
    color: #ffffff;
    font-weight: 700;
}
headerbar viewswitcher button {
    padding: 2px 9px;
    min-height: 28px;
}
headerbar viewswitcher button label {
    font-size: 0.88em;
}

button {
    border-radius: 12px;
    border: 1px solid alpha(white, 0.20);
    background-image: linear-gradient(160deg, alpha(white, 0.18),
                                      alpha(white, 0.04));
    box-shadow: inset 0 1px 0 alpha(white, 0.22);
    color: #f2f8ff;
}
button:hover {
    background-image: linear-gradient(160deg, alpha(white, 0.24),
                                      alpha(white, 0.07));
}
button:active {
    background-image: linear-gradient(180deg, alpha(#2f9bff, 0.30),
                                      alpha(#0a63b8, 0.20));
}
button.flat {
    background: transparent;
    border-color: transparent;
    box-shadow: none;
}
button.flat:hover {
    background-color: alpha(white, 0.07);
}
button.suggested-action {
    background-image: linear-gradient(180deg, alpha(#5cb6ff, 0.95),
                                      alpha(#0066cf, 0.92));
    border: 1px solid alpha(#bfe6ff, 0.55);
    color: #ffffff;
    font-weight: 700;
    box-shadow: inset 0 1px 0 alpha(white, 0.40);
}
button.suggested-action:hover {
    background-image: linear-gradient(180deg, #58b4ff, #0a74e0);
}
button.suggested-action:disabled {
    background-image: linear-gradient(180deg, alpha(white, 0.08),
                                      alpha(white, 0.02));
    background-color: alpha(white, 0.04);
    border-color: alpha(white, 0.10);
    color: alpha(white, 0.45);
    box-shadow: inset 0 1px 0 alpha(white, 0.08);
}
button.circular {
    border-radius: 999px;
}
.color-dot,
.mouse-hotspot {
    border-radius: 999px;
}
headerbar button {
    background-image: linear-gradient(160deg, alpha(white, 0.12),
                                      alpha(white, 0.02));
    border: 1px solid alpha(white, 0.14);
    box-shadow: inset 0 1px 0 alpha(white, 0.16);
}
headerbar button:hover {
    background-image: linear-gradient(160deg, alpha(white, 0.18),
                                      alpha(white, 0.05));
}
headerbar button:focus,
headerbar button:focus-visible,
headerbar dropdown:focus-within,
viewswitcher button:focus,
viewswitcher button:focus-visible {
    outline: none;
}
headerbar button.titlebutton {
    border-radius: 12px;
}
headerbar button.suggested-action {
    background-image: linear-gradient(180deg, alpha(#5cb6ff, 0.95),
                                      alpha(#0066cf, 0.92));
    border: 1px solid alpha(#bfe6ff, 0.55);
    box-shadow: inset 0 1px 0 alpha(white, 0.40);
}

.profile-select {
    background-color: alpha(white, 0.055);
    background-image: linear-gradient(180deg, alpha(white, 0.05),
                                      alpha(white, 0.01));
    border: 1px solid alpha(white, 0.12);
    border-radius: 12px;
    box-shadow: inset 0 1px 0 alpha(white, 0.08);
    padding: 2px 8px;
}
.profile-select button {
    background: transparent;
    background-image: none;
    border-color: transparent;
    box-shadow: none;
}

preferencesgroup {
    margin-bottom: 10px;
}
preferencesgroup > box > box.header {
    margin-bottom: 4px;
}
preferencesgroup label.h4 {
    color: #eef6ff;
    font-size: 0.96em;
    font-weight: 700;
}
preferencesgroup > box > box.header label.body {
    color: alpha(#e9f4ff, 0.84);
    font-size: 0.82em;
}
preferencesgroup > box > box:last-child {
    background-color: alpha(#cfe6ff, 0.07);
    background-image: linear-gradient(180deg, alpha(white, 0.065),
                                      alpha(white, 0.008));
    border: 1px solid alpha(white, 0.12);
    border-radius: 18px;
    box-shadow: inset 0 1px 0 alpha(white, 0.18),
                0 16px 38px alpha(black, 0.34);
}
preferencesgroup row {
    min-height: 30px;
    background: transparent;
    border-color: alpha(white, 0.06);
}
preferencesgroup row:hover {
    background-color: alpha(white, 0.055);
}
preferencesgroup row .title {
    font-size: 0.94em;
}
preferencesgroup row .subtitle {
    font-size: 0.79em;
    color: alpha(#e9f4ff, 0.86);
}

switch {
    background-color: alpha(white, 0.10);
    border: 1px solid alpha(white, 0.12);
}
switch:checked {
    background-image: linear-gradient(180deg, alpha(#5cb6ff, 0.90),
                                      alpha(#0a63b8, 0.90));
    border: 1px solid alpha(#bfe6ff, 0.50);
}
scale > trough {
    background-color: alpha(white, 0.12);
    border-radius: 999px;
}
scale > trough > highlight {
    background-image: linear-gradient(90deg, alpha(#2f9bff, 0.90),
                                      alpha(#7cc4ff, 0.90));
}
checkbutton check:checked {
    background-image: linear-gradient(180deg, #4da3ff, #0a63b8);
    border: 1px solid alpha(#a9dcff, 0.55);
    color: #ffffff;
}

entry, spinbutton, dropdown {
    background-color: alpha(white, 0.07);
    background-image: linear-gradient(180deg, alpha(white, 0.05),
                                      alpha(white, 0.01));
    border: 1px solid alpha(white, 0.14);
    border-radius: 12px;
}
entry:focus, spinbutton:focus, dropdown:focus {
    border-color: alpha(#7cc4ff, 0.55);
    box-shadow: 0 0 10px alpha(#2f9bff, 0.25);
}

popover > contents {
    background-color: alpha(#0a1424, 0.80);
    background-image: linear-gradient(180deg, alpha(white, 0.06),
                                      alpha(white, 0.01));
    border: 1px solid alpha(white, 0.14);
    border-radius: 14px;
    box-shadow: 0 18px 40px alpha(black, 0.40);
}
popover.menu modelbutton {
    min-height: 30px;
    padding-top: 2px;
    padding-bottom: 2px;
    border-radius: 10px;
}
popover.menu modelbutton:hover {
    background-color: alpha(#2f9bff, 0.18);
}

scrollbar slider {
    background: alpha(white, 0.18);
    border-radius: 999px;
    min-width: 6px;
    min-height: 6px;
}
scrollbar slider:hover {
    background: alpha(white, 0.30);
}
tooltip {
    background-color: alpha(#0a1424, 0.95);
    border: 1px solid alpha(white, 0.12);
    border-radius: 10px;
}

.app-status {
    background-color: alpha(#070c16, 0.40);
    border-top: 1px solid alpha(white, 0.08);
    border-bottom-left-radius: 14px;
    border-bottom-right-radius: 14px;
}
.app-status label {
    color: alpha(#cfe6ff, 0.78);
}

.profile-pill {
    border-radius: 999px;
    padding: 2px 10px;
    background: alpha(currentColor, 0.08);
}
.macro-event-delay {
    font-feature-settings: "tnum";
}

.mouse-hotspot {
    min-width: 30px;
    min-height: 30px;
    padding: 0;
    font-weight: 700;
    color: #ffffff;
    background-color: alpha(#0b1626, 0.72);
    border: 1px solid alpha(#bfe3ff, 0.55);
    box-shadow: inset 0 1px 0 alpha(white, 0.15),
                0 0 14px alpha(#2f9bff, 0.35);
}
.mouse-hotspot:hover,
.mouse-hotspot:focus {
    background-image: linear-gradient(180deg, alpha(#4da3ff, 0.45),
                                      alpha(#0a63b8, 0.35));
    border-color: alpha(#dff2ff, 0.90);
    box-shadow: 0 0 18px alpha(#2f9bff, 0.55);
}
.mouse-hotspot-selected {
    background-image: linear-gradient(180deg, #3ba4ff, #0066cf);
    border: 1px solid alpha(#eaf7ff, 0.90);
    box-shadow: 0 0 20px 3px alpha(#2f9bff, 0.60);
}

.color-dot {
    min-width: 22px;
    min-height: 22px;
    padding: 0;
    border: 1px solid alpha(white, 0.40);
    border-radius: 999px;
    box-shadow: 0 0 0 1px alpha(black, 0.25),
                0 0 10px alpha(black, 0.25);
}
.color-dot:hover,
.color-dot:focus {
    border-color: alpha(white, 0.85);
    box-shadow: 0 0 10px 2px alpha(#7cc4ff, 0.45);
}
.color-scale {
    min-height: 24px;
    padding: 0;
}
.color-scale trough {
    min-height: 6px;
    border-radius: 999px;
}
"""


class M602Application(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID,
                         flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_application_name("Redragon M602-KS")
        GLib.set_prgname("redragon-m602ks")
        style = Adw.StyleManager.get_default()
        style.set_color_scheme(Adw.ColorScheme.DEFAULT)
        provider = Gtk.CssProvider()
        try:
            provider.load_from_string(CSS)
        except AttributeError:
            provider.load_from_data(CSS.encode(), -1)
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def do_activate(self):
        win = self.props.active_window
        if win is None:
            win = MainWindow(self)
            self._window = win
            self.hold()

            def destroyed(*_a):
                self.release()

            win.connect("destroy", destroyed)
        win.present()
