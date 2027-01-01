#!/bin/bash
echo "=== 假 systemctl 是否已清 ==="
ls -la /usr/local/bin/systemctl 2>&1 | head -2
echo ""
echo "=== 半装包数量 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo ""
echo "=== dpkg 还在跑吗 ==="
pgrep -a dpkg | head -3
echo "(空=没在跑)"
echo ""
echo "=== gnome 包 ==="
dpkg -l gnome-shell ubuntu-session 2>/dev/null | grep '^ii' | cut -d' ' -f1-3
echo ""
echo "=== systemctl ==="
systemctl is-system-running 2>&1 | head -1