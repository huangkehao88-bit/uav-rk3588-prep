#!/bin/bash
for i in $(seq 1 40); do
  if [ -f /tmp/dpkg_done ]; then
    echo "=== dpkg 配置完成（第 ${i}0 秒）==="
    break
  fi
  sleep 10
done
echo "--- 最后 8 行 ---"
tail -8 /tmp/dpkg_cfg.log 2>/dev/null
echo ""
echo "--- 半装包数 ---"
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0