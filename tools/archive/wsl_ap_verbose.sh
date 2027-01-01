#!/bin/bash
cd /opt/ardupilot-src/ardupilot
pkill -9 -f "waf copter" 2>/dev/null
sleep 2
echo "=== verbose 单线程跑 90 秒，看停在哪 ==="
timeout 90 ./waf copter -j 1 -v 2>&1 | tail -30
echo ""
echo "=== 退出码 $? ==="
echo "=== .o 数量 ==="
find build -name "*.o" 2>/dev/null | wc -l