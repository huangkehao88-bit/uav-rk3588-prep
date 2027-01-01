#!/bin/bash
for i in $(seq 1 24); do
  [ -f /tmp/dpkg_done2 ] && break
  sleep 10
done
echo "=== 完成标记 ==="
cat /tmp/dpkg_done2 2>/dev/null || echo "(未完成)"
echo ""
echo "=== 半装包数 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo ""
echo "=== 日志尾 12 行 ==="
tail -12 /tmp/dpkg_cfg2.log 2>/dev/null