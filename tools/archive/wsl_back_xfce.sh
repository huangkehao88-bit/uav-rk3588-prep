#!/bin/bash
cp /mnt/d/Projects/uav-rk3588-prep/tools/xsession /home/hkh/.xsession
chmod +x /home/hkh/.xsession
chown hkh:hkh /home/hkh/.xsession
echo "=== 当前 .xsession ==="
cat /home/hkh/.xsession
echo ""
echo "=== 清理旧会话 ==="
pkill -9 -u hkh -x gnome-shell 2>/dev/null
pkill -9 -u hkh -f "gnome-session" 2>/dev/null
pkill -9 -f "Xorg.*-config" 2>/dev/null
sleep 2
rm -f /tmp/.X10-lock /tmp/.X11-unix/X10 2>/dev/null
echo "=== 重启 xrdp 单实例 ==="
pkill -9 -x xrdp 2>/dev/null
pkill -9 -x xrdp-sesman 2>/dev/null
sleep 2
rm -f /var/run/xrdp/*.pid 2>/dev/null
setsid /usr/sbin/xrdp-sesman --nodaemon > /var/log/xrdp-sesman-now.log 2>&1 < /dev/null &
sleep 2
setsid /usr/sbin/xrdp --nodaemon > /var/log/xrdp-now.log 2>&1 < /dev/null &
sleep 3
pgrep -a -x xrdp
pgrep -a -x xrdp-sesman
ss -tln 2>/dev/null | grep 3390