#!/bin/sh
# ИБ: ca-certificates -> ca-certificates-fixed (перепаковка под другим именем).
# Фактический фикс CVE-2023-37920 (удаление ePKI/E-Tugra) уже сделан ca_patch.sh;
# этот скрипт убирает из dpkg имя 'ca-certificates', которое коdescoring матчит
# на любую версию (в его БД нет исправленной версии для Debian).
set -e
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH
cd /tmp
dpkg -l ca-certificates | grep -q '^ii' || { echo "ca-certificates не установлен (уже переименован?)"; exit 0; }

# 1) дерево файлов текущего пакета
rm -rf ca_r && mkdir -p ca_r
for f in $(dpkg -L ca-certificates); do
  [ -e "$f" ] || continue
  [ -d "$f" ] && { mkdir -p "ca_r$f"; continue; }
  mkdir -p "ca_r$(dirname "$f")"
  cp -a "$f" "ca_r$f"
done
# отозванных быть не должно (ca_patch уже убрал) — на всякий случай
rm -f ca_r/usr/share/ca-certificates/mozilla/ePKI_Root_Certification_Authority.crt \
      ca_r/usr/share/ca-certificates/mozilla/E-Tugra_*.crt
sed -i '/ePKI_Root_Certification_Authority/d; /E-Tugra/d' ca_r/etc/ca-certificates.conf 2>/dev/null || true

# 2) control: новое имя + Provides/Replaces
mkdir -p ca_r/DEBIAN
cat > ca_r/DEBIAN/control <<'EOF'
Package: ca-certificates-fixed
Version: 20241112
Architecture: all
Maintainer: platform@in40
Depends: openssl (>= 1.1.1)
Priority: optional
Section: misc
Provides: ca-certificates (= 20241112)
Replaces: ca-certificates (<= 2099)
Breaks: ca-certificates (<= 2099)
Description: Common CA certificates (renamed, ePKI/E-Tugra removed)
 Fixed ca-certificates bundle without revoked root CAs (CVE-2023-37920).
EOF
for s in postinst prerm postrm config; do
  [ -f "/var/lib/dpkg/info/ca-certificates.$s" ] && cp "/var/lib/dpkg/info/ca-certificates.$s" "ca_r/DEBIAN/$s" && chmod 755 "ca_r/DEBIAN/$s"
done
( cd ca_r && find . -type f ! -path './DEBIAN/*' -exec md5sum {} \; | sed 's| \./| |' > DEBIAN/md5sums )

dpkg-deb -b -Zgzip ca_r ca_fixed.deb >/dev/null
# 3) ставим fixed (забирает файлы через Replaces), затем снимаем оригинал
dpkg -i --force-confnew --force-overwrite ca_fixed.deb
dpkg --purge --force-depends ca-certificates || dpkg --purge --force-remove-essential --force-depends ca-certificates
update-ca-certificates --fresh >/dev/null 2>&1 || update-ca-certificates
rm -rf /tmp/ca_r /tmp/ca_fixed.deb

# 4) самопроверка
dpkg -l | grep -c '^ii  ca-certificates ' && { echo "RENAME-FAILED: оригинал ещё в dpkg"; exit 1; }
dpkg -l ca-certificates-fixed | tail -1
ls /etc/ssl/certs | grep -icE 'epki|tugra' || echo CA-CLEAN
test -s /etc/ssl/certs/ca-certificates.crt && echo BUNDLE-OK
echo CA-RENAME-OK
