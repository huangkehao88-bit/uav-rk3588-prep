#!/bin/bash
pgrep -u hkh -a "xfce4-session|xfwm4|xfdesktop" | head -4
echo "--- sesman ---"
tail -6 /var/log/xrdp-sesman.log 2>/dev/null