#!/bin/bash
pkill -9 xrdp-sesman 2>/dev/null
pkill -9 xrdp 2>/dev/null
sleep 2
rm -f /var/run/xrdp/xrdp-sesman.pid /var/run/xrdp/xrdp.pid /run/xrdp/*.pid 2>/dev/null
ls -la /var/run/xrdp/ 2>&1 | head -8
echo "=== 重起 ==="
/usr/sbin/xrdp-sesman
sleep 2
/usr/sbin/xrdp
sleep 3
echo "=== 进程 ==="
pgrep -a xrdp | head -4
echo "=== 3390 ==="
ss -tln 2>/dev/null | grep 3390