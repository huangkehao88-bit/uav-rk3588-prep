#!/bin/bash
cd /opt/ardupilot-src/ardupilot
echo "=== 检查各 submodule 是否为空 ==="
for d in modules/*/; do
  n=$(ls -A "$d" 2>/dev/null | wc -l)
  echo "$n  $d"
done
echo ""
echo "=== 初始化 littlefs ==="
git submodule update --init --depth 1 modules/littlefs 2>&1 | tail -4
ls modules/littlefs/ | head -6