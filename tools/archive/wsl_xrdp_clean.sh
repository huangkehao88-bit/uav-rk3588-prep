#!/bin/bash
echo "=== 1. 杀掉所有 xrdp / Xorg 会话 ==="
pkill -9 -f "xrdp" 2>/dev/null
pkill -9 -f "Xorg.*xrdp" 2>/dev/null
pkill -9 -u hkh -f "gnome-session|gnome-shell" 2>/dev/null
sleep 2
rm -f /var/run/xrdp/xrdp.pid /var/run/xrdp/xrdp-sesman.pid /run/xrdp/*.pid 2>/dev/null
rm -f /tmp/.X10-lock /tmp/.X11-unix/X10 2>/dev/null
echo "残留进程:"
pgrep -a xrdp || echo "  无"
echo ""
echo "=== 2. 只启动一个 sesman，再启动一个 xrdp ==="
/usr/sbin/xrdp-sesman --nodaemon > /var/log/xrdp-sesman-now.log 2>&1 &
sleep 2
/usr/sbin/xrdp --nodaemon > /var/log/xrdp-now.log 2>&1 &
sleep 3
echo "进程:"
pgrep -a xrdp
echo ""
echo "=== 3. 端口 ==="
ss -tlnp 2>/dev/null | grep 3390 || netstat -tlnp 2>/dev/null | grep 3390
echo ""
echo "=== 4. 启动日志 ==="
cat /var/log/xrdp-now.log | head -8