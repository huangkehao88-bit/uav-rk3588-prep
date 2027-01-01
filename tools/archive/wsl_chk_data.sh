#!/bin/bash
source /opt/ros/humble/setup.bash
WS=/mnt/d/Projects/uav-rk3588-prep/ros2_ws
cd "$WS" && source install/setup.bash
echo "=== ign 话题 ==="
ign topic -l 2>/dev/null | grep -iE "camera|image" | head -8
echo ""
echo "=== ROS 话题数据量 ==="
timeout 6 ros2 topic hz /camera/image_raw 2>&1 | head -4
echo "--- detections ---"
timeout 6 ros2 topic hz /detections 2>&1 | head -4
echo "--- detections/image ---"
timeout 6 ros2 topic hz /detections/image 2>&1 | head -4
echo ""
echo "=== bridge 日志 ==="
tail -6 /tmp/demo/bridge.log