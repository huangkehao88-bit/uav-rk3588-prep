#!/bin/bash
cd /opt/ardupilot-src/ardupilot
echo "=== submodules 状态 ==="
ls Modules/ 2>/dev/null
echo "--- mavlink ---"
ls Modules/mavlink 2>/dev/null | head -5 || echo "  空"
echo ""
echo "=== 初始化需要的 submodule ==="
git submodule update --init --depth 1 Modules/mavlink 2>&1 | tail -6
echo ""
ls Modules/mavlink/ | head -5
echo ""
echo "=== configure ==="
./waf configure --board sitl 2>&1 | tail -20