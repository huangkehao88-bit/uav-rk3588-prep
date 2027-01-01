#!/bin/bash
echo "=== 杀掉卡住的 postinst ==="
pkill -9 -f "language-selector-common.postinst" 2>/dev/null
pkill -9 -f "dbus-send" 2>/dev/null
sleep 2
echo ""
echo "=== 当前 dbus 进程 ==="
pgrep -a dbus-daemon
echo ""
echo "=== /run/dbus 目录 ==="
ls -la /run/dbus/ 2>&1 | head -6
echo ""
echo "=== 测试 dbus 是否响应 ==="
timeout 5 dbus-send --system --dest=org.freedesktop.DBus --print-reply /org/freedesktop/DBus org.freedesktop.DBus.ListNames 2>&1 | head -3
echo "退出码: $?"