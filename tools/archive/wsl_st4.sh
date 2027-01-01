#!/bin/bash
for i in $(seq 1 13); do
  [ -f /tmp/dpkg_done ] && break
  sleep 10
done
echo "=== 完成标记 ==="
ls /tmp/dpkg_done 2>&1 | head -1
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== 日志尾 ==="
tail -6 /tmp/dpkg_cfg.log 2>/dev/null
echo "=== 当前 postinst ==="
ps -eo pid,etime,stat,cmd | grep postinst | grep -v grep | head -3