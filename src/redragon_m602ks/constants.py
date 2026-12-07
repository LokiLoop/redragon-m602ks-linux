# SPDX-License-Identifier: GPL-3.0-or-later
"""Статические данные для Redragon M602-KS.

Все значения взяты из Cfg.ini официального драйвера и из протокола
SinoWealth BY24G (OemDrv.exe / libratbag).
"""

from __future__ import annotations

APP_ID = "ru.redragon.M602KS"
APP_NAME = "Redragon M602-KS"
APP_NAME_RU = "Redragon M602-KS"
APP_VERSION = "1.0.0"

VENDOR_ID = 0x258A
PRODUCT_WIRED = 0x002E
PRODUCT_DONGLE = 0x002F
PSD = (0x20, 0x26, 0x26, 0x1E)

# Cfg.ini: DPISET=250,500,...,8000 (24 значения)
DPI_LADDER: tuple[int, ...] = (
    250, 500, 750, 1000, 1200, 1500, 1750, 2000,
    2250, 2400, 2750, 3000, 3250, 3500, 3750, 4000,
    4500, 5000, 5500, 6000, 6500, 7000, 7500, 8000,
)
DPI_MIN = DPI_LADDER[0]
DPI_MAX = DPI_LADDER[-1]
DPI_DEFAULT_LEVELS = (500, 1000, 2000, 3000, 4000)
DPI_DEFAULT_COLORS = (
    (255, 0, 0),
    (0, 0, 255),
    (0, 255, 0),
    (255, 0, 255),
    (255, 255, 0),
)
MAX_DPI_LEVELS = 8

REPORT_RATES = (125, 250, 500, 1000)
RATE_TO_CODE = {125: 1, 250: 2, 500: 3, 1000: 4}
CODE_TO_RATE = {v: k for k, v in RATE_TO_CODE.items()}

# Порядок и названия эффектов из Text/*/text.xml официальной программы.
LED_EFFECTS: tuple[dict, ...] = (
    {"id": 1, "name": "Цветной поток", "colors": 0, "random": True,
     "hint": "Плавно переливающиеся цвета, движущиеся по корпусу."},
    {"id": 2, "name": "Постоянный цвет", "colors": 1,
     "hint": "Один выбранный цвет без мерцания."},
    {"id": 3, "name": "Дыхание", "colors": 7,
     "hint": "Плавное затухание и разгорание до семи цветов."},
    {"id": 4, "name": "Цветной шлейф", "colors": 0,
     "hint": "За мышью тянется цветной след."},
    {"id": 5, "name": "Неон", "colors": 0,
     "hint": "Яркое неоновое свечение."},
    {"id": 6, "name": "Цветной статичный", "colors": 5,
     "hint": "Несколько статичных цветов одновременно."},
    {"id": 7, "name": "Мерцание", "colors": 2,
     "hint": "Быстрое переключение двух цветов."},
    {"id": 8, "name": "Звёзды", "colors": 0,
     "hint": "Мерцающие точки, как звёзды."},
    {"id": 9, "name": "Волна", "colors": 0,
     "hint": "Бегущая волна цвета."},
    {"id": 10, "name": "Подсветка выключена", "colors": 0,
     "hint": "Полностью отключить подсветку."},
)
LED_BY_ID = {e["id"]: e for e in LED_EFFECTS}
LED_DEFAULT_COLORS: dict[int, list[tuple[int, int, int]]] = {
    2: [(255, 0, 0)],
    3: [(255, 0, 0), (255, 128, 0), (255, 255, 0), (0, 255, 0),
        (0, 128, 255), (0, 0, 255), (160, 0, 255)],
    6: [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 0, 255), (255, 255, 0)],
    7: [(255, 0, 0), (0, 0, 255)],
}

# Смещения внутри 146-байтового general-блока (не внутри 520-байтного отчёта).
# Проверены по дизассемблеру OemDrv.exe и живым дампам M910-KS (тот же OEM-драйвер).
LED_MODE_OFFSET = {
    1: 0x3E,
    2: 0x40,
    3: 0x44,
    4: 0x5B,
    5: 0x5C,
    6: 0x5D,
    7: 0x7C,
    8: 0x83,
    9: 0x84,
    10: 0x85,
}
LED_MODE_HIGH_NIBBLE_ONLY = {4, 10}
LED_COLOR_OFFSET = {
    2: 0x41,
    3: 0x46,
    6: 0x5E,
    7: 0x7D,
}
LED_COLOR_SLOTS = {2: 1, 3: 7, 6: 10, 7: 2}
# Число цветовых слотов, которое показывает официальный редактор.
# Эффект 6 хранит 10 ячеек в блоке, но UI предлагает 5 (шестая
# дублируется прошивкой/пакером).
LED_EDITABLE_COLOR_COUNTS = {2: 1, 3: 7, 6: 5, 7: 2}
LED3_COUNT_OFFSET = 0x45
LED1_RANDOM_OFFSET = 0x3F
GENERAL_ACTIVE_EFFECT_OFFSET = 0x3D

# 10 логических кнопок M602-KS.
BUTTON_LABELS: tuple[str, ...] = (
    "Левая кнопка",
    "Правая кнопка",
    "Средняя кнопка (колесо)",
    "Боковая кнопка «Назад»",
    "Боковая кнопка «Вперёд»",
    "DPI +",
    "DPI −",
    "Дополнительное действие 8",
    "Дополнительное действие 9",
    "Дополнительное действие 10",
)
# Индексы физических кнопок в 20-элементной матрице M602-KS.
# Логический порядок: левая, правая, средняя, назад, вперёд,
# DPI+, DPI−, подсветка, профиль, профиль.
# Правая кнопка — слот 1, как в Cfg.ini: проверено на живой мыши
# (обнуление слота 1 ломает правый клик).
BUTTON_MATRIX_INDEX = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9)

# Координаты семи физических кнопок в оригинальном рендере из комплекта
# драйвера M602-KS: Mark1..Mark7 из Cfg.ini, формат (x, y, w, h).
BUTTON_HOTSPOTS: tuple[tuple[int, int, int, int], ...] = (
    (126, 155, 25, 25),
    (55, 105, 25, 25),
    (109, 95, 25, 25),
    (221, 137, 25, 25),
    (257, 104, 25, 25),
    (157, 58, 25, 25),
    (196, 30, 25, 25),
)

# Действия мыши: (код, русское имя)
MOUSE_ACTIONS = (
    ("left", "Левый клик"),
    ("right", "Правый клик"),
    ("middle", "Средний клик"),
    ("forward", "Вперёд"),
    ("back", "Назад"),
    ("dblclick", "Двойной клик"),
    ("rdblclick", "Двойной правый клик"),
    ("threeclick", "Тройной клик"),
    ("scrollup", "Прокрутка вверх"),
    ("scrolldown", "Прокрутка вниз"),
)
# Стандартные HID-биты кнопок мыши.
MOUSE_BIT = {"left": 0x01, "right": 0x02, "middle": 0x04,
             "back": 0x08, "forward": 0x10}

MEDIA_ACTIONS = (
    # (байт, бит, русское имя)
    (0, 0x08, "Плей / Пауза"),
    (0, 0x04, "Стоп"),
    (0, 0x02, "Предыдущий трек"),
    (0, 0x01, "Следующий трек"),
    (0, 0x40, "Громкость +"),
    (0, 0x80, "Громкость −"),
    (0, 0x10, "Выключить звук"),
)
WEB_ACTIONS = (
    (1, 0x01, "Поиск"),
    (1, 0x02, "Проводник"),
    (1, 0x10, "Почта"),
    (1, 0x20, "Калькулятор"),
    (2, 0x02, "Домашняя страница"),
    (2, 0x04, "Назад (браузер)"),
    (2, 0x08, "Вперёд (браузер)"),
    (2, 0x10, "Остановить загрузку"),
    (2, 0x20, "Обновить"),
    (2, 0x40, "Избранное"),
)

SPECIAL_ACTIONS = (
    (0x50, 0x06, "Переключить профиль"),
    (0x50, 0x04, "Переключить частоту опроса"),
    (0x50, 0x07, "Переключить эффект подсветки"),
)
DPI_ACTIONS = (
    (0x41, 0x00, "Следующий уровень DPI"),
    (0x41, 0x01, "DPI +"),
    (0x41, 0x02, "DPI −"),
)

# ---------------------------------------------------------------- HID usage
# Таблица «имя клавиши GTK/GDK -> HID keyboard usage».
HID_USAGE: dict[str, int] = {
    "Escape": 0x29, "Tab": 0x2B, "Caps_Lock": 0x39, "BackSpace": 0x2A,
    "Return": 0x28, "KP_Enter": 0x58, "space": 0x2C,
    "minus": 0x2D, "equal": 0x2E, "bracketleft": 0x2F, "bracketright": 0x30,
    "backslash": 0x31, "semicolon": 0x33, "apostrophe": 0x34, "grave": 0x35,
    "comma": 0x36, "period": 0x37, "slash": 0x38,
    "Insert": 0x49, "Home": 0x4A, "Prior": 0x4B, "Delete": 0x4C,
    "End": 0x4D, "Next": 0x4E, "Right": 0x4F, "Left": 0x50,
    "Down": 0x51, "Up": 0x52, "Num_Lock": 0x53,
    "KP_Divide": 0x54, "KP_Multiply": 0x55, "KP_Subtract": 0x56,
    "KP_Add": 0x57, "KP_Decimal": 0x63, "KP_Equal": 0x67,
    "Print": 0x46, "Scroll_Lock": 0x47, "Pause": 0x48,
    "Menu": 0x65, "Help": 0x75, "Undo": 0x7A, "Cut": 0x7B,
    "Copy": 0x7C, "Paste": 0x7D, "Find": 0x7E,
    "XF86AudioMute": 0x7F, "XF86AudioRaiseVolume": 0x80,
    "XF86AudioLowerVolume": 0x81, "XF86AudioPlay": 0xCD,
    "XF86AudioStop": 0xB7, "XF86AudioPrev": 0xB6, "XF86AudioNext": 0xB5,
    # Модификаторы как отдельные HID-коды (для макросов).
    "Control_L": 0xE0, "Control_R": 0xE4,
    "Shift_L": 0xE1, "Shift_R": 0xE5,
    "Alt_L": 0xE2, "Alt_R": 0xE6,
    "Super_L": 0xE3, "Super_R": 0xE7,
    "Meta_L": 0xE3, "Meta_R": 0xE7,
}
for _i, _c in enumerate("abcdefghijklmnopqrstuvwxyz"):
    HID_USAGE[_c] = 0x04 + _i
    HID_USAGE[_c.upper()] = 0x04 + _i
for _i, _c in enumerate("1234567890"):
    HID_USAGE[_c] = 0x1E + _i
for _i in range(1, 13):
    HID_USAGE[f"F{_i}"] = 0x3A + _i - 1
for _i, _c in enumerate(("KP_1", "KP_2", "KP_3", "KP_4", "KP_5",
                         "KP_6", "KP_7", "KP_8", "KP_9", "KP_0")):
    HID_USAGE[_c] = 0x59 + _i
for _i, _c in enumerate(("KP_Insert", "KP_Delete", "KP_End", "KP_Down",
                         "KP_Next", "KP_Left", "KP_Begin", "KP_Right",
                         "KP_Home", "KP_Up", "KP_Prior")):
    HID_USAGE[_c] = 0x62 + _i
HID_USAGE_REVERSE = {v: k for k, v in HID_USAGE.items()}

# Имена, которые GDK может вернуть для модификаторов.
MODIFIER_KEYS = {
    "Control_L": 0x01, "Control_R": 0x01,
    "Shift_L": 0x02, "Shift_R": 0x02,
    "Alt_L": 0x04, "Alt_R": 0x04,
    "Super_L": 0x08, "Super_R": 0x08,
    "Meta_L": 0x08, "Meta_R": 0x08,
}
MODIFIER_NAMES = (
    (0x01, "Ctrl"),
    (0x02, "Shift"),
    (0x04, "Alt"),
    (0x08, "Super"),
)

# Человекочитаемые имена клавиш для редактора макросов.
KEY_DISPLAY = {
    "space": "Пробел", "Return": "Enter", "KP_Enter": "Enter (Num)",
    "BackSpace": "Backspace", "Tab": "Tab", "Escape": "Esc",
    "Left": "←", "Right": "→", "Up": "↑", "Down": "↓",
    "Prior": "Page Up", "Next": "Page Down", "Delete": "Delete",
    "Insert": "Insert", "Home": "Home", "End": "End",
    "Caps_Lock": "Caps Lock", "Num_Lock": "Num Lock",
    "minus": "−", "equal": "=", "bracketleft": "[", "bracketright": "]",
    "backslash": "\\", "semicolon": ";", "apostrophe": "'", "grave": "`",
    "comma": ",", "period": ".", "slash": "/",
    "KP_Add": "Num +", "KP_Subtract": "Num −", "KP_Multiply": "Num ×",
    "KP_Divide": "Num ÷", "KP_Decimal": "Num .",
}


def key_display(name: str) -> str:
    if not name:
        return "—"
    return KEY_DISPLAY.get(name, name)


def dpi_to_wire(dpi: int) -> int:
    """DPI -> индекс в DPISET + 1 (значение, которое пишется в мышь)."""
    closest = min(range(len(DPI_LADDER)), key=lambda i: abs(DPI_LADDER[i] - dpi))
    return closest + 1


def wire_to_dpi(wire: int) -> int:
    idx = max(1, min(len(DPI_LADDER), wire)) - 1
    return DPI_LADDER[idx]


def nearest_dpi_index(dpi: int) -> int:
    return min(range(len(DPI_LADDER)), key=lambda i: abs(DPI_LADDER[i] - dpi))
