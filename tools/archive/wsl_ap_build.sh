#!/bin/bash
cd /opt/ardupilot-src/ardupilot
echo "=== 编译 ArduCopter ==="
time ./waf copter 2>&1 | tail -30
echo ""
echo "=== 产物 ==="
ls -lh build/sitl/bin/ 2>/dev/null