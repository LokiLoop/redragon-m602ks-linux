# SPDX-License-Identifier: GPL-3.0-or-later
"""Транспорт и структуры данных SinoWealth BY24G для Redragon M602-KS.

Протокол восстановлен из официального OemDrv.exe (класс CDrvBY24G),
Cfg.ini и открытых реализаций libratbag / mouse_m908. Все записи в мышь
выполняются по тем же пакетам, что и официальная программа:

    general : SET_FEATURE(0x08, 520)  [0]=08 [1]=11/21/31 [2]=0x92
              [8..0x99] = 146-байтовый general-блок
    buttons : SET_FEATURE(0x08, 520)  [0]=08 [1]=12/22/32 [2]=0x50
              [8..0x57] = 20 записей по 4 байта, [0x58]=0xa5
    macro   : SET_FEATURE(0x08, 520)  [0]=08 [1]=30 [2]=02
              [8]=индекс [10]=количество [11..] = события по 3 байта
    profile : SET_FEATURE(0x05, 8)    [05 02 <номер> 00 ...]
    power   : SET_FEATURE(0x05, 8)    [05 90 ...] -> GET_FEATURE(0x05, 8)

Команда 0x75 (DFU) не используется никогда.
"""

from __future__ import annotations

import errno
import fcntl
import os
import struct
import threading
import time
from dataclasses import dataclass, field
from typing import Iterable

from .constants import (
    CODE_TO_RATE,
    DPI_DEFAULT_COLORS,
    DPI_DEFAULT_LEVELS,
    DPI_LADDER,
    DPI_MAX,
    DPI_MIN,
    GENERAL_ACTIVE_EFFECT_OFFSET,
    LED3_COUNT_OFFSET,
    LED_EDITABLE_COLOR_COUNTS,
    LED1_RANDOM_OFFSET,
    LED_BY_ID,
    LED_COLOR_OFFSET,
    LED_COLOR_SLOTS,
    LED_DEFAULT_COLORS,
    LED_EFFECTS,
    LED_MODE_HIGH_NIBBLE_ONLY,
    LED_MODE_OFFSET,
    MAX_DPI_LEVELS,
    RATE_TO_CODE,
    dpi_to_wire,
    wire_to_dpi,
)

REPORT_ID_CMD = 0x05
REPORT_ID_CONFIG = 0x08
CONFIG_REPORT_SIZE = 520
GENERAL_SIZE = 0x92          # 146
BUTTON_SIZE = 0x50           # 80
BUTTON_TERMINATOR = 0xA5
MACRO_MAX_EVENTS = 168

CMD_FIRMWARE = 0x01
CMD_PROFILE = 0x02
CMD_CONFIG = {0: 0x11, 1: 0x21, 2: 0x31}
CMD_BUTTONS = {0: 0x12, 1: 0x22, 2: 0x32}
CMD_MACRO = 0x30
CMD_POWER = 0x90

HIDIOCGFEATURE = 0xC0000000
HIDIOCSFEATURE = 0xC0000000
HIDIOCGRAWINFO = 0x80084803


class HidError(RuntimeError):
    pass


class DevicePermissionError(HidError):
    pass


class DeviceNotFoundError(HidError):
    pass


class ProtocolError(HidError):
    pass


def _ioc(size: int, nr: int) -> int:
    return 0xC0000000 | (size << 16) | (ord("H") << 8) | nr


def _read_sysfs(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


@dataclass
class HidrawInfo:
    path: str
    vid: int
    pid: int
    name: str
    interface: int
    phys: str = ""

    @property
    def is_wired(self) -> bool:
        return self.pid == 0x002E

    @property
    def is_dongle(self) -> bool:
        return self.pid == 0x002F


def discover_hidraw() -> list[HidrawInfo]:
    """Найти hidraw-узлы SinoWealth 258a:002e/002f без открытия устройства."""
    result: list[HidrawInfo] = []
    base = "/sys/class/hidraw"
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return result
    for name in names:
        if not name.startswith("hidraw"):
            continue
        dev = os.path.join(base, name, "device")
        uevent = _read_sysfs(os.path.join(dev, "uevent")) or ""
        info: dict[str, str] = {}
        for line in uevent.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                info[k] = v
        hid_id = info.get("HID_ID", "")
        parts = hid_id.split(":")
        if len(parts) != 3:
            continue
        try:
            vid = int(parts[1], 16)
            pid = int(parts[2], 16)
        except ValueError:
            continue
        if vid != 0x258A or pid not in (0x002E, 0x002F):
            continue
        phys = info.get("HID_PHYS", "")
        iface = 0
        if "/input" in phys:
            try:
                iface = int(phys.rsplit("/input", 1)[1])
            except ValueError:
                iface = 0
        result.append(
            HidrawInfo(
                path=f"/dev/{name}",
                vid=vid,
                pid=pid,
                name=info.get("HID_NAME", "SinoWealth"),
                interface=iface,
                phys=phys,
            )
        )
    # Сначала проводной интерфейс (он честнее по батарее), затем dongle.
    result.sort(key=lambda i: (0 if i.is_wired else 1, -(i.interface)))
    return result


class HidrawDevice:
    """Минимальный HID feature-report транспорт без внешних зависимостей."""

    def __init__(self, path: str):
        self.path = path
        self.fd: int | None = None
        self._lock = threading.RLock()
        self._open()

    def _open(self) -> None:
        try:
            self.fd = os.open(self.path, os.O_RDWR | os.O_CLOEXEC)
        except PermissionError as exc:
            raise DevicePermissionError(
                f"Нет доступа к {self.path}. Установите udev-правило "
                "(см. install.sh) и переподключите мышь."
            ) from exc
        except FileNotFoundError as exc:
            raise DeviceNotFoundError(f"Устройство {self.path} не найдено") from exc
        except OSError as exc:
            raise HidError(f"Не удалось открыть {self.path}: {exc}") from exc

    def close(self) -> None:
        with self._lock:
            if self.fd is not None:
                try:
                    os.close(self.fd)
                finally:
                    self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def raw_info(self) -> tuple[int, int, int]:
        if self.fd is None:
            raise HidError("Устройство закрыто")
        buf = bytearray(8)
        fcntl.ioctl(self.fd, HIDIOCGRAWINFO, buf, True)
        bus, vid, pid = struct.unpack("<HHH", bytes(buf[:6]))
        return bus, vid, pid

    def get_feature(self, report_id: int, size: int) -> bytes:
        if self.fd is None:
            raise HidError("Устройство закрыто")
        if size < 1:
            raise ValueError("size must be positive")
        buf = bytearray(size)
        buf[0] = report_id
        with self._lock:
            try:
                fcntl.ioctl(self.fd, _ioc(size, 0x07), buf, True)
            except OSError as exc:
                raise HidError(
                    f"GET_FEATURE {report_id:#04x}/{size} не удался: {exc}"
                ) from exc
        return bytes(buf)

    def set_feature(self, report_id: int, data: bytes | bytearray, size: int | None = None) -> None:
        if self.fd is None:
            raise HidError("Устройство закрыто")
        if size is None:
            size = len(data)
        buf = bytearray(size)
        buf[: min(size, len(data))] = bytes(data[:size])
        buf[0] = report_id
        with self._lock:
            try:
                fcntl.ioctl(self.fd, _ioc(size, 0x06), buf, True)
            except OSError as exc:
                raise HidError(
                    f"SET_FEATURE {report_id:#04x}/{size} не удался: {exc}"
                ) from exc

    # --------------------------------------------------------- high level
    def query(self, command: int, a1: int = 0, a2: int = 0,
              a3: int = 0, a4: int = 0, retries: int = 3) -> bytes:
        """Короткая команда: SET_FEATURE 0x05 -> GET_FEATURE 0x05 (8 байт)."""
        packet = bytearray(8)
        packet[0] = REPORT_ID_CMD
        packet[1] = command
        packet[2] = a1
        packet[3] = a2
        packet[4] = a3
        packet[5] = a4
        last: Exception | None = None
        for attempt in range(retries):
            try:
                self.set_feature(REPORT_ID_CMD, packet, 8)
                time.sleep(0.01 + attempt * 0.02)
                reply = self.get_feature(REPORT_ID_CMD, 8)
                if reply[1] == command:
                    return reply
                last = ProtocolError(
                    f"команда {command:#04x}: ответ на {reply[1]:#04x}"
                )
            except HidError as exc:
                last = exc
            time.sleep(0.2)
        raise last or HidError("команда не выполнена")

    def read_config(self, command: int, retries: int = 3) -> bytes:
        """SET_FEATURE 0x05 -> GET_FEATURE 0x08 (520 байт)."""
        packet = bytearray(8)
        packet[0] = REPORT_ID_CMD
        packet[1] = command
        last: Exception | None = None
        for attempt in range(retries):
            try:
                self.set_feature(REPORT_ID_CMD, packet, 8)
                time.sleep(0.02 + attempt * 0.03)
                reply = self.get_feature(REPORT_ID_CONFIG, CONFIG_REPORT_SIZE)
                if reply[1] == command:
                    return reply
                last = ProtocolError(
                    f"конфигурация {command:#04x}: ответ на {reply[1]:#04x}"
                )
            except HidError as exc:
                last = exc
            time.sleep(0.15)
        raise last or HidError("конфигурация не прочитана")

    def write_config(self, command: int, body: bytes, config_write: int,
                     terminator_at: int | None = None) -> None:
        packet = bytearray(CONFIG_REPORT_SIZE)
        packet[0] = REPORT_ID_CONFIG
        packet[1] = command
        packet[2] = 0
        # config_write лежит в байте 3 полного HID-отчёта: официальный
        # SetGeneral/SetMatrix кладёт длину в pkt[2], а транспорт сдвигает
        # пакет на один байт из-за report id.
        packet[3] = config_write
        packet[8:8 + len(body)] = body
        if terminator_at is not None:
            packet[terminator_at] = BUTTON_TERMINATOR
        self.set_feature(REPORT_ID_CONFIG, packet, CONFIG_REPORT_SIZE)


# ------------------------------------------------------------------ data


RGB = tuple[int, int, int]


@dataclass
class DpiLevel:
    enabled: bool = True
    dpi: int = 1000
    dpi_y: int | None = None
    color: RGB = (255, 0, 0)


@dataclass
class LedState:
    effect: int = 1
    modes: dict[int, tuple[int, int]] = field(default_factory=dict)  # id -> (speed, brightness)
    colors: dict[int, list[RGB]] = field(default_factory=dict)
    random: bool = False

    def mode(self, effect: int) -> tuple[int, int]:
        return self.modes.get(effect, (2, 4))

    def color_list(self, effect: int) -> list[RGB]:
        if effect in self.colors:
            return self.colors[effect]
        return list(LED_DEFAULT_COLORS.get(effect, []))


@dataclass
class GeneralConfig:
    """146-байтовый general-блок профиля (OEM-раскладка BY24G)."""

    raw: bytearray
    levels: list[DpiLevel]
    rate: int
    led: LedState
    y_axis: bool = False
    active_level: int = 0

    # ------------------------------------------------------------- parse
    @classmethod
    def from_blob(cls, blob: bytes) -> "GeneralConfig":
        if len(blob) < 8 + GENERAL_SIZE:
            raise ProtocolError(
                f"Короткий ответ конфигурации: {len(blob)} байт"
            )
        raw = bytearray(blob[8:8 + GENERAL_SIZE])
        return cls.from_payload(raw)

    @classmethod
    def from_payload(cls, raw: bytes | bytearray) -> "GeneralConfig":
        if len(raw) != GENERAL_SIZE:
            raise ProtocolError(
                f"General-блок должен быть {GENERAL_SIZE} байт, а не {len(raw)}"
            )
        raw = bytearray(raw)
        # Быстрая проверка раскладки: первый байт OEM-блока всегда 0x64.
        if raw[0] != 0x64:
            raise ProtocolError(
                "Неизвестная раскладка конфигурации (нет сигнатуры 0x64). "
                "Эта модель мыши может использовать другой прошивочный формат. "
                "Экспортируйте дамп и сообщите о проблеме."
            )
        y_axis = bool(raw[2] & 0x80)
        rate = CODE_TO_RATE.get(raw[2] & 0x0F, 125)
        count = raw[3] & 0x0F
        active = raw[3] >> 4
        if not 1 <= count <= MAX_DPI_LEVELS:
            raise ProtocolError(f"Некорректное число уровней DPI: {count}")
        levels: list[DpiLevel] = []
        for i in range(count):
            wire = struct.unpack_from("<H", raw, 5 + 2 * i)[0]
            dpi = wire_to_dpi(wire) if wire else DPI_MIN
            dpi_y = None
            if y_axis:
                wire_y = struct.unpack_from("<H", raw, 0x15 + 2 * i)[0]
                dpi_y = wire_to_dpi(wire_y) if wire_y else dpi
            color = tuple(raw[0x25 + 3 * i:0x25 + 3 * i + 3])
            if len(color) != 3:
                color = (255, 0, 0)
            levels.append(DpiLevel(True, dpi, dpi_y, color))  # type: ignore[arg-type]
        # Дополняем выключенными уровнями до 5 для удобства UI.
        while len(levels) < max(5, count):
            levels.append(DpiLevel(False, DPI_DEFAULT_LEVELS[len(levels) % 5],
                                   None, DPI_DEFAULT_COLORS[len(levels) % 5]))
        active_index = max(0, min(len(levels) - 1, active - 1))
        led = LedState()
        led.effect = raw[GENERAL_ACTIVE_EFFECT_OFFSET] or 1
        if led.effect not in LED_BY_ID:
            led.effect = 1
        for eff in LED_BY_ID:
            off = LED_MODE_OFFSET[eff]
            b = raw[off]
            led.modes[eff] = (b & 0x0F, (b >> 4) & 0x0F)
        led.random = raw[LED1_RANDOM_OFFSET] == 3
        for eff, off in LED_COLOR_OFFSET.items():
            slots = LED_COLOR_SLOTS[eff]
            vals: list[RGB] = []
            for i in range(slots):
                c = tuple(raw[off + 3 * i:off + 3 * i + 3])
                if len(c) == 3:
                    vals.append(c)  # type: ignore[arg-type]
            if eff == 3:
                actual_count = raw[LED3_COUNT_OFFSET]
                slots = (actual_count if 1 <= actual_count <= 7 else 7)
            else:
                slots = LED_EDITABLE_COLOR_COUNTS[eff]
            led.colors[eff] = vals[:slots]
        return cls(raw, levels, rate, led, y_axis, active_index)

    # ------------------------------------------------------------- pack
    def to_payload(self) -> bytes:
        raw = bytearray(self.raw)
        raw[0] = 0x64
        enabled = [(i, lv) for i, lv in enumerate(self.levels) if lv.enabled]
        if not enabled:
            raise ProtocolError("Нельзя отключить все уровни DPI")
        if len(enabled) > MAX_DPI_LEVELS:
            raise ProtocolError("Слишком много уровней DPI")
        count = len(enabled)
        active_pos = 0
        for pos, (idx, _lv) in enumerate(enabled):
            if idx == self.active_level:
                active_pos = pos
                break
        raw[2] = (raw[2] & 0xF0) | RATE_TO_CODE.get(self.rate, 3)
        if self.y_axis:
            raw[2] |= 0x80
        else:
            raw[2] &= 0x7F
        raw[3] = ((active_pos + 1) << 4) | count
        # Таблицы DPI: 16 байт X + 16 байт Y, только включённые уровни.
        raw[5:0x25] = b"\x00" * 0x20
        for pos, (_idx, lv) in enumerate(enabled):
            struct.pack_into("<H", raw, 5 + 2 * pos, dpi_to_wire(lv.dpi))
            if self.y_axis:
                struct.pack_into("<H", raw, 0x15 + 2 * pos,
                                 dpi_to_wire(lv.dpi_y or lv.dpi))
        # Цвета уровней: по тройке на каждый включённый уровень.
        for pos, (_idx, lv) in enumerate(enabled):
            raw[0x25 + 3 * pos:0x25 + 3 * pos + 3] = bytes(lv.color)
        # Подсветка.
        raw[GENERAL_ACTIVE_EFFECT_OFFSET] = max(1, min(10, self.led.effect))
        for eff, off in LED_MODE_OFFSET.items():
            speed, brightness = self.led.mode(eff)
            speed = max(0, min(0x0F, speed))
            brightness = max(0, min(0x0F, brightness))
            if eff in LED_MODE_HIGH_NIBBLE_ONLY:
                raw[off] = (raw[off] & 0xF0) | speed
            else:
                raw[off] = (brightness << 4) | speed
        raw[LED1_RANDOM_OFFSET] = 3 if self.led.random else 0
        # Цвета эффектов.
        for eff, off in LED_COLOR_OFFSET.items():
            colors = self.led.color_list(eff)
            slots = LED_COLOR_SLOTS[eff]
            if eff == 6:
                # Официальная программа (WuYU=1) дублирует последний цвет.
                wanted = 5
                colors = (colors + [(0, 0, 0)] * wanted)[:wanted]
                write_colors = colors + [colors[-1]]
            else:
                write_colors = colors[:slots]
            for i, c in enumerate(write_colors):
                raw[off + 3 * i:off + 3 * i + 3] = bytes(c)
            if eff == 3:
                raw[LED3_COUNT_OFFSET] = max(1, min(7, len(colors)))
        raw[0x90] = 0xA5
        return bytes(raw)

    @classmethod
    def make_default(cls) -> "GeneralConfig":
        raw = bytearray(GENERAL_SIZE)
        raw[0] = 0x64
        raw[2] = RATE_TO_CODE[500]
        raw[3] = (1 << 4) | 5
        for i, dpi in enumerate(DPI_DEFAULT_LEVELS):
            struct.pack_into("<H", raw, 5 + 2 * i, dpi_to_wire(dpi))
            raw[0x25 + 3 * i:0x28 + 3 * i] = bytes(DPI_DEFAULT_COLORS[i])
        raw[GENERAL_ACTIVE_EFFECT_OFFSET] = 1
        for eff, off in LED_MODE_OFFSET.items():
            raw[off] = (4 << 4) | 2
        raw[LED1_RANDOM_OFFSET] = 0
        # Цвета и параметры — в «сырых» смещениях general-блока
        # (blob-смещение минус 8).
        raw[LED_MODE_OFFSET[2]] = (4 << 4) | 2
        raw[LED_COLOR_OFFSET[2]:LED_COLOR_OFFSET[2] + 3] = bytes((255, 0, 0))
        raw[LED_MODE_OFFSET[3]] = (4 << 4) | 2
        raw[LED3_COUNT_OFFSET] = 7
        rainbow = [(255, 0, 0), (255, 128, 0), (255, 255, 0), (0, 255, 0),
                   (0, 128, 255), (0, 0, 255), (160, 0, 255)]
        for i, c in enumerate(rainbow):
            o = LED_COLOR_OFFSET[3] + 3 * i
            raw[o:o + 3] = bytes(c)
        raw[LED_MODE_OFFSET[4]] = 0x02
        raw[LED_MODE_OFFSET[5]] = (4 << 4) | 2
        raw[LED_MODE_OFFSET[6]] = (4 << 4) | 2
        colors6 = [(255, 0, 0), (0, 255, 0), (0, 0, 255),
                   (255, 0, 255), (255, 255, 0), (255, 255, 0)]
        for i, c in enumerate(colors6):
            o = LED_COLOR_OFFSET[6] + 3 * i
            raw[o:o + 3] = bytes(c)
        raw[LED_MODE_OFFSET[7]] = (4 << 4) | 2
        raw[LED_COLOR_OFFSET[7]:LED_COLOR_OFFSET[7] + 3] = bytes((255, 0, 0))
        raw[LED_COLOR_OFFSET[7] + 3:LED_COLOR_OFFSET[7] + 6] = bytes((0, 0, 255))
        raw[LED_MODE_OFFSET[8]] = (4 << 4) | 2
        raw[LED_MODE_OFFSET[9]] = (4 << 4) | 2
        raw[LED_MODE_OFFSET[10]] = 0x02
        raw[0x90] = 0xA5
        return cls.from_payload(raw)

    def set_defaults(self) -> None:
        """Сбросить пользовательские поля к значениям Cfg.ini, сохранив
        незнакомые байты прошивки нетронутыми."""
        self.rate = 500
        self.y_axis = False
        self.active_level = 0
        self.levels = [DpiLevel(True, d, None, c) for d, c in
                       zip(DPI_DEFAULT_LEVELS, DPI_DEFAULT_COLORS)]
        while len(self.levels) < 5:
            self.levels.append(DpiLevel(False, 1000, None, (255, 0, 0)))
        led = LedState()
        led.effect = 1
        led.modes = {eff: (2, 4) for eff in LED_BY_ID}
        led.modes[1] = (1, 4)
        led.random = False
        led.colors = {eff: list(cols) for eff, cols in LED_DEFAULT_COLORS.items()}
        self.led = led


# --------------------------------------------------------------- buttons


@dataclass
class ButtonAction:
    kind: str                 # mouse/key/media/dpi/special/dpi_lock/macro/repeat/none/unknown
    value: int = 0
    modifiers: int = 0
    media_byte: int = 0
    media_bit: int = 0
    macro_index: int = 0
    macro_mode: int = 1
    macro_option: int = 5
    repeat_delay: int = 5
    repeat_count: int = 0
    label: str = ""

    def display(self) -> str:
        if self.label:
            return self.label
        from .constants import (DPI_ACTIONS, MEDIA_ACTIONS, MOUSE_ACTIONS,
                                SPECIAL_ACTIONS, WEB_ACTIONS, key_display)
        if self.kind == "none":
            return "Отключено"
        if self.kind == "unknown":
            return "Неизвестное действие"
        if self.kind == "mouse":
            for key, name in MOUSE_ACTIONS:
                if key in ("scrollup", "scrolldown"):
                    continue
                from .constants import MOUSE_BIT
                if MOUSE_BIT.get(key, -1) == self.value:
                    return name
            return f"Кнопка мыши {self.value:#x}"
        if self.kind == "wheel":
            return "Прокрутка вверх" if self.value == 1 else "Прокрутка вниз"
        if self.kind == "key":
            mods = " + ".join(name for bit, name in
                              ((0x01, "Ctrl"), (0x02, "Shift"),
                               (0x04, "Alt"), (0x08, "Super"))
                              if self.modifiers & bit)
            from .constants import HID_USAGE_REVERSE
            key = key_display(HID_USAGE_REVERSE.get(self.value, f"0x{self.value:02x}"))
            return f"{mods} + {key}" if mods else key
        if self.kind == "media":
            for b, bit, name in MEDIA_ACTIONS + WEB_ACTIONS:
                if b == self.media_byte and bit == self.media_bit:
                    return name
            return "Мультимедиа"
        if self.kind == "dpi":
            for _t, v, name in DPI_ACTIONS:
                if v == self.value:
                    return name
            return "DPI"
        if self.kind == "special":
            for _t, v, name in SPECIAL_ACTIONS:
                if v == self.value:
                    return name
            return f"Специальная функция {self.value:#04x}"
        if self.kind == "dpi_lock":
            return f"Зафиксировать DPI {self.value * 100}"
        if self.kind == "macro":
            return f"Макрос №{self.macro_index}"
        if self.kind == "repeat":
            return "Автоповтор кнопки"
        return "Неизвестное действие"


MASK32 = 0xFFFFFFFF


def decode_button(data4: bytes) -> ButtonAction:
    if len(data4) < 4:
        return ButtonAction("unknown")
    t = data4[0]
    d = data4[1:4]
    if t == 0x00:
        return ButtonAction("none")
    if t == 0x11:
        names = {0x01: "Левый клик", 0x02: "Правый клик", 0x04: "Средний клик",
                 0x08: "Вперёд", 0x10: "Назад"}
        return ButtonAction("mouse", value=d[0], label=names.get(d[0], ""))
    if t == 0x12:
        return ButtonAction("wheel", value=d[0])
    if t == 0x21:
        return ButtonAction("key", value=d[1], modifiers=d[0])
    if t == 0x22:
        bits = d[0] | (d[1] << 8) | (d[2] << 16)
        if bits == 0:
            return ButtonAction("media", media_byte=0, media_bit=0)
        # Находим первый установленный бит.
        for byte in range(3):
            for bit in range(8):
                if bits & (1 << (byte * 8 + bit)):
                    return ButtonAction("media", media_byte=byte, media_bit=1 << bit)
        return ButtonAction("media")
    if t == 0x31:
        return ButtonAction("repeat", value=d[0], repeat_delay=d[1],
                            repeat_count=d[2])
    if t == 0x41:
        return ButtonAction("dpi", value=d[0])
    if t == 0x42:
        return ButtonAction("dpi_lock", value=d[0])
    if t == 0x50:
        return ButtonAction("special", value=d[0])
    if t == 0x70:
        return ButtonAction("macro", macro_index=d[0], macro_mode=d[1] or 1,
                            macro_option=d[2] or 5)
    return ButtonAction("unknown", label=f"Тип {t:#04x}")


def encode_button(action: ButtonAction) -> bytes:
    k = action.kind
    if k == "none":
        return b"\x00\x00\x00\x00"
    if k == "mouse":
        return bytes((0x11, action.value & 0xFF, 0, 0))
    if k == "wheel":
        return bytes((0x12, action.value & 0xFF, 0, 0))
    if k == "key":
        return bytes((0x21, action.modifiers & 0xFF, action.value & 0xFF, 0))
    if k == "media":
        bits = (action.media_bit << (8 * action.media_byte)) & 0xFFFFFF
        return bytes((0x22, bits & 0xFF, (bits >> 8) & 0xFF, (bits >> 16) & 0xFF))
    if k == "dpi":
        return bytes((0x41, action.value & 0xFF, 0, 0))
    if k == "dpi_lock":
        return bytes((0x42, action.value & 0xFF, 0, 0))
    if k == "special":
        return bytes((0x50, action.value & 0xFF, 0, 0))
    if k == "macro":
        return bytes((0x70, action.macro_index & 0xFF,
                      action.macro_mode & 0xFF, action.macro_option & 0xFF))
    if k == "repeat":
        return bytes((0x31, action.value & 0xFF, action.repeat_delay & 0xFF,
                      action.repeat_count & 0xFF))
    return b"\x00\x00\x00\x00"


def parse_buttons(blob: bytes, count: int = 20,
                  matrix_map: Iterable[int] | None = None) -> list[ButtonAction]:
    if len(blob) < 8 + 4 * count:
        raise ProtocolError("Короткий ответ матрицы кнопок")
    order = list(matrix_map) if matrix_map is not None else list(range(count))
    out = []
    for i in order:
        if 0 <= i < count:
            out.append(decode_button(blob[8 + 4 * i:8 + 4 * i + 4]))
        else:
            out.append(ButtonAction("unknown"))
    # Остальные (не входящие в логическую карту) записи — как есть.
    used = set(order)
    for i in range(count):
        if i not in used:
            out.append(decode_button(blob[8 + 4 * i:8 + 4 * i + 4]))
    return out


def pack_buttons(actions: Iterable[ButtonAction],
                 keep_tail: Iterable[ButtonAction] = (),
                 matrix_map: Iterable[int] | None = None) -> bytes:
    actions = list(actions)
    tail = list(keep_tail)
    if len(actions) > 20:
        raise ProtocolError("Слишком много кнопок")
    if not any(a.kind == "mouse" and a.value == 0x01 for a in actions):
        raise ProtocolError(
            "Хотя бы одна кнопка должна быть настроена как «Левый клик»."
        )
    data = bytearray(b"\x00\x00\x00\x00" * 20)
    if matrix_map is None:
        for i, action in enumerate(actions):
            data[4 * i:4 * i + 4] = encode_button(action)
        for j, action in enumerate(tail):
            k = len(actions) + j
            if k < 20:
                data[4 * k:4 * k + 4] = encode_button(action)
    else:
        order = list(matrix_map)
        for action, idx in zip(actions, order):
            if 0 <= idx < 20:
                data[4 * idx:4 * idx + 4] = encode_button(action)
        # tail здесь не используется: он относится к «сырым» слотам,
        # которые на M602-KS не читаются и могут пересекаться с картой.
    return bytes(data)


def default_buttons() -> list[ButtonAction]:
    """Значения K1..K10 из Cfg.ini (первые 10 кнопок)."""
    from .constants import MOUSE_BIT
    return [
        ButtonAction("mouse", value=MOUSE_BIT["left"]),
        ButtonAction("mouse", value=MOUSE_BIT["right"]),
        ButtonAction("mouse", value=MOUSE_BIT["middle"]),
        ButtonAction("mouse", value=MOUSE_BIT["back"]),
        ButtonAction("mouse", value=MOUSE_BIT["forward"]),
        ButtonAction("dpi", value=0x01),
        ButtonAction("dpi", value=0x02),
        ButtonAction("special", value=0x07),
        ButtonAction("special", value=0x06),
        ButtonAction("special", value=0x06),
    ]


# ----------------------------------------------------------------- macros


@dataclass
class MacroEvent:
    kind: str                 # "key_down" | "key_up" | "button_down" | "button_up"
    code: str = ""            # имя клавиши GDK или BTN_LEFT
    delay: int = 1            # мс до предыдущего события (1..255)

    def to_raw(self) -> bytes:
        from .constants import HID_USAGE
        if self.kind == "key_down":
            cmd = 0x50
            code = HID_USAGE.get(self.code, 0)
        elif self.kind == "key_up":
            cmd = 0xD0
            code = HID_USAGE.get(self.code, 0)
        elif self.kind == "button_down":
            cmd = 0x10
            code = {"left": 1, "right": 2, "middle": 4}.get(self.code, 0)
        else:
            cmd = 0x90
            code = {"left": 1, "right": 2, "middle": 4}.get(self.code, 0)
        delay = max(1, min(255, int(self.delay or 1)))
        return bytes((cmd, delay, code & 0xFF))

    @classmethod
    def from_raw(cls, b: bytes) -> "MacroEvent":
        from .constants import HID_USAGE_REVERSE
        cmd, delay, code = b[0], b[1], b[2]
        if cmd == 0x50:
            return cls("key_down", HID_USAGE_REVERSE.get(code, f"0x{code:02x}"), delay)
        if cmd == 0xD0:
            return cls("key_up", HID_USAGE_REVERSE.get(code, f"0x{code:02x}"), delay)
        if cmd == 0x10:
            return cls("button_down", {1: "left", 2: "right", 4: "middle"}.get(code, "left"), delay)
        if cmd == 0x90:
            return cls("button_up", {1: "left", 2: "right", 4: "middle"}.get(code, "left"), delay)
        return cls("key_down", "", delay)

    def display(self) -> str:
        from .constants import key_display
        if self.kind == "delay":
            return f"Пауза {self.delay} мс"
        names = {"key_down": "Нажатие", "key_up": "Отпускание",
                 "button_down": "Кнопка мыши вниз", "button_up": "Кнопка мыши вверх"}
        if self.kind.startswith("button"):
            c = {"left": "левая", "right": "правая", "middle": "средняя"}.get(self.code, self.code)
            return f"{names[self.kind]}: {c}"
        return f"{names[self.kind]}: {key_display(self.code)}"


@dataclass
class Macro:
    name: str = "Новый макрос"
    index: int = 0
    mode: int = 1          # 1 = повторить N раз, 2 = до нажатия, 4 = до отпускания
    option: int = 1        # количество повторов для mode=1
    events: list[MacroEvent] = field(default_factory=list)
    unknown: bool = False  # назначен в Windows, содержимое не читается

    def to_report(self) -> bytes:
        packet = bytearray(CONFIG_REPORT_SIZE)
        packet[0] = REPORT_ID_CONFIG
        packet[1] = CMD_MACRO
        packet[2] = 0x02
        packet[8] = self.index & 0xFF
        packet[9] = 0
        # «Пауза» в редакторе превращается в задержку следующего события:
        # в протоколе отдельного события задержки нет.
        flat: list[MacroEvent] = []
        pending = 0
        for ev in self.events:
            if ev.kind == "delay":
                pending += max(1, int(ev.delay))
                continue
            if pending:
                ev = MacroEvent(ev.kind, ev.code,
                                max(1, min(255, int(ev.delay) + pending)))
                pending = 0
            flat.append(ev)
        if pending and flat:
            flat[-1] = MacroEvent(flat[-1].kind, flat[-1].code,
                                  max(1, min(255, int(flat[-1].delay) + pending)))
        events = flat[:MACRO_MAX_EVENTS]
        packet[10] = len(events)
        for i, ev in enumerate(events):
            packet[11 + 3 * i:14 + 3 * i] = ev.to_raw()
        return bytes(packet)


# ------------------------------------------------------------ full profile


@dataclass
class ProfileConfig:
    index: int
    name: str = ""
    general: GeneralConfig | None = None
    buttons: list[ButtonAction] = field(default_factory=list)
    button_tail: list[ButtonAction] = field(default_factory=list)
    macros: dict[int, Macro] = field(default_factory=dict)
    general_dirty: bool = False
    buttons_dirty: bool = False
    macros_dirty: set[int] = field(default_factory=set)
    buttons_source: str = "unknown"  # device | local | defaults
    raw_general_blob: bytes | None = None
    raw_button_blob: bytes | None = None
    general_readable: bool = False
    buttons_readable: bool = False
    available: bool = True
    notes: list[str] = field(default_factory=list)

    def mark_general(self):
        self.general_dirty = True

    def mark_buttons(self):
        self.buttons_dirty = True

    def mark_macro(self, index: int):
        self.macros_dirty.add(index)
