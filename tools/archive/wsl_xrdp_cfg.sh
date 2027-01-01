#!/bin/bash
ls -la /run/xrdp/ 2>&1 | head -8
ls -la /var/run/xrdp/ 2>&1 | head -8
echo "=== xrdp.ini ==="
grep -E "^port|^\[|crypt_level|security_layer" /etc/xrdp/xrdp.ini | head -12
echo "=== 进程 ==="
pgrep -a xrdp | head -4