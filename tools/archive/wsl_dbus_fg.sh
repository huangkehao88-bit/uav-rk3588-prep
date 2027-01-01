#!/bin/bash
pkill -9 -x dbus-daemon 2>/dev/null
sleep 1
rm -f /run/dbus/system_bus_socket
echo "=== /run 挂载类型 ==="
mount | grep -E " /run " | head -2
echo ""
echo "=== 前台跑 4 秒看真实报错 ==="
timeout 4 dbus-daemon --config-file=/mnt/d/Projects/uav-rk3588-prep/tools/dbus-standalone.conf --nofork --nopidfile
echo "exit=$?"
echo ""
echo "=== 期间 socket 是否出现 ==="
ls -la /run/dbus/ 2>&1