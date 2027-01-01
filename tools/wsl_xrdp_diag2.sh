#!/bin/bash
# 停掉 WSLg 里的 xfce
pkill -f xfce4-session 2>/dev/null
pkill -f xfce4-panel 2>/dev/null
pkill -f dbus-run-session 2>/dev/null
sleep 1
echo "=== .xsession-errors ==="
cat /home/hkh/.xsession-errors 2>/dev/null | tail -40
echo ""
echo "=== xorgxrdp 日志（最后 40 行）==="
ls -la /home/hkh/.xorgxrdp.*.log 2>/dev/null
tail -40 /home/hkh/.xorgxrdp.10.log 2>/dev/null
echo ""
echo "=== 检查 GLX 模块 ==="
ls /usr/lib/xorg/modules/extensions/ | head
echo ""
echo "=== xfwm4 版本 ==="
xfwm4 --version 2>&1 | head -3
