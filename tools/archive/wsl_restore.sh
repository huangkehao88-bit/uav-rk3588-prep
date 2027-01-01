#!/bin/bash
echo "=== 恢复真 adduser ==="
if [ -f /usr/sbin/adduser.real ]; then
  cp -a /usr/sbin/adduser.real /usr/sbin/adduser
  rm -f /usr/sbin/adduser.real
  echo "已恢复"
fi
echo "=== 删除假命令 ==="
for c in systemctl dbus-send systemd-tmpfiles systemd-sysusers deb-systemd-helper deb-systemd-invoke invoke-rc.d update-rc.d service chfn; do
  rm -f /usr/local/bin/$c
done
ls /usr/local/bin/ | head -5
echo "=== 确认 ==="
which -a systemctl | head -2
head -1 /usr/sbin/adduser