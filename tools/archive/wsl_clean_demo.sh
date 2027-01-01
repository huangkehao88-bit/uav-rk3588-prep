#!/bin/bash
pkill -9 -f "ign gazebo" 2>/dev/null
pkill -9 -f "detector_node" 2>/dev/null
pkill -9 -f "parameter_bridge" 2>/dev/null
pkill -9 -f "rqt_image_view" 2>/dev/null
sleep 2
echo "剩余:"
pgrep -af "ign gazebo|detector_node|rqt_image" || echo "  已清空"
echo ""
echo "=== 当前负载 ==="
uptime
nproc