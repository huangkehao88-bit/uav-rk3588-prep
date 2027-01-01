#!/bin/bash
echo "=== 找 onnx/rknn 模型 ==="
find /mnt/d/Projects -name "*.onnx" 2>/dev/null | head -8
echo "--- home 下 ---"
find /home/hkh /root -name "*.onnx" 2>/dev/null | head -5
echo ""
echo "=== detector_node 读模型的参数 ==="
grep -nE "onnx|model_path|declare_parameter" /mnt/d/Projects/uav-rk3588-prep/ros2_ws/src/uav_detector/uav_detector/detector_node.py | head -12
echo ""
echo "=== ArduPilot clone ==="
du -sh /opt/ardupilot-src/ardupilot 2>/dev/null
pgrep -f "git clone" >/dev/null && echo "进行中" || echo "已结束"