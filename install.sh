#!/usr/bin/env bash
# Установка Redragon M602-KS для текущего пользователя.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PREFIX="${XDG_DATA_HOME:-$HOME/.local/share}"
LIBDIR="$PREFIX/redragon-m602ks"
BINDIR="$HOME/.local/bin"
APPDIR="$PREFIX/applications"
ICONDIR="$PREFIX/icons/hicolor/scalable/apps"
METAINFODIR="$PREFIX/metainfo"

NO_UDEV=0
for arg in "$@"; do
  case "$arg" in
    --no-udev) NO_UDEV=1 ;;
    -h|--help)
      cat <<EOF
Использование: ./install.sh [--no-udev]

  --no-udev   не устанавливать правило udev (потребуется запуск от root
              или ручная настройка доступа к /dev/hidraw*)
EOF
      exit 0 ;;
    *) echo "Неизвестный аргумент: $arg" >&2; exit 2 ;;
  esac
done

echo "==> Проверка зависимостей"
python3 - <<'PY'
import sys
try:
    import gi
except Exception:
    sys.exit("Не найден PyGObject. Установите python-gobject / python3-gobject.")
for mod, ver in (("Gtk", "4.0"), ("Adw", "1")):
    try:
        gi.require_version(mod, ver)
    except Exception:
        sys.exit(f"Не найден {mod} {ver}. Установите gtk4 и libadwaita.")
print("    Python, GTK4 и libadwaita найдены")
PY

echo "==> Установка файлов в $PREFIX"
mkdir -p "$LIBDIR" "$LIBDIR/data/images" "$BINDIR" "$APPDIR" \
         "$ICONDIR" "$METAINFODIR"
rm -rf "$LIBDIR/redragon_m602ks"
cp -a "$ROOT/src/redragon_m602ks" "$LIBDIR/"
cp -a "$ROOT/src/redragon_m602ks/integrity.py" "$LIBDIR/integrity.py"
cp -a "$ROOT/data/images/m602ks-mouse.png" "$LIBDIR/data/images/"
find "$LIBDIR/redragon_m602ks" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
cp -a "$ROOT/data/70-redragon-m602ks.rules" "$LIBDIR/"
cp -a "$ROOT/data/ru.redragon.M602KS.desktop" "$APPDIR/"
cp -a "$ROOT/data/ru.redragon.M602KS.metainfo.xml" "$METAINFODIR/"
cp -a "$ROOT/data/icons/hicolor/scalable/apps/ru.redragon.M602KS.svg" \
      "$ICONDIR/"

if [[ -f "$ROOT/packaging/tools/generate_integrity.py" ]]; then
  python3 "$ROOT/packaging/tools/generate_integrity.py" "$LIBDIR" \
    --app "Redragon M602-KS"
else
  echo "    ВНИМАНИЕ: генератор integrity.json не найден — проверка целостности пропущена."
fi

cat > "$BINDIR/redragon-m602ks" <<EOF
#!/bin/sh
if [ -f "$LIBDIR/integrity.py" ]; then
  python3 "$LIBDIR/integrity.py" --check --root "$LIBDIR" \
    --app "Redragon M602-KS" >/dev/null 2>&1 || {
      python3 "$LIBDIR/integrity.py" --check --root "$LIBDIR" \
        --app "Redragon M602-KS" >&2
      exit 3
    }
fi
export PYTHONPATH="$LIBDIR\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m redragon_m602ks "\$@"
EOF
chmod 0755 "$BINDIR/redragon-m602ks"

echo "==> Обновление кэшей рабочего стола"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPDIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$PREFIX/icons/hicolor" >/dev/null 2>&1 || true
fi
if command -v update-mime-database >/dev/null 2>&1; then
  :
fi

if [[ "$NO_UDEV" -eq 0 ]]; then
  echo "==> Установка правила udev (нужен пароль администратора)"
  RULE=/etc/udev/rules.d/70-redragon-m602ks.rules
  if sudo -v 2>/dev/null; then
    sudo install -m 0644 "$ROOT/data/70-redragon-m602ks.rules" "$RULE"
    sudo udevadm control --reload-rules
    sudo udevadm trigger --subsystem-match=hidraw || true
    echo "    Правило установлено: $RULE"
  else
    cat <<EOF
    Не удалось получить sudo. Установите правило вручную:

      sudo install -m 0644 "$ROOT/data/70-redragon-m602ks.rules" "$RULE"
      sudo udevadm control --reload-rules
      sudo udevadm trigger --subsystem-match=hidraw

    После этого переподключите мышь или выйдите и войдите снова.
EOF
  fi
else
  echo "==> Правило udev пропущено (--no-udev)"
fi

cat <<EOF

Готово.

  Запуск из меню:  «Redragon M602-KS»
  Из терминала:    $BINDIR/redragon-m602ks
  Диагностика:     $BINDIR/redragon-m602ks --info
  Батарея:         $BINDIR/redragon-m602ks --battery

Если доступа к мыши нет — переподключите её или выйдите и войдите
в сеанс, чтобы применилось правило udev.
EOF
