#!/bin/bash
cd /opt/ardupilot-src/ardupilot
echo "=== 杀掉所有 waf 进程 ==="
pkill -9 -f "waf copter" 2>/dev/null
pkill -9 -f "waf-light" 2>/dev/null
for p in $(pgrep -f "import os, sys, traceback, base64" 2>/dev/null); do kill -9 $p 2>/dev/null; done
sleep 3
pgrep -af "waf" | head -3 || echo "  已清空"
echo ""
echo "=== 清 build ==="
rm -rf build
echo "已清"
echo ""
echo "=== 重新 configure ==="
./waf configure --board sitl 2>&1 | tail -5
echo ""
echo "=== 编译（-j 8 降并行，避开 jobserver 死锁）==="
timeout 1500 ./waf copter -j 8 2>&1 | tail -18
echo ""
echo "=== 产物 ==="
ls -lh build/sitl/bin/ 2>/dev/null