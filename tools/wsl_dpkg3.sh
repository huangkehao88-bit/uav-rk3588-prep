#!/bin/bash
rm -f /tmp/dpkg3.log /tmp/dpkg3.rc
export DEBIAN_FRONTEND=noninteractive
export APT_LISTCHANGES_FRONTEND=none
nohup bash -c 'dpkg --configure -a > /tmp/dpkg3.log 2>&1; echo $? > /tmp/dpkg3.rc' > /dev/null 2>&1 &
sleep 8
echo "=== 是否在跑 ==="
pgrep -c dpkg || echo 0
echo "=== 日志 ==="
tail -5 /tmp/dpkg3.log 2>/dev/null