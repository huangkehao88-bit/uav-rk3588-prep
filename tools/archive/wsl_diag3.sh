#!/bin/bash
echo "=== xrdp.log 尾 ==="
tail -8 /var/log/xrdp.log 2>/dev/null
echo "=== sesman 尾 ==="
tail -8 /var/log/xrdp-sesman.log 2>/dev/null
echo "=== X 会话 ==="
ls /tmp/.X11-unix/ 2>/dev/null
echo "=== gnome 进程 ==="
pgrep -u hkh -a "gnome-shell|gnome-session" | head -3