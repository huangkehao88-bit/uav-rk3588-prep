#!/bin/bash
echo "=== 运行状态总览 ==="
echo "PID1: $(ps -p 1 -o comm=)"
echo "dbus: $(pgrep -c dbus-daemon) 个进程"
echo "xrdp: $(pgrep -c xrdp) 个进程"
echo "GNOME: $(which gnome-shell)"
echo "ROS2: $(ls /opt/ros/)"
echo "Gazebo: $(which ign)"
echo "半装包: $(dpkg -l 2>/dev/null | grep -c '^i[UF]')"
echo ""
echo "=== 磁盘 ==="
df -h / | tail -1
echo "=== 内存 ==="
free -h | head -2