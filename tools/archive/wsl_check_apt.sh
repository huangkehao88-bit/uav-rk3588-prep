#!/bin/bash
echo "apt: $(pgrep -c apt-get)  dpkg: $(pgrep -c dpkg)"
echo "--- 最近 dpkg 动作 ---"
tail -3 /var/log/apt/term.log 2>/dev/null
echo "--- GNOME 包 ---"
dpkg -l gnome-shell 2>/dev/null | grep '^ii' | cut -c1-60
