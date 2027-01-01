#!/bin/bash
echo "=== 清理 stale socket 并启动系统 dbus ==="
rm -f /run/dbus/pid /run/dbus/system_bus_socket
dbus-daemon --system --fork --print-pid
sleep 2
echo ""
echo "=== dbus 进程 ==="
pgrep -a dbus-daemon
echo ""
echo "=== 测试响应 ==="
timeout 5 dbus-send --system --dest=org.freedesktop.DBus --print-reply /org/freedesktop/DBus org.freedesktop.DBus.ListNames 2>&1 | head -3
echo ""
echo "=== 顺便看 systemd 能否通信 ==="
timeout 5 systemctl is-system-running 2>&1 | head -2