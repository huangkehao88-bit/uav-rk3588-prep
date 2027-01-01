#!/bin/bash
pkill -9 -x dbus-daemon 2>/dev/null
pkill -9 -f "dbus-daemon --system" 2>/dev/null
sleep 2
rm -f /run/dbus/pid /run/dbus/system_bus_socket
# 关键：加 --nofork 并用 nohup 放后台，跳过 systemd socket activation
nohup dbus-daemon --system --nofork --nopidfile > /tmp/dbus.log 2>&1 &
sleep 4
echo "=== dbus 进程 ==="
pgrep -a dbus-daemon
echo ""
echo "=== socket ==="
ls -la /run/dbus/system_bus_socket 2>&1
echo ""
echo "=== 测试 ==="
timeout 6 dbus-send --system --dest=org.freedesktop.DBus --print-reply /org/freedesktop/DBus org.freedesktop.DBus.ListNames 2>&1 | head -4
echo "rc=$?"
echo ""
echo "=== dbus 日志 ==="
tail -5 /tmp/dbus.log 2>/dev/null