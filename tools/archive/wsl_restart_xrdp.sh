#!/bin/bash
echo "=== 停掉旧 xrdp/sesman ==="
pkill -9 xrdp-sesman 2>/dev/null
pkill -9 xrdp 2>/dev/null
sleep 2
rm -f /run/xrdp/sockdir/* 2>/dev/null
echo "=== 重起 sesman + xrdp ==="
/usr/sbin/xrdp-sesman
sleep 2
/usr/sbin/xrdp
sleep 2
pgrep -a xrdp | head -3
echo "=== 3390 ==="
ss -tln 2>/dev/null | grep 3390
echo "=== 日志清空重记 ==="
: > /var/log/xrdp.log
: > /var/log/xrdp-sesman.log
echo ok