#!/bin/bash
sleep 100
echo "=== 半装包数 ==="
dpkg -l 2>/dev/null | grep -c '^i[UF]' || echo 0
echo "=== 日志尾 ==="
tail -4 /tmp/dpkg_cfg.log 2>/dev/null
echo "=== 当前在跑哪个 postinst ==="
ps -eo pid,etime,stat,cmd | grep -E "postinst|invoke-rc" | grep -v grep | head -5
echo "(空=没卡在脚本)"