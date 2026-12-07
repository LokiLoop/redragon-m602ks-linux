# SPDX-License-Identifier: GPL-3.0-or-later
"""Высокоуровневая работа с мышью: профили, резервные копии, батарея."""

from __future__ import annotations

import base64
import glob
import json
import os
import select
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .constants import (
    APP_VERSION,
    BUTTON_MATRIX_INDEX,
    DPI_DEFAULT_COLORS,
    DPI_DEFAULT_LEVELS,
    LED_BY_ID,
    LED_EDITABLE_COLOR_COUNTS,
    LED_MODE_HIGH_NIBBLE_ONLY,
    PSD,
    VENDOR_ID,
    PRODUCT_DONGLE,
    PRODUCT_WIRED,
)
from .protocol import (
    CMD_BUTTONS,
    CMD_CONFIG,
    CMD_FIRMWARE,
    CMD_POWER,
    CMD_PROFILE,
    BUTTON_SIZE,
    CONFIG_REPORT_SIZE,
    DeviceNotFoundError,
    DevicePermissionError,
    GeneralConfig,
    HidError,
    HidrawDevice,
    HidrawInfo,
    Macro,
    MacroEvent,
    ProfileConfig,
    ProtocolError,
    ButtonAction,
    default_buttons,
    discover_hidraw,
    pack_buttons,
    parse_buttons,
)

STATE_HOME = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
BACKUP_DIR = STATE_HOME / "redragon-m602ks" / "backups"
PRESET_DIR = CONFIG_HOME / "redragon-m602ks" / "presets"
MAX_JSON = 4 * 1024 * 1024


def read_json_file(path: str | Path, max_size: int = MAX_JSON):
    """Прочитать JSON без симлинков и без неограниченного размера."""
    file = Path(path)
    if file.is_symlink() or not file.is_file():
        raise OSError("файл не является обычным файлом")
    if file.stat().st_size > max_size:
        raise ValueError("файл слишком большой")
    return json.loads(file.read_text("utf-8"))


@dataclass
class BatteryStatus:
    percent: int | None = None
    charging: bool = False
    wireless: bool = False
    link_code: int = 0
    valid: bool = False

    def text(self) -> str:
        if not self.valid or self.percent is None:
            return "нет данных"
        if self.charging:
            return f"{self.percent}% (заряжается)"
        return f"{self.percent}%"


@dataclass
class DeviceInfo:
    path: str
    vid: int
    pid: int
    name: str
    interface: int
    firmware: str = ""
    active_profile: int = 0

    @property
    def connection(self) -> str:
        return "USB-кабель" if self.pid == PRODUCT_WIRED else "2,4 ГГц ресивер"

    @property
    def model(self) -> str:
        return "Redragon M602-KS"


@dataclass
class ProfileSnapshot:
    index: int
    general_blob: bytes | None
    button_blob: bytes | None
    readable: bool
    notes: list[str] = field(default_factory=list)
    local_state: dict | None = None


class Device:
    """Одно физическое устройство (проводное или ресивер)."""

    def __init__(self, info: HidrawInfo, hid: HidrawDevice):
        self.info = info
        self.hid = hid
        self.firmware = ""
        self.active_profile = 0
        self._profiles: dict[int, ProfileConfig] = {}
        self._readable: dict[int, bool] = {}
        self._active_blob: bytes | None = None
        self.active_write_cmd: int | None = None
        self.multi_profile: bool = True

    def _local_profile_path(self, index: int) -> Path:
        directory = STATE_HOME / "redragon-m602ks" / "profiles"
        safe_fw = "".join(c for c in self.firmware if c.isalnum() or c in "-_")
        return directory / f"{safe_fw or 'unknown'}-profile-{index + 1}.json"

    def _load_local_profile(self, index: int) -> dict | None:
        path = self._local_profile_path(index)
        try:
            data = read_json_file(path)
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        if (data.get("format") != "redragon-m602ks-local-profile"
                or data.get("firmware") != self.firmware
                or int(data.get("profile", 0)) != index + 1):
            return None
        return data

    def _save_local_profile(self, profile: ProfileConfig) -> Path:
        path = self._local_profile_path(profile.index)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "format": "redragon-m602ks-local-profile",
            "version": 1,
            "updated": datetime.now().isoformat(timespec="seconds"),
            "firmware": self.firmware,
            "vid": self.info.vid,
            "pid": self.info.pid,
            "profile": profile.index + 1,
            "buttons": [asdict(action) for action in profile.buttons],
            "macros": {
                str(idx): {
                    "name": macro.name,
                    "index": macro.index,
                    "mode": macro.mode,
                    "option": macro.option,
                    "unknown": macro.unknown,
                    "events": [asdict(event) for event in macro.events],
                }
                for idx, macro in profile.macros.items()
            },
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(path)
        profile.buttons_source = "local"
        return path

    # ------------------------------------------------------------ opening
    @classmethod
    def open(cls) -> "Device":
        candidates = discover_hidraw()
        if not candidates:
            raise DeviceNotFoundError(
                "Мышь Redragon M602-KS не найдена. Подключите её по USB "
                "или вставьте ресивер 2,4 ГГц."
            )
        permission_error: Exception | None = None
        last_error: Exception | None = None
        # Проводной узел приоритетнее: он честно сообщает заряд и работает
        # без радиосна. Если его нет — ресивер.
        for info in candidates:
            if info.interface not in (1,):
                # Интерфейс 0 — обычная мышь; вендорный канал обычно input1.
                pass
            try:
                hid = HidrawDevice(info.path)
            except DevicePermissionError as exc:
                permission_error = exc
                continue
            except Exception as exc:
                last_error = exc
                continue
            try:
                reply = hid.query(CMD_FIRMWARE)
                fw = bytes(reply[2:6]).split(b"\x00", 1)[0].decode(
                    "ascii", "replace").strip()
                if not fw:
                    raise ProtocolError("пустой ответ прошивки")
                dev = cls(info, hid)
                dev.firmware = fw
                try:
                    p = hid.query(CMD_PROFILE)
                    dev.active_profile = max(0, min(2, p[2] - 1))
                except HidError:
                    dev.active_profile = 0
                return dev
            except Exception as exc:
                last_error = exc
                hid.close()
                continue
        if permission_error is not None:
            raise permission_error
        raise DeviceNotFoundError(
            f"Устройство найдено, но вендорный HID-интерфейс не отвечает. "
            f"Последняя ошибка: {last_error}"
        )

    def close(self) -> None:
        self.hid.close()

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            path=self.info.path,
            vid=self.info.vid,
            pid=self.info.pid,
            name=self.info.name,
            interface=self.info.interface,
            firmware=self.firmware,
            active_profile=self.active_profile,
        )

    # ----------------------------------------------------------- battery
    def read_battery(self, retries: int = 3) -> BatteryStatus:
        last = BatteryStatus()
        for attempt in range(retries):
            try:
                reply = self.hid.query(CMD_POWER, retries=2)
            except HidError:
                time.sleep(0.2)
                continue
            code = reply[2]
            pct = reply[3]
            if code in (0x10, 0x11):
                st = BatteryStatus(
                    percent=pct if 0 < pct <= 100 else None,
                    charging=(code == 0x10),
                    wireless=(code == 0x11),
                    link_code=code,
                    valid=(pct > 0),
                )
                if st.valid:
                    return st
                last = st
            time.sleep(0.25)
        return last

    def observe_button_outputs(self, duration: float = 12.0) -> dict:
        """Read-only check of standard mouse button reports from hidraw input.

        This cannot reveal the write-only 20-slot vendor matrix. It does
        confirm which standard button bits the mouse actually emits after
        that matrix has been applied.
        """
        nodes = [
            item for item in discover_hidraw()
            if item.vid == self.info.vid
            and item.pid == self.info.pid
            and item.interface == 0
        ]
        if not nodes:
            raise DeviceNotFoundError(
                "Не найден HID-вход мыши для проверки кнопок.")
        try:
            fd = os.open(nodes[0].path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        except PermissionError as exc:
            raise DevicePermissionError(
                f"Нет доступа к {nodes[0].path}; переподключите мышь "
                "после установки правила udev."
            ) from exc
        counts = {bit: 0 for bit in (0x01, 0x02, 0x04, 0x08, 0x10)}
        reports = 0
        end = time.monotonic() + max(1.0, min(30.0, duration))
        try:
            while time.monotonic() < end:
                wait = min(0.25, max(0.0, end - time.monotonic()))
                ready, _, _ = select.select([fd], [], [], wait)
                if not ready:
                    continue
                try:
                    data = os.read(fd, 64)
                except BlockingIOError:
                    continue
                if not data:
                    continue
                reports += 1
                mask = data[0] & 0x1F
                for bit in counts:
                    if mask & bit:
                        counts[bit] += 1
        finally:
            os.close(fd)
        return {
            "path": nodes[0].path,
            "reports": reports,
            "counts": counts,
        }

    # ----------------------------------------------------------- profiles
    def read_profile(self, index: int, light: bool = False) -> ProfileConfig:
        """Прочитать general-блок и матрицу кнопок профиля.

        light=True — быстрая попытка без долгих повторов (для старта UI).
        """
        if not 0 <= index <= 2:
            raise ValueError("profile index")
        notes: list[str] = []
        cfg_cmd = CMD_CONFIG[index]
        btn_cmd = CMD_BUTTONS[index]
        general: GeneralConfig | None = None
        raw_general = None
        buttons: list[ButtonAction] = []
        macros: dict[int, Macro] = {}
        raw_buttons = None
        buttons_source = "defaults"
        readable = False
        available = True

        # Активный профиль нужен как эталон: некоторые прошивки M602-KS
        # отвечают на команды 0x11/0x21 одним и тем же активным профилем.
        if self._active_blob is None:
            try:
                self._active_blob = self.hid.read_config(
                    CMD_CONFIG[self.active_profile], retries=2)
            except HidError:
                self._active_blob = None

        # Некоторые прошивки/ресиверы отвечают только на команду активного
        # профиля. Пробуем нужную, затем остальные как запасной вариант.
        commands = [cfg_cmd] + [c for c in CMD_CONFIG.values() if c != cfg_cmd]
        for cmd in commands:
            try:
                blob = self.hid.read_config(cmd, retries=1 if light else 2)
            except HidError:
                continue
            try:
                parsed_general = GeneralConfig.from_blob(blob)
            except ProtocolError as exc:
                notes.append(str(exc))
                continue
            if cmd != cfg_cmd:
                if index == self.active_profile:
                    # Активный профиль можно читать/писать любой командой,
                    # которую понимает прошивка (у ресиверов бывает только
                    # одна рабочая команда).
                    general = parsed_general
                    raw_general = blob
                    readable = True
                    self.active_write_cmd = cmd
                    notes.append(
                        f"Активный профиль прочитан командой {cmd:#04x}; "
                        f"запись будет выполнена этой же командой."
                    )
                else:
                    available = False
                    notes.append(
                        "Этот профиль не отвечает на свою команду чтения. "
                        "Показаны значения по умолчанию; запись отключена."
                    )
                break
            general = parsed_general
            raw_general = blob
            readable = True
            if index == self.active_profile:
                self.active_write_cmd = cmd
            break

        if general is None:
            general = GeneralConfig.make_default()
            available = False
            notes.append(
                "Настройки этого профиля не читаются по текущему каналу. "
                "Показаны значения по умолчанию; запись отключена."
            )
        elif index == self.active_profile:
            self._active_blob = raw_general
        elif raw_general is not None and self._active_blob is not None:
            # Сравниваем первые 154 байта (report id + полезная нагрузка),
            # игнорируя байт эха команды [1].
            def norm(b: bytes) -> bytes:
                return b[:1] + b[2:2 + 0x92]

            same = norm(raw_general) == norm(self._active_blob)
            if same:
                available = False
                readable = False
                self.multi_profile = False
                notes.append(
                    "Прошивка вернула настройки активного профиля вместо "
                    "этого. Похоже, M602-KS с этой прошивкой поддерживает "
                    "только один профиль: запись в профиль 2/3 перезапишет "
                    "активный профиль, поэтому она отключена."
                )
            else:
                self.multi_profile = True

        # Кнопки читаются той же командой, что и конфигурация профиля.
        for cmd in [btn_cmd] + [c for c in CMD_BUTTONS.values() if c != btn_cmd]:
            try:
                blob = self.hid.read_config(cmd, retries=1 if light else 2)
            except HidError:
                continue
            if cmd != btn_cmd:
                continue
            try:
                parsed = parse_buttons(blob, 20,
                                   matrix_map=BUTTON_MATRIX_INDEX)
            except ProtocolError:
                continue
            if any(a.kind != "none" for a in parsed[:10]):
                buttons = parsed[:10]
                raw_buttons = blob
                buttons_source = "device"
                break

        if not buttons:
            buttons = default_buttons()
        local_state = self._load_local_profile(index)
        local_buttons_loaded = False
        if not raw_buttons and local_state:
            try:
                saved_buttons = [
                    ButtonAction(**item)
                    for item in local_state.get("buttons", [])
                ]
                if len(saved_buttons) >= 10:
                    buttons = saved_buttons[:10]
                    buttons_source = "local"
                    local_buttons_loaded = True
                for key, item in local_state.get("macros", {}).items():
                    events = [
                        MacroEvent(**event)
                        for event in item.get("events", [])
                    ]
                    macro_index = int(key)
                    profile_macros = Macro(
                        name=item.get("name", f"Макрос №{macro_index}"),
                        index=int(item.get("index", macro_index)),
                        mode=int(item.get("mode", 1)),
                        option=int(item.get("option", 1)),
                        events=events,
                        unknown=bool(item.get("unknown", False)),
                    )
                    # Attach after ProfileConfig creation below.
                    macros[macro_index] = profile_macros
            except (TypeError, ValueError, KeyError):
                local_state = None
                macros = {}

        if not raw_buttons and not local_buttons_loaded:
            notes.append(
                "Прошивка не отдаёт назначения кнопок. Показаны заводские "
                "значения; перед первой записью проверьте их."
            )
        elif local_buttons_loaded:
            notes.append(
                "Показаны последние назначения, сохранённые этой программой. "
                "Мышь не позволяет прочитать их обратно; изменения в Windows "
                "могут отличаться."
            )
        tail = parse_buttons(raw_buttons, 20,
                                 matrix_map=BUTTON_MATRIX_INDEX)[10:] if raw_buttons else []

        profile = ProfileConfig(
            index=index,
            general=general,
            buttons=buttons,
            button_tail=tail,
            macros=macros,
            buttons_source=buttons_source,
            raw_general_blob=raw_general,
            raw_button_blob=raw_buttons,
            general_readable=readable,
            buttons_readable=bool(raw_buttons),
            available=available,
        )
        profile.notes = notes  # type: ignore[attr-defined]
        self._profiles[index] = profile
        self._readable[index] = readable
        return profile

    def is_readable(self, index: int) -> bool:
        return self._readable.get(index, False)

    def set_active_profile(self, index: int) -> None:
        self.hid.query(CMD_PROFILE, a1=index + 1)
        time.sleep(0.1)
        try:
            cur = self.hid.query(CMD_PROFILE)
            actual = max(0, min(2, cur[2] - 1))
        except HidError:
            actual = self.active_profile
        if actual != index:
            raise ProtocolError(
                "Мышь не переключила профиль. Скорее всего, прошивка этой "
                "модели поддерживает только один профиль.")
        self.active_profile = index
        self._active_blob = None
        self.active_write_cmd = None

    # ------------------------------------------------------------ backup
    def snapshot(self, index: int) -> ProfileSnapshot:
        cfg = self._profiles.get(index)
        if cfg is None:
            cfg = self.read_profile(index, light=True)
        return ProfileSnapshot(
            index=index,
            general_blob=cfg.raw_general_blob,
            button_blob=cfg.raw_button_blob,
            readable=self.is_readable(index),
            notes=list(getattr(cfg, "notes", [])),
            local_state=self._load_local_profile(index),
        )

    def backup(self, reason: str = "manual") -> Path:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        data = {
            "app_version": APP_VERSION,
            "created": datetime.now().isoformat(timespec="seconds"),
            "reason": reason,
            "device": {
                "vid": self.info.vid,
                "pid": self.info.pid,
                "firmware": self.firmware,
                "path": self.info.path,
                "active_profile": self.active_profile,
            },
            "profiles": {},
        }
        for i in range(3):
            snap = self.snapshot(i)
            cached = self._profiles.get(i)
            real = (snap.readable and cached is not None and cached.available)
            data["profiles"][str(i)] = {
                "general": base64.b64encode(snap.general_blob).decode()
                if (real and snap.general_blob) else None,
                "buttons": base64.b64encode(snap.button_blob).decode()
                if (real and snap.button_blob) else None,
                "local_state": snap.local_state,
                "readable": real,
                "available": bool(cached.available) if cached else False,
            }
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        path = BACKUP_DIR / f"{stamp}-{reason}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(path)
        # Храним не больше 40 копий.
        files = sorted(BACKUP_DIR.glob("*.json"))
        for old in files[:-40]:
            try:
                old.unlink()
            except OSError:
                pass
        return path

    def restore_snapshot(self, snap: ProfileSnapshot) -> None:
        if (snap.general_blob is None and snap.button_blob is None
                and not snap.local_state):
            raise ProtocolError("В резервной копии нет данных профиля")
        cmd_cfg = CMD_CONFIG[snap.index]
        if (snap.index == self.active_profile
                and self.active_write_cmd is not None):
            cmd_cfg = self.active_write_cmd
        cmd_btn = CMD_BUTTONS[snap.index]
        if snap.general_blob is not None:
            # Восстанавливаем ровно те байты, что были прочитаны, без
            # повторной упаковки — это важно для неизвестных полей прошивки.
            body = snap.general_blob[8:8 + 0x92]
            self.hid.write_config(cmd_cfg, body, 0x92)
            time.sleep(0.2)
        if snap.button_blob is not None:
            body = snap.button_blob[8:8 + BUTTON_SIZE]
            self.hid.write_config(cmd_btn, body, BUTTON_SIZE, terminator_at=0x58)
            time.sleep(0.2)
        if snap.local_state:
            state = snap.local_state
            saved_buttons = [
                ButtonAction(**item) for item in state.get("buttons", [])
            ]
            if len(saved_buttons) >= 10:
                body = pack_buttons(
                    saved_buttons[:10], matrix_map=BUTTON_MATRIX_INDEX)
                self.hid.write_config(
                    cmd_btn, body, BUTTON_SIZE, terminator_at=0x58)
                time.sleep(0.2)
            for item in state.get("macros", {}).values():
                events = [
                    MacroEvent(**event)
                    for event in item.get("events", [])
                ]
                macro = Macro(
                    name=item.get("name", "Макрос"),
                    index=int(item.get("index", 0)),
                    mode=int(item.get("mode", 1)),
                    option=int(item.get("option", 1)),
                    events=events,
                    unknown=bool(item.get("unknown", False)),
                )
                self.hid.set_feature(
                    0x08, macro.to_report(), CONFIG_REPORT_SIZE)
                time.sleep(0.2)

    # ------------------------------------------------------------- apply
    def apply_general(self, profile: ProfileConfig) -> None:
        """Быстро записать general-блок (например, активный уровень DPI).

        Без резервной копии: используется для частых переключений из трея.
        """
        if profile.general is None:
            raise ProtocolError("Нет конфигурации для записи")
        if not profile.available:
            raise ProtocolError("Этот профиль недоступен на прошивке мыши")
        if not profile.general_readable:
            raise ProtocolError(
                "Конфигурация не прочитана из мыши — запись отменена")
        cmd_cfg = CMD_CONFIG[profile.index]
        if (profile.index == self.active_profile
                and self.active_write_cmd is not None):
            cmd_cfg = self.active_write_cmd
        payload = profile.general.to_payload()
        self.hid.write_config(cmd_cfg, payload, 0x92)
        time.sleep(0.2)
        blob = self.hid.read_config(cmd_cfg, retries=2)
        self._verify_general(profile.general, GeneralConfig.from_blob(blob))
        profile.raw_general_blob = blob
        profile.general_dirty = False
        if profile.index == self.active_profile:
            self._active_blob = blob

    def apply_profile(self, profile: ProfileConfig,
                      progress: Callable[[str], None] | None = None,
                      allow_unread: bool = False) -> Path | None:
        """Записать изменения. Возвращает путь созданной резервной копии."""
        if not (profile.general_dirty or profile.buttons_dirty
                or profile.macros_dirty):
            return None
        if profile.general is None:
            raise ProtocolError("Нет конфигурации для записи")
        if not profile.available:
            raise ProtocolError(
                "Этот профиль недоступен на прошивке мыши. Запись отменена, "
                "чтобы не перезаписать активный профиль.")
        if not allow_unread:
            if profile.general_dirty and not profile.general_readable:
                raise ProtocolError(
                    "Конфигурация профиля не была прочитана из мыши. "
                    "Запись поверх неизвестных настроек требует подтверждения.")
            if profile.buttons_dirty and not profile.buttons_readable:
                raise ProtocolError(
                    "Матрица кнопок не была прочитана из мыши. "
                    "Запись поверх неизвестных назначений требует подтверждения.")
        mirror_dirty = bool(profile.buttons_dirty or profile.macros_dirty)

        backup_path: Path | None = None
        try:
            backup_path = self.backup("before-apply")
        except Exception:
            # Бэкап не должен блокировать работу, но предупредим.
            backup_path = None

        def step(text: str):
            if progress:
                progress(text)

        cmd_cfg = CMD_CONFIG[profile.index]
        if (profile.index == self.active_profile
                and self.active_write_cmd is not None):
            cmd_cfg = self.active_write_cmd
        cmd_btn = CMD_BUTTONS[profile.index]

        # Порядок как в Apply_24G официальной программы:
        # general -> macro -> matrix.
        if profile.general_dirty:
            step("Запись DPI, частоты опроса и подсветки…")
            payload = profile.general.to_payload()
            self.hid.write_config(cmd_cfg, payload, 0x92)
            time.sleep(0.25)

        for macro_index in sorted(profile.macros_dirty):
            macro = profile.macros.get(macro_index)
            if macro is None:
                continue
            step(f"Запись макроса №{macro_index}…")
            self.hid.set_feature(0x08, macro.to_report(), CONFIG_REPORT_SIZE)
            time.sleep(0.2)

        if profile.buttons_dirty:
            step("Запись назначений кнопок…")
            body = pack_buttons(profile.buttons, profile.button_tail,
                         matrix_map=BUTTON_MATRIX_INDEX)
            if len(body) != BUTTON_SIZE:
                raise ProtocolError("Некорректный размер матрицы кнопок")
            self.hid.write_config(cmd_btn, body, BUTTON_SIZE,
                                  terminator_at=0x58)
            time.sleep(0.25)

        # Проверяем чтением (только если профиль читается).
        step("Проверка записанных настроек…")
        time.sleep(0.15)
        try:
            if profile.general_dirty:
                blob = self.hid.read_config(cmd_cfg, retries=2)
                check = GeneralConfig.from_blob(blob)
                self._verify_general(profile.general, check)
            if profile.buttons_dirty:
                blob = self.hid.read_config(cmd_btn, retries=2)
                check_buttons = parse_buttons(
                    blob, 20, matrix_map=BUTTON_MATRIX_INDEX)[:10]
                for i, (want, got) in enumerate(
                        zip(profile.buttons, check_buttons)):
                    if encode_action(want) != encode_action(got):
                        raise ProtocolError(
                            f"Кнопка {i + 1} прочиталась иначе после записи")
        except ProtocolError:
            raise
        except HidError:
            # Донгл может не отдавать проверку для неактивного профиля.
            step("Проверка недоступна на этом канале — данные отправлены.")

        if mirror_dirty:
            step("Сохранение локальной копии кнопок и макросов…")
            self._save_local_profile(profile)

        profile.general_dirty = False
        profile.buttons_dirty = False
        profile.macros_dirty.clear()
        if profile.raw_general_blob is not None and profile.general is not None:
            try:
                profile.raw_general_blob = self.hid.read_config(cmd_cfg, retries=1)
            except HidError:
                pass
        if profile.raw_button_blob is not None and profile.buttons:
            try:
                profile.raw_button_blob = self.hid.read_config(cmd_btn, retries=1)
            except HidError:
                pass
        return backup_path

    @staticmethod
    def _verify_general(want: GeneralConfig, got: GeneralConfig) -> None:
        if want.rate != got.rate:
            raise ProtocolError(
                f"Частота опроса не сохранилась ({want.rate} -> {got.rate})")
        w_enabled = [lv.dpi for lv in want.levels if lv.enabled]
        g_enabled = [lv.dpi for lv in got.levels if lv.enabled]
        if w_enabled != g_enabled:
            raise ProtocolError(
                f"Уровни DPI не сохранились ({w_enabled} -> {g_enabled})")
        wanted_levels = [lv.color for lv in want.levels if lv.enabled]
        got_levels = [lv.color for lv in got.levels if lv.enabled]
        if wanted_levels != got_levels:
            raise ProtocolError(
                "Цвета уровней DPI не сохранились. "
                f"Ожидалось {wanted_levels}, мышь вернула {got_levels}.")
        if want.led.effect != got.led.effect:
            raise ProtocolError(
                f"Эффект подсветки не сохранился ({want.led.effect} -> "
                f"{got.led.effect})")
        effect = want.led.effect
        if effect in LED_EDITABLE_COLOR_COUNTS:
            color_count = (max(1, len(want.led.color_list(effect)))
                           if effect == 3
                           else LED_EDITABLE_COLOR_COUNTS[effect])
            wanted_colors = want.led.color_list(effect)[:color_count]
            got_colors = got.led.color_list(effect)[:color_count]
            if wanted_colors != got_colors:
                raise ProtocolError(
                    f"Не все цвета эффекта «{LED_BY_ID[effect]['name']}» "
                    f"сохранились. "
                    f"Ожидалось {wanted_colors}, мышь вернула {got_colors}.")
        if effect == 1 and want.led.random != got.led.random:
            raise ProtocolError(
                "Настройка случайной смены цветов не сохранилась.")
        want_mode = want.led.mode(effect)
        got_mode = got.led.mode(effect)
        if effect in LED_MODE_HIGH_NIBBLE_ONLY:
            # У этих эффектов прошивка хранит только скорость; старшая
            # тетрада (яркость) не записывается.
            want_mode = want_mode[:1]
            got_mode = got_mode[:1]
        if want_mode != got_mode:
            raise ProtocolError(
                "Скорость или яркость подсветки прочиталась не так, как "
                "ожидалось: "
                f"{want_mode} -> {got_mode}.")


def encode_action(a: ButtonAction) -> bytes:
    from .protocol import encode_button
    return encode_button(a)


# --------------------------------------------------------------- presets


def export_preset(path: str | Path, profile: ProfileConfig,
                  macros: dict[int, Macro] | None = None) -> None:
    data = {
        "format": "redragon-m602ks-profile",
        "version": 1,
        "created": datetime.now().isoformat(timespec="seconds"),
        "name": profile.name or f"Профиль {profile.index + 1}",
        "profile": profile.index + 1,
        "general": base64.b64encode(
            profile.general.to_payload() if profile.general else b""
        ).decode(),
        "buttons": base64.b64encode(
            pack_buttons(profile.buttons, profile.button_tail,
                         matrix_map=BUTTON_MATRIX_INDEX)
        ).decode(),
        "macros": {
            str(k): {
                "name": m.name,
                "index": m.index,
                "mode": m.mode,
                "option": m.option,
                "events": [asdict(e) for e in m.events],
            }
            for k, m in (macros or profile.macros).items()
        },
    }
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2),
                          "utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def import_preset(path: str | Path) -> tuple[GeneralConfig, list[ButtonAction],
                                             dict[int, Macro]]:
    data = read_json_file(path)
    if data.get("format") != "redragon-m602ks-profile":
        raise ProtocolError("Это не файл профиля Redragon M602-KS")
    general = GeneralConfig.from_payload(base64.b64decode(data["general"]))
    raw_buttons = base64.b64decode(data["buttons"])
    buttons = parse_buttons(b"\x08\x12\x00\x00\x00\x00\x00\x00" + raw_buttons
                            + b"\x00" * (CONFIG_REPORT_SIZE - 8 - len(raw_buttons)),
                            20, matrix_map=BUTTON_MATRIX_INDEX)
    macros: dict[int, Macro] = {}
    from .protocol import MacroEvent
    for k, m in data.get("macros", {}).items():
        events = [MacroEvent(**e) for e in m.get("events", [])]
        macros[int(k)] = Macro(m.get("name", "Макрос"), int(k),
                               int(m.get("mode", 1)), int(m.get("option", 1)),
                               events)
    return general, buttons[:10], macros


def list_backups() -> list[Path]:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    return sorted(BACKUP_DIR.glob("*.json"), reverse=True)


def load_backup(path: str | Path) -> dict[int, ProfileSnapshot]:
    data = read_json_file(path)
    out: dict[int, ProfileSnapshot] = {}
    for idx, p in data.get("profiles", {}).items():
        i = int(idx)
        g = base64.b64decode(p["general"]) if p.get("general") else None
        b = base64.b64decode(p["buttons"]) if p.get("buttons") else None
        out[i] = ProfileSnapshot(
            i, g, b, bool(p.get("readable")),
            local_state=p.get("local_state"))
    return out
