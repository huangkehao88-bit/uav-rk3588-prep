#!/bin/bash
echo "=== 1. 精确杀掉 xrdp 进程 ==="
pkill -9 -x xrdp 2>/dev/null
pkill -9 -x xrdp-sesman 2>/dev/null
pkill -9 -f "Xorg.*-config" 2>/dev/null
pkill -9 -u hkh -x gnome-shell 2>/dev/null
pkill -9 -u hkh -f "gnome-session-binary" 2>/dev/null
sleep 2
rm -f /var/run/xrdp/xrdp.pid /var/run/xrdp/xrdp-sesman.pid 2>/dev/null
rm -f /tmp/.X10-lock /tmp/.X11-unix/X10 2>/dev/null
echo "残留:"
pgrep -x xrdp || echo "  xrdp 已清"
pgrep -x xrdp-sesman || echo "  sesman 已清"
echo ""
echo "=== 2. setsid 启动单实例 ==="
setsid /usr/sbin/xrdp-sesman --nodaemon > /var/log/xrdp-sesman-now.log 2>&1 < /dev/null &
sleep 2
setsid /usr/sbin/xrdp --nodaemon > /var/log/xrdp-now.log 2>&1 < /dev/null &
sleep 4
echo "进程:"
pgrep -a -x xrdp
pgrep -a -x xrdp-sesman
echo ""
echo "=== 3. 端口 3390 ==="
ss -tln 2>/dev/null | grep 3390 || echo "  未监听"
echo ""
echo "=== 4. xrdp 启动日志 ==="
head -6 /var/log/xrdp-now.log