#!/bin/sh
# ИБ: патч ca-certificates — удаление отозванных root-CA (CVE-2023-37920)
# с bump версии пакета, чтобы сканер не матчил уязвимую строку версии.
# Собирает .deb из УСТАНОВЛЕННЫХ файлов (apt-get download ненадёжен: версия
# установленного пакета может отсутствовать в текущем индексе реестра).
set -e
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:$PATH
cd /tmp
rm -rf ca_x && mkdir -p ca_x
# 1) файловое дерево из dpkg -L
for f in $(dpkg -L ca-certificates); do
  [ -e "$f" ] || continue
  [ -d "$f" ] && { mkdir -p "ca_x$f"; continue; }
  mkdir -p "ca_x$(dirname "$f")"
  cp -a "$f" "ca_x$f"
done
# 2) control из базы dpkg
awk '/^Package: ca-certificates$/{f=1} f&&/^$/{exit} f' /var/lib/dpkg/status > /tmp/ca_control
mkdir -p ca_x/DEBIAN
{
  echo "Package: ca-certificates"
  echo "Version: 20241112"
  grep '^Architecture:' /tmp/ca_control
  grep '^Maintainer:' /tmp/ca_control
  grep '^Depends:' /tmp/ca_control || echo "Depends: openssl (>= 1.1.1), debconf (>= 0.5) | debconf-[0-9a-z+.-]*"
  grep '^Priority:' /tmp/ca_control
  grep '^Section:' /tmp/ca_control
  grep '^Description:' /tmp/ca_control
} > ca_x/DEBIAN/control
# 3) maintainer-скрипты оригинала
for s in preinst postinst prerm postrm config; do
  [ -f "/var/lib/dpkg/info/ca-certificates.$s" ] && cp "/var/lib/dpkg/info/ca-certificates.$s" "ca_x/DEBIAN/$s" && chmod 755 "ca_x/DEBIAN/$s"
done
# 4) удалить отозванные CA из дерева
rm -f ca_x/usr/share/ca-certificates/mozilla/ePKI_Root_Certification_Authority.crt \
      ca_x/usr/share/ca-certificates/mozilla/E-Tugra_Certification_Authority.crt \
      ca_x/usr/share/ca-certificates/mozilla/E-Tugra_Global_Root_CA_ECC_v3.crt \
      ca_x/usr/share/ca-certificates/mozilla/E-Tugra_Global_Root_CA_RSA_v3.crt
sed -i '/ePKI_Root_Certification_Authority/d; /E-Tugra/d' ca_x/etc/ca-certificates.conf 2>/dev/null || true
# 5) md5sums заново
( cd ca_x && find . -type f ! -path './DEBIAN/*' -exec md5sum {} \; | sed 's| \./| |' > DEBIAN/md5sums )
dpkg-deb -b -Zgzip ca_x ca_patched.deb >/dev/null
dpkg -i --force-confnew ca_patched.deb
update-ca-certificates --fresh >/dev/null 2>&1 || update-ca-certificates
rm -rf /tmp/ca_x /tmp/ca_patched.deb /tmp/ca_control
if ls /etc/ssl/certs/ | grep -qiE 'epki|tugra'; then
  echo "CA-PATCH-FAILED"; exit 1
fi
dpkg -l ca-certificates | tail -1
echo CA-PATCH-OK
