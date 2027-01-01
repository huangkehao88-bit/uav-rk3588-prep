#!/bin/bash
pkill -9 -x dbus-daemon 2>/dev/null
sleep 2
rm -f /run/dbus/pid /run/dbus/system_bus_socket
mkdir -p /run/dbus
sed -i 's/\r$//' /mnt/d/Projects/uav-rk3588-prep/tools/dbus-standalone.conf
nohup dbus-daemon --config-file=/mnt/d/Projects/uav-rk3588-prep/tools/dbus-standalone.conf --nofork --nopidfile > /tmp/dbus2.log 2>&1 &
sleep 4
echo "=== 进程 ==="
pgrep -a dbus-daemon
echo "=== socket ==="
ls -la /run/dbus/system_bus_socket 2>&1
echo "=== 测试 ==="
timeout 6 dbus-send --system --dest=org.freedesktop.DBus --print-reply /org/freedesktop/DBus org.freedesktop.DBus.ListNames 2>&1 | head -4
echo "=== 日志 ==="
cat /tmp/dbus2.log 2>/dev/null | head -10