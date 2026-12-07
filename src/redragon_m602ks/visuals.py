# SPDX-License-Identifier: GPL-3.0-or-later
"""Общие визуальные элементы для рендера Redragon M602-KS."""

from __future__ import annotations

import colorsys
import math
import time
from pathlib import Path

import cairo

from .protocol import GeneralConfig


def find_mouse_image() -> Path | None:
    source = Path(__file__).resolve()
    for parent in source.parents:
        candidate = parent / "data" / "images" / "m602ks-mouse.png"
        if candidate.is_file():
            return candidate
    return None


def draw_led_glow(cr, width: int, height: int,
                  general: GeneralConfig | None) -> None:
    """Пульсирующий контур корпуса, окрашенный выбранным LED-эффектом."""
    if general is None:
        return
    effect = general.led.effect
    if effect == 10:
        return

    now = time.monotonic()
    speed, _brightness = general.led.mode(effect)
    speed = max(1, min(3, speed))
    phase = now * (0.65 + (4 - speed) * 0.32)
    colors = general.led.color_list(effect)
    if effect in (1, 4, 8, 9):
        shift = (now * (0.11 + (4 - speed) * 0.06)) % 1.0
        colors = [
            tuple(round(channel * 255) for channel in
                  colorsys.hsv_to_rgb((shift + i / 7) % 1.0, 0.92, 1.0))
            for i in range(7)
        ]
    elif not colors:
        colors = [(0, 210, 255)]

    pulse = 0.42 + 0.34 * (0.5 + 0.5 * math.sin(phase * 2.0))
    if effect == 7:
        pulse = 0.12 if int(now * (4 + speed)) % 2 else 0.82
    if effect in (2, 6):
        pulse = 0.62

    cr.save()
    cr.scale(width / 376.0, height / 259.0)

    def color_source(alpha: float):
        pattern = cairo.LinearGradient(14, 133, 362, 47)
        if len(colors) == 1:
            colors_for_stroke = (colors[0], colors[0])
        else:
            colors_for_stroke = colors
        for i, color in enumerate(colors_for_stroke):
            offset = i / max(1, len(colors_for_stroke) - 1)
            pattern.add_color_stop_rgba(
                offset,
                color[0] / 255,
                color[1] / 255,
                color[2] / 255,
                alpha,
            )
        return pattern

    def outline():
        # Трассировка внешнего контура оригинального рендера мыши.
        cr.move_to(14, 133)
        cr.curve_to(12, 120, 17, 109, 31, 99)
        cr.curve_to(55, 83, 91, 69, 121, 56)
        cr.curve_to(164, 36, 205, 15, 253, 10)
        cr.curve_to(303, 5, 343, 18, 362, 47)
        cr.curve_to(375, 68, 375, 103, 365, 129)
        cr.curve_to(354, 158, 330, 184, 303, 202)
        cr.curve_to(273, 223, 236, 239, 198, 246)
        cr.curve_to(164, 252, 127, 246, 97, 230)
        cr.curve_to(66, 212, 37, 183, 22, 157)
        cr.curve_to(17, 148, 14, 140, 14, 133)
        cr.close_path()

    for line_width, alpha in ((24, 0.035), (14, 0.075), (7, pulse * 0.24)):
        cr.new_path()
        outline()
        cr.set_line_width(line_width)
        cr.set_source(color_source(alpha))
        cr.stroke()
    cr.new_path()
    outline()
    cr.set_line_width(2.2)
    cr.set_source(color_source(min(0.9, pulse + 0.22)))
    cr.stroke()
    cr.restore()
