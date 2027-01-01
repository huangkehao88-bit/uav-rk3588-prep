#!/bin/bash
echo "=== language-selector 子进程 ==="
ps -ef --forest | grep -A4 "language-selector-common.postinst" | grep -v grep | head -8
echo ""
echo "=== 有没有 locale-gen 在跑 ==="
pgrep -a locale-gen | head -2
pgrep -a dpkg-reconfigure | head -2
echo "(空=没有)"
echo ""
sleep 60
echo "=== 60s 后 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
tail -3 /tmp/dpkg_cfg.log 2>/dev/null