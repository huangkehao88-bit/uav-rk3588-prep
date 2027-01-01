#!/bin/bash
echo "=== 启动日志 ==="
cat /var/log/wsl-boot.log 2>/dev/null | tail -20
echo ""
echo "=== dbus 进程 ==="
pgrep -a dbus-daemon | head -3
echo "=== socket ==="
ls -la /run/dbus/system_bus_socket 2>&1
echo "=== dbus 测试 ==="
timeout 6 dbus-send --system --dest=org.freedesktop.DBus --print-reply /org/freedesktop/DBus org.freedesktop.DBus.ListNames 2>&1 | head -3
echo ""
echo "=== xrdp 进程 ==="
pgrep -a xrdp | head -3
echo "=== 3390 监听 ==="
ss -tln 2>/dev/null | grep 3390 || netstat -tln 2>/dev/null | grep 3390