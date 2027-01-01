#!/bin/bash
echo "=== dpkg 完成标记 ==="
ls -la /tmp/dpkg_done 2>&1 | head -2
echo ""
echo "=== 日志尾部 ==="
tail -6 /tmp/dpkg_cfg.log 2>/dev/null
echo ""
echo "=== 半装包数 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo ""
echo "=== dpkg 进程 ==="
pgrep -c dpkg || echo 0