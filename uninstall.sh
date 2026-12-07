#!/usr/bin/env bash
# Удаление пользовательской установки.
set -euo pipefail

PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}"
LIBDIR="$PREFIX/redragon-m602ks"
BINDIR="$HOME/.local/bin"
APPDIR="$PREFIX/applications"
ICONDIR="$PREFIX/icons/hicolor/scalable/apps"
METAINFODIR="$PREFIX/metainfo"

rm -rf "$LIBDIR"
rm -f "$BINDIR/redragon-m602ks"
rm -f "$APPDIR/ru.redragon.M602KS.desktop"
rm -f "$ICONDIR/ru.redragon.M602KS.svg"
rm -f "$METAINFODIR/ru.redragon.M602KS.metainfo.xml"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPDIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$PREFIX/icons/hicolor" >/dev/null 2>&1 || true
fi

RULE=/etc/udev/rules.d/70-redragon-m602ks.rules
if [[ -f "$RULE" ]]; then
  echo "Правило udev осталось: $RULE"
  echo "Удалить: sudo rm '$RULE' && sudo udevadm control --reload-rules"
fi

echo "Удалено. Резервные копии остались в ~/.local/state/redragon-m602ks."
