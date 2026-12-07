#!/usr/bin/env bash
# Собрать универсальный архив, пакет Arch/CachyOS и SHA256SUMS.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
NAME=redragon-m602ks
VERSION="$(python3 -c 'import re,pathlib; print(re.search(r"APP_VERSION = \"([^\"]+)\"", pathlib.Path("src/redragon_m602ks/constants.py").read_text()).group(1))')"
DIST="$ROOT/dist"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

rm -rf "$DIST"
mkdir -p "$DIST"

echo "==> Универсальный архив $NAME-$VERSION"
rm -rf packaging/arch/src packaging/arch/pkg
rm -f packaging/arch/*.pkg.tar.zst packaging/arch/*.tar.gz
mkdir -p "$STAGE/$NAME-$VERSION"
cp -a README.md LICENSE SECURITY.md install.sh uninstall.sh data docs src \
      packaging tests .gitignore "$STAGE/$NAME-$VERSION/"
find "$STAGE/$NAME-$VERSION" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
find "$STAGE/$NAME-$VERSION" -type f \( -name '*.pyc' -o -name '*.pyo' \) -delete 2>/dev/null || true
tar -czf "$DIST/$NAME-$VERSION.tar.gz" -C "$STAGE" "$NAME-$VERSION"

echo "==> Пакет Arch/CachyOS"
cp "$DIST/$NAME-$VERSION.tar.gz" packaging/arch/
SUM="$(sha256sum "packaging/arch/$NAME-$VERSION.tar.gz" | cut -d' ' -f1)"
python3 - "$SUM" <<'PY'
import pathlib, re, sys
p = pathlib.Path("packaging/arch/PKGBUILD")
text = p.read_text()
text = re.sub(r"^sha256sums=.*$", f"sha256sums=('{sys.argv[1]}')",
              text, flags=re.M)
p.write_text(text)
PY
( cd packaging/arch && makepkg -f --nodeps --nocheck )
cp packaging/arch/*.pkg.tar.zst "$DIST/"
PKG="$(ls "$DIST"/*.pkg.tar.zst | head -1)"
GPG_HOME="${REDRAGON_GPG_HOME:-$HOME/.config/redragon-m602ks/gnupg}"
if [ -d "$GPG_HOME" ]; then
  FPR="$(GNUPGHOME="$GPG_HOME" gpg --list-secret-keys --with-colons 2>/dev/null | awk -F: '/^fpr/{print $10; exit}')"
  if [ -n "$FPR" ]; then
    GNUPGHOME="$GPG_HOME" gpg --detach-sign --local-user "$FPR" "$PKG"
    echo "    Подпись пакета: $(basename "$PKG").sig"
  fi
fi

echo "==> Контрольные суммы"
( cd "$DIST" && sha256sum ./* > SHA256SUMS )
SIGN_KEY="${REDRAGON_SIGN_KEY:-$HOME/.config/redragon-m602ks/release-signing}"
if [ -f "$SIGN_KEY" ]; then
  ssh-keygen -Y sign -f "$SIGN_KEY" -n redragon-m602ks "$DIST/SHA256SUMS"
  echo "    SHA256SUMS.sig создан"
else
  echo "    ВНИМАНИЕ: ключ $SIGN_KEY не найден, подпись пропущена"
fi

echo
echo "Готово:"
ls -lh "$DIST"
