#!/bin/bash
echo "=== PID 1 ==="
ps -p 1 -o pid,comm=
echo ""
echo "=== systemctl 状态 ==="
systemctl is-system-running 2>&1 | head -2
echo ""
echo "=== dbus / xrdp ==="
systemctl is-active dbus 2>&1 | head -1
systemctl is-active xrdp 2>&1 | head -1
echo ""
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c "^i[UF]" || true
echo ""
echo "=== gnome-shell 在不在 ==="
which gnome-shell 2>&1
echo ""
echo "=== 内存 ==="
free -m | head -2
