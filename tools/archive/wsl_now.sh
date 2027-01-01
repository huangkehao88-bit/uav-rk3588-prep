#!/bin/bash
echo "=== xfce 进程 ==="
pgrep -u hkh -a "xfce4-session|xfwm4|xfdesktop" | head -5
echo "=== sesman 尾 ==="
tail -6 /var/log/xrdp-sesman-now.log
echo "=== xrdp 尾 ==="
tail -4 /var/log/xrdp-now.log