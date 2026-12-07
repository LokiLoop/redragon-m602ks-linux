# Сборка и установка

## Готовый пакет

Релизы: <https://github.com/LokiLoop/redragon-m602ks-linux/releases>

- `redragon-m602ks-1.0.0-1-any.pkg.tar.zst` — CachyOS/Arch Linux;
- `redragon-m602ks-1.0.0.tar.gz` — универсальный архив с `install.sh`;
- `SHA256SUMS` — контрольные суммы (при наличии — `SHA256SUMS.asc`).

Установка пакета (сначала добавьте ключ проекта в доверенные):

```bash
gpg --import release-key.asc
sudo pacman-key --add release-key.asc
sudo pacman-key --lsign-key 1721F11B020E85AD6BC16D66BCA840E385127BA5
sudo pacman -U redragon-m602ks-1.0.0-1-any.pkg.tar.zst
```

Отпечаток: `1721 F11B 020E 85AD 6BC1 6D66 BCA8 40E3 8512 7BA5`.

Установка из архива на любом дистрибутиве с GTK4/libadwaita:

```bash
tar -xzf redragon-m602ks-1.0.0.tar.gz
cd redragon-m602ks-1.0.0
./install.sh
```

## Сборка релиза

```bash
./packaging/build-release.sh
```

Скрипт:

1. создаёт `dist/redragon-m602ks-1.0.0.tar.gz`;
2. копирует архив в `packaging/arch/`;
3. обновляет SHA-256 в `PKGBUILD`;
4. собирает `redragon-m602ks-1.0.0-1-any.pkg.tar.zst`;
5. создаёт `dist/SHA256SUMS`, `SHA256SUMS.sig` и, если найден ключ
   `~/.config/redragon-m602ks/gnupg`, подпись пакета `.pkg.tar.zst.sig`.

Для подписи:

```bash
REDRAGON_SIGN=1 ./packaging/build-release.sh
```

Нужен настроенный GPG-ключ. Пакет Arch можно подписать отдельно:

```bash
cd packaging/arch
makepkg -s --sign
```

## Проверка пакета

```bash
bsdtar -tf dist/redragon-m602ks-1.0.0-1-any.pkg.tar.zst
pacman -Qip dist/redragon-m602ks-1.0.0-1-any.pkg.tar.zst
```

## Целостность

`install.sh` и PKGBUILD создают `integrity.json`. Обёртка проверяет его
перед запуском. После ручной правки установленных файлов запуск
останавливается; для разработки:

```bash
REDRAGON_ALLOW_MODIFIED=1 redragon-m602ks
```
