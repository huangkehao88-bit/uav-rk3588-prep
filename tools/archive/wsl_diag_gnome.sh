#!/bin/bash
echo "=== gnome 进程 ==="
pgrep -u hkh -a gnome-shell | head -3
pgrep -u hkh -a gnome-session | head -3
echo ""
echo "=== .xsession-errors 尾部 40 行 ==="
tail -40 /home/hkh/.xsession-errors 2>/dev/null
echo ""
echo "=== xrdp-sesman 日志尾部 ==="
tail -14 /var/log/xrdp-sesman.log 2>/dev/null
echo ""
echo "=== 当前 X 显示 ==="
ls /tmp/.X11-unix/ 2>/dev/null