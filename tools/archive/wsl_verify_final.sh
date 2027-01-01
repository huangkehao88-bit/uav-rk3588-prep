#!/bin/bash
echo "=== systemd ==="
systemctl is-system-running 2>&1 | head -1
echo "=== dbus ==="
systemctl is-active dbus 2>&1 | head -1
pgrep -a dbus-daemon | head -2
echo "=== xrdp ==="
systemctl is-active xrdp 2>&1 | head -1
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== gnome ==="
which gnome-shell gnome-session 2>&1