#!/bin/bash
cd /opt/ardupilot-src/ardupilot
echo "=== modules 目录 ==="
ls modules/ 2>/dev/null
echo ""
echo "=== 再跑 configure ==="
./waf configure --board sitl 2>&1 | tail -25