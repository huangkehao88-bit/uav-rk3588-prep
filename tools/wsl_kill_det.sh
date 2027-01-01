#!/bin/bash
kill -9 8050 8052 2>/dev/null
pkill -9 -f "ros2 launch uav_detector" 2>/dev/null
sleep 2
pgrep -af "detector_node" || echo "detector 已清空"
echo ""
echo "=== 编译进度 ==="
pgrep -af "waf copter|g\\+\\+|cc1plus" | head -3
echo "产物:"
ls -lh /opt/ardupilot-src/ardupilot/build/sitl/bin/ 2>/dev/null || echo "  还没出"
uptime