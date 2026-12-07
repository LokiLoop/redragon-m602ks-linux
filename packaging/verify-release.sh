#!/bin/sh
# Проверить подпись SHA256SUMS и контрольные суммы релиза.
set -eu
DIR="${1:-dist}"
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ ! -f "$DIR/SHA256SUMS" ] || [ ! -f "$DIR/SHA256SUMS.sig" ]; then
  echo "Нужны $DIR/SHA256SUMS и $DIR/SHA256SUMS.sig" >&2
  exit 2
fi
ssh-keygen -Y verify -f "$HERE/allowed_signers" -I release \
  -n redragon-m602ks -s "$DIR/SHA256SUMS.sig" < "$DIR/SHA256SUMS"
( cd "$DIR" && sha256sum -c SHA256SUMS )
