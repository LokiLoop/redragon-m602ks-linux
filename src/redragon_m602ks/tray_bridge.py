# SPDX-License-Identifier: GPL-3.0-or-later
"""Связь основного GTK4-приложения с GTK3-процессом трея."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from gi.repository import GLib

if TYPE_CHECKING:  # pragma: no cover
    from .window import MainWindow


class TrayBridge:
    """Запускает трей и обменивается с ним JSON-строками."""

    def __init__(self, window: "MainWindow") -> None:
        self.window = window
        self.proc: subprocess.Popen[str] | None = None
        self.active = False
        self._lock = threading.Lock()
        self._stopped = False

    # ------------------------------------------------------------------
    def start(self) -> bool:
        if os.environ.get("REDRAGON_NO_TRAY") == "1":
            return False
        package_root = Path(__file__).resolve().parent.parent
        env = os.environ.copy()
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            str(package_root)
            + (os.pathsep + existing if existing else "")
        )
        try:
            self.proc = subprocess.Popen(
                [sys.executable, "-m", "redragon_m602ks.tray"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
                env=env,
            )
        except Exception:
            self.proc = None
            return False
        threading.Thread(target=self._read, daemon=True).start()
        return True

    def _read(self) -> None:
        proc = self.proc
        if proc is None or proc.stdout is None:
            return
        for line in proc.stdout:
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            GLib.idle_add(self._handle, message)
        self.active = False

    def _handle(self, message: dict) -> bool:
        if os.environ.get("REDRAGON_TRAY_DEBUG") == "1":
            print("tray:", message, flush=True)
        kind = message.get("type")
        if kind == "ready":
            self.active = True
            self.window.on_tray_ready()
            self.update()
            return False
        command = message.get("cmd")
        if command == "show":
            self.window.present_window()
        elif command == "quit":
            self.window.request_quit()
        elif command == "dpi":
            self.window.tray_set_dpi(int(message.get("pos", 0)))
        elif command == "dpi_step":
            self.window.tray_step_dpi(int(message.get("step", 0)))
        elif command == "slider":
            self.window.show_dpi_slider()
        return False

    # ------------------------------------------------------------------
    def _send(self, payload: dict) -> None:
        proc = self.proc
        if proc is None or proc.stdin is None or self._stopped:
            return
        if os.environ.get("REDRAGON_TRAY_DEBUG") == "1":
            print("send:", payload, flush=True)
        with self._lock:
            try:
                proc.stdin.write(json.dumps(payload) + "\n")
                proc.stdin.flush()
            except (BrokenPipeError, OSError):
                pass

    def update(self) -> None:
        if not self.active:
            return
        self._send(self.window.tray_payload())

    def stop(self) -> None:
        self._stopped = True
        self.active = False
        proc = self.proc
        self.proc = None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            try:
                proc.terminate()
            except OSError:
                pass
