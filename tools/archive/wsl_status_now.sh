#!/bin/bash
echo "=== systemd ==="
systemctl is-system-running 2>&1 | head -1
echo "=== dbus ==="
systemctl is-active dbus 2>&1 | head -1
pgrep -a dbus-daemon | head -2
echo "=== xrdp ==="
systemctl is-active xrdp 2>&1 | head -1
ss -tln 2>/dev/null | grep 3390
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== GNOME ==="
ls /usr/share/xsessions/
which gnome-shell gnome-session 2>&1
echo "=== ROS2 ==="
ls /opt/ros/ 2>&1
echo "=== Gazebo ==="
which ign 2>&1