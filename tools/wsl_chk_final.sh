#!/bin/bash
pgrep -u hkh -a "xfce4-session|xfwm4|xfdesktop|xfce4-panel" | head -4
echo "--- sockdir ---"
ls -la /run/xrdp/sockdir/
echo "--- Xorg 错误 ---"
tail -6 /home/hkh/.xorgxrdp.10.log 2>/dev/null