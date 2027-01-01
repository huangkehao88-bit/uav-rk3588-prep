#!/bin/bash
sleep 110
echo "=== 半装包数 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== 日志尾 ==="
tail -3 /tmp/dpkg_cfg.log 2>/dev/null
echo "=== 完成标记 ==="
ls /tmp/dpkg_done 2>&1 | head -1