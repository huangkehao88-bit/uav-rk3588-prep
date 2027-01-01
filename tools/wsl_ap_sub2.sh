#!/bin/bash
cd /opt/ardupilot-src/ardupilot
echo "=== 批量初始化（跳过 ChibiOS）==="
for m in mavlink lwip picolibc gtest gsoap Micro-CDR Micro-XRCE-DDS-Client gbenchmark; do
  n=$(ls -A "modules/$m" 2>/dev/null | wc -l)
  if [ "$n" -eq 0 ]; then
    echo "--- $m ---"
    git submodule update --init --depth 1 "modules/$m" 2>&1 | tail -2
  fi
done
echo ""
echo "=== 复查 ==="
for d in modules/*/; do
  n=$(ls -A "$d" 2>/dev/null | wc -l)
  echo "$n  $d"
done