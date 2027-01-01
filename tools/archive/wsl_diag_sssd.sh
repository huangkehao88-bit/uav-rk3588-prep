#!/bin/bash
echo "=== sssd 进程树 ==="
ps -ef --forest | grep -A5 "sssd-common.postinst" | grep -v grep | head -12
echo ""
echo "=== 卡在内核哪个调用 ==="
for p in $(pgrep -f sssd-common.postinst); do
  echo "pid $p: $(cat /proc/$p/wchan 2>/dev/null)"
  ls -l /proc/$p/fd 2>/dev/null | tail -4
done
echo ""
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0