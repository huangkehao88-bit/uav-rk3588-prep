#!/bin/bash
export DISPLAY=:0
export XDG_RUNTIME_DIR=/run/user/1000
export XDG_SESSION_TYPE=x11
export GDK_BACKEND=x11
mkdir -p /run/user/1000
chmod 700 /run/user/1000
# 起 dbus + xfce4 桌面
nohup dbus-run-session -- startxfce4 > /tmp/xfce.log 2>&1 &
sleep 10
echo "=== 进程 ==="
ps -ef | grep -E "xfce|dbus" | grep -v grep | head -20
echo "=== 日志 ==="
tail -40 /tmp/xfce.log
