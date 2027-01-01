#!/bin/bash
cd /opt/ardupilot-src/ardupilot
pkill -9 -f "git submodule" 2>/dev/null
echo "=== submodule 现状 ==="
for d in modules/*/; do
  n=$(ls -A "$d" 2>/dev/null | wc -l)
  echo "$n  $d"
done
echo ""
echo "=== 开始编译 ==="
time ./waf copter 2>&1 | tail -20
echo ""
echo "=== 产物 ==="
ls -lh build/sitl/bin/ 2>/dev/null