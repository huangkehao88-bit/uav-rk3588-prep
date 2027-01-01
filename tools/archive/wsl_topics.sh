#!/bin/bash
echo "=== detector 的话题 ==="
grep -nE "create_publisher|create_subscription|image_transport|Publisher\(" /mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_detector/uav_detector/detector_node.py | head -10
echo ""
echo "=== launch 文件 ==="
cat /mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_detector/launch/detect.launch.py | head -40