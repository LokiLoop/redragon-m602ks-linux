# SPDX-License-Identifier: GPL-3.0-or-later
"""Запуск: python3 -m redragon_m602ks [--info|--battery|--selftest|…]"""

from __future__ import annotations

import sys

from .integrity import verify_or_exit

verify_or_exit("Redragon M602-KS")

from .cli import main as cli_main  # noqa: E402


def main() -> int:
    code = cli_main(sys.argv[1:])
    if code >= 0:
        return code
    # GUI
    from .app import M602Application
    app = M602Application()
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    raise SystemExit(main())
