#!/bin/bash
for i in $(seq 1 18); do
  [ -f /tmp/dpkg5.rc ] && break
  sleep 10
done
echo "=== 退出码 ==="
cat /tmp/dpkg5.rc 2>/dev/null || echo "(仍在跑)"
echo "=== 半装包 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== 剩哪些 ==="
dpkg -l 2>/dev/null | awk '$1 ~ /^i[UF]/{print $1, $2}' | head -10
echo "=== 日志尾 5 ==="
tail -5 /tmp/dpkg5.log 2>/dev/null