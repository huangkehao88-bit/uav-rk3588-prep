#!/bin/bash
pgrep -u hkh -a "gnome-shell|gnome-session" | head -4
echo "--- sesman ---"
tail -5 /var/log/xrdp-sesman.log