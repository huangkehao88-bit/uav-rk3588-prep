#!/bin/bash
echo "=== 当前进程树（找卡住的） ==="
ps -ef --forest | grep -B2 -A4 "postinst" | grep -v grep | head -16
echo ""
echo "=== 所有 postinst 相关进程 ==="
ps -eo pid,ppid,etime,stat,cmd | grep -E "postinst|dbus-send|systemctl|update-" | grep -v grep | head -8
echo ""
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== 日志尾 ==="
tail -3 /tmp/dpkg4.log 2>/dev/null