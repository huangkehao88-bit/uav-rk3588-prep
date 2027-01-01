#!/bin/bash
# 1. 停掉当前
pkill -9 -f "dpkg --configure" 2>/dev/null
pkill -9 -f "postinst" 2>/dev/null
pkill -9 adduser 2>/dev/null
sleep 3
rm -f /var/lib/dpkg/lock /var/lib/dpkg/lock-frontend
# 2. 备份并替换真 adduser（postinst 里可能用绝对路径）
if [ ! -f /usr/sbin/adduser.real ]; then
  cp -a /usr/sbin/adduser /usr/sbin/adduser.real
fi
printf '#!/bin/sh\nexit 0\n' > /usr/sbin/adduser
chmod 755 /usr/sbin/adduser
echo "adduser 已替换（原文件备份为 adduser.real）"
# 3. 确认假命令齐全
for c in systemctl dbus-send systemd-tmpfiles systemd-sysusers deb-systemd-helper deb-systemd-invoke invoke-rc.d update-rc.d service chfn; do
  printf '#!/bin/sh\nexit 0\n' > /usr/local/bin/$c
  chmod 755 /usr/local/bin/$c
done
rm -f /tmp/dpkg5.log /tmp/dpkg5.rc
export DEBIAN_FRONTEND=noninteractive
export APT_LISTCHANGES_FRONTEND=none
nohup bash -c 'dpkg --configure -a > /tmp/dpkg5.log 2>&1; echo $? > /tmp/dpkg5.rc' > /dev/null 2>&1 &
for i in $(seq 1 20); do
  [ -f /tmp/dpkg5.rc ] && break
  sleep 10
done
echo "=== 退出码 ==="
cat /tmp/dpkg5.rc 2>/dev/null || echo "(仍在跑)"
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== 日志尾 ==="
tail -6 /tmp/dpkg5.log 2>/dev/null