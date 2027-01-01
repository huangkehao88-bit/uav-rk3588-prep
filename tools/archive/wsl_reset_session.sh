#!/bin/bash
echo "=== 1. 修 /run/user/1000 权限 ==="
ls -ld /run/user/1000
chown hkh:hkh /run/user/1000
chmod 700 /run/user/1000
ls -ld /run/user/1000
echo ""
echo "=== 2. 建 dconf 目录 ==="
mkdir -p /run/user/1000/dconf
chown hkh:hkh /run/user/1000/dconf
echo ""
echo "=== 3. 结束当前异常会话 ==="
pkill -9 -f gnome-session-failed 2>/dev/null
pkill -9 -f "gnome-session-binary" 2>/dev/null
sleep 2
pkill -9 -f gnome-shell 2>/dev/null
sleep 2
echo "剩余 gnome 进程："
pgrep -u hkh -a "gnome" | head -5
echo "(空=已清)"
echo ""
echo "=== 4. 清 X 锁，让会话可重建 ==="
rm -f /tmp/.X10-lock /tmp/.X11-unix/X10 2>/dev/null
echo ok