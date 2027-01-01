#!/bin/bash
echo "=== 假命令还在吗 ==="
ls /usr/local/bin/systemctl /usr/local/bin/dbus-send 2>&1 | head -3
echo ""
sleep 80
echo "=== 80s 后 ==="
echo "半装包: $(dpkg -l 2>/dev/null | grep -c '^i[UF]')"
echo "dpkg 进程: $(pgrep -c dpkg || echo 0)"
ps -eo pid,etime,stat,cmd | grep -E "postinst|dpkg --configure" | grep -v grep | head -4