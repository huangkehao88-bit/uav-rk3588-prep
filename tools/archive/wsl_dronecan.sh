#!/bin/bash
cd /opt/ardupilot-src/ardupilot
echo "=== DroneCAN 现状 ==="
ls modules/DroneCAN/
echo ""
echo "=== 递归初始化 ==="
git submodule update --init --recursive --depth 1 modules/DroneCAN 2>&1 | tail -8
echo ""
echo "=== 复查 ==="
ls modules/DroneCAN/dronecan_dsdlc/ 2>/dev/null | head -5
echo ""
echo "=== 其他模块是否也缺递归 ==="
for m in mavlink lwip littlefs picolibc; do
  echo "--- $m ---"
  git submodule status --recursive "modules/$m" 2>/dev/null | head -3
done